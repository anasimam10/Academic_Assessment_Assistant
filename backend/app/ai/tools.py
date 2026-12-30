"""Deterministic Python tools and permission-scoped RAG/CLO tools for the central agent."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from langchain_core.tools import BaseTool, tool
from sqlalchemy.orm import Session

from app.api.routes.courses import assert_course_access, get_course_with_relations
from app.models.clo import CLO
from app.models.user import User
from app.rag.embeddings import EmbeddingProvider
from app.rag.service import search_documents
from app.rag.vector_store import ChromaVectorStore


# ---------------------------------------------------------------------------
# Pure Deterministic Academic Functions (zero LLM calls)
# ---------------------------------------------------------------------------


def compute_marks_distribution(
    total_marks: float,
    items: list[dict[str, Any]],
    required_clos: list[str] | None = None,
) -> dict[str, Any]:
    """Calculate exact marks totals, percentages by CLO/type/difficulty, and check validity."""
    actual_total = round(sum(float(item["marks"]) for item in items), 2)
    expected_total = round(float(total_marks), 2)
    diff = round(actual_total - expected_total, 2)

    clo_totals: dict[str, float] = defaultdict(float)
    type_totals: dict[str, float] = defaultdict(float)
    diff_totals: dict[str, float] = defaultdict(float)
    covered_clos: list[str] = []

    for item in items:
        m = float(item["marks"])
        clo = (item.get("clo_code") or "").strip().upper()
        if clo:
            clo_totals[clo] += m
            if clo not in covered_clos:
                covered_clos.append(clo)
        qtype = (item.get("question_type") or "unspecified").strip().lower()
        type_totals[qtype] += m
        difficulty = (item.get("difficulty") or "unspecified").strip().lower()
        diff_totals[difficulty] += m

    def _with_pct(buckets: dict[str, float]) -> dict[str, dict[str, float]]:
        denom = actual_total if actual_total > 0 else 1.0
        return {
            key: {
                "marks": round(val, 2),
                "percentage": round((val / denom) * 100.0, 2),
            }
            for key, val in sorted(buckets.items())
        }

    coverage_report = (
        compute_clo_coverage(required_clos, covered_clos) if required_clos is not None else None
    )

    return {
        "expected_total_marks": expected_total,
        "actual_total_marks": actual_total,
        "is_total_valid": abs(diff) < 1e-6,
        "difference": diff,
        "by_clo": _with_pct(clo_totals),
        "by_question_type": _with_pct(type_totals),
        "by_difficulty": _with_pct(diff_totals),
        "clo_coverage": coverage_report,
    }


def compute_clo_coverage(required_clos: list[str], covered_clos: list[str]) -> dict[str, Any]:
    """Compare required CLOs against covered CLOs deterministically."""
    req_set = {c.strip().upper() for c in required_clos if c and c.strip()}
    cov_set = {c.strip().upper() for c in covered_clos if c and c.strip()}

    covered = sorted(req_set & cov_set)
    missing = sorted(req_set - cov_set)
    extra = sorted(cov_set - req_set)
    pct = round((len(covered) / len(req_set)) * 100.0, 2) if req_set else 0.0

    return {
        "required_clos": sorted(req_set),
        "covered_clos": covered,
        "missing_clos": missing,
        "extra_clos": extra,
        "coverage_percentage": pct,
        "is_fully_covered": len(missing) == 0 and len(req_set) > 0,
    }


def compute_question_counts(questions: list[dict[str, Any]]) -> dict[str, Any]:
    """Count questions and sum marks grouped by type, difficulty, and CLO."""
    by_type: dict[str, int] = defaultdict(int)
    by_difficulty: dict[str, int] = defaultdict(int)
    by_clo: dict[str, int] = defaultdict(int)
    total_marks = 0.0

    for q in questions:
        total_marks += float(q.get("marks", 0))
        by_type[(q.get("question_type") or "unspecified").strip().lower()] += 1
        by_difficulty[(q.get("difficulty") or "unspecified").strip().lower()] += 1
        clo = (q.get("clo_code") or "").strip().upper()
        if clo:
            by_clo[clo] += 1

    return {
        "total_questions": len(questions),
        "total_marks": round(total_marks, 2),
        "counts_by_type": dict(sorted(by_type.items())),
        "counts_by_difficulty": dict(sorted(by_difficulty.items())),
        "counts_by_clo": dict(sorted(by_clo.items())),
    }


def compute_student_performance(
    attempts: list[dict[str, Any]],
    weak_threshold_percent: float = 60.0,
) -> dict[str, Any]:
    """Calculate exact CLO-wise performance and flag weak CLOs below threshold."""
    total_score = 0.0
    total_max = 0.0
    clo_scores: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0])

    for attempt in attempts:
        score = float(attempt["score"])
        max_score = float(attempt["max_score"])
        if max_score <= 0:
            raise ValueError("max_score must be greater than zero.")
        clo = str(attempt["clo_code"]).strip().upper()
        total_score += score
        total_max += max_score
        clo_scores[clo][0] += score
        clo_scores[clo][1] += max_score
        clo_scores[clo][2] += 1

    clo_performance: dict[str, dict[str, float]] = {}
    weak_clos: list[str] = []
    for clo in sorted(clo_scores):
        s, m, count = clo_scores[clo]
        pct = round((s / m) * 100.0, 2) if m > 0 else 0.0
        clo_performance[clo] = {
            "score": round(s, 2),
            "max_score": round(m, 2),
            "percentage": pct,
            "attempts": float(count),
        }
        if pct < weak_threshold_percent:
            weak_clos.append(clo)

    overall_pct = round((total_score / total_max) * 100.0, 2) if total_max > 0 else 0.0
    return {
        "total_attempts": len(attempts),
        "total_score": round(total_score, 2),
        "total_max_score": round(total_max, 2),
        "overall_percentage": overall_pct,
        "weak_threshold_percent": round(float(weak_threshold_percent), 2),
        "clo_performance": clo_performance,
        "weak_clos": weak_clos,
    }


AVAILABLE_TOOL_NAMES = [
    "retrieve_course_knowledge",
    "get_course_clos",
    "calculate_marks_distribution",
    "validate_clo_coverage",
    "count_questions_and_marks",
    "calculate_student_performance",
]


# ---------------------------------------------------------------------------
# Tool Builder (binds DB + authenticated User securely via closure)
# ---------------------------------------------------------------------------


def build_agent_tools(
    db: Session,
    user: User,
    default_course_id: int | None = None,
    include_rag: bool = True,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> list[BaseTool]:
    """Create LangChain tools strictly bound to the calling user's permissions."""

    @tool("get_course_clos")
    def get_course_clos_tool(course_id: int) -> str:
        """Fetch verified Course Learning Outcomes (CLOs) for a permitted course ID."""
        course = get_course_with_relations(db, course_id)
        assert_course_access(db, course, user)
        clos = (
            db.query(CLO)
            .filter(CLO.course_id == course_id)
            .order_by(CLO.order_index, CLO.code)
            .all()
        )
        payload = {
            "course_id": course.id,
            "course_code": course.code,
            "course_title": course.title,
            "clos": [
                {
                    "code": c.code,
                    "description": c.description,
                    "topic_references": c.topic_references,
                    "bloom_level": c.bloom_level,
                }
                for c in clos
            ],
        }
        return json.dumps(payload, ensure_ascii=False)

    @tool("calculate_marks_distribution")
    def calculate_marks_distribution_tool(
        total_marks: float,
        items: list[dict[str, Any]],
        required_clos: list[str] | None = None,
    ) -> str:
        """Deterministically validate total marks and compute percentages by CLO, question type, and difficulty."""
        result = compute_marks_distribution(total_marks, items, required_clos)
        return json.dumps(result, ensure_ascii=False)

    @tool("validate_clo_coverage")
    def validate_clo_coverage_tool(
        required_clos: list[str],
        covered_clos: list[str],
    ) -> str:
        """Deterministically compare required CLOs against covered CLOs and return missing CLOs and coverage %."""
        result = compute_clo_coverage(required_clos, covered_clos)
        return json.dumps(result, ensure_ascii=False)

    @tool("count_questions_and_marks")
    def count_questions_and_marks_tool(questions: list[dict[str, Any]]) -> str:
        """Count exam questions and sum marks grouped by question_type, difficulty, and clo_code."""
        result = compute_question_counts(questions)
        return json.dumps(result, ensure_ascii=False)

    @tool("calculate_student_performance")
    def calculate_student_performance_tool(
        attempts: list[dict[str, Any]],
        weak_threshold_percent: float = 60.0,
    ) -> str:
        """Calculate overall and CLO-wise student percentages and list weak CLOs below threshold."""
        result = compute_student_performance(attempts, weak_threshold_percent)
        return json.dumps(result, ensure_ascii=False)

    tools: list[BaseTool] = [
        get_course_clos_tool,
        calculate_marks_distribution_tool,
        validate_clo_coverage_tool,
        count_questions_and_marks_tool,
        calculate_student_performance_tool,
    ]

    if include_rag:

        @tool("retrieve_course_knowledge")
        def retrieve_course_knowledge_tool(
            query: str,
            course_id: int | None = None,
            top_k: int = 5,
            document_type: str | None = None,
            clo_reference: str | None = None,
        ) -> str:
            """Search permitted course documents in ChromaDB and return passages with exact source citations."""
            scoped_course_id = course_id if course_id is not None else default_course_id
            refs = search_documents(
                db=db,
                user=user,
                query=query,
                course_id=scoped_course_id,
                top_k=min(max(1, top_k), 10),
                document_type=document_type,
                clo_reference=clo_reference,
                embedding_provider=embedding_provider,
                vector_store=vector_store,
            )
            return json.dumps(
                {
                    "query": query,
                    "result_count": len(refs),
                    "sources": [r.model_dump() for r in refs],
                },
                ensure_ascii=False,
            )

        tools.insert(0, retrieve_course_knowledge_tool)

    return tools
