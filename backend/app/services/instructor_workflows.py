"""Phase 5 Instructor workflows routed through the single central Academic Assessment Agent.

Every AI action makes AT MOST ONE Gemini call via `run_assessment_agent(...)`,
using deterministic Python validation for marks, CLO coverage, duplicates, and rubric totals.
"""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import HTTPException, status
from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.orm import Session

from app.ai.service import run_assessment_agent
from app.ai.tools import compute_clo_coverage, compute_marks_distribution, compute_question_counts
from app.models.clo import CLO
from app.models.course import Course
from app.models.document import AcademicDocument
from app.models.user import User
from app.rag.embeddings import EmbeddingProvider
from app.rag.vector_store import ChromaVectorStore
from app.schemas.instructor_modules import (
    AssignmentGenerateRequest,
    BlueprintGenerateRequest,
    CLOAnalyzeResponse,
    ExamPaperGenerateRequest,
    ExtractedCLOItem,
    ExtractedUnitItem,
    QuestionTypeAllocationInput,
)

_MAX_DOC_CHARS = 16_000


def parse_json_payload(raw_text: str) -> dict[str, Any]:
    """Robustly extract a JSON object from an LLM text response."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent returned an empty response instead of structured JSON.",
        )

    # Strip optional markdown code fences
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"The AI agent returned invalid JSON: {exc.msg}. Please retry.",
        ) from exc

    if not isinstance(parsed, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Expected a JSON object from the AI agent.",
        )
    return parsed


def _tokenize_for_similarity(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "what", "which", "how", "why", "explain", "define", "describe", "discuss",
        "write", "brief", "short", "marks", "mark", "question", "using", "into",
    }
    return {
        tok
        for tok in re.findall(r"[a-z0-9]{3,}", text.lower())
        if tok not in stop
    }


def detect_duplicate_questions(questions: list[dict[str, Any]], threshold: float = 0.55) -> list[dict[str, Any]]:
    """Deterministically detect duplicate or highly similar question pairs via Jaccard similarity."""
    pairs: list[dict[str, Any]] = []
    tokenized = [
        (
            q.get("label") or f"Q{i + 1}",
            str(q.get("question") or "").strip(),
            _tokenize_for_similarity(str(q.get("question") or "")),
        )
        for i, q in enumerate(questions)
    ]
    for i in range(len(tokenized)):
        label_a, text_a, toks_a = tokenized[i]
        if not toks_a:
            continue
        for j in range(i + 1, len(tokenized)):
            label_b, text_b, toks_b = tokenized[j]
            if not toks_b:
                continue
            union = toks_a | toks_b
            sim = len(toks_a & toks_b) / len(union) if union else 0.0
            if sim >= threshold:
                pairs.append(
                    {
                        "question_a": label_a,
                        "question_b": label_b,
                        "similarity": round(sim, 2),
                        "reason": f"High lexical overlap ({round(sim * 100)}% similar keywords).",
                        "excerpt_a": text_a[:120],
                        "excerpt_b": text_b[:120],
                    }
                )
    return pairs


def validate_blueprint_structure(
    blueprint_data: dict[str, Any],
    expected_total_marks: float,
    required_clos: list[str],
) -> dict[str, Any]:
    """Deterministically validate marks totals and CLO coverage across a generated blueprint."""
    flat_items: list[dict[str, Any]] = []
    for sec in blueprint_data.get("sections") or []:
        qtype = str(sec.get("question_type") or "unspecified")
        for idx, item in enumerate(sec.get("items") or []):
            flat_items.append(
                {
                    "label": item.get("label") or f"{qtype.upper()}-{idx + 1}",
                    "marks": float(item.get("marks") or sec.get("marks_per_question") or 0),
                    "clo_code": item.get("clo_code") or "",
                    "question_type": qtype,
                    "difficulty": item.get("difficulty") or "Medium",
                }
            )

    if not flat_items:
        return {
            "expected_total_marks": round(float(expected_total_marks), 2),
            "actual_total_marks": 0.0,
            "is_total_valid": False,
            "difference": -round(float(expected_total_marks), 2),
            "by_clo": {},
            "by_question_type": {},
            "by_difficulty": {},
            "clo_coverage": compute_clo_coverage(required_clos, []),
        }
    return compute_marks_distribution(expected_total_marks, flat_items, required_clos)


def validate_exam_paper_structure(
    sections: dict[str, Any],
    expected_total_marks: float,
    required_clos: list[str],
) -> dict[str, Any]:
    """Deterministically validate generated exam paper marks, counts, CLO coverage & duplicates."""
    flat_items: list[dict[str, Any]] = []
    counter = 1
    for key, qtype in (
        ("mcqs", "mcq"),
        ("short_questions", "short"),
        ("long_questions", "long"),
    ):
        for q in sections.get(key) or []:
            flat_items.append(
                {
                    "label": f"Q{counter}",
                    "question": q.get("question") or "",
                    "marks": float(q.get("marks") or 0),
                    "clo_code": q.get("clo_code") or "",
                    "question_type": qtype,
                    "difficulty": q.get("difficulty") or "Medium",
                }
            )
            counter += 1

    marks_report = (
        compute_marks_distribution(expected_total_marks, flat_items, required_clos or None)
        if flat_items
        else {
            "expected_total_marks": round(float(expected_total_marks), 2),
            "actual_total_marks": 0.0,
            "is_total_valid": False,
            "difference": -round(float(expected_total_marks), 2),
            "by_clo": {},
            "by_question_type": {},
            "by_difficulty": {},
            "clo_coverage": compute_clo_coverage(required_clos, []) if required_clos else None,
        }
    )
    count_report = compute_question_counts(flat_items)
    duplicates = detect_duplicate_questions(flat_items)
    return {
        **marks_report,
        **count_report,
        "duplicate_warnings": duplicates,
    }


def _course_clos_summary(db: Session, course_id: int) -> list[CLO]:
    return (
        db.query(CLO)
        .filter(CLO.course_id == course_id)
        .order_by(CLO.order_index, CLO.code)
        .all()
    )


def _format_clos_for_prompt(clos: list[CLO], filter_codes: list[str] | None = None) -> str:
    allowed = {c.strip().upper() for c in filter_codes} if filter_codes else None
    lines = []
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
    return "\n".join(lines) if lines else "(No CLOs defined yet)"


# ---------------------------------------------------------------------------
# 1. Course & CLO Analyzer
# ---------------------------------------------------------------------------


def analyze_course_outline(
    db: Session,
    user: User,
    course: Course,
    document: AcademicDocument,
    llm_override: BaseChatModel | None = None,
) -> CLOAnalyzeResponse:
    if document.extraction_status != "completed" or not (document.extracted_text or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected document does not have completed extracted text.",
        )

    excerpt = document.extracted_text[:_MAX_DOC_CHARS]
    prompt = (
        f"You are executing the CLO Analysis workflow for {course.code} — {course.title}.\n"
        f"Analyze the following extracted course outline text from '{document.title}'.\n"
        "Do NOT call any tools — return ONLY a single valid JSON object (no markdown prose outside JSON) matching this exact schema:\n"
        "{\n"
        '  "summary": "2-3 sentence summary of the course scope",\n'
        '  "units": [\n'
        '    {"unit_number": "Unit 1", "title": "...", "topics": ["topic A", "topic B"], "mapped_clo_codes": ["CLO-1"]}\n'
        "  ],\n"
        '  "clos": [\n'
        '    {"code": "CLO-1", "description": "...", "bloom_level": "Understand|Apply|Analyze|Evaluate|Create|Remember", "topic_references": "Unit 1: topic A, topic B"}\n'
        "  ],\n"
        '  "recommendations": ["optional suggestion for clarity or alignment"]\n'
        "}\n\n"
        "Rules: Use only content present in the document. Preserve CLO identifiers if stated (otherwise number CLO-1, CLO-2...). "
        "Keep topics organized under the most relevant unit and CLO.\n\n"
        f"COURSE OUTLINE TEXT:\n{excerpt}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="clo_analysis",
        course_id=course.id,
        include_rag=False,
        allow_tools=False,
        llm_override=llm_override,
    )
    parsed = parse_json_payload(agent_res.answer)

    units = [ExtractedUnitItem(**u) for u in (parsed.get("units") or []) if isinstance(u, dict) and u.get("title")]
    clos = [
        ExtractedCLOItem(
            code=str(c.get("code") or f"CLO-{idx + 1}").strip().upper(),
            description=str(c.get("description") or "").strip(),
            bloom_level=(str(c.get("bloom_level")).strip() or None) if c.get("bloom_level") else None,
            topic_references=(str(c.get("topic_references")).strip() or None) if c.get("topic_references") else None,
        )
        for idx, c in enumerate(parsed.get("clos") or [])
        if isinstance(c, dict) and str(c.get("description") or "").strip()
    ]
    recommendations = [str(r) for r in (parsed.get("recommendations") or []) if str(r).strip()]

    return CLOAnalyzeResponse(
        course_id=course.id,
        course_code=course.code,
        document_id=document.id,
        document_title=document.title,
        summary=str(parsed.get("summary") or "Course outline analyzed.").strip(),
        units=units,
        clos=clos,
        recommendations=recommendations,
        model_id=agent_res.model_id,
    )


# ---------------------------------------------------------------------------
# 2. AI Exam Blueprint Generator
# ---------------------------------------------------------------------------


def generate_exam_blueprint(
    db: Session,
    user: User,
    course: Course,
    payload: BlueprintGenerateRequest,
    llm_override: BaseChatModel | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    clos = _course_clos_summary(db, course.id)
    selected_codes = [c.strip().upper() for c in payload.selected_clo_codes if c.strip()]
    clos_block = _format_clos_for_prompt(clos, selected_codes)
    qcfg = payload.question_config
    cfg_total = round(
        qcfg.mcq_count * qcfg.mcq_marks_each
        + qcfg.short_count * qcfg.short_marks_each
        + qcfg.long_count * qcfg.long_marks_each,
        2,
    )

    prompt = (
        f"Create an Exam Blueprint for {course.code} — {course.title}.\n"
        f"Title: {payload.title}\n"
        f"Target Total Marks: {payload.total_marks:g} | Duration: {payload.duration_minutes} minutes | Difficulty: {payload.difficulty}\n"
        f"Selected CLOs:\n{clos_block}\n"
        f"Topics Focus: {payload.topics_text or 'All topics mapped to selected CLOs'}\n"
        f"Requested Question Configuration (sum={cfg_total:g} marks):\n"
        f"- MCQ: {qcfg.mcq_count} questions x {qcfg.mcq_marks_each:g} marks\n"
        f"- Short: {qcfg.short_count} questions x {qcfg.short_marks_each:g} marks\n"
        f"- Long: {qcfg.long_count} questions x {qcfg.long_marks_each:g} marks\n\n"
        "Do NOT call any tools — return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "summary": "Brief rationale of balance and cognitive levels",\n'
        '  "sections": [\n'
        '    {\n'
        '      "section_name": "Section A - MCQs",\n'
        '      "question_type": "mcq",\n'
        '      "question_count": 5,\n'
        '      "marks_per_question": 2,\n'
        '      "total_marks": 10,\n'
        '      "items": [\n'
        '        {"label": "Q1", "clo_code": "CLO-1", "topic": "...", "difficulty": "Medium", "marks": 2}\n'
        "      ]\n"
        "    }\n"
        "  ],\n"
        '  "difficulty_notes": "...",\n'
        '  "recommendations": ["..."]\n'
        "}\n"
        "Ensure every selected CLO is covered and question marks sum accurately to Target Total Marks."
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="exam_blueprint",
        course_id=course.id,
        include_rag=False,
        allow_tools=False,
        llm_override=llm_override,
    )
    blueprint_data = parse_json_payload(agent_res.answer)
    validation = validate_blueprint_structure(blueprint_data, payload.total_marks, selected_codes)
    return blueprint_data, validation


# ---------------------------------------------------------------------------
# 3. Exam Paper Generator
# ---------------------------------------------------------------------------


def generate_exam_paper(
    db: Session,
    user: User,
    course: Course,
    payload: ExamPaperGenerateRequest,
    blueprint_data: dict[str, Any] | None = None,
    llm_override: BaseChatModel | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    clos = _course_clos_summary(db, course.id)
    selected_codes = [c.strip().upper() for c in payload.selected_clo_codes if c.strip()]
    clos_block = _format_clos_for_prompt(clos, selected_codes or None)

    qcfg = payload.question_config or QuestionTypeAllocationInput()
    if blueprint_data:
        plan_note = f"Follow this APPROVED BLUEPRINT strictly:\n{json.dumps(blueprint_data, ensure_ascii=False)}"
    else:
        plan_note = (
            f"Question allocation:\n"
            f"- {qcfg.mcq_count} MCQs x {qcfg.mcq_marks_each:g} marks\n"
            f"- {qcfg.short_count} Short Questions x {qcfg.short_marks_each:g} marks\n"
            f"- {qcfg.long_count} Long Questions x {qcfg.long_marks_each:g} marks"
        )

    prompt = (
        f"Generate a complete examination paper, answer key, and marking scheme for {course.code} — {course.title}.\n"
        f"Title: {payload.title}\n"
        f"Total Marks: {payload.total_marks:g} | Duration: {payload.duration_minutes} minutes | Difficulty: {payload.difficulty}\n"
        f"Selected CLOs:\n{clos_block}\n"
        f"Topics Focus: {payload.topics_text or 'Approved course materials & selected CLOs'}\n"
        f"{plan_note}\n\n"
        "Use the pre-loaded course passages (if any) as authoritative syllabus context. Do NOT call any tools — return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "instructions": "General candidate instructions",\n'
        '  "mcqs": [\n'
        '    {"question": "...", "options": ["opt1", "opt2", "opt3", "opt4"], "correct_answer": "A", "explanation": "...", "marks": 2, "clo_code": "CLO-1", "difficulty": "Medium"}\n'
        "  ],\n"
        '  "short_questions": [\n'
        '    {"question": "...", "answer_key": "...", "marking_scheme": "Point breakdown...", "marks": 5, "clo_code": "CLO-2", "difficulty": "Medium"}\n'
        "  ],\n"
        '  "long_questions": [\n'
        '    {"question": "...", "answer_key": "...", "marking_scheme": "Rubric/step marks breakdown...", "marks": 10, "clo_code": "CLO-3", "difficulty": "Hard"}\n'
        "  ]\n"
        "}\n"
        "Every question must be unique, unambiguous, academic, and aligned to the syllabus and CLO."
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="exam_generation",
        course_id=course.id,
        include_rag=True,
        allow_tools=False,
        llm_override=llm_override,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
    sections = parse_json_payload(agent_res.answer)
    validation = validate_exam_paper_structure(sections, payload.total_marks, selected_codes)
    sources = [s.model_dump() for s in agent_res.sources]
    return sections, validation, sources


# ---------------------------------------------------------------------------
# 4. Examination Paper Checker
# ---------------------------------------------------------------------------


def check_examination_paper(
    db: Session,
    user: User,
    course: Course,
    exam_text: str,
    expected_total_marks: float | None = None,
    llm_override: BaseChatModel | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> dict[str, Any]:
    clos = _course_clos_summary(db, course.id)
    clos_block = _format_clos_for_prompt(clos)
    all_clo_codes = [c.code.upper() for c in clos]
    excerpt = exam_text[:_MAX_DOC_CHARS]

    prompt = (
        f"Perform a thorough academic quality audit of the following examination paper for {course.code} — {course.title}.\n"
        f"Course CLOs:\n{clos_block}\n"
        f"Expected Total Marks: {expected_total_marks if expected_total_marks else 'Infer from paper'}\n\n"
        "Use pre-loaded course passages (if any) as the syllabus reference to spot out-of-syllabus questions. "
        "Do NOT call any tools — return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "summary": "Overall audit assessment",\n'
        '  "questions": [\n'
        '    {"label": "Q1", "question": "Brief question text", "marks": 5, "clo_code": "CLO-1", "difficulty": "Medium", "in_syllabus": true, "ambiguity_note": null}\n'
        "  ],\n"
        '  "ambiguous_questions": [{"label": "Q2", "issue": "...", "suggestion": "..."}],\n'
        '  "out_of_syllabus_questions": [{"label": "Q4", "reason": "..."}],\n'
        '  "difficulty_assessment": "Evaluation of Easy/Medium/Hard balance",\n'
        '  "recommendations": ["Concrete actionable recommendation"]\n'
        "}\n\n"
        f"EXAMINATION PAPER TEXT:\n{excerpt}"
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="paper_checking",
        course_id=course.id,
        include_rag=True,
        allow_tools=False,
        llm_override=llm_override,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
    parsed = parse_json_payload(agent_res.answer)
    questions = [q for q in (parsed.get("questions") or []) if isinstance(q, dict)]

    # Deterministic marks, CLO coverage & duplicate detection
    inferred_total = expected_total_marks or sum(float(q.get("marks") or 0) for q in questions) or 1.0
    det_items = [
        {
            "label": q.get("label") or f"Q{idx + 1}",
            "question": q.get("question") or "",
            "marks": float(q.get("marks") or 0),
            "clo_code": q.get("clo_code") or "",
            "question_type": q.get("question_type") or "unspecified",
            "difficulty": q.get("difficulty") or "Medium",
        }
        for idx, q in enumerate(questions)
    ]
    marks_validation = (
        compute_marks_distribution(inferred_total, det_items, all_clo_codes or None)
        if det_items
        else None
    )
    duplicates = detect_duplicate_questions(det_items)

    return {
        "summary": str(parsed.get("summary") or "Paper audit completed.").strip(),
        "questions": questions,
        "marks_distribution": marks_validation,
        "duplicate_questions": duplicates,
        "ambiguous_questions": parsed.get("ambiguous_questions") or [],
        "out_of_syllabus_questions": parsed.get("out_of_syllabus_questions") or [],
        "difficulty_assessment": str(parsed.get("difficulty_assessment") or "").strip(),
        "recommendations": [str(r) for r in (parsed.get("recommendations") or []) if str(r).strip()],
        "rag_sources_used": [s.model_dump() for s in agent_res.sources],
        "model_id": agent_res.model_id,
    }


# ---------------------------------------------------------------------------
# 5. Assignment & Rubric Creator
# ---------------------------------------------------------------------------


def generate_assignment_and_rubric(
    db: Session,
    user: User,
    course: Course,
    payload: AssignmentGenerateRequest,
    llm_override: BaseChatModel | None = None,
) -> dict[str, Any]:
    clos = _course_clos_summary(db, course.id)
    selected_codes = [c.strip().upper() for c in payload.selected_clo_codes if c.strip()]
    clos_block = _format_clos_for_prompt(clos, selected_codes)

    prompt = (
        f"Create a university-level assignment and CLO-mapped marking rubric for {course.code} — {course.title}.\n"
        f"Title: {payload.title}\n"
        f"Topic / Focus: {payload.topic}\n"
        f"Total Marks: {payload.total_marks:g} | Difficulty: {payload.difficulty} | Due Date: {payload.due_date or 'TBD'}\n"
        f"Target CLOs:\n{clos_block}\n"
        f"Additional Instructions: {payload.extra_instructions or 'None'}\n\n"
        "Do NOT call any tools — return ONLY a single valid JSON object matching:\n"
        '{\n'
        '  "objective": "2-3 sentence learning objective explaining what students will demonstrate",\n'
        '  "instructions": "Clear structured assignment brief including deliverables, formatting, and submission guidelines",\n'
        '  "questions": [\n'
        "    {\n"
        '      "id": "T1",\n'
        '      "label": "Task 1",\n'
        '      "title": "Short descriptive task title",\n'
        '      "section": "Part A — Analysis",\n'
        '      "prompt": "Full question or task instructions for students",\n'
        '      "marks": 10,\n'
        '      "clo_code": "CLO-1"\n'
        "    }\n"
        "  ],\n"
        '  "rubric_criteria": [\n'
        "    {\n"
        '      "id": "C1",\n'
        '      "criterion": "Criterion title",\n'
        '      "description": "What is assessed",\n'
        '      "clo_code": "CLO-1",\n'
        '      "max_marks": 5,\n'
        '      "levels": {\n'
        '        "excellent": "...",\n'
        '        "good": "...",\n'
        '        "satisfactory": "...",\n'
        '        "needs_improvement": "..."\n'
        "      }\n"
        "    }\n"
        "  ],\n"
        '  "answer_key": [\n'
        "    {\n"
        '      "question_id": "T1",\n'
        '      "model_answer": "Comprehensive model answer for instructor master copy only",\n'
        '      "solution_steps": "Suggested step-by-step solution and explanation",\n'
        '      "expected_outcomes": "Expected concepts, evidence, or deliverables",\n'
        '      "marking_scheme": "Detailed marks breakdown matching max_marks",\n'
        '      "max_marks": 10\n'
        '    }\n'
        "  ]\n"
        "}\n"
        f"Ensure both the sum of questions marks AND the sum of rubric_criteria max_marks equal EXACTLY {payload.total_marks:g}. "
        "CRITICAL: Place ALL model answers, solutions, and marking guidance strictly inside 'answer_key' — NEVER inside student-facing 'questions', 'objective', or 'instructions'."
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
    return parse_json_payload(agent_res.answer)


def generate_suggested_answer_key(
    db: Session,
    user: User,
    course: Course,
    assignment_title: str,
    instructions: str,
    total_marks: float,
    questions: list[dict[str, Any]],
    extracted_document_text: str | None = None,
    llm_override: BaseChatModel | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Generate draft model answers & marking guidance for instructor review (never auto-approved)."""
    if questions:
        q_block = json.dumps(questions, ensure_ascii=False)
        source_section = f"ASSIGNMENT QUESTIONS:\n{q_block}"
    elif extracted_document_text and extracted_document_text.strip():
        source_section = f"EXTRACTED ASSIGNMENT DOCUMENT TEXT:\n{extracted_document_text[:_MAX_DOC_CHARS]}"
    else:
        source_section = f"ASSIGNMENT INSTRUCTIONS:\n{instructions[:_MAX_DOC_CHARS]}"

    prompt = (
        f"Generate a draft INSTRUCTOR ANSWER KEY & MARKING SCHEME for review for {course.code} — {course.title}.\n"
        f"Assignment Title: {assignment_title} | Total Marks: {total_marks:g}\n"
        "Note: These are suggested answers for instructor review and approval only.\n\n"
        f"{source_section}\n\n"
        "Do NOT call any tools — return ONLY a single valid JSON object matching:\n"
        "{\n"
        '  "answer_key": [\n'
        "    {\n"
        '      "question_id": "T1",\n'
        '      "model_answer": "Clear model answer",\n'
        '      "solution_steps": "Step-by-step explanation",\n'
        '      "expected_outcomes": "Expected concepts or evidence",\n'
        '      "marking_scheme": "Marks allocation breakdown",\n'
        '      "max_marks": 5\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Match question_id values from the provided questions (or use 'OVERALL' if no discrete question list exists)."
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
    raw = parsed.get("answer_key") or []
    items = [item for item in raw if isinstance(item, dict)]
    return items, agent_res.model_id
