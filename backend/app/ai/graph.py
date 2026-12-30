"""Single central LangGraph StateGraph for the Academic Assessment Agent."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.ai.prompts import build_system_prompt
from app.ai.state import WORKFLOW_DEFINITIONS, AgentState, allowed_workflows_for_role
from app.models.clo import CLO
from app.models.course import Course
from app.models.user import User
from app.rag.embeddings import EmbeddingProvider
from app.rag.service import search_documents_with_diagnostics
from app.rag.vector_store import ChromaVectorStore

logger = logging.getLogger(__name__)


def classify_workflow(message: str, role: str, requested_workflow: str | None = None) -> str:
    """Select workflow deterministically without burning extra LLM quota."""
    allowed = set(allowed_workflows_for_role(role))
    if requested_workflow:
        candidate = requested_workflow.strip().lower()
        if candidate in WORKFLOW_DEFINITIONS and candidate in allowed:
            return candidate

    lowered = message.lower()
    for wf_key, meta in WORKFLOW_DEFINITIONS.items():
        if wf_key not in allowed:
            continue
        if any(kw in lowered for kw in meta["keywords"]):
            return wf_key

    return "general_academic"


def _extract_text_content(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return "\n".join(parts).strip()
    return str(content).strip() if content is not None else ""


def _summarize_tool_output(tool_name: str, raw_output: str) -> str:
    try:
        data = json.loads(raw_output)
    except (json.JSONDecodeError, TypeError):
        return str(raw_output)[:180]

    if tool_name == "retrieve_course_knowledge":
        return f"Retrieved {data.get('result_count', 0)} source chunk(s)."
    if tool_name == "get_course_clos":
        return f"Loaded {len(data.get('clos', []))} CLO(s) for {data.get('course_code', 'course')}."
    if tool_name == "calculate_marks_distribution":
        return f"Actual total {data.get('actual_total_marks')} / {data.get('expected_total_marks')} (valid={data.get('is_total_valid')})."
    if tool_name == "validate_clo_coverage":
        return f"Coverage {data.get('coverage_percentage')}% (missing: {', '.join(data.get('missing_clos', [])) or 'none'})."
    if tool_name == "count_questions_and_marks":
        return f"{data.get('total_questions')} question(s), {data.get('total_marks')} total marks."
    if tool_name == "calculate_student_performance":
        return f"Overall {data.get('overall_percentage')}% (weak CLOs: {', '.join(data.get('weak_clos', [])) or 'none'})."
    return "Tool completed."


def build_assessment_agent_graph(
    llm: BaseChatModel,
    tools: list[BaseTool],
    db: Session | None = None,
    user: User | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
    allow_tools: bool = True,
):
    """Compile the single central Academic Assessment Agent LangGraph workflow."""
    tool_map: dict[str, BaseTool] = {t.name: t for t in tools} if allow_tools else {}
    llm_runnable = llm.bind_tools(tools) if (allow_tools and tools) else llm

    def route_workflow(state: AgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        last_msg = _extract_text_content(state["messages"][-1].content) if state["messages"] else ""
        selected = classify_workflow(
            message=last_msg,
            role=state["user_role"],
            requested_workflow=state.get("requested_workflow"),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        logger.info("Agent stage=route_workflow workflow=%s elapsed_ms=%.1f", selected, elapsed_ms)
        return {"workflow": selected}

    def gather_context(state: AgentState) -> dict[str, Any]:
        """Pre-fetch permitted CLOs and RAG passages deterministically to avoid an extra Gemini call."""
        t0 = time.perf_counter()
        context_sections: list[str] = []
        rag_sources = list(state.get("rag_sources", []))
        executions = list(state.get("tool_executions", []))
        seen_chunk_ids = {s.get("chunk_id") for s in rag_sources}

        course_id = state.get("course_id")
        last_msg = _extract_text_content(state["messages"][-1].content) if state["messages"] else ""

        clo_count = 0
        clo_ms = 0.0
        if db is not None and user is not None and course_id is not None:
            t_clo = time.perf_counter()
            course = db.query(Course).filter(Course.id == course_id).first()
            if course:
                clos = (
                    db.query(CLO)
                    .filter(CLO.course_id == course_id)
                    .order_by(CLO.order_index, CLO.code)
                    .all()
                )
                clo_count = len(clos)
                if clos:
                    lines = [
                        f"- {c.code}: {c.description}"
                        + (f" (Bloom: {c.bloom_level})" if c.bloom_level else "")
                        + (f" [Topics: {c.topic_references}]" if c.topic_references else "")
                        for c in clos
                    ]
                    context_sections.append(
                        f"Course CLOs for {course.code} ({course.title}):\n" + "\n".join(lines)
                    )
                    executions.append(
                        {
                            "tool_name": "get_course_clos",
                            "arguments": {"course_id": course_id, "prefetched": True},
                            "summary": f"Pre-loaded {clo_count} CLO(s) for {course.code}.",
                        }
                    )
            clo_ms = (time.perf_counter() - t_clo) * 1000

        rag_count = 0
        rag_ms = 0.0
        rag_skipped = False
        if state.get("include_rag") and db is not None and user is not None and len(last_msg) >= 2:
            t_rag = time.perf_counter()
            try:
                refs, rag_diag = search_documents_with_diagnostics(
                    db=db,
                    user=user,
                    query=last_msg,
                    course_id=course_id,
                    top_k=4,
                    embedding_provider=embedding_provider,
                    vector_store=vector_store,
                )
                rag_count = len(refs)
                if refs:
                    rag_lines: list[str] = []
                    for ref in refs:
                        dumped = ref.model_dump()
                        cid = dumped.get("chunk_id")
                        if cid and cid not in seen_chunk_ids:
                            seen_chunk_ids.add(cid)
                            rag_sources.append(dumped)
                        rag_lines.append(f"[{ref.citation}] {ref.text}")
                    context_sections.append(
                        "Retrieved Course Passages (cite using the exact bracketed citation):\n"
                        + "\n\n".join(rag_lines)
                    )
                    executions.append(
                        {
                            "tool_name": "retrieve_course_knowledge",
                            "arguments": {"course_id": course_id, "top_k": 4, "prefetched": True},
                            "summary": f"Pre-loaded {rag_count} source chunk(s).",
                        }
                    )
                else:
                    rag_skipped = True
                    context_sections.append(
                        f"Retrieved Course Passages: none available ({rag_diag.code}: {rag_diag.message})"
                    )
                    executions.append(
                        {
                            "tool_name": "retrieve_course_knowledge",
                            "arguments": {"course_id": course_id, "top_k": 4, "prefetched": True},
                            "summary": f"0 chunks ({rag_diag.code}): {rag_diag.message}",
                        }
                    )
            except Exception as exc:
                rag_skipped = True
                logger.warning("Agent pre-fetch RAG failed (continuing without RAG): %s", type(exc).__name__)
            rag_ms = (time.perf_counter() - t_rag) * 1000

        total_ms = (time.perf_counter() - t0) * 1000
        logger.info(
            "Agent stage=gather_context clo_count=%d clo_ms=%.1f rag_count=%d rag_ms=%.1f rag_empty_or_skipped=%s elapsed_ms=%.1f",
            clo_count,
            clo_ms,
            rag_count,
            rag_ms,
            rag_skipped,
            total_ms,
        )
        return {
            "preloaded_context": "\n\n".join(context_sections),
            "rag_sources": rag_sources,
            "tool_executions": executions,
        }

    def agent_node(state: AgentState) -> dict[str, Any]:
        call_num = state.get("gemini_calls", 0) + 1
        system_prompt = build_system_prompt(
            user_role=state["user_role"],
            user_name=state["user_name"],
            workflow=state["workflow"],
            course_id=state.get("course_id"),
            preloaded_context=state.get("preloaded_context", ""),
        )
        messages = [SystemMessage(content=system_prompt), *state["messages"]]
        t0 = time.perf_counter()
        logger.info("Agent stage=gemini_call_start call=%d", call_num)
        try:
            response = llm_runnable.invoke(messages)
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000
            logger.warning(
                "Agent stage=gemini_call_error call=%d elapsed_ms=%.1f error_type=%s",
                call_num,
                elapsed_ms,
                type(exc).__name__,
            )
            raise
        elapsed_ms = (time.perf_counter() - t0) * 1000
        tool_call_count = len(getattr(response, "tool_calls", None) or [])
        logger.info(
            "Agent stage=gemini_call_done call=%d elapsed_ms=%.1f tool_calls=%d",
            call_num,
            elapsed_ms,
            tool_call_count,
        )
        return {"messages": [response], "gemini_calls": call_num}

    def should_continue(state: AgentState) -> str:
        if not state["messages"]:
            return "validate_response"
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        if allow_tools and tool_calls and state.get("tool_steps", 0) < state.get("max_tool_steps", 2):
            return "execute_tools"
        return "validate_response"

    def execute_tools(state: AgentState) -> dict[str, Any]:
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        new_tool_messages: list[ToolMessage] = []
        executions = list(state.get("tool_executions", []))
        rag_sources = list(state.get("rag_sources", []))
        seen_chunk_ids = {s.get("chunk_id") for s in rag_sources}

        for call in tool_calls:
            tool_name = call.get("name", "")
            tool_args = call.get("args") or {}
            call_id = call.get("id") or f"call_{tool_name}"
            target_tool = tool_map.get(tool_name)

            t_tool = time.perf_counter()
            if target_tool is None:
                raw_output = json.dumps({"error": f"Unknown or disallowed tool: {tool_name}"})
            else:
                try:
                    raw_output = str(target_tool.invoke(tool_args))
                except Exception as exc:
                    raw_output = json.dumps({"error": str(exc)})
            tool_ms = (time.perf_counter() - t_tool) * 1000
            logger.info("Agent stage=execute_tool tool=%s elapsed_ms=%.1f", tool_name, tool_ms)

            # Capture verified RAG source references deterministically
            if tool_name == "retrieve_course_knowledge":
                try:
                    parsed = json.loads(raw_output)
                    for src in parsed.get("sources", []):
                        cid = src.get("chunk_id")
                        if cid and cid not in seen_chunk_ids:
                            seen_chunk_ids.add(cid)
                            rag_sources.append(src)
                except (json.JSONDecodeError, TypeError):
                    pass

            executions.append(
                {
                    "tool_name": tool_name,
                    "arguments": tool_args,
                    "summary": _summarize_tool_output(tool_name, raw_output),
                }
            )
            new_tool_messages.append(
                ToolMessage(content=raw_output, tool_call_id=call_id, name=tool_name)
            )

        return {
            "messages": new_tool_messages,
            "tool_steps": state.get("tool_steps", 0) + 1,
            "tool_executions": executions,
            "rag_sources": rag_sources,
        }

    def validate_response(state: AgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        warnings = list(state.get("validation_warnings", []))
        answer = ""

        for msg in reversed(state.get("messages", [])):
            if isinstance(msg, AIMessage):
                text = _extract_text_content(msg.content)
                if text:
                    answer = text
                    break

        if not answer:
            answer = "I completed the tool checks but could not produce a final response."
            warnings.append("Empty final model response encountered.")

        last_msg = state["messages"][-1] if state.get("messages") else None
        if getattr(last_msg, "tool_calls", None) and state.get("tool_steps", 0) >= state.get(
            "max_tool_steps", 2
        ):
            warnings.append("Reached maximum tool execution steps before final synthesis.")

        if re.search(r"\(Page\s+\d+\)", answer, flags=re.IGNORECASE) and not state.get(
            "rag_sources"
        ):
            warnings.append(
                "Response mentions a PDF page reference without retrieved RAG sources; verify carefully."
            )

        elapsed_ms = (time.perf_counter() - t0) * 1000
        logger.info(
            "Agent stage=validate_response gemini_calls=%d warnings=%d elapsed_ms=%.1f",
            state.get("gemini_calls", 0),
            len(warnings),
            elapsed_ms,
        )
        return {
            "final_answer": answer,
            "validation_warnings": warnings,
        }

    graph = StateGraph(AgentState)
    graph.add_node("route_workflow", route_workflow)
    graph.add_node("gather_context", gather_context)
    graph.add_node("agent_node", agent_node)
    graph.add_node("execute_tools", execute_tools)
    graph.add_node("validate_response", validate_response)

    graph.add_edge(START, "route_workflow")
    graph.add_edge("route_workflow", "gather_context")
    graph.add_edge("gather_context", "agent_node")
    graph.add_conditional_edges(
        "agent_node",
        should_continue,
        {
            "execute_tools": "execute_tools",
            "validate_response": "validate_response",
        },
    )
    graph.add_edge("execute_tools", "agent_node")
    graph.add_edge("validate_response", END)

    return graph.compile()
