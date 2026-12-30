"""REST API routes for student assignment submissions, AI grading, and instructor review."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_instructor, require_student
from app.api.routes.courses import assert_course_access, assert_course_owner
from app.core.config import get_settings
from app.core.database import get_db
from app.models.assessment import Assignment, AssignmentSubmission
from app.models.enrollment import CourseEnrollment
from app.models.student_learning import StudentAttempt
from app.models.user import User
from app.schemas.assignment_submissions import (
    AnswerKeyGenerateResponse,
    AssignmentSubmissionsRosterResponse,
    EvaluationReportPayload,
    InstructorSubmissionDetail,
    InstructorSubmissionSummary,
    PendingStudentItem,
    StudentSubmissionResponse,
    SubmissionReviewRequest,
)
from app.services.assignment_grading import (
    build_reference_questions,
    evaluate_assignment_submission,
    validate_and_finalize_evaluation,
)
from app.services.document_extraction import (
    DocumentExtractionError,
    DocumentValidationError,
    extract_document,
    validate_file_content,
    validate_file_extension,
)
from app.services.instructor_workflows import generate_suggested_answer_key
from app.services.notifications import notify_student_grade_released

router = APIRouter(tags=["Assignment Submissions & Grading"])


def _submissions_root() -> Path:
    root = (get_settings().resolved_storage_dir / "submissions").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _answer_keys_root() -> Path:
    root = (get_settings().resolved_storage_dir / "assignments" / "answer_keys").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sanitize_filename(filename: str | None, fallback: str = "submission") -> str:
    raw = (filename or fallback).replace("\\", "/")
    base = Path(raw).name.strip()
    cleaned = re.sub(r"[^\w.\- ()]+", "_", base)
    return cleaned[:200] or fallback


def _resolve_safe_path(relative_path: str, allowed_root: Path) -> Path:
    storage_root = get_settings().resolved_storage_dir.resolve()
    candidate = (storage_root / relative_path).resolve()
    if not candidate.is_relative_to(allowed_root):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid stored file reference.")
    return candidate


def _is_past_due(due_date: str | None, now: datetime) -> bool:
    if not due_date or not due_date.strip():
        return False
    raw = due_date.strip()[:10]
    try:
        due_day = datetime.fromisoformat(raw).date()
        return now.date() > due_day
    except ValueError:
        return False


def _serialize_student_submission(sub: AssignmentSubmission) -> StudentSubmissionResponse:
    is_released = sub.evaluation_status == "released"
    released_report = None
    if is_released and sub.final_evaluation_json:
        released_report = EvaluationReportPayload(**json.loads(sub.final_evaluation_json))

    return StudentSubmissionResponse(
        id=sub.id,
        assignment_id=sub.assignment_id,
        course_id=sub.course_id,
        original_file_name=sub.original_file_name,
        mime_type=sub.mime_type,
        file_size_bytes=sub.file_size_bytes,
        student_comments=sub.student_comments,
        submitted_at=sub.submitted_at,
        updated_at=sub.updated_at,
        revision_count=sub.revision_count,
        is_late=sub.is_late,
        evaluation_status=sub.evaluation_status,
        final_total_score=sub.final_total_score if is_released else None,
        final_max_score=sub.final_max_score if is_released else None,
        final_percentage=sub.final_percentage if is_released else None,
        instructor_comments=sub.instructor_comments if is_released else None,
        released_at=sub.released_at if is_released else None,
        released_report=released_report,
    )


def _serialize_instructor_summary(sub: AssignmentSubmission) -> InstructorSubmissionSummary:
    return InstructorSubmissionSummary(
        id=sub.id,
        assignment_id=sub.assignment_id,
        course_id=sub.course_id,
        student_id=sub.student_id,
        student_name=sub.student.full_name if sub.student else "Student",
        student_email=sub.student.email if sub.student else "",
        original_file_name=sub.original_file_name,
        mime_type=sub.mime_type,
        file_size_bytes=sub.file_size_bytes,
        student_comments=sub.student_comments,
        submitted_at=sub.submitted_at,
        updated_at=sub.updated_at,
        revision_count=sub.revision_count,
        is_late=sub.is_late,
        evaluation_status=sub.evaluation_status,
        ai_total_score=sub.ai_total_score,
        ai_max_score=sub.ai_max_score,
        ai_percentage=sub.ai_percentage,
        ai_evaluated_at=sub.ai_evaluated_at,
        ai_model_id=sub.ai_model_id,
        final_total_score=sub.final_total_score,
        final_max_score=sub.final_max_score,
        final_percentage=sub.final_percentage,
        instructor_comments=sub.instructor_comments,
        reviewed_at=sub.reviewed_at,
        released_at=sub.released_at,
        mistake_tracker_synced=sub.mistake_tracker_synced,
    )


def _serialize_instructor_detail(sub: AssignmentSubmission) -> InstructorSubmissionDetail:
    ai_eval = (
        EvaluationReportPayload(**json.loads(sub.ai_evaluation_json))
        if sub.ai_evaluation_json
        else None
    )
    final_eval = (
        EvaluationReportPayload(**json.loads(sub.final_evaluation_json))
        if sub.final_evaluation_json
        else None
    )
    preview = (sub.extracted_text or "")[:6000] if sub.extracted_text else None
    return InstructorSubmissionDetail(
        **_serialize_instructor_summary(sub).model_dump(),
        ai_evaluation=ai_eval,
        final_evaluation=final_eval,
        extracted_text_preview=preview,
    )


def _sync_submission_to_mistake_tracker(
    db: Session,
    submission: AssignmentSubmission,
    final_report: dict,
) -> None:
    """Record released assignment question results into StudentAttempt ONCE (no duplicates)."""
    if submission.mistake_tracker_synced:
        return

    for q in final_report.get("questions") or []:
        max_m = float(q.get("max_marks") or 0)
        if max_m <= 0:
            continue
        score = float(q.get("awarded_marks") or 0)
        pct = round((score / max_m) * 100.0, 2)
        assessment = str(q.get("assessment") or "")
        is_correct = assessment == "Correct" or pct >= 70.0
        weaknesses = q.get("weaknesses") or []
        mistake_summary = "; ".join(str(w) for w in weaknesses if str(w).strip()) if not is_correct else None
        mistake_cat = (
            None
            if is_correct
            else (str(q.get("mistake_category") or "Assignment Concept Gap").strip()[:80])
        )
        db.add(
            StudentAttempt(
                course_id=submission.course_id,
                student_id=submission.student_id,
                clo_code=(str(q.get("clo_code") or "GENERAL").strip().upper())[:32],
                source_type="assignment",
                source_id=submission.id,
                question_text=f"[{q.get('label') or q.get('question_id')}] {q.get('question') or ''}".strip(),
                student_answer=str(q.get("student_answer_excerpt") or submission.original_file_name)[:2000],
                score=round(score, 2),
                max_score=round(max_m, 2),
                percentage=pct,
                is_correct=is_correct,
                mistake_category=mistake_cat,
                mistake_summary=mistake_summary,
                feedback_summary=str(q.get("feedback") or "").strip() or None,
            )
        )
    submission.mistake_tracker_synced = True


# ---------------------------------------------------------------------------
# Instructor Answer Key Upload / Download / AI Suggestion Endpoints
# ---------------------------------------------------------------------------


@router.post("/assignments/{assignment_id}/answer-key/upload")
async def upload_assignment_answer_key(
    assignment_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> dict:
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_owner(row.course, current_user)

    original_name = _sanitize_filename(file.filename, fallback="answer_key")
    try:
        ext, canonical_mime = validate_file_extension(original_name)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    keys_root = _answer_keys_root()
    server_name = f"{uuid.uuid4().hex}{ext}"
    dest = (keys_root / server_name).resolve()
    if not dest.is_relative_to(keys_root):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename.")

    max_bytes = get_settings().max_upload_size_bytes
    bytes_written = 0
    old_path = row.answer_key_file_path
    try:
        with dest.open("xb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                bytes_written += len(chunk)
                if bytes_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds {max_bytes // (1024 * 1024)} MB limit.",
                    )
                out.write(chunk)

        validate_file_content(dest, ext)
        extracted_text = ""
        try:
            extraction = extract_document(dest, ext)
            extracted_text = extraction.extracted_text
        except DocumentExtractionError:
            extracted_text = ""

        row.answer_key_file_name = original_name
        row.answer_key_file_path = f"assignments/answer_keys/{server_name}"
        row.answer_key_mime_type = canonical_mime
        row.answer_key_extracted_text = extracted_text or None
        row.answers_approved = True
        db.commit()

        if old_path:
            try:
                old_fp = _resolve_safe_path(old_path, keys_root)
                if old_fp.exists() and old_fp.is_file():
                    old_fp.unlink(missing_ok=True)
            except HTTPException:
                pass

        return {
            "assignment_id": row.id,
            "answer_key_file_name": row.answer_key_file_name,
            "answers_approved": row.answers_approved,
            "has_extracted_text": bool(extracted_text.strip()),
        }
    except HTTPException:
        db.rollback()
        dest.unlink(missing_ok=True)
        raise
    except DocumentValidationError as exc:
        db.rollback()
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    finally:
        await file.close()


@router.get("/assignments/{assignment_id}/answer-key/download")
def download_assignment_answer_key(
    assignment_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> FileResponse:
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_owner(row.course, current_user)
    if not row.answer_key_file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No uploaded answer key file found.")

    fp = _resolve_safe_path(row.answer_key_file_path, _answer_keys_root())
    if not fp.exists() or not fp.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Answer key file missing on disk.")
    return FileResponse(
        path=str(fp),
        media_type=row.answer_key_mime_type or "application/octet-stream",
        filename=_sanitize_filename(row.answer_key_file_name, fallback="answer_key"),
    )


@router.post("/assignments/{assignment_id}/answer-key/generate", response_model=AnswerKeyGenerateResponse)
def generate_assignment_answer_key_draft(
    assignment_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> AnswerKeyGenerateResponse:
    row = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_owner(row.course, current_user)

    questions = json.loads(row.questions_json or "[]")
    extracted_doc_text = None
    if row.source_type == "uploaded" and row.file_path:
        assignments_root = (get_settings().resolved_storage_dir / "assignments").resolve()
        try:
            fp = _resolve_safe_path(row.file_path, assignments_root)
            if fp.exists():
                ext = fp.suffix.lower()
                extracted_doc_text = extract_document(fp, ext).extracted_text
        except Exception:
            extracted_doc_text = None

    items, model_id = generate_suggested_answer_key(
        db=db,
        user=current_user,
        course=row.course,
        assignment_title=row.title,
        instructions=row.instructions,
        total_marks=row.total_marks,
        questions=questions,
        extracted_document_text=extracted_doc_text,
    )
    row.answer_key_json = json.dumps(items, ensure_ascii=False)
    row.answers_approved = False  # Must be explicitly reviewed & approved by instructor
    db.commit()
    return AnswerKeyGenerateResponse(
        assignment_id=row.id,
        answers_approved=False,
        answer_key=items,
        model_id=model_id,
    )


# ---------------------------------------------------------------------------
# Student Submission Endpoints
# ---------------------------------------------------------------------------


@router.get("/assignments/{assignment_id}/my-submission", response_model=StudentSubmissionResponse | None)
def get_my_submission(
    assignment_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> StudentSubmissionResponse | None:
    assignment = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_access(db, assignment.course, current_user)
    if assignment.status != "published":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Assignment is not published.")

    sub = (
        db.query(AssignmentSubmission)
        .filter(
            AssignmentSubmission.assignment_id == assignment_id,
            AssignmentSubmission.student_id == current_user.id,
        )
        .first()
    )
    return _serialize_student_submission(sub) if sub else None


@router.post(
    "/assignments/{assignment_id}/submissions",
    response_model=StudentSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_assignment(
    assignment_id: int,
    student_comments: str | None = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> StudentSubmissionResponse:
    assignment = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_access(db, assignment.course, current_user)
    if assignment.status != "published":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only submit to published assignments.",
        )

    now = datetime.now(timezone.utc)
    past_due = _is_past_due(assignment.due_date, now)
    if past_due and not getattr(assignment, "allow_late_submissions", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The submission deadline has passed and late submissions are not allowed for this assignment.",
        )

    existing = (
        db.query(AssignmentSubmission)
        .filter(
            AssignmentSubmission.assignment_id == assignment_id,
            AssignmentSubmission.student_id == current_user.id,
        )
        .first()
    )
    if existing:
        if existing.evaluation_status == "released":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This assignment has already been graded and released and cannot be replaced.",
            )
        if not past_due and not getattr(assignment, "allow_resubmission_before_due", True):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Replacing a submitted assignment is disabled by the instructor.",
            )

    original_name = _sanitize_filename(file.filename, fallback="submission")
    try:
        ext, canonical_mime = validate_file_extension(original_name)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    subs_root = _submissions_root()
    server_name = f"{uuid.uuid4().hex}{ext}"
    dest = (subs_root / server_name).resolve()
    if not dest.is_relative_to(subs_root):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename.")

    max_bytes = get_settings().max_upload_size_bytes
    bytes_written = 0
    old_file_path = existing.file_path if existing else None

    try:
        with dest.open("xb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                bytes_written += len(chunk)
                if bytes_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds the {max_bytes // (1024 * 1024)} MB limit.",
                    )
                out.write(chunk)

        validate_file_content(dest, ext)
        # Extract text WITHOUT altering the original uploaded file
        extracted_text = ""
        try:
            extraction = extract_document(dest, ext)
            extracted_text = extraction.extracted_text
        except DocumentExtractionError:
            extracted_text = ""

        if existing:
            existing.original_file_name = original_name
            existing.file_path = f"submissions/{server_name}"
            existing.mime_type = canonical_mime
            existing.file_size_bytes = bytes_written
            existing.extracted_text = extracted_text or None
            existing.student_comments = (student_comments.strip() or None) if student_comments is not None else existing.student_comments
            existing.updated_at = now
            existing.revision_count = (existing.revision_count or 1) + 1
            existing.is_late = past_due
            existing.evaluation_status = "submitted"
            # Clear stale pending AI evaluation when student replaces their submission
            existing.ai_evaluation_json = None
            existing.ai_total_score = None
            existing.ai_max_score = None
            existing.ai_percentage = None
            existing.ai_evaluated_at = None
            existing.ai_model_id = None
            existing.final_evaluation_json = None
            existing.final_total_score = None
            existing.final_max_score = None
            existing.final_percentage = None
            target = existing
        else:
            target = AssignmentSubmission(
                assignment_id=assignment.id,
                course_id=assignment.course_id,
                student_id=current_user.id,
                original_file_name=original_name,
                file_path=f"submissions/{server_name}",
                mime_type=canonical_mime,
                file_size_bytes=bytes_written,
                extracted_text=extracted_text or None,
                student_comments=(student_comments.strip() or None) if student_comments else None,
                submitted_at=now,
                updated_at=now,
                revision_count=1,
                is_late=past_due,
                evaluation_status="submitted",
            )
            db.add(target)

        db.commit()
        db.refresh(target)

        if old_file_path and old_file_path != target.file_path:
            try:
                old_fp = _resolve_safe_path(old_file_path, subs_root)
                if old_fp.exists() and old_fp.is_file():
                    old_fp.unlink(missing_ok=True)
            except HTTPException:
                pass

        return _serialize_student_submission(target)
    except HTTPException:
        db.rollback()
        dest.unlink(missing_ok=True)
        raise
    except DocumentValidationError as exc:
        db.rollback()
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        db.rollback()
        dest.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save assignment submission.",
        ) from exc
    finally:
        await file.close()


@router.get("/submissions/{submission_id}/download")
def download_submission_file(
    submission_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    sub = (
        db.query(AssignmentSubmission)
        .options(joinedload(AssignmentSubmission.course))
        .filter(AssignmentSubmission.id == submission_id)
        .first()
    )
    if not sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")

    if current_user.role.name == "STUDENT":
        if sub.student_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    else:
        assert_course_owner(sub.course, current_user)

    fp = _resolve_safe_path(sub.file_path, _submissions_root())
    if not fp.exists() or not fp.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submitted file not found on disk.")

    return FileResponse(
        path=str(fp),
        media_type=sub.mime_type or "application/octet-stream",
        filename=_sanitize_filename(sub.original_file_name, fallback="submission"),
    )


# ---------------------------------------------------------------------------
# Instructor Receiving, AI Evaluation, Review & Release Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/assignments/{assignment_id}/submissions",
    response_model=AssignmentSubmissionsRosterResponse,
)
def list_assignment_submissions(
    assignment_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> AssignmentSubmissionsRosterResponse:
    assignment = (
        db.query(Assignment)
        .options(joinedload(Assignment.course))
        .filter(Assignment.id == assignment_id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found.")
    assert_course_owner(assignment.course, current_user)

    enrollments = (
        db.query(CourseEnrollment)
        .options(joinedload(CourseEnrollment.student))
        .filter(
            CourseEnrollment.course_id == assignment.course_id,
            CourseEnrollment.status == "active",
        )
        .all()
    )
    submissions = (
        db.query(AssignmentSubmission)
        .options(joinedload(AssignmentSubmission.student))
        .filter(AssignmentSubmission.assignment_id == assignment_id)
        .order_by(AssignmentSubmission.submitted_at.desc())
        .all()
    )
    submitted_student_ids = {s.student_id for s in submissions}
    pending = [
        PendingStudentItem(
            student_id=e.student.id,
            student_name=e.student.full_name,
            student_email=e.student.email,
        )
        for e in enrollments
        if e.student and e.student.id not in submitted_student_ids
    ]

    late_count = sum(1 for s in submissions if s.is_late)
    evaluated_count = sum(
        1 for s in submissions if s.evaluation_status in ("ai_evaluated_pending_review", "released")
    )
    released_count = sum(1 for s in submissions if s.evaluation_status == "released")

    return AssignmentSubmissionsRosterResponse(
        assignment_id=assignment.id,
        assignment_title=assignment.title,
        due_date=assignment.due_date,
        total_marks=assignment.total_marks,
        total_enrolled=len(enrollments),
        submitted_count=len(submissions),
        pending_count=len(pending),
        late_count=late_count,
        evaluated_count=evaluated_count,
        released_count=released_count,
        submissions=[_serialize_instructor_summary(s) for s in submissions],
        pending_students=pending,
    )


@router.get("/submissions/{submission_id}", response_model=InstructorSubmissionDetail)
def get_submission_detail(
    submission_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> InstructorSubmissionDetail:
    sub = (
        db.query(AssignmentSubmission)
        .options(
            joinedload(AssignmentSubmission.course),
            joinedload(AssignmentSubmission.student),
        )
        .filter(AssignmentSubmission.id == submission_id)
        .first()
    )
    if not sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")
    assert_course_owner(sub.course, current_user)
    return _serialize_instructor_detail(sub)


@router.post("/submissions/{submission_id}/evaluate", response_model=InstructorSubmissionDetail)
def run_ai_evaluation_for_submission(
    submission_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> InstructorSubmissionDetail:
    sub = (
        db.query(AssignmentSubmission)
        .options(
            joinedload(AssignmentSubmission.assignment),
            joinedload(AssignmentSubmission.course),
            joinedload(AssignmentSubmission.student),
        )
        .filter(AssignmentSubmission.id == submission_id)
        .first()
    )
    if not sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")
    assert_course_owner(sub.course, current_user)

    report = evaluate_assignment_submission(
        db=db,
        instructor=current_user,
        course=sub.course,
        assignment=sub.assignment,
        submission=sub,
    )
    now = datetime.now(timezone.utc)
    sub.ai_evaluation_json = json.dumps(report, ensure_ascii=False)
    sub.ai_total_score = report["total_score"]
    sub.ai_max_score = report["max_score"]
    sub.ai_percentage = report["percentage"]
    sub.ai_evaluated_at = now
    sub.ai_model_id = report.get("model_id")

    # Initialize editable final evaluation from AI snapshot; status stays Pending Instructor Review
    sub.final_evaluation_json = json.dumps(report, ensure_ascii=False)
    sub.final_total_score = report["total_score"]
    sub.final_max_score = report["max_score"]
    sub.final_percentage = report["percentage"]
    sub.evaluation_status = "ai_evaluated_pending_review"
    db.commit()
    db.refresh(sub)
    return _serialize_instructor_detail(sub)


@router.put("/submissions/{submission_id}/review", response_model=InstructorSubmissionDetail)
def review_and_optionally_release_submission(
    submission_id: int,
    payload: SubmissionReviewRequest,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> InstructorSubmissionDetail:
    sub = (
        db.query(AssignmentSubmission)
        .options(
            joinedload(AssignmentSubmission.assignment),
            joinedload(AssignmentSubmission.course),
            joinedload(AssignmentSubmission.student),
        )
        .filter(AssignmentSubmission.id == submission_id)
        .first()
    )
    if not sub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found.")
    assert_course_owner(sub.course, current_user)

    questions = build_reference_questions(sub.assignment)
    base_raw = (
        json.loads(sub.final_evaluation_json)
        if sub.final_evaluation_json
        else (json.loads(sub.ai_evaluation_json) if sub.ai_evaluation_json else {})
    )
    base_items_map = {
        str(item.get("question_id")): dict(item)
        for item in (base_raw.get("questions") or [])
        if isinstance(item, dict) and item.get("question_id")
    }
    q_max_map = {str(q.get("id") or f"T{i+1}"): float(q.get("marks") or 0) for i, q in enumerate(questions)}

    for adj in payload.question_adjustments:
        qid = adj.question_id.strip()
        if qid not in q_max_map:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown question_id '{qid}' for this assignment.",
            )
        max_m = q_max_map[qid]
        if adj.awarded_marks < 0 or adj.awarded_marks > max_m:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Awarded marks for '{qid}' must be between 0 and {max_m:g}.",
            )
        entry = base_items_map.get(qid, {"question_id": qid})
        entry["awarded_marks"] = round(float(adj.awarded_marks), 2)
        if adj.assessment is not None:
            entry["assessment"] = adj.assessment
        if adj.strengths is not None:
            entry["strengths"] = adj.strengths
        if adj.weaknesses is not None:
            entry["weaknesses"] = adj.weaknesses
        if adj.feedback is not None:
            entry["feedback"] = adj.feedback
        base_items_map[qid] = entry

    final_report = validate_and_finalize_evaluation(
        questions=questions,
        assignment_total_marks=sub.assignment.total_marks,
        raw_items=list(base_items_map.values()),
        summary=str(base_raw.get("summary") or ""),
        recommended_improvements=(
            payload.recommended_improvements
            if payload.recommended_improvements is not None
            else base_raw.get("recommended_improvements") or []
        ),
        model_id=sub.ai_model_id,
    )

    now = datetime.now(timezone.utc)
    sub.final_evaluation_json = json.dumps(final_report, ensure_ascii=False)
    sub.final_total_score = final_report["total_score"]
    sub.final_max_score = final_report["max_score"]
    sub.final_percentage = final_report["percentage"]
    if payload.instructor_comments is not None:
        sub.instructor_comments = payload.instructor_comments.strip() or None
    sub.reviewed_by_id = current_user.id
    sub.reviewed_at = now

    if payload.release:
        sub.evaluation_status = "released"
        sub.released_at = now
        _sync_submission_to_mistake_tracker(db, sub, final_report)
        notify_student_grade_released(
            db=db,
            student_id=sub.student_id,
            assignment=sub.assignment,
            course=sub.course,
            final_total=final_report["total_score"],
            final_max=final_report["max_score"],
            final_pct=final_report["percentage"],
        )
    elif sub.evaluation_status == "submitted":
        sub.evaluation_status = "ai_evaluated_pending_review"

    db.commit()
    db.refresh(sub)
    return _serialize_instructor_detail(sub)
