"""AI-powered formal assignment evaluation with strict deterministic Python score validation.

Workflow:
  Student Submission -> Text Extraction -> Retrieve Assignment Questions
  -> Retrieve Instructor Answer Key & Rubric -> Central Academic Assessment Agent (1 call)
  -> Deterministic Marks Validation -> Evaluation Report (Pending Instructor Review)
  -> Instructor Review & Approval -> Release to Student + Sync Mistake Tracker (once)
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException, status
from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.orm import Session

from app.ai.service import run_assessment_agent
from app.ai.tools import compute_student_performance
from app.models.assessment import Assignment, AssignmentSubmission
from app.models.course import Course
from app.models.user import User
from app.services.instructor_workflows import parse_json_payload

_MAX_SUBMISSION_CHARS = 22_000
_MAX_KEY_CHARS = 10_000


def _overall_label(percentage: float) -> str:
    if percentage >= 85.0:
        return "Excellent"
    if percentage >= 70.0:
        return "Good"
    if percentage >= 50.0:
        return "Satisfactory"
    return "Needs Improvement"


def _assessment_label(score: float, max_score: float, raw_label: str | None = None) -> str:
    if max_score <= 0:
        return "Incorrect"
    pct = (score / max_score) * 100.0
    if raw_label:
        norm = raw_label.strip().lower()
        if norm == "correct" and pct >= 85.0:
            return "Correct"
        if "partial" in norm and 0 < pct < 100.0:
            return "Partially Correct"
        if norm == "incorrect" and pct == 0.0:
            return "Incorrect"
    if pct >= 85.0:
        return "Correct"
    if pct > 0.0:
        return "Partially Correct"
    return "Incorrect"


def _clean_str_list(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    return [str(x).strip() for x in val if str(x).strip()]


def build_reference_questions(assignment: Assignment) -> list[dict[str, Any]]:
    """Return authoritative question list from DB (or a single OVERALL item for unsegmented uploads)."""
    raw_questions = json.loads(getattr(assignment, "questions_json", "[]") or "[]")
    if raw_questions:
        return raw_questions
    clos = json.loads(getattr(assignment, "selected_clos_json", "[]") or "[]")
    default_clo = clos[0] if clos else "GENERAL"
    return [
        {
            "id": "OVERALL",
            "label": "Overall Assignment",
            "title": assignment.title,
            "section": None,
            "prompt": assignment.instructions or f"Evaluate the submitted assignment: {assignment.title}",
            "marks": float(assignment.total_marks),
            "clo_code": default_clo,
        }
    ]


def validate_and_finalize_evaluation(
    questions: list[dict[str, Any]],
    assignment_total_marks: float,
    raw_items: list[dict[str, Any]],
    summary: str = "",
    recommended_improvements: list[str] | None = None,
    model_id: str | None = None,
    initial_warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministically enforce mark bounds, exact totals, percentages, and CLO performance.

    Never trusts arithmetic returned by the LLM.
    """
    warnings = list(initial_warnings or [])
    by_qid: dict[str, dict[str, Any]] = {}
    for item in raw_items:
        if isinstance(item, dict) and item.get("question_id"):
            by_qid[str(item["question_id"]).strip()] = item

    graded_questions: list[dict[str, Any]] = []
    expected_total = 0.0
    awarded_total = 0.0
    perf_inputs: list[dict[str, Any]] = []

    for idx, q in enumerate(questions, start=1):
        qid = str(q.get("id") or f"T{idx}").strip()
        label = str(q.get("label") or f"Task {idx}").strip()
        title = str(q.get("title") or "").strip()
        q_display = f"{label}: {title}" if title else label
        max_m = round(float(q.get("marks") or 0.0), 2)
        clo_code = (str(q.get("clo_code") or "GENERAL").strip().upper()) or "GENERAL"

        if max_m <= 0:
            warnings.append(f"Question '{q_display}' has invalid max marks ({max_m:g}); defaulted to 1.")
            max_m = 1.0

        expected_total += max_m
        ai_item = by_qid.get(qid)
        if ai_item is None:
            warnings.append(f"AI evaluation omitted '{q_display}'; defaulted to 0/{max_m:g} for instructor review.")
            awarded = 0.0
            assessment = "Incorrect"
            strengths: list[str] = []
            weaknesses = ["No evaluation returned for this question — please review manually."]
            feedback = "Instructor review required."
            excerpt = None
            mistake_cat = "Incomplete Evaluation"
        else:
            raw_awarded = ai_item.get("awarded_marks")
            try:
                parsed_awarded = float(raw_awarded if raw_awarded is not None else 0.0)
            except (TypeError, ValueError):
                warnings.append(f"Invalid score returned for '{q_display}'; defaulted to 0.")
                parsed_awarded = 0.0

            if parsed_awarded < 0:
                warnings.append(f"Negative score ({parsed_awarded:g}) for '{q_display}' clamped to 0.")
                parsed_awarded = 0.0
            elif parsed_awarded > max_m:
                warnings.append(
                    f"Score ({parsed_awarded:g}) for '{q_display}' exceeded max marks ({max_m:g}); clamped to {max_m:g}."
                )
                parsed_awarded = max_m

            awarded = round(parsed_awarded, 2)
            assessment = _assessment_label(awarded, max_m, ai_item.get("assessment"))
            strengths = _clean_str_list(ai_item.get("strengths"))
            weaknesses = _clean_str_list(ai_item.get("weaknesses"))
            feedback = str(ai_item.get("feedback") or "").strip()
            excerpt_raw = str(ai_item.get("student_answer_excerpt") or "").strip()
            excerpt = excerpt_raw[:600] if excerpt_raw else None
            raw_cat = ai_item.get("mistake_category")
            if assessment == "Correct" or not raw_cat or str(raw_cat).strip().lower() == "none":
                mistake_cat = None
            else:
                mistake_cat = str(raw_cat).strip()[:80]

        awarded_total += awarded
        graded_questions.append(
            {
                "question_id": qid,
                "label": q_display,
                "question": str(q.get("prompt") or "").strip(),
                "clo_code": clo_code,
                "max_marks": max_m,
                "awarded_marks": awarded,
                "assessment": assessment,
                "student_answer_excerpt": excerpt,
                "strengths": strengths,
                "weaknesses": weaknesses,
                "feedback": feedback,
                "mistake_category": mistake_cat,
            }
        )
        perf_inputs.append({"clo_code": clo_code, "score": awarded, "max_score": max_m})

    expected_total = round(expected_total, 2)
    awarded_total = round(awarded_total, 2)

    if abs(expected_total - round(float(assignment_total_marks), 2)) > 1e-6:
        warnings.append(
            f"Sum of evaluated question max marks ({expected_total:g}) differs from assignment total marks ({float(assignment_total_marks):g})."
        )

    perf = compute_student_performance(perf_inputs, weak_threshold_percent=65.0) if perf_inputs else {
        "overall_percentage": 0.0,
        "clo_performance": {},
        "weak_clos": [],
    }
    pct = round((awarded_total / expected_total) * 100.0, 2) if expected_total > 0 else 0.0

    return {
        "summary": (summary or "").strip() or f"Evaluated {len(graded_questions)} task(s) with total {awarded_total:g}/{expected_total:g} ({pct:g}%).",
        "questions": graded_questions,
        "total_score": awarded_total,
        "max_score": expected_total,
        "percentage": pct,
        "overall_assessment": _overall_label(pct),
        "clo_performance": perf["clo_performance"],
        "weak_clos": perf["weak_clos"],
        "recommended_improvements": _clean_str_list(recommended_improvements),
        "validation_warnings": warnings,
        "model_id": model_id,
    }


def evaluate_assignment_submission(
    db: Session,
    instructor: User,
    course: Course,
    assignment: Assignment,
    submission: AssignmentSubmission,
    llm_override: BaseChatModel | None = None,
) -> dict[str, Any]:
    """Evaluate a formally submitted student assignment via the central Academic Assessment Agent.

    Model answers and private marking schemes are injected strictly server-side into the
    evaluation prompt and are NEVER included in the returned evaluation report.
    """
    extracted = (submission.extracted_text or "").strip()
    if not extracted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No readable text could be extracted from the student submission file.",
        )

    questions = build_reference_questions(assignment)
    rubric_criteria = json.loads(assignment.rubric_criteria_json or "[]")
    answer_key = json.loads(getattr(assignment, "answer_key_json", "[]") or "[]")
    uploaded_key_text = (getattr(assignment, "answer_key_extracted_text", None) or "").strip()

    answer_key_section_parts: list[str] = []
    if answer_key:
        status_note = "Instructor-Approved" if getattr(assignment, "answers_approved", False) else "Draft (not yet marked approved)"
        answer_key_section_parts.append(
            f"STRUCTURED ANSWER KEY ({status_note}):\n{json.dumps(answer_key, ensure_ascii=False)[:_MAX_KEY_CHARS]}"
        )
    if uploaded_key_text:
        answer_key_section_parts.append(
            f"UPLOADED ANSWER KEY DOCUMENT:\n{uploaded_key_text[:_MAX_KEY_CHARS]}"
        )
    answer_key_block = (
        "\n\n".join(answer_key_section_parts)
        if answer_key_section_parts
        else "(No separate answer key provided; evaluate strictly against the questions, rubric criteria, and CLOs.)"
    )

    rubric_block = (
        json.dumps(rubric_criteria, ensure_ascii=False)[:_MAX_KEY_CHARS]
        if rubric_criteria
        else "(No rubric criteria attached.)"
    )

    prompt = (
        f"You are evaluating a formally submitted student assignment for {course.code} — {course.title}.\n"
        f"Assignment: {assignment.title} (Total Marks: {assignment.total_marks:g})\n\n"
        "FAIR GRADING RULES:\n"
        "1. Award partial credit generously and fairly when a student demonstrates partially correct understanding.\n"
        "2. Do NOT require word-for-word matches with the model answer — accept equivalent correct explanations and valid alternative approaches.\n"
        "3. Never award negative marks or marks exceeding a question's max_marks.\n"
        "4. Do NOT quote or reveal confidential model answers or instructor marking guidance verbatim in student-facing feedback.\n"
        "5. Identify which submitted section answers each question.\n\n"
        f"ASSIGNMENT QUESTIONS:\n{json.dumps(questions, ensure_ascii=False)}\n\n"
        f"MARKING RUBRIC:\n{rubric_block}\n\n"
        f"INSTRUCTOR ANSWER KEY (CONFIDENTIAL SERVER-SIDE REFERENCE):\n{answer_key_block}\n\n"
        f"STUDENT SUBMISSION TEXT ({submission.original_file_name}):\n{extracted[:_MAX_SUBMISSION_CHARS]}\n\n"
        "Do NOT call any tools — return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "summary": "Balanced 2-3 sentence overall evaluation summary",\n'
        '  "questions": [\n'
        "    {\n"
        '      "question_id": "T1",\n'
        '      "awarded_marks": 4.0,\n'
        '      "assessment": "Correct | Partially Correct | Incorrect",\n'
        '      "student_answer_excerpt": "Short excerpt of the relevant submitted answer",\n'
        '      "strengths": ["What the student answered well"],\n'
        '      "weaknesses": ["Missing or incorrect concept"],\n'
        '      "feedback": "Constructive improvement suggestion (without revealing private answer key)",\n'
        '      "mistake_category": "Missing Concept | Incomplete Explanation | Technical Error | Concept Confusion | None"\n'
        "    }\n"
        "  ],\n"
        '  "recommended_improvements": ["Specific next steps for the student"]\n'
        "}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=instructor,
        message=prompt,
        workflow="answer_evaluation",
        course_id=course.id,
        include_rag=False,
        allow_tools=False,
        llm_override=llm_override,
    )
    parsed = parse_json_payload(agent_res.answer)
    raw_items = parsed.get("questions") or []
    initial_warnings: list[str] = []
    if not answer_key and not uploaded_key_text:
        initial_warnings.append("No instructor answer key was attached; evaluation used questions and rubric criteria.")
    elif answer_key and not getattr(assignment, "answers_approved", False):
        initial_warnings.append("Instructor answer key is currently marked as unapproved draft; review grades carefully.")

    return validate_and_finalize_evaluation(
        questions=questions,
        assignment_total_marks=assignment.total_marks,
        raw_items=raw_items,
        summary=str(parsed.get("summary") or ""),
        recommended_improvements=parsed.get("recommended_improvements") or [],
        model_id=agent_res.model_id,
        initial_warnings=initial_warnings,
    )
