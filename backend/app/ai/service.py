"""Service wrapper invoking the central Academic Assessment Agent with automatic Gemini failover.

Failover rules:
- Tries configured primary model first, then backups in exact .env order.
- Fails over ONLY on transient HTTP 503 (UNAVAILABLE), HTTP 504 / timeout (DEADLINE_EXCEEDED),
  or model-specific HTTP 429 (RESOURCE_EXHAUSTED / rate limit).
- Never retries the same model repeatedly.
- Never falls back on invalid API key (401/403), malformed requests (400), or config errors.
- Enforces a strict overall request deadline across all attempts.
- Never leaks API keys in logs or error messages.
"""

from __future__ import annotations

import logging
import time
from typing import Callable

from fastapi import HTTPException, status
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage
from sqlalchemy.orm import Session

from app.ai.graph import build_assessment_agent_graph
from app.ai.llm import (
    GeminiNotConfiguredError,
    get_configured_model_chain,
    get_gemini_chat_model,
)
from app.ai.state import (
    AGENT_NAME,
    ORCHESTRATOR_NAME,
    WORKFLOW_DEFINITIONS,
    allowed_workflows_for_role,
)
from app.ai.tools import AVAILABLE_TOOL_NAMES, build_agent_tools
from app.api.routes.courses import assert_course_access, get_course_with_relations
from app.core.config import get_settings
from app.models.user import User
from app.rag.embeddings import EmbeddingProvider
from app.rag.vector_store import ChromaVectorStore
from app.schemas.agent import (
    AgentRunResponse,
    AgentStatusResponse,
    ToolExecutionSummary,
)
from app.schemas.rag import RagSourceReference

logger = logging.getLogger(__name__)

_MIN_ATTEMPT_TIMEOUT_SECONDS = 3.0


def _classify_error_category(exc: Exception) -> tuple[str, int, bool]:
    """Return (category_label, http_status_code, should_failover)."""
    err_text = str(exc)
    err_lower = err_text.lower()
    err_upper = err_text.upper()
    code = getattr(exc, "code", None)

    # Non-retryable auth / permission errors
    if (
        code in (401, 403)
        or "API_KEY_INVALID" in err_upper
        or "INVALID_ARGUMENT" in err_upper and "key" in err_lower
        or ("api key" in err_lower and ("invalid" in err_lower or "expired" in err_lower or "not valid" in err_lower))
        or "PERMISSION_DENIED" in err_upper
        or "UNAUTHENTICATED" in err_upper
    ):
        return "auth_error", status.HTTP_401_UNAUTHORIZED, False

    # Non-retryable malformed request / unsupported config errors
    if code == 400 or "INVALID_ARGUMENT" in err_upper or "unsupported" in err_lower and "thinking" in err_lower:
        return "bad_request", status.HTTP_400_BAD_REQUEST, False

    # Timeout / 504 DEADLINE_EXCEEDED -> failover allowed
    if (
        isinstance(exc, TimeoutError)
        or code == 504
        or "DEADLINE_EXCEEDED" in err_upper
        or "504" in err_text
        or "timed out" in err_lower
        or "timeout" in err_lower
    ):
        return "timeout_504", status.HTTP_504_GATEWAY_TIMEOUT, True

    # Rate limit / 429 -> failover allowed (different models have separate Free Tier RPM/RPD buckets)
    if (
        code == 429
        or "429" in err_text
        or "RESOURCE_EXHAUSTED" in err_upper
        or "quota" in err_lower
        or "rate limit" in err_lower
        or "too many requests" in err_lower
    ):
        return "rate_limit_429", status.HTTP_429_TOO_MANY_REQUESTS, True

    # Temporary service overload / 503 -> failover allowed
    if (
        code == 503
        or "503" in err_text
        or "UNAVAILABLE" in err_upper
        or "overloaded" in err_lower
        or "high demand" in err_lower
    ):
        return "unavailable_503", status.HTTP_503_SERVICE_UNAVAILABLE, True

    # Missing model / 404 -> non-transient config error, do not mask silently
    if code == 404 or "NOT_FOUND" in err_upper:
        return "model_not_found", status.HTTP_404_NOT_FOUND, False

    return "api_error", status.HTTP_502_BAD_GATEWAY, False


def _format_failure_http_exception(
    attempts: list[dict[str, str]],
    last_status: int,
    deadline_hit: bool = False,
) -> HTTPException:
    """Build a clear HTTP error summarizing every attempted model and its error category."""
    if len(attempts) == 1:
        only = attempts[0]
        cat = only["category"]
        model = only["model"]
        if cat == "auth_error":
            return HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Gemini API key is invalid or unauthorized. Check GEMINI_API_KEY in backend/.env.",
            )
        if cat == "bad_request":
            return HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Malformed or unsupported Gemini request for model '{model}': {only['detail']}",
            )
        if cat == "timeout_504":
            return HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=f"The Gemini API request timed out on {model} ({cat}). Please try again shortly.",
            )
        if cat == "rate_limit_429":
            return HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Gemini Free Tier rate limit reached on {model} ({cat}). "
                    "Wait a minute before retrying, or check https://aistudio.google.com/rate-limit."
                ),
            )
        if cat == "unavailable_503":
            return HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Gemini model {model} is temporarily unavailable or overloaded ({cat}). Please retry shortly.",
            )
        return HTTPException(
            status_code=last_status,
            detail=f"Academic Assessment Agent failed on {model} ({cat}): {only['detail']}",
        )

    summary_parts = [f"{a['model']} [{a['category']}]" for a in attempts]
    deadline_note = " Overall request deadline reached." if deadline_hit else ""
    return HTTPException(
        status_code=last_status,
        detail=(
            f"All attempted Gemini models failed: {', '.join(summary_parts)}.{deadline_note} "
            "Please wait briefly and retry."
        ),
    )


def _redact_secret(text: str, secret: str) -> str:
    if secret and secret in text:
        return text.replace(secret, "<REDACTED>")
    return text


def get_agent_status(user_role: str) -> AgentStatusResponse:
    settings = get_settings()
    return AgentStatusResponse(
        agent_name=AGENT_NAME,
        orchestrator=ORCHESTRATOR_NAME,
        phase=settings.phase,
        gemini_enabled=settings.gemini_enabled,
        gemini_configured=settings.gemini_configured,
        model_id=settings.gemini_model_id,
        fallback_models=settings.gemini_fallback_model_list,
        supported_workflows=allowed_workflows_for_role(user_role),
        available_tools=list(AVAILABLE_TOOL_NAMES),
    )


def run_assessment_agent(
    db: Session,
    user: User,
    message: str,
    workflow: str | None = None,
    course_id: int | None = None,
    include_rag: bool = True,
    allow_tools: bool = True,
    llm_override: BaseChatModel | None = None,
    model_factory: Callable[[str, float], BaseChatModel] | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> AgentRunResponse:
    """Validate permissions, run the central LangGraph agent with failover, and return verified output."""
    settings = get_settings()

    if workflow is not None:
        wf_clean = workflow.strip().lower()
        if wf_clean not in WORKFLOW_DEFINITIONS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown workflow '{workflow}'.",
            )
        if wf_clean not in allowed_workflows_for_role(user.role.name):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Workflow '{wf_clean}' is not permitted for role {user.role.name}.",
            )
        workflow = wf_clean

    if course_id is not None:
        course = get_course_with_relations(db, course_id)
        assert_course_access(db, course, user)

    tools = build_agent_tools(
        db=db,
        user=user,
        default_course_id=course_id,
        include_rag=include_rag,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )

    initial_state = {
        "messages": [HumanMessage(content=message.strip())],
        "user_id": user.id,
        "user_role": user.role.name,
        "user_name": user.full_name,
        "course_id": course_id,
        "requested_workflow": workflow,
        "workflow": "general_academic",
        "include_rag": include_rag,
        "tool_steps": 0,
        "max_tool_steps": settings.agent_max_tool_steps,
        "gemini_calls": 0,
        "preloaded_context": "",
        "tool_executions": [],
        "rag_sources": [],
        "validation_warnings": [],
        "final_answer": "",
    }

    # Build ordered attempt chain
    if llm_override is not None:
        override_name = str(getattr(llm_override, "model", None) or settings.gemini_model_id)
        model_chain = [override_name]
    else:
        if not settings.gemini_enabled:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Gemini AI integration is disabled (GEMINI_ENABLED=false in backend/.env).",
            )
        if not settings.gemini_api_key.strip() or not settings.gemini_model_id.strip():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY and GEMINI_MODEL_ID "
                    "in backend/.env (obtain a free-tier key from Google AI Studio)."
                ),
            )
        model_chain = get_configured_model_chain(settings)

    t_overall = time.perf_counter()
    overall_deadline = t_overall + max(5.0, float(settings.gemini_overall_deadline_seconds))
    attempts: list[dict[str, str]] = []
    last_status = status.HTTP_503_SERVICE_UNAVAILABLE
    deadline_hit = False

    for idx, candidate_model in enumerate(model_chain):
        remaining_s = overall_deadline - time.perf_counter()
        if idx > 0 and remaining_s < _MIN_ATTEMPT_TIMEOUT_SECONDS:
            deadline_hit = True
            logger.warning(
                "Agent failover stopped: overall deadline reached (remaining_s=%.1f, tried=%s)",
                remaining_s,
                [a["model"] for a in attempts],
            )
            break

        attempt_timeout = (
            min(float(settings.gemini_timeout_seconds), max(_MIN_ATTEMPT_TIMEOUT_SECONDS, remaining_s))
            if llm_override is None
            else float(settings.gemini_timeout_seconds)
        )

        logger.info(
            "Agent run attempt %d/%d (model=%s, role=%s, course_id=%s, include_rag=%s, allow_tools=%s, timeout_s=%.1f)",
            idx + 1,
            len(model_chain),
            candidate_model,
            user.role.name,
            course_id,
            include_rag,
            allow_tools,
            attempt_timeout,
        )

        try:
            if llm_override is not None:
                llm = llm_override
            elif model_factory is not None:
                llm = model_factory(candidate_model, attempt_timeout)
            else:
                llm = get_gemini_chat_model(model_id=candidate_model, timeout_seconds=attempt_timeout)
        except GeminiNotConfiguredError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        compiled_graph = build_assessment_agent_graph(
            llm=llm,
            tools=tools,
            db=db,
            user=user,
            embedding_provider=embedding_provider,
            vector_store=vector_store,
            allow_tools=allow_tools,
        )

        try:
            result_state = compiled_graph.invoke(initial_state)
            attempted_models = [a["model"] for a in attempts] + [candidate_model]
            total_ms = (time.perf_counter() - t_overall) * 1000
            logger.info(
                "Agent run completed (model=%s, fallback_used=%s, attempted=%s, workflow=%s, gemini_calls=%d, sources=%d, elapsed_ms=%.1f)",
                candidate_model,
                idx > 0,
                attempted_models,
                result_state.get("workflow", "general_academic"),
                result_state.get("gemini_calls", 0),
                len(result_state.get("rag_sources", [])),
                total_ms,
            )

            sources = [RagSourceReference(**s) for s in result_state.get("rag_sources", [])]
            tool_execs = [ToolExecutionSummary(**t) for t in result_state.get("tool_executions", [])]
            warnings = list(result_state.get("validation_warnings", []))
            if idx > 0:
                warnings.append(
                    f"Primary model unavailable; answered using backup model '{candidate_model}'."
                )

            return AgentRunResponse(
                agent_name=AGENT_NAME,
                orchestrator=ORCHESTRATOR_NAME,
                model_id=candidate_model,
                fallback_used=idx > 0,
                attempted_models=attempted_models,
                workflow=result_state.get("workflow", "general_academic"),
                course_id=course_id,
                answer=result_state.get("final_answer", ""),
                sources=sources,
                tool_executions=tool_execs,
                validation_warnings=warnings,
            )
        except HTTPException:
            raise
        except Exception as exc:
            category, http_code, should_failover = _classify_error_category(exc)
            last_status = http_code
            safe_detail = _redact_secret(str(exc), settings.gemini_api_key.strip())[:240]
            attempts.append(
                {
                    "model": candidate_model,
                    "category": category,
                    "detail": safe_detail,
                }
            )
            logger.warning(
                "Agent model failed (model=%s, category=%s, failover=%s, error_type=%s)",
                candidate_model,
                category,
                should_failover,
                type(exc).__name__,
            )
            if not should_failover:
                raise _format_failure_http_exception(attempts, http_code) from exc

    raise _format_failure_http_exception(attempts, last_status, deadline_hit=deadline_hit)
