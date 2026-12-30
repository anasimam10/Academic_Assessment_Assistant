"""Phase 6 Student workflows routed through the single central Academic Assessment Agent.

Design principles:
- At most ONE Gemini API call per AI action (MCQs graded deterministically; short answers batched).
- Mistake tracking & CLO performance calculations are 100% deterministic Python.
- Students only see authorized course materials (`course_members`) and `published` assignments.
- When grading answers, instructor `marking_scheme` documents may guide scoring server-side
  without ever leaking raw `instructor_only` document text or metadata back to the student.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.orm import Session

from app.ai.service import run_assessment_agent
from app.ai.tools import compute_student_performance
from app.models.assessment import Assignment
from app.models.clo import CLO
from app.models.course import Course
from app.models.document import AcademicDocument
from app.models.student_learning import StudentAttempt
from app.models.user import User
from app.rag.embeddings import EmbeddingProvider
from app.rag.vector_store import ChromaVectorStore
from app.schemas.student_modules import (
    AnswerEvaluateRequest,
    PracticeGenerateRequest,
    RevisionGenerateRequest,
    StudyPlanGenerateRequest,
)
from app.services.instructor_workflows import parse_json_payload

_MAX_DRAFT_CHARS = 16_000
_MAX_SCHEME_CHARS = 6_000


def _course_clos(db: Session, course_id: int) -> list[CLO]:
    return (
        db.query(CLO)
        .filter(CLO.course_id == course_id)
        .order_by(CLO.order_index, CLO.code)
        .all()
    )


def _format_clos_block(clos: list[CLO], filter_codes: list[str] | None = None) -> str:
    allowed = {c.strip().upper() for c in filter_codes} if filter_codes else None
    lines: list[str] = []
    for c in clos:
        if allowed and c.code.upper() not in allowed:
            continue
        extras = []
        if c.bloom_level:
            extras.append(f"Bloom: {c.bloom_level}")
        if c.topic_references:
            extras.append(f"Topics: {c.topic_references}")
        suffix = f" ({'; '.join(extras)})" if extras else ""
        lines.append(f"- {c.code}: {c.description}{suffix}")
    return "\n".join(lines) if lines else "(No CLOs defined for this selection)"


# ---------------------------------------------------------------------------
# 1. CLO-Based Exam Preparation
# ---------------------------------------------------------------------------


def generate_practice_questions(
    db: Session,
    user: User,
    course: Course,
    payload: PracticeGenerateRequest,
    llm_override: BaseChatModel | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    clos = _course_clos(db, course.id)
    selected_codes = [c.strip().upper() for c in payload.selected_clo_codes if c.strip()]
    clos_block = _format_clos_block(clos, selected_codes)

    mcq_count = max(0, payload.mcq_count)
    short_count = max(0, payload.short_count)
    total_q = mcq_count + short_count
    if total_q == 0:
        mcq_count = payload.question_count
        total_q = mcq_count

    prompt = (
        f"Generate {total_q} academic practice questions for {course.code} — {course.title}.\n"
        f"Breakdown: {mcq_count} MCQ(s) (2 marks each) and {short_count} short-answer question(s) (5 marks each).\n"
        f"Difficulty: {payload.difficulty}\n"
        f"Target CLOs:\n{clos_block}\n"
        f"Topics Focus: {payload.topics_text or 'Authorized course materials & selected CLOs'}\n\n"
        "Use pre-loaded course passages (if any) for syllabus grounding. Do NOT call any tools. "
        "Return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "questions": [\n'
        "    {\n"
        '      "id": "Q1",\n'
        '      "type": "mcq",\n'
        '      "clo_code": "CLO-1",\n'
        '      "difficulty": "Medium",\n'
        '      "marks": 2,\n'
        '      "question": "...",\n'
        '      "options": ["opt A", "opt B", "opt C", "opt D"],\n'
        '      "correct_answer": "A",\n'
        '      "explanation": "Why A is correct"\n'
        "    },\n"
        "    {\n"
        '      "id": "Q2",\n'
        '      "type": "short",\n'
        '      "clo_code": "CLO-2",\n'
        '      "difficulty": "Hard",\n'
        '      "marks": 5,\n'
        '      "question": "...",\n'
        '      "expected_answer": "Concise model answer",\n'
        '      "key_concepts": ["concept 1", "concept 2"],\n'
        '      "explanation": "Key grading explanation"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="general_academic",
        course_id=course.id,
        include_rag=True,
        allow_tools=False,
        llm_override=llm_override,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
    parsed = parse_json_payload(agent_res.answer)
    raw_qs = [q for q in (parsed.get("questions") or []) if isinstance(q, dict) and q.get("question")]
    if not raw_qs:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent did not generate any practice questions. Please retry.",
        )

    normalized: list[dict[str, Any]] = []
    for idx, q in enumerate(raw_qs):
        qtype = str(q.get("type") or ("mcq" if q.get("options") else "short")).strip().lower()
        if qtype not in ("mcq", "short"):
            qtype = "short"
        default_marks = 2.0 if qtype == "mcq" else 5.0
        marks = float(q.get("marks") or default_marks)
        if marks <= 0:
            marks = default_marks
        item: dict[str, Any] = {
            "id": str(q.get("id") or f"Q{idx + 1}").strip(),
            "type": qtype,
            "clo_code": str(q.get("clo_code") or (selected_codes[0] if selected_codes else "CLO-1")).strip().upper(),
            "difficulty": str(q.get("difficulty") or payload.difficulty).strip(),
            "marks": round(marks, 2),
            "question": str(q.get("question")).strip(),
            "explanation": str(q.get("explanation") or "").strip(),
        }
        if qtype == "mcq":
            item["options"] = [str(o) for o in (q.get("options") or [])]
            item["correct_answer"] = str(q.get("correct_answer") or "").strip().upper()[:1]
        else:
            item["expected_answer"] = str(q.get("expected_answer") or q.get("correct_answer") or "").strip()
            item["key_concepts"] = [str(k) for k in (q.get("key_concepts") or []) if str(k).strip()]
        normalized.append(item)

    sources = [s.model_dump() for s in agent_res.sources]
    return normalized, sources


def evaluate_practice_submission(
    db: Session,
    user: User,
    course: Course,
    questions: list[dict[str, Any]],
    answers: dict[str, str],
    llm_override: BaseChatModel | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], float, float, float]:
    """Grade MCQs deterministically & batch non-empty short answers in AT MOST 1 Gemini call."""
    results_by_id: dict[str, dict[str, Any]] = {}
    short_to_grade: list[dict[str, Any]] = []

    for q in questions:
        qid = q["id"]
        student_ans = str(answers.get(qid, "")).strip()
        qtype = q.get("type", "short")
        max_m = float(q.get("marks", 2.0))
        clo_code = str(q.get("clo_code") or "GENERAL").strip().upper()

        if qtype == "mcq":
            expected_letter = str(q.get("correct_answer") or "").strip().upper()[:1]
            chosen_letter = student_ans.strip().upper()[:1]
            correct = bool(expected_letter and chosen_letter == expected_letter)
            score = max_m if correct else 0.0
            results_by_id[qid] = {
                "question_id": qid,
                "type": "mcq",
                "clo_code": clo_code,
                "question": q["question"],
                "student_answer": student_ans or "(No answer)",
                "expected_answer": expected_letter,
                "score": round(score, 2),
                "max_score": round(max_m, 2),
                "percentage": 100.0 if correct else 0.0,
                "is_correct": correct,
                "feedback": (
                    f"Correct! {q.get('explanation', '')}".strip()
                    if correct
                    else f"Incorrect (expected {expected_letter}). {q.get('explanation', '')}".strip()
                ),
                "mistake_category": None if correct else "Concept Confusion",
                "mistake_summary": None if correct else f"Selected '{chosen_letter or 'blank'}' instead of '{expected_letter}'.",
            }
        elif not student_ans:
            results_by_id[qid] = {
                "question_id": qid,
                "type": "short",
                "clo_code": clo_code,
                "question": q["question"],
                "student_answer": "(No answer)",
                "expected_answer": q.get("expected_answer", ""),
                "score": 0.0,
                "max_score": round(max_m, 2),
                "percentage": 0.0,
                "is_correct": False,
                "feedback": "No answer submitted.",
                "mistake_category": "Unanswered Question",
                "mistake_summary": "Left the short-answer question blank.",
            }
        else:
            short_to_grade.append(
                {
                    "question_id": qid,
                    "clo_code": clo_code,
                    "question": q["question"],
                    "max_score": max_m,
                    "expected_answer": q.get("expected_answer", ""),
                    "key_concepts": q.get("key_concepts", []),
                    "student_answer": student_ans,
                }
            )

    if short_to_grade:
        prompt = (
            f"Grade the following student short-answer responses for {course.code} — {course.title}.\n"
            "Do NOT call any tools. Return ONLY a single valid JSON object matching:\n"
            "{\n"
            '  "evaluations": [\n'
            "    {\n"
            '      "question_id": "Q4",\n'
            '      "score": 3.5,\n'
            '      "feedback": "Constructive concise feedback",\n'
            '      "mistake_category": "Missing Concept | Incomplete Explanation | Calculation/Logic Error | None",\n'
            '      "mistake_summary": "Brief description of the main error or null if fully correct"\n'
            "    }\n"
            "  ]\n"
            "}\n\n"
            f"RESPONSES TO GRADE:\n{json.dumps(short_to_grade, ensure_ascii=False)}"
        )
        agent_res = run_assessment_agent(
            db=db,
            user=user,
            message=prompt,
            workflow="answer_evaluation",
            course_id=course.id,
            include_rag=False,
            allow_tools=False,
            llm_override=llm_override,
        )
        parsed = parse_json_payload(agent_res.answer)
        graded_map = {
            str(e.get("question_id")): e
            for e in (parsed.get("evaluations") or [])
            if isinstance(e, dict) and e.get("question_id")
        }

        for item in short_to_grade:
            qid = item["question_id"]
            g = graded_map.get(qid, {})
            max_m = float(item["max_score"])
            raw_score = float(g.get("score") or 0.0)
            score = round(max(0.0, min(max_m, raw_score)), 2)
            pct = round((score / max_m) * 100.0, 2) if max_m > 0 else 0.0
            is_correct = pct >= 70.0
            raw_cat = g.get("mistake_category")
            mistake_cat = None if (is_correct or not raw_cat or str(raw_cat).lower() == "none") else str(raw_cat)[:80]
            mistake_sum = None if is_correct else (str(g.get("mistake_summary") or "").strip() or None)
            results_by_id[qid] = {
                "question_id": qid,
                "type": "short",
                "clo_code": item["clo_code"],
                "question": item["question"],
                "student_answer": item["student_answer"],
                "expected_answer": item["expected_answer"],
                "score": score,
                "max_score": round(max_m, 2),
                "percentage": pct,
                "is_correct": is_correct,
                "feedback": str(g.get("feedback") or "Evaluated against expected concepts.").strip(),
                "mistake_category": mistake_cat,
                "mistake_summary": mistake_sum,
            }

    ordered_results = [results_by_id[q["id"]] for q in questions if q["id"] in results_by_id]
    perf = compute_student_performance(
        [
            {"clo_code": r["clo_code"], "score": r["score"], "max_score": r["max_score"]}
            for r in ordered_results
        ],
        weak_threshold_percent=65.0,
    )
    feedback = {
        "question_results": ordered_results,
        "clo_performance": perf["clo_performance"],
        "weak_clos": perf["weak_clos"],
        "overall_percentage": perf["overall_percentage"],
    }
    return (
        feedback,
        ordered_results,
        float(perf["total_score"]),
        float(perf["total_max_score"]),
        float(perf["overall_percentage"]),
    )


# ---------------------------------------------------------------------------
# 2. Assignment Requirement Checker (RubricTrace)
# ---------------------------------------------------------------------------


def run_rubric_trace_check(
    db: Session,
    user: User,
    course: Course,
    assignment: Assignment,
    draft_text: str,
    llm_override: BaseChatModel | None = None,
) -> dict[str, Any]:
    if assignment.status != "published":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="RubricTrace only works on published instructor assignments.",
        )

    rubric_criteria = json.loads(assignment.rubric_criteria_json or "[]")
    excerpt = draft_text[:_MAX_DRAFT_CHARS]

    prompt = (
        f"You are running RubricTrace (Assignment Requirement Checker) for {course.code} — {course.title}.\n"
        f"Assignment: {assignment.title} (Total Marks: {assignment.total_marks:g})\n"
        f"Assignment Instructions:\n{assignment.instructions}\n\n"
        f"Instructor Rubric Criteria:\n{json.dumps(rubric_criteria, ensure_ascii=False)}\n\n"
        "Carefully compare the student draft below against EVERY rubric criterion.\n"
        "Do NOT call any tools. Return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "summary": "Brief overall readiness assessment",\n'
        '  "criteria_checks": [\n'
        "    {\n"
        '      "criterion_id": "C1",\n'
        '      "criterion": "Criterion title",\n'
        '      "clo_code": "CLO-1",\n'
        '      "max_marks": 10,\n'
        '      "status": "met | partial | missing",\n'
        '      "evidence": "Brief quote/summary found in draft or none",\n'
        '      "missing_details": "What is still missing or incomplete"\n'
        "    }\n"
        "  ],\n"
        '  "correction_checklist": [\n'
        '    {"priority": "high | medium | low", "criterion": "Criterion title", "item": "Specific actionable fix"}\n'
        "  ],\n"
        '  "recommendations": ["General polish advice"]\n'
        "}\n\n"
        f"STUDENT DRAFT SUBMISSION:\n{excerpt}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="rubric_analysis",
        course_id=course.id,
        include_rag=False,
        allow_tools=False,
        llm_override=llm_override,
    )
    parsed = parse_json_payload(agent_res.answer)
    checks = [c for c in (parsed.get("criteria_checks") or []) if isinstance(c, dict)]

    # Deterministic readiness calculation based on met=1.0, partial=0.5, missing=0.0 weighted by max_marks
    total_weight = sum(float(c.get("max_marks") or 1.0) for c in checks)
    earned_weight = 0.0
    missing_count = 0
    partial_count = 0
    for c in checks:
        st = str(c.get("status") or "missing").strip().lower()
        w = float(c.get("max_marks") or 1.0)
        if st == "met":
            earned_weight += w
        elif st == "partial":
            earned_weight += w * 0.5
            partial_count += 1
        else:
            missing_count += 1

    readiness_pct = round((earned_weight / total_weight) * 100.0, 2) if total_weight > 0 else 0.0
    checklist = [
        {
            "priority": str(item.get("priority") or "medium").lower(),
            "criterion": str(item.get("criterion") or "").strip(),
            "item": str(item.get("item") or "").strip(),
            "completed": False,
        }
        for item in (parsed.get("correction_checklist") or [])
        if isinstance(item, dict) and str(item.get("item") or "").strip()
    ]

    return {
        "summary": str(parsed.get("summary") or "RubricTrace analysis completed.").strip(),
        "overall_readiness_percent": readiness_pct,
        "met_count": sum(1 for c in checks if str(c.get("status") or "").lower() == "met"),
        "partial_count": partial_count,
        "missing_count": missing_count,
        "criteria_checks": checks,
        "correction_checklist": checklist,
        "recommendations": [str(r) for r in (parsed.get("recommendations") or []) if str(r).strip()],
        "model_id": agent_res.model_id,
    }


# ---------------------------------------------------------------------------
# 3. Written Answer Evaluation Assistant
# ---------------------------------------------------------------------------


def _resolve_marking_scheme_context(
    db: Session,
    course_id: int,
    payload: AnswerEvaluateRequest,
) -> tuple[str, str]:
    """Select the best available marking scheme while never exposing private docs to students."""
    if payload.assignment_id is not None:
        assignment = (
            db.query(Assignment)
            .filter(
                Assignment.id == payload.assignment_id,
                Assignment.course_id == course_id,
                Assignment.status == "published",
            )
            .first()
        )
        if not assignment:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Published assignment not found in this course.",
            )
        criteria = json.loads(assignment.rubric_criteria_json or "[]")
        return (
            f"Published Assignment Rubric: {assignment.title}",
            json.dumps(criteria, ensure_ascii=False)[:_MAX_SCHEME_CHARS],
        )

    if payload.marking_scheme_text and payload.marking_scheme_text.strip():
        return (
            "Provided Marking Criteria",
            payload.marking_scheme_text.strip()[:_MAX_SCHEME_CHARS],
        )

    # Check for instructor-uploaded marking_scheme documents in this course
    scheme_doc = (
        db.query(AcademicDocument)
        .filter(
            AcademicDocument.course_id == course_id,
            AcademicDocument.document_type == "marking_scheme",
            AcademicDocument.extraction_status == "completed",
            AcademicDocument.extracted_text.is_not(None),
        )
        .order_by(AcademicDocument.created_at.desc())
        .first()
    )
    if scheme_doc and (scheme_doc.extracted_text or "").strip():
        label = (
            f"Shared Marking Scheme: {scheme_doc.title}"
            if scheme_doc.visibility == "course_members"
            else "Course Marking Scheme (applied server-side; private document not disclosed)"
        )
        return label, scheme_doc.extracted_text[:_MAX_SCHEME_CHARS]

    return "Course CLOs & Authorized RAG Context", ""


def evaluate_written_answer(
    db: Session,
    user: User,
    course: Course,
    payload: AnswerEvaluateRequest,
    llm_override: BaseChatModel | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> tuple[str, float, float, dict[str, Any], list[dict[str, Any]]]:
    scheme_label, scheme_text = _resolve_marking_scheme_context(db, course.id, payload)
    clos = _course_clos(db, course.id)
    clo_code = payload.clo_code.strip().upper() if payload.clo_code and payload.clo_code.strip() else None
    clos_block = _format_clos_block(clos, [clo_code] if clo_code else None)

    scheme_section = (
        f"MARKING SCHEME / GRADING CRITERIA (evaluate strictly against this; do NOT quote confidential text verbatim if marked private):\n{scheme_text}\n\n"
        if scheme_text
        else "MARKING SCHEME: None uploaded; evaluate against the course CLOs and authorized RAG passages.\n\n"
    )

    prompt = (
        f"Evaluate the following written student answer for {course.code} — {course.title}.\n"
        f"Maximum Score: {payload.max_score:g}\n"
        f"Target CLO: {clo_code or 'Infer best matching CLO from course CLOs'}\n"
        f"Relevant CLOs:\n{clos_block}\n\n"
        f"{scheme_section}"
        f"QUESTION:\n{payload.question_text.strip()}\n\n"
        f"STUDENT ANSWER:\n{payload.student_answer.strip()}\n\n"
        "Do NOT call any tools. Return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "score": 7.5,\n'
        '  "inferred_clo_code": "CLO-2",\n'
        '  "summary": "Balanced academic evaluation summary",\n'
        '  "strengths": ["Strong point 1"],\n'
        '  "weaknesses": ["Weakness 1"],\n'
        '  "missing_concepts": ["Key concept omitted"],\n'
        '  "improvement_suggestions": ["Actionable suggestion to earn full marks"],\n'
        '  "criteria_breakdown": [\n'
        '    {"criterion": "...", "awarded": 3.0, "max_marks": 5.0, "note": "..."}\n'
        "  ],\n"
        '  "mistake_category": "Missing Concept | Incomplete Explanation | Structural Gap | Terminology Error | None",\n'
        '  "mistake_summary": "Brief description of the main conceptual gap or null if score >= 80%"\n'
        "}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="answer_evaluation",
        course_id=course.id,
        include_rag=True,
        allow_tools=False,
        llm_override=llm_override,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
    parsed = parse_json_payload(agent_res.answer)

    max_score = round(float(payload.max_score), 2)
    raw_score = float(parsed.get("score") or 0.0)
    score = round(max(0.0, min(max_score, raw_score)), 2)
    pct = round((score / max_score) * 100.0, 2) if max_score > 0 else 0.0

    # Never expose private marking scheme text in returned payload
    evaluation = {
        "summary": str(parsed.get("summary") or "Answer evaluated.").strip(),
        "inferred_clo_code": str(parsed.get("inferred_clo_code") or clo_code or "GENERAL").strip().upper(),
        "strengths": [str(s) for s in (parsed.get("strengths") or []) if str(s).strip()],
        "weaknesses": [str(w) for w in (parsed.get("weaknesses") or []) if str(w).strip()],
        "missing_concepts": [str(m) for m in (parsed.get("missing_concepts") or []) if str(m).strip()],
        "improvement_suggestions": [str(i) for i in (parsed.get("improvement_suggestions") or []) if str(i).strip()],
        "criteria_breakdown": [b for b in (parsed.get("criteria_breakdown") or []) if isinstance(b, dict)],
        "mistake_category": str(parsed.get("mistake_category") or "None").strip(),
        "mistake_summary": str(parsed.get("mistake_summary")).strip() if parsed.get("mistake_summary") else None,
        "model_id": agent_res.model_id,
    }
    sources = [s.model_dump() for s in agent_res.sources]
    return scheme_label, score, pct, evaluation, sources


# ---------------------------------------------------------------------------
# 4. Deterministic Mistake Aggregation & Study Planner
# ---------------------------------------------------------------------------


def build_mistake_summary(
    db: Session,
    student_id: int,
    course: Course,
    weak_threshold_percent: float = 65.0,
) -> dict[str, Any]:
    attempts = (
        db.query(StudentAttempt)
        .filter(
            StudentAttempt.student_id == student_id,
            StudentAttempt.course_id == course.id,
        )
        .order_by(StudentAttempt.created_at.desc())
        .all()
    )

    if not attempts:
        return {
            "course_id": course.id,
            "course_code": course.code,
            "total_attempts": 0,
            "overall_percentage": 0.0,
            "weak_threshold_percent": weak_threshold_percent,
            "clo_performance": {},
            "weak_clos": [],
            "recurring_mistakes": [],
            "recent_attempts": [],
        }

    perf = compute_student_performance(
        [{"clo_code": a.clo_code, "score": a.score, "max_score": a.max_score} for a in attempts],
        weak_threshold_percent=weak_threshold_percent,
    )

    counter: Counter[tuple[str, str]] = Counter()
    sample_notes: dict[tuple[str, str], str] = {}
    for a in attempts:
        if not a.is_correct and a.mistake_category and a.mistake_category.lower() != "none":
            key = (a.clo_code.upper(), a.mistake_category.strip())
            counter[key] += 1
            if key not in sample_notes and a.mistake_summary:
                sample_notes[key] = a.mistake_summary

    recurring = [
        {
            "clo_code": clo_code,
            "category": cat,
            "count": count,
            "example_summary": sample_notes.get((clo_code, cat), ""),
        }
        for (clo_code, cat), count in counter.most_common(10)
    ]

    recent = [
        {
            "id": a.id,
            "clo_code": a.clo_code,
            "source_type": a.source_type,
            "question_excerpt": a.question_text[:140],
            "score": a.score,
            "max_score": a.max_score,
            "percentage": a.percentage,
            "is_correct": a.is_correct,
            "mistake_category": a.mistake_category,
            "mistake_summary": a.mistake_summary,
            "created_at": a.created_at.isoformat(),
        }
        for a in attempts[:15]
    ]

    return {
        "course_id": course.id,
        "course_code": course.code,
        "total_attempts": int(perf["total_attempts"]),
        "overall_percentage": float(perf["overall_percentage"]),
        "weak_threshold_percent": weak_threshold_percent,
        "clo_performance": perf["clo_performance"],
        "weak_clos": list(perf["weak_clos"]),
        "recurring_mistakes": recurring,
        "recent_attempts": recent,
    }


def generate_personalized_study_plan(
    db: Session,
    user: User,
    course: Course,
    payload: StudyPlanGenerateRequest,
    llm_override: BaseChatModel | None = None,
) -> tuple[int, list[str], dict[str, Any], dict[str, Any]]:
    try:
        exam_dt = date.fromisoformat(payload.exam_date.strip())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="exam_date must be a valid ISO date (YYYY-MM-DD).",
        ) from exc

    today = datetime.now(timezone.utc).date()
    days_remaining = (exam_dt - today).days
    if days_remaining < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="exam_date must be at least 1 day in the future.",
        )

    clos = _course_clos(db, course.id)
    clos_block = _format_clos_block(clos)
    snapshot = build_mistake_summary(
        db=db,
        student_id=user.id,
        course=course,
        weak_threshold_percent=payload.weak_threshold_percent,
    )
    weak_clos = snapshot["weak_clos"]

    prompt = (
        f"Create a personalized exam revision schedule for {course.code} — {course.title}.\n"
        f"Exam Date: {exam_dt.isoformat()} ({days_remaining} days remaining)\n"
        f"Available Study Time: {payload.hours_per_week:g} hours/week\n"
        f"Course CLOs:\n{clos_block}\n\n"
        f"Student Performance Snapshot:\n"
        f"- Total Attempts: {snapshot['total_attempts']}\n"
        f"- Overall Percentage: {snapshot['overall_percentage']}%\n"
        f"- Weak CLOs (< {payload.weak_threshold_percent:g}%): {', '.join(weak_clos) if weak_clos else 'None identified yet (cover all CLOs balanced)'}\n"
        f"- CLO Breakdown: {json.dumps(snapshot['clo_performance'])}\n"
        f"- Recurring Mistakes: {json.dumps(snapshot['recurring_mistakes'])}\n"
        f"- Extra Student Notes: {payload.extra_notes or 'None'}\n\n"
        "Do NOT call any tools. Return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "summary": "Brief tailored strategy",\n'
        '  "priority_clos": [\n'
        '    {"clo_code": "CLO-2", "priority": "high | medium | low", "recommended_hours": 4.0, "reason": "..."}\n'
        "  ],\n"
        '  "schedule": [\n'
        '    {"period": "Week 1 / Days 1-3", "focus_clos": ["CLO-2"], "hours": 3.0, "tasks": ["task 1", "task 2"], "milestone": "..."}\n'
        "  ],\n"
        '  "revision_tips": ["Practical exam-prep tip"]\n'
        "}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="study_planning",
        course_id=course.id,
        include_rag=False,
        allow_tools=False,
        llm_override=llm_override,
    )
    plan_data = parse_json_payload(agent_res.answer)
    return days_remaining, weak_clos, snapshot, plan_data


# ---------------------------------------------------------------------------
# 5. AI Mistake Tracker & Targeted Revision Generator
# ---------------------------------------------------------------------------


def generate_mistake_revision_questions(
    db: Session,
    user: User,
    course: Course,
    payload: RevisionGenerateRequest,
    llm_override: BaseChatModel | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> tuple[list[str], dict[str, Any], list[dict[str, Any]]]:
    snapshot = build_mistake_summary(db=db, student_id=user.id, course=course)
    if payload.target_clo_codes:
        target_clos = [c.strip().upper() for c in payload.target_clo_codes if c.strip()]
    elif snapshot["weak_clos"]:
        target_clos = list(snapshot["weak_clos"])
    else:
        clos = _course_clos(db, course.id)
        target_clos = [c.code.upper() for c in clos[:3]]

    clos = _course_clos(db, course.id)
    clos_block = _format_clos_block(clos, target_clos or None)

    prompt = (
        f"Generate {payload.question_count} targeted revision questions with detailed explanations for {course.code} — {course.title}.\n"
        f"Difficulty: {payload.difficulty}\n"
        f"Target Weak CLOs:\n{clos_block}\n"
        f"Recurring Mistakes to Address:\n{json.dumps(snapshot['recurring_mistakes'], ensure_ascii=False)}\n\n"
        "Use pre-loaded authorized course passages (if any). Do NOT call any tools. "
        "Return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "questions": [\n'
        "    {\n"
        '      "id": "R1",\n'
        '      "clo_code": "CLO-2",\n'
        '      "targets_mistake": "Category or concept gap",\n'
        '      "difficulty": "Medium",\n'
        '      "question": "...",\n'
        '      "model_answer": "...",\n'
        '      "explanation": "Step-by-step explanation addressing the common misconception",\n'
        '      "revision_tip": "How to avoid this mistake in the exam"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="mistake_analysis",
        course_id=course.id,
        include_rag=True,
        allow_tools=False,
        llm_override=llm_override,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
    parsed = parse_json_payload(agent_res.answer)
    questions = [q for q in (parsed.get("questions") or []) if isinstance(q, dict) and q.get("question")]
    if not questions:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent did not generate any targeted revision questions.",
        )
    return target_clos, snapshot, questions
