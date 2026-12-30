"""REST API routes for all 5 Phase 5 Instructor Specialized Modules."""

from __future__ import annotations

import json
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_instructor
from app.api.routes.courses import assert_course_access, assert_course_owner, get_course_with_relations
from app.core.config import get_settings
from app.core.database import get_db
from app.models.assessment import Assignment, ExamBlueprint, ExamPaper, PaperCheckReport
from app.models.clo import CLO
from app.models.document import AcademicDocument
from app.models.user import User
from app.schemas.instructor_modules import (
    AssignmentAnswerKeyItem,
    AssignmentGenerateRequest,
    AssignmentQuestion,
    AssignmentResponse,
    AssignmentSaveRequest,
    AssignmentStatusUpdateRequest,
    BlueprintGenerateRequest,
    BlueprintStatusUpdateRequest,
    BlueprintUpdateRequest,
    CLOAnalyzeRequest,
    CLOAnalyzeResponse,
    CLOApplyRequest,
    CLOApplyResponse,
    ExamBlueprintResponse,
    ExamPaperGenerateRequest,
    ExamPaperResponse,
    ExamPaperStatusUpdateRequest,
    ExamPaperUpdateRequest,
    PaperCheckReportResponse,
    PaperCheckTextRequest,
    RubricCriterion,
    RubricLevels,
)
from app.services.assignment_export import export_assignment_docx, export_assignment_pdf
from app.services.document_extraction import (
    DocumentExtractionError,
    DocumentValidationError,
    extract_document,
    validate_file_content,
    validate_file_extension,
)
from app.services.notifications import notify_course_students_assignment_published
from app.services.exam_export import export_exam_paper_docx, export_exam_paper_pdf
from app.services.instructor_workflows import (
    analyze_course_outline,
    check_examination_paper,
    generate_assignment_and_rubric,
    generate_exam_blueprint,
    generate_exam_paper,
    validate_blueprint_structure,
    validate_exam_paper_structure,
)

router = APIRouter(tags=["Instructor Modules"])


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------


def _serialize_blueprint(bp: ExamBlueprint) -> ExamBlueprintResponse:
    return ExamBlueprintResponse(
        id=bp.id,
        course_id=bp.course_id,
        course_code=bp.course.code if bp.course else None,
        title=bp.title,
        total_marks=bp.total_marks,
        duration_minutes=bp.duration_minutes,
        difficulty=bp.difficulty,
        status=bp.status,
        selected_clos=json.loads(bp.selected_clos_json or "[]"),
        topics_text=bp.topics_text,
        question_config=json.loads(bp.question_config_json or "{}"),
        blueprint=json.loads(bp.blueprint_json or "{}"),
        validation=json.loads(bp.validation_json or "{}"),
        created_at=bp.created_at,
        updated_at=bp.updated_at,
    )


def _serialize_exam_paper(paper: ExamPaper) -> ExamPaperResponse:
    return ExamPaperResponse(
        id=paper.id,
        course_id=paper.course_id,
        course_code=paper.course.code if paper.course else None,
        blueprint_id=paper.blueprint_id,
        title=paper.title,
        total_marks=paper.total_marks,
        duration_minutes=paper.duration_minutes,
        difficulty=paper.difficulty,
        instructions=paper.instructions,
        sections=json.loads(paper.sections_json or "{}"),
        validation=json.loads(paper.validation_json or "{}"),
        sources=json.loads(paper.sources_json or "[]"),
        status=paper.status,
        created_at=paper.created_at,
        updated_at=paper.updated_at,
    )


def _serialize_paper_check(rep: PaperCheckReport) -> PaperCheckReportResponse:
    return PaperCheckReportResponse(
        id=rep.id,
        course_id=rep.course_id,
        course_code=rep.course.code if rep.course else None,
        exam_paper_id=rep.exam_paper_id,
        source_label=rep.source_label,
        source_file_name=rep.source_file_name,
        report=json.loads(rep.report_json or "{}"),
        created_at=rep.created_at,
    )


def _assignments_root() -> Path:
    root = (get_settings().resolved_storage_dir / "assignments").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sanitize_assignment_filename(filename: str | None) -> str:
    raw = (filename or "assignment").replace("\\", "/")
    base = Path(raw).name.strip()
    cleaned = re.sub(r"[^\w.\- ()]+", "_", base)
    return cleaned[:200] or "assignment"


def _resolve_safe_assignment_path(relative_path: str) -> Path:
    storage_root = get_settings().resolved_storage_dir.resolve()
    assignments_root = _assignments_root()
    candidate = (storage_root / relative_path).resolve()
    if not candidate.is_relative_to(assignments_root):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid assignment file reference.",
        )
    return candidate


def _normalize_generated_answer_key(raw_list: list[dict], questions: list[dict]) -> list[dict]:
    q_marks_map = {str(q.get("id")): float(q.get("marks") or 0) for q in questions}
    normalized: list[dict] = []
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            continue
        qid = str(item.get("question_id") or (questions[idx]["id"] if idx < len(questions) else f"T{idx + 1}")).strip()[:40]
        raw_max = item.get("max_marks")
        max_m = float(raw_max) if raw_max is not None and float(raw_max) > 0 else (q_marks_map.get(qid) or None)
        ak = AssignmentAnswerKeyItem(
            question_id=qid,
            model_answer=str(item.get("model_answer") or "").strip()[:8000],
            solution_steps=str(item.get("solution_steps") or "").strip()[:8000],
            expected_outcomes=str(item.get("expected_outcomes") or "").strip()[:4000],
            marking_scheme=str(item.get("marking_scheme") or "").strip()[:4000],
            max_marks=max_m,
        )
        normalized.append(ak.model_dump())
    return normalized


def _serialize_assignment(a: Assignment, include_private: bool = False) -> AssignmentResponse:
    raw_criteria = json.loads(a.rubric_criteria_json or "[]")
    criteria = [RubricCriterion(**c) for c in raw_criteria]
    raw_questions = json.loads(getattr(a, "questions_json", "[]") or "[]")
    questions = [AssignmentQuestion(**q) for q in raw_questions]
    raw_answer_key = json.loads(getattr(a, "answer_key_json", "[]") or "[]") if include_private else []
    answer_key = [AssignmentAnswerKeyItem(**k) for k in raw_answer_key if isinstance(k, dict) and k.get("question_id")] if include_private else []
    marks_sum = round(sum(c.max_marks for c in criteria), 2)
    q_sum = round(sum(q.marks for q in questions), 2)
    explicit_clos = json.loads(getattr(a, "selected_clos_json", "[]") or "[]")
    selected_clos: list[str] = []
    for item_clo in [*explicit_clos, *(q.clo_code for q in questions), *(c.clo_code for c in criteria)]:
        if item_clo:
            norm = str(item_clo).strip().upper()
            if norm and norm not in selected_clos:
                selected_clos.append(norm)
    source_type = getattr(a, "source_type", "structured") or "structured"
    has_file = bool(getattr(a, "file_path", None))
    is_q_balanced = (len(questions) == 0) or (abs(q_sum - round(a.total_marks, 2)) < 1e-6)
    is_r_balanced = (
        True
        if (source_type == "uploaded" and len(criteria) == 0)
        else abs(marks_sum - round(a.total_marks, 2)) < 1e-6
    )
    return AssignmentResponse(
        id=a.id,
        course_id=a.course_id,
        course_code=a.course.code if a.course else None,
        course_title=a.course.title if a.course else None,
        title=a.title,
        objective=getattr(a, "objective", None),
        instructions=a.instructions,
        total_marks=a.total_marks,
        rubric_marks_sum=marks_sum,
        questions_marks_sum=q_sum,
        is_marks_balanced=is_r_balanced,
        is_questions_balanced=is_q_balanced,
        due_date=a.due_date,
        status=a.status,
        source_type=source_type,
        original_file_name=getattr(a, "original_file_name", None),
        mime_type=getattr(a, "mime_type", None),
        file_size_bytes=getattr(a, "file_size_bytes", None),
        has_uploaded_file=has_file,
        selected_clos=selected_clos,
        questions=questions,
        rubric_criteria=criteria,
        allow_late_submissions=bool(getattr(a, "allow_late_submissions", False)),
        allow_resubmission_before_due=bool(getattr(a, "allow_resubmission_before_due", True)),
        answer_key=answer_key,
        answers_approved=bool(getattr(a, "answers_approved", False)) if include_private else False,
        has_answer_key_file=bool(getattr(a, "answer_key_file_path", None)) if include_private else False,
        answer_key_file_name=getattr(a, "answer_key_file_name", None) if include_private else None,
        instructor_notes=a.instructor_notes if include_private else None,
        published_at=getattr(a, "published_at", None),
        created_at=a.created_at,
        updated_at=a.updated_at,
    )


def _normalize_generated_questions(raw_list: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            continue
        prompt = str(item.get("prompt") or item.get("question") or "").strip()
        if len(prompt) < 3:
            continue
        marks = float(item.get("marks") or 1.0)
        if marks <= 0:
            marks = 1.0
        q = AssignmentQuestion(
            id=str(item.get("id") or f"T{idx + 1}")[:40],
            label=(str(item.get("label") or f"Task {idx + 1}").strip()[:64] or None),
            title=(str(item.get("title")).strip()[:200] or None) if item.get("title") else None,
            section=(str(item.get("section")).strip()[:120] or None) if item.get("section") else None,
            prompt=prompt[:4000],
            marks=marks,
            clo_code=(str(item.get("clo_code")).strip().upper()[:32] or None) if item.get("clo_code") else None,
        )
        normalized.append(q.model_dump())
    return normalized


def _validate_structured_assignment_for_publish(
    total_marks: float,
    questions: list[AssignmentQuestion],
    rubric_criteria: list[RubricCriterion],
    instructions: str,
) -> None:
    if len(instructions.strip()) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Assignment instructions must be at least 5 characters long.",
        )
    if not rubric_criteria:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Structured assignments require at least one rubric criterion.",
        )
    if questions:
        q_sum = round(sum(float(q.marks) for q in questions), 2)
        expected = round(float(total_marks), 2)
        if abs(q_sum - expected) > 1e-6:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Task marks sum ({q_sum:g}) must equal assignment total marks ({expected:g}) "
                    "before publishing."
                ),
            )


def _parse_clo_codes_form(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return []
    text = raw.strip()
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return [str(x).strip().upper() for x in parsed if str(x).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip().upper() for part in text.split(",") if part.strip()]


def _normalize_generated_criteria(raw_list: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            continue
        raw_levels = item.get("levels") or {}
        levels = RubricLevels(
            excellent=str(raw_levels.get("excellent") or ""),
            good=str(raw_levels.get("good") or ""),
            satisfactory=str(raw_levels.get("satisfactory") or ""),
            needs_improvement=str(raw_levels.get("needs_improvement") or ""),
        )
        max_marks = float(item.get("max_marks") or 1.0)
        if max_marks <= 0:
            max_marks = 1.0
        crit = RubricCriterion(
            id=str(item.get("id") or f"C{idx + 1}")[:40],
            criterion=str(item.get("criterion") or f"Criterion {idx + 1}")[:200],
            description=str(item.get("description") or "Assessment criterion")[:1500],
            clo_code=(str(item.get("clo_code")).strip().upper() or None) if item.get("clo_code") else None,
            max_marks=max_marks,
            levels=levels,
        )
        normalized.append(crit.model_dump())
    return normalized


# ---------------------------------------------------------------------------
# 1. Course & CLO Analyzer
# ---------------------------------------------------------------------------


@router.post("/courses/{course_id}/clo-analyzer/analyze", response_model=CLOAnalyzeResponse)
def analyze_course_clos(
    course_id: int,
    payload: CLOAnalyzeRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CLOAnalyzeResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    doc = (
        db.query(AcademicDocument)
        .filter(
            AcademicDocument.id == payload.document_id,
            AcademicDocument.course_id == course_id,
        )
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found in this course.",
        )

    return analyze_course_outline(db=db, user=current_user, course=course, document=doc)


@router.post("/courses/{course_id}/clo-analyzer/apply", response_model=CLOApplyResponse)
def apply_analyzed_clos(
    course_id: int,
    payload: CLOApplyRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CLOApplyResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    if payload.document_id is not None:
        doc = (
            db.query(AcademicDocument)
            .filter(
                AcademicDocument.id == payload.document_id,
                AcademicDocument.course_id == course_id,
            )
            .first()
        )
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Referenced source document does not belong to this course.",
            )

    created = 0
    updated = 0
    max_order = db.query(func.max(CLO.order_index)).filter(CLO.course_id == course_id).scalar() or 0

    for item in payload.clos:
        code = item.code.strip().upper()
        existing = (
            db.query(CLO)
            .filter(CLO.course_id == course_id, func.upper(CLO.code) == code)
            .first()
        )
        if existing:
            existing.description = item.description.strip()
            existing.bloom_level = (item.bloom_level.strip() or None) if item.bloom_level else None
            existing.topic_references = (item.topic_references.strip() or None) if item.topic_references else None
            if payload.document_id is not None:
                existing.source_document_id = payload.document_id
            updated += 1
        else:
            max_order += 1
            db.add(
                CLO(
                    course_id=course_id,
                    code=code,
                    description=item.description.strip(),
                    bloom_level=(item.bloom_level.strip() or None) if item.bloom_level else None,
                    topic_references=(item.topic_references.strip() or None) if item.topic_references else None,
                    source_document_id=payload.document_id,
                    order_index=max_order,
                )
            )
            created += 1

    db.commit()
    total = db.query(CLO).filter(CLO.course_id == course_id).count()
    return CLOApplyResponse(created_count=created, updated_count=updated, total_clos=total)


# ---------------------------------------------------------------------------
# 2. AI Exam Blueprint Generator
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/blueprints", response_model=list[ExamBlueprintResponse])
def list_blueprints(
    course_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> list[ExamBlueprintResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)
    rows = (
        db.query(ExamBlueprint)
        .options(joinedload(ExamBlueprint.course))
        .filter(ExamBlueprint.course_id == course_id)
        .order_by(ExamBlueprint.created_at.desc())
        .all()
    )
    return [_serialize_blueprint(r) for r in rows]


@router.post(
    "/courses/{course_id}/blueprints/generate",
    response_model=ExamBlueprintResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_generated_blueprint(
    course_id: int,
    payload: BlueprintGenerateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> ExamBlueprintResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    blueprint_data, validation = generate_exam_blueprint(
        db=db,
        user=current_user,
        course=course,
        payload=payload,
    )
    row = ExamBlueprint(
        course_id=course_id,
        created_by_id=current_user.id,
        title=payload.title.strip(),
        total_marks=payload.total_marks,
        duration_minutes=payload.duration_minutes,
        difficulty=payload.difficulty,
        status="draft",
        selected_clos_json=json.dumps([c.strip().upper() for c in payload.selected_clo_codes]),
        topics_text=(payload.topics_text.strip() or None) if payload.topics_text else None,
        question_config_json=json.dumps(payload.question_config.model_dump()),
        blueprint_json=json.dumps(blueprint_data, ensure_ascii=False),
        validation_json=json.dumps(validation, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_blueprint(row)


@router.put("/blueprints/{blueprint_id}", response_model=ExamBlueprintResponse)
def update_blueprint(
    blueprint_id: int,
    payload: BlueprintUpdateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> ExamBlueprintResponse:
    bp = (
        db.query(ExamBlueprint)
        .options(joinedload(ExamBlueprint.course))
        .filter(ExamBlueprint.id == blueprint_id)
        .first()
    )
    if not bp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blueprint not found.")
    assert_course_owner(bp.course, current_user)

    selected_clos = [c.strip().upper() for c in payload.selected_clos if c.strip()]
    if not selected_clos:
        selected_clos = json.loads(bp.selected_clos_json or "[]")

    blueprint_data = payload.blueprint.model_dump()
    for sec in blueprint_data.get("sections") or []:
        sec["section_name"] = str(sec.get("section_name") or "").strip()
        sec["question_type"] = str(sec.get("question_type") or "unspecified").strip().lower()
        items = sec.get("items") or []
        if items:
            sec["question_count"] = len(items)
            sec["total_marks"] = round(sum(float(i.get("marks") or 0) for i in items), 2)
            sec["marks_per_question"] = (
                round(sec["total_marks"] / len(items), 2) if len(items) > 0 else 0.0
            )
        else:
            sec["total_marks"] = round(
                float(sec.get("total_marks") or (int(sec.get("question_count") or 0) * float(sec.get("marks_per_question") or 0))),
                2,
            )

    # Preserve any extra top-level metadata keys if not explicitly supplied
    existing_bp = json.loads(bp.blueprint_json or "{}")
    if blueprint_data.get("summary") is None and existing_bp.get("summary") is not None:
        blueprint_data["summary"] = existing_bp.get("summary")
    if blueprint_data.get("difficulty_notes") is None and existing_bp.get("difficulty_notes") is not None:
        blueprint_data["difficulty_notes"] = existing_bp.get("difficulty_notes")

    validation = validate_blueprint_structure(blueprint_data, payload.total_marks, selected_clos)

    bp.title = payload.title.strip()
    bp.total_marks = payload.total_marks
    bp.duration_minutes = payload.duration_minutes
    bp.difficulty = payload.difficulty
    bp.selected_clos_json = json.dumps(selected_clos)
    bp.topics_text = (payload.topics_text.strip() or None) if payload.topics_text else None
    bp.blueprint_json = json.dumps(blueprint_data, ensure_ascii=False)
    bp.validation_json = json.dumps(validation, ensure_ascii=False)
    db.commit()
    db.refresh(bp)
    return _serialize_blueprint(bp)


@router.patch("/blueprints/{blueprint_id}/status", response_model=ExamBlueprintResponse)
def update_blueprint_status(
    blueprint_id: int,
    payload: BlueprintStatusUpdateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> ExamBlueprintResponse:
    bp = (
        db.query(ExamBlueprint)
        .options(joinedload(ExamBlueprint.course))
        .filter(ExamBlueprint.id == blueprint_id)
        .first()
    )
    if not bp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blueprint not found.")
    assert_course_owner(bp.course, current_user)
    bp.status = payload.status
    db.commit()
    db.refresh(bp)
    return _serialize_blueprint(bp)


@router.delete("/blueprints/{blueprint_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_blueprint(
    blueprint_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> Response:
    bp = (
        db.query(ExamBlueprint)
        .options(joinedload(ExamBlueprint.course))
        .filter(ExamBlueprint.id == blueprint_id)
        .first()
    )
    if not bp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Blueprint not found.")
    assert_course_owner(bp.course, current_user)
    db.delete(bp)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# 3. Exam Paper Generator & PDF/DOCX Export
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/exam-papers", response_model=list[ExamPaperResponse])
def list_exam_papers(
    course_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> list[ExamPaperResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)
    rows = (
        db.query(ExamPaper)
        .options(joinedload(ExamPaper.course))
        .filter(ExamPaper.course_id == course_id)
        .order_by(ExamPaper.created_at.desc())
        .all()
    )
    return [_serialize_exam_paper(r) for r in rows]


@router.post(
    "/courses/{course_id}/exam-papers/generate",
    response_model=ExamPaperResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_generated_exam_paper(
    course_id: int,
    payload: ExamPaperGenerateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> ExamPaperResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    blueprint_data = None
    total_marks = payload.total_marks
    duration_minutes = payload.duration_minutes
    difficulty = payload.difficulty
    selected_clos = list(payload.selected_clo_codes)

    if payload.blueprint_id is not None:
        bp = (
            db.query(ExamBlueprint)
            .filter(
                ExamBlueprint.id == payload.blueprint_id,
                ExamBlueprint.course_id == course_id,
            )
            .first()
        )
        if not bp:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Referenced blueprint not found in this course.",
            )
        blueprint_data = json.loads(bp.blueprint_json or "{}")
        total_marks = bp.total_marks
        duration_minutes = bp.duration_minutes
        difficulty = bp.difficulty
        if not selected_clos:
            selected_clos = json.loads(bp.selected_clos_json or "[]")

    effective_payload = payload.model_copy(
        update={
            "total_marks": total_marks,
            "duration_minutes": duration_minutes,
            "difficulty": difficulty,
            "selected_clo_codes": selected_clos,
        }
    )

    sections, validation, sources = generate_exam_paper(
        db=db,
        user=current_user,
        course=course,
        payload=effective_payload,
        blueprint_data=blueprint_data,
    )

    paper = ExamPaper(
        course_id=course_id,
        blueprint_id=payload.blueprint_id,
        created_by_id=current_user.id,
        title=payload.title.strip(),
        total_marks=total_marks,
        duration_minutes=duration_minutes,
        difficulty=difficulty,
        instructions=payload.instructions or str(sections.get("instructions") or ""),
        sections_json=json.dumps(sections, ensure_ascii=False),
        validation_json=json.dumps(validation, ensure_ascii=False),
        sources_json=json.dumps(sources, ensure_ascii=False),
        status="draft",
    )
    db.add(paper)
    db.commit()
    db.refresh(paper)
    paper.course = course
    return _serialize_exam_paper(paper)


@router.put("/exam-papers/{paper_id}", response_model=ExamPaperResponse)
def update_exam_paper(
    paper_id: int,
    payload: ExamPaperUpdateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> ExamPaperResponse:
    paper = (
        db.query(ExamPaper)
        .options(joinedload(ExamPaper.course))
        .filter(ExamPaper.id == paper_id)
        .first()
    )
    if not paper:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam paper not found.")
    assert_course_owner(paper.course, current_user)

    sections_data = payload.sections.model_dump()
    instructions = (
        payload.instructions.strip()
        if payload.instructions is not None
        else (sections_data.get("instructions") or "").strip()
    )
    sections_data["instructions"] = instructions

    # Clean option whitespace while keeping non-empty ordering
    for mcq in sections_data.get("mcqs") or []:
        mcq["question"] = str(mcq.get("question") or "").strip()
        mcq["options"] = [str(opt).strip() for opt in (mcq.get("options") or [])]
        mcq["correct_answer"] = str(mcq.get("correct_answer") or "").strip().upper()
        if mcq.get("clo_code"):
            mcq["clo_code"] = str(mcq["clo_code"]).strip().upper()
    for key in ("short_questions", "long_questions"):
        for q in sections_data.get(key) or []:
            q["question"] = str(q.get("question") or "").strip()
            if q.get("clo_code"):
                q["clo_code"] = str(q["clo_code"]).strip().upper()

    required_clos: list[str] = []
    if paper.blueprint_id is not None:
        bp = db.query(ExamBlueprint).filter(ExamBlueprint.id == paper.blueprint_id).first()
        if bp:
            required_clos = json.loads(bp.selected_clos_json or "[]")
    if not required_clos:
        course_clos = db.query(CLO).filter(CLO.course_id == paper.course_id).all()
        required_clos = [c.code.strip().upper() for c in course_clos]

    validation = validate_exam_paper_structure(sections_data, payload.total_marks, required_clos)

    paper.title = payload.title.strip()
    paper.total_marks = payload.total_marks
    paper.duration_minutes = payload.duration_minutes
    paper.difficulty = payload.difficulty
    paper.instructions = instructions or None
    paper.sections_json = json.dumps(sections_data, ensure_ascii=False)
    paper.validation_json = json.dumps(validation, ensure_ascii=False)
    db.commit()
    db.refresh(paper)
    return _serialize_exam_paper(paper)


@router.patch("/exam-papers/{paper_id}/status", response_model=ExamPaperResponse)
def update_exam_paper_status(
    paper_id: int,
    payload: ExamPaperStatusUpdateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> ExamPaperResponse:
    paper = (
        db.query(ExamPaper)
        .options(joinedload(ExamPaper.course))
        .filter(ExamPaper.id == paper_id)
        .first()
    )
    if not paper:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam paper not found.")
    assert_course_owner(paper.course, current_user)
    paper.status = payload.status
    db.commit()
    db.refresh(paper)
    return _serialize_exam_paper(paper)


@router.get("/exam-papers/{paper_id}/export")
def export_exam_paper(
    paper_id: int,
    format: str = Query(default="pdf", pattern="^(pdf|docx)$"),
    variant: str = Query(default="paper", pattern="^(paper|answer_key)$"),
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    paper = (
        db.query(ExamPaper)
        .options(joinedload(ExamPaper.course))
        .filter(ExamPaper.id == paper_id)
        .first()
    )
    if not paper:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam paper not found.")
    assert_course_owner(paper.course, current_user)

    sections = json.loads(paper.sections_json or "{}")
    if format == "pdf":
        file_bytes, filename = export_exam_paper_pdf(
            paper_title=paper.title,
            course_code=paper.course.code,
            course_title=paper.course.title,
            total_marks=paper.total_marks,
            duration_minutes=paper.duration_minutes,
            difficulty=paper.difficulty,
            instructions=paper.instructions,
            sections=sections,
            variant=variant,
        )
        media_type = "application/pdf"
    else:
        file_bytes, filename = export_exam_paper_docx(
            paper_title=paper.title,
            course_code=paper.course.code,
            course_title=paper.course.title,
            total_marks=paper.total_marks,
            duration_minutes=paper.duration_minutes,
            difficulty=paper.difficulty,
            instructions=paper.instructions,
            sections=sections,
            variant=variant,
        )
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    return StreamingResponse(
        iter([file_bytes]),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/exam-papers/{paper_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exam_paper(
    paper_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> Response:
    paper = (
        db.query(ExamPaper)
        .options(joinedload(ExamPaper.course))
        .filter(ExamPaper.id == paper_id)
        .first()
    )
    if not paper:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam paper not found.")
    assert_course_owner(paper.course, current_user)
    db.delete(paper)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# 4. Examination Paper Checker
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/paper-checks", response_model=list[PaperCheckReportResponse])
def list_paper_checks(
    course_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> list[PaperCheckReportResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)
    rows = (
        db.query(PaperCheckReport)
        .options(joinedload(PaperCheckReport.course))
        .filter(PaperCheckReport.course_id == course_id)
        .order_by(PaperCheckReport.created_at.desc())
        .all()
    )
    return [_serialize_paper_check(r) for r in rows]


@router.post(
    "/courses/{course_id}/paper-checks/text",
    response_model=PaperCheckReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_paper_check_text(
    course_id: int,
    payload: PaperCheckTextRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> PaperCheckReportResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    report_data = check_examination_paper(
        db=db,
        user=current_user,
        course=course,
        exam_text=payload.exam_text,
        expected_total_marks=payload.expected_total_marks,
    )
    row = PaperCheckReport(
        course_id=course_id,
        created_by_id=current_user.id,
        exam_paper_id=payload.exam_paper_id,
        source_label=payload.source_label.strip(),
        source_file_name=None,
        extracted_text=payload.exam_text[:50000],
        report_json=json.dumps(report_data, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_paper_check(row)


@router.post(
    "/courses/{course_id}/paper-checks/upload",
    response_model=PaperCheckReportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def run_paper_check_upload(
    course_id: int,
    source_label: str = Form(..., min_length=2, max_length=200),
    expected_total_marks: float | None = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> PaperCheckReportResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    original_name = Path((file.filename or "exam_paper").replace("\\", "/")).name
    try:
        extension, _ = validate_file_extension(original_name)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    max_bytes = get_settings().max_upload_size_bytes
    tmp_path: Path | None = None
    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds the {max_bytes // (1024 * 1024)} MB upload limit.",
            )

        with tempfile.NamedTemporaryFile(suffix=extension, delete=False) as tmp:
            tmp.write(content)
            tmp_path = Path(tmp.name)

        extraction = extract_document(tmp_path, extension)
    except HTTPException:
        raise
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DocumentExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Text extraction failed: {exc}",
        ) from exc
    finally:
        await file.close()
        if tmp_path and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    report_data = check_examination_paper(
        db=db,
        user=current_user,
        course=course,
        exam_text=extraction.extracted_text,
        expected_total_marks=expected_total_marks,
    )
    row = PaperCheckReport(
        course_id=course_id,
        created_by_id=current_user.id,
        exam_paper_id=None,
        source_label=source_label.strip(),
        source_file_name=original_name[:200],
        extracted_text=extraction.extracted_text[:50000],
        report_json=json.dumps(report_data, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_paper_check(row)


@router.delete("/paper-checks/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_paper_check(
    report_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> Response:
    rep = (
        db.query(PaperCheckReport)
        .options(joinedload(PaperCheckReport.course))
        .filter(PaperCheckReport.id == report_id)
        .first()
    )
    if not rep:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    assert_course_owner(rep.course, current_user)
    db.delete(rep)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# 5. Assignment & Rubric Creator (published assignments visible to enrolled students)
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/assignments", response_model=list[AssignmentResponse])
def list_assignments(
    course_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AssignmentResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    query = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.course_id == course_id)
    )
    if current_user.role.name == "STUDENT":
        query = query.filter(Assignment.status == "published")
    rows = query.order_by(Assignment.created_at.desc()).all()
    include_private = current_user.role.name == "INSTRUCTOR"
    return [_serialize_assignment(r, include_private=include_private) for r in rows]


@router.get("/assignments/{assignment_id}", response_model=AssignmentResponse)
def get_assignment_detail(
    assignment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssignmentResponse:
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_access(db, row.course, current_user)
    if current_user.role.name == "STUDENT" and row.status != "published":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Draft assignments are not accessible to students.",
        )
    return _serialize_assignment(row, include_private=(current_user.role.name == "INSTRUCTOR"))


@router.get("/assignments/{assignment_id}/export")
def export_assignment_paper(
    assignment_id: int,
    format: str | None = Query(default=None, pattern="^(pdf|docx)$"),
    variant: str = Query(default="student", pattern="^(student|instructor_master)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_access(db, row.course, current_user)

    if variant == "instructor_master" and current_user.role.name != "INSTRUCTOR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the course instructor can download the Instructor Master Copy.",
        )

    if current_user.role.name == "STUDENT" and row.status != "published":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Draft assignments cannot be downloaded by students.",
        )

    # For externally uploaded PDF/DOCX assignments:
    # - student variant serves the EXACT original assignment file untouched.
    # - instructor_master serves the uploaded answer key file if available, else generates master PDF/DOCX.
    if getattr(row, "source_type", "structured") == "uploaded":
        if variant == "student" and row.file_path:
            file_path = _resolve_safe_assignment_path(row.file_path)
            if not file_path.exists() or not file_path.is_file():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Uploaded assignment file is not available on disk.",
                )
            safe_name = _sanitize_assignment_filename(row.original_file_name or file_path.name)
            return FileResponse(
                path=str(file_path),
                media_type=row.mime_type or "application/octet-stream",
                filename=safe_name,
            )
        if variant == "instructor_master" and getattr(row, "answer_key_file_path", None) and format is None:
            ak_root = (get_settings().resolved_storage_dir / "assignments" / "answer_keys").resolve()
            ak_path = (get_settings().resolved_storage_dir.resolve() / row.answer_key_file_path).resolve()
            if ak_path.is_relative_to(ak_root) and ak_path.exists() and ak_path.is_file():
                safe_ak = _sanitize_assignment_filename(row.answer_key_file_name or ak_path.name)
                return FileResponse(
                    path=str(ak_path),
                    media_type=row.answer_key_mime_type or "application/octet-stream",
                    filename=safe_ak,
                )

    export_fmt = format or "pdf"
    questions = json.loads(getattr(row, "questions_json", "[]") or "[]")
    rubric_criteria = json.loads(row.rubric_criteria_json or "[]")
    selected_clos = json.loads(getattr(row, "selected_clos_json", "[]") or "[]")
    objective = getattr(row, "objective", None)
    answer_key = (
        json.loads(getattr(row, "answer_key_json", "[]") or "[]")
        if variant == "instructor_master"
        else None
    )
    answers_approved = bool(getattr(row, "answers_approved", False)) if variant == "instructor_master" else False

    # Never include instructor_notes or private answer keys in student paper exports.
    if export_fmt == "pdf":
        file_bytes, filename = export_assignment_pdf(
            title=row.title,
            course_code=row.course.code,
            course_title=row.course.title,
            total_marks=row.total_marks,
            due_date=row.due_date,
            instructions=row.instructions,
            questions=questions,
            rubric_criteria=rubric_criteria,
            objective=objective,
            selected_clos=selected_clos,
            variant=variant,
            answer_key=answer_key,
            answers_approved=answers_approved,
        )
        media_type = "application/pdf"
    else:
        file_bytes, filename = export_assignment_docx(
            title=row.title,
            course_code=row.course.code,
            course_title=row.course.title,
            total_marks=row.total_marks,
            due_date=row.due_date,
            instructions=row.instructions,
            questions=questions,
            rubric_criteria=rubric_criteria,
            objective=objective,
            selected_clos=selected_clos,
            variant=variant,
            answer_key=answer_key,
            answers_approved=answers_approved,
        )
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    return StreamingResponse(
        iter([file_bytes]),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/courses/{course_id}/assignments/upload",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_external_assignment(
    course_id: int,
    title: str = Form(..., min_length=2, max_length=200),
    total_marks: float = Form(..., gt=0, le=200),
    due_date: str | None = Form(None),
    instructions: str | None = Form(None),
    objective: str | None = Form(None),
    selected_clo_codes: str | None = Form(None),
    assignment_status: str = Form("draft", alias="status"),
    instructor_notes: str | None = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> AssignmentResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    clean_status = assignment_status.strip().lower()
    if clean_status not in ("draft", "published"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid assignment status. Use 'draft' or 'published'.",
        )

    original_filename = _sanitize_assignment_filename(file.filename)
    try:
        extension, canonical_mime = validate_file_extension(original_filename)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    max_bytes = get_settings().max_upload_size_bytes
    assignments_root = _assignments_root()
    server_filename = f"{uuid.uuid4().hex}{extension}"
    destination = (assignments_root / server_filename).resolve()
    if not destination.is_relative_to(assignments_root):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename.")

    bytes_written = 0
    try:
        with destination.open("xb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                bytes_written += len(chunk)
                if bytes_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds the maximum upload limit of {max_bytes // (1024 * 1024)} MB.",
                    )
                out.write(chunk)

        validate_file_content(destination, extension)
        clo_codes = _parse_clo_codes_form(selected_clo_codes)
        default_instr = (instructions or "").strip() or f"Refer to the attached assignment document ({original_filename})."
        now = datetime.now(timezone.utc)

        row = Assignment(
            course_id=course_id,
            created_by_id=current_user.id,
            title=title.strip(),
            objective=(objective.strip() or None) if objective else None,
            instructions=default_instr,
            total_marks=total_marks,
            due_date=(due_date.strip() or None) if due_date else None,
            status=clean_status,
            source_type="uploaded",
            original_file_name=original_filename,
            file_path=f"assignments/{server_filename}",
            mime_type=canonical_mime,
            file_size_bytes=bytes_written,
            selected_clos_json=json.dumps(clo_codes),
            questions_json="[]",
            rubric_criteria_json="[]",
            instructor_notes=(instructor_notes.strip() or None) if instructor_notes else None,
            published_at=now if clean_status == "published" else None,
        )
        db.add(row)
        db.flush()

        if clean_status == "published":
            notify_course_students_assignment_published(db, row, course)

        db.commit()
        db.refresh(row)
        row.course = course
        return _serialize_assignment(row, include_private=True)
    except HTTPException:
        db.rollback()
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise
    except DocumentValidationError as exc:
        db.rollback()
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        db.rollback()
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload and save assignment file.",
        ) from exc
    finally:
        await file.close()


@router.post(
    "/courses/{course_id}/assignments/generate",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_generated_assignment(
    course_id: int,
    payload: AssignmentGenerateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> AssignmentResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    generated = generate_assignment_and_rubric(db=db, user=current_user, course=course, payload=payload)
    criteria = _normalize_generated_criteria(generated.get("rubric_criteria") or [])
    questions = _normalize_generated_questions(generated.get("questions") or [])
    answer_key = _normalize_generated_answer_key(generated.get("answer_key") or [], questions)
    if not criteria:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent did not generate any rubric criteria. Please retry.",
        )

    row = Assignment(
        course_id=course_id,
        created_by_id=current_user.id,
        title=payload.title.strip(),
        objective=(str(generated.get("objective") or "").strip() or None),
        instructions=str(generated.get("instructions") or "").strip(),
        total_marks=payload.total_marks,
        due_date=(payload.due_date.strip() or None) if payload.due_date else None,
        status="draft",
        source_type="structured",
        selected_clos_json=json.dumps([c.strip().upper() for c in payload.selected_clo_codes if c.strip()]),
        questions_json=json.dumps(questions, ensure_ascii=False),
        rubric_criteria_json=json.dumps(criteria, ensure_ascii=False),
        answer_key_json=json.dumps(answer_key, ensure_ascii=False),
        answers_approved=False,
        instructor_notes=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_assignment(row, include_private=True)


@router.post(
    "/courses/{course_id}/assignments",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manual_assignment(
    course_id: int,
    payload: AssignmentSaveRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> AssignmentResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    if payload.status == "published":
        _validate_structured_assignment_for_publish(
            total_marks=payload.total_marks,
            questions=payload.questions,
            rubric_criteria=payload.rubric_criteria,
            instructions=payload.instructions,
        )
    elif len(payload.instructions.strip()) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Assignment instructions must be at least 5 characters long.",
        )

    now = datetime.now(timezone.utc)
    row = Assignment(
        course_id=course_id,
        created_by_id=current_user.id,
        title=payload.title.strip(),
        objective=(payload.objective.strip() or None) if payload.objective else None,
        instructions=payload.instructions.strip(),
        total_marks=payload.total_marks,
        due_date=(payload.due_date.strip() or None) if payload.due_date else None,
        status=payload.status,
        source_type="structured",
        selected_clos_json=json.dumps([c.strip().upper() for c in payload.selected_clos if c.strip()]),
        questions_json=json.dumps([q.model_dump() for q in payload.questions], ensure_ascii=False),
        rubric_criteria_json=json.dumps([c.model_dump() for c in payload.rubric_criteria], ensure_ascii=False),
        answer_key_json=json.dumps([k.model_dump() for k in (payload.answer_key or [])], ensure_ascii=False),
        answers_approved=bool(payload.answers_approved) if payload.answers_approved is not None else False,
        allow_late_submissions=bool(payload.allow_late_submissions) if payload.allow_late_submissions is not None else False,
        allow_resubmission_before_due=bool(payload.allow_resubmission_before_due) if payload.allow_resubmission_before_due is not None else True,
        instructor_notes=(payload.instructor_notes.strip() or None) if payload.instructor_notes else None,
        published_at=now if payload.status == "published" else None,
    )
    db.add(row)
    db.flush()

    if payload.status == "published":
        notify_course_students_assignment_published(db, row, course)

    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_assignment(row, include_private=True)


@router.put("/assignments/{assignment_id}", response_model=AssignmentResponse)
def update_assignment(
    assignment_id: int,
    payload: AssignmentSaveRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> AssignmentResponse:
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_owner(row.course, current_user)

    source_type = getattr(row, "source_type", "structured") or "structured"
    if source_type == "structured" and payload.status == "published":
        _validate_structured_assignment_for_publish(
            total_marks=payload.total_marks,
            questions=payload.questions,
            rubric_criteria=payload.rubric_criteria,
            instructions=payload.instructions,
        )

    previous_status = row.status
    row.title = payload.title.strip()
    if payload.objective is not None:
        row.objective = payload.objective.strip() or None
    if payload.instructions.strip():
        row.instructions = payload.instructions.strip()
    row.total_marks = payload.total_marks
    row.due_date = (payload.due_date.strip() or None) if payload.due_date else None
    row.status = payload.status
    if payload.selected_clos:
        row.selected_clos_json = json.dumps([c.strip().upper() for c in payload.selected_clos if c.strip()])
    if source_type == "structured":
        row.questions_json = json.dumps([q.model_dump() for q in payload.questions], ensure_ascii=False)
        row.rubric_criteria_json = json.dumps([c.model_dump() for c in payload.rubric_criteria], ensure_ascii=False)
    elif payload.rubric_criteria:
        row.rubric_criteria_json = json.dumps([c.model_dump() for c in payload.rubric_criteria], ensure_ascii=False)
    if payload.instructor_notes is not None:
        row.instructor_notes = payload.instructor_notes.strip() or None
    if payload.answer_key is not None:
        row.answer_key_json = json.dumps([k.model_dump() for k in payload.answer_key], ensure_ascii=False)
    if payload.answers_approved is not None:
        row.answers_approved = bool(payload.answers_approved)
    if payload.allow_late_submissions is not None:
        row.allow_late_submissions = bool(payload.allow_late_submissions)
    if payload.allow_resubmission_before_due is not None:
        row.allow_resubmission_before_due = bool(payload.allow_resubmission_before_due)

    # Notify students strictly on Draft -> Published transition (duplicate-safe in DB).
    if previous_status != "published" and payload.status == "published":
        if row.published_at is None:
            row.published_at = datetime.now(timezone.utc)
        notify_course_students_assignment_published(db, row, row.course)

    db.commit()
    db.refresh(row)
    return _serialize_assignment(row, include_private=True)


@router.patch("/assignments/{assignment_id}/status", response_model=AssignmentResponse)
def update_assignment_status(
    assignment_id: int,
    payload: AssignmentStatusUpdateRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> AssignmentResponse:
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_owner(row.course, current_user)

    source_type = getattr(row, "source_type", "structured") or "structured"
    if source_type == "structured" and payload.status == "published":
        raw_questions = [AssignmentQuestion(**q) for q in json.loads(row.questions_json or "[]")]
        raw_criteria = [RubricCriterion(**c) for c in json.loads(row.rubric_criteria_json or "[]")]
        _validate_structured_assignment_for_publish(
            total_marks=row.total_marks,
            questions=raw_questions,
            rubric_criteria=raw_criteria,
            instructions=row.instructions,
        )

    previous_status = row.status
    row.status = payload.status
    if previous_status != "published" and payload.status == "published":
        if row.published_at is None:
            row.published_at = datetime.now(timezone.utc)
        notify_course_students_assignment_published(db, row, row.course)

    db.commit()
    db.refresh(row)
    return _serialize_assignment(row, include_private=True)


@router.delete("/assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_assignment(
    assignment_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> Response:
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_owner(row.course, current_user)

    stored_path = getattr(row, "file_path", None)
    ak_path = getattr(row, "answer_key_file_path", None)
    db.delete(row)
    db.commit()

    if stored_path:
        try:
            fp = _resolve_safe_assignment_path(stored_path)
            if fp.exists() and fp.is_file():
                fp.unlink(missing_ok=True)
        except HTTPException:
            pass
    if ak_path:
        try:
            ak_fp = _resolve_safe_assignment_path(ak_path)
            if ak_fp.exists() and ak_fp.is_file():
                ak_fp.unlink(missing_ok=True)
        except HTTPException:
            pass

    return Response(status_code=status.HTTP_204_NO_CONTENT)
