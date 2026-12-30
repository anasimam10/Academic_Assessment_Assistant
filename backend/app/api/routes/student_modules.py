"""REST API routes for all 5 Phase 6 Student Specialized Modules.

Strictly enforces STUDENT role, active course enrollment, ownership of personal
records, visibility='course_members' on documents, and status='published' on assignments.
"""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_student
from app.api.routes.courses import assert_course_access, get_course_with_relations
from app.core.config import get_settings
from app.core.database import get_db
from app.models.assessment import Assignment
from app.models.student_learning import (
    AnswerEvaluation,
    MistakeRevisionSession,
    PracticeSession,
    RubricTraceReport,
    StudentAttempt,
    StudyPlan,
)
from app.models.user import User
from app.schemas.student_modules import (
    AnswerEvaluateRequest,
    AnswerEvaluationResponse,
    MistakeRevisionSessionResponse,
    MistakeSummaryResponse,
    PracticeGenerateRequest,
    PracticeSessionResponse,
    PracticeSubmitRequest,
    RevisionGenerateRequest,
    RubricTraceChecklistToggleRequest,
    RubricTraceReportResponse,
    RubricTraceTextRequest,
    StudyPlanGenerateRequest,
    StudyPlanResponse,
)
from app.services.document_extraction import (
    DocumentExtractionError,
    DocumentValidationError,
    extract_document,
    validate_file_extension,
)
from app.services.student_workflows import (
    build_mistake_summary,
    evaluate_practice_submission,
    evaluate_written_answer,
    generate_mistake_revision_questions,
    generate_personalized_study_plan,
    generate_practice_questions,
    run_rubric_trace_check,
)

router = APIRouter(prefix="/student", tags=["Student Modules"])


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------


def _serialize_practice(row: PracticeSession) -> PracticeSessionResponse:
    return PracticeSessionResponse(
        id=row.id,
        course_id=row.course_id,
        course_code=row.course.code if row.course else None,
        title=row.title,
        selected_clos=json.loads(row.selected_clos_json or "[]"),
        difficulty=row.difficulty,
        question_count=row.question_count,
        questions=json.loads(row.questions_json or "[]"),
        attempt_answers=json.loads(row.attempt_answers_json or "{}"),
        feedback=json.loads(row.feedback_json or "{}"),
        score=row.score,
        max_score=row.max_score,
        percentage=row.percentage,
        status=row.status,
        sources=json.loads(row.sources_json or "[]"),
        created_at=row.created_at,
        submitted_at=row.submitted_at,
    )


def _serialize_rubric_trace(row: RubricTraceReport) -> RubricTraceReportResponse:
    return RubricTraceReportResponse(
        id=row.id,
        course_id=row.course_id,
        course_code=row.course.code if row.course else None,
        assignment_id=row.assignment_id,
        assignment_title=row.assignment.title if row.assignment else None,
        submission_title=row.submission_title,
        source_file_name=row.source_file_name,
        report=json.loads(row.report_json or "{}"),
        created_at=row.created_at,
    )


def _serialize_answer_eval(row: AnswerEvaluation) -> AnswerEvaluationResponse:
    return AnswerEvaluationResponse(
        id=row.id,
        course_id=row.course_id,
        course_code=row.course.code if row.course else None,
        assignment_id=row.assignment_id,
        clo_code=row.clo_code,
        question_text=row.question_text,
        student_answer=row.student_answer,
        marking_scheme_source=row.marking_scheme_source,
        score=row.score,
        max_score=row.max_score,
        percentage=row.percentage,
        evaluation=json.loads(row.evaluation_json or "{}"),
        sources=json.loads(row.sources_json or "[]"),
        created_at=row.created_at,
    )


def _serialize_study_plan(row: StudyPlan) -> StudyPlanResponse:
    return StudyPlanResponse(
        id=row.id,
        course_id=row.course_id,
        course_code=row.course.code if row.course else None,
        title=row.title,
        exam_date=row.exam_date,
        hours_per_week=row.hours_per_week,
        days_remaining=row.days_remaining,
        weak_clos=json.loads(row.weak_clos_json or "[]"),
        performance_snapshot=json.loads(row.performance_snapshot_json or "{}"),
        plan=json.loads(row.plan_json or "{}"),
        created_at=row.created_at,
    )


def _serialize_revision(row: MistakeRevisionSession) -> MistakeRevisionSessionResponse:
    return MistakeRevisionSessionResponse(
        id=row.id,
        course_id=row.course_id,
        course_code=row.course.code if row.course else None,
        target_clos=json.loads(row.target_clos_json or "[]"),
        mistake_snapshot=json.loads(row.mistake_snapshot_json or "{}"),
        questions=json.loads(row.questions_json or "[]"),
        created_at=row.created_at,
    )


# ---------------------------------------------------------------------------
# 1. CLO-Based Exam Preparation
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/practice", response_model=list[PracticeSessionResponse])
def list_practice_sessions(
    course_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[PracticeSessionResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    rows = (
        db.query(PracticeSession)
        .options(joinedload(PracticeSession.course))
        .filter(
            PracticeSession.course_id == course_id,
            PracticeSession.student_id == current_user.id,
        )
        .order_by(PracticeSession.created_at.desc())
        .all()
    )
    return [_serialize_practice(r) for r in rows]


@router.post(
    "/courses/{course_id}/practice/generate",
    response_model=PracticeSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_practice_session(
    course_id: int,
    payload: PracticeGenerateRequest,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> PracticeSessionResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)

    questions, sources = generate_practice_questions(
        db=db,
        user=current_user,
        course=course,
        payload=payload,
    )
    row = PracticeSession(
        course_id=course_id,
        student_id=current_user.id,
        title=payload.title.strip(),
        selected_clos_json=json.dumps([c.strip().upper() for c in payload.selected_clo_codes]),
        difficulty=payload.difficulty,
        question_count=len(questions),
        questions_json=json.dumps(questions, ensure_ascii=False),
        sources_json=json.dumps(sources, ensure_ascii=False),
        status="generated",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_practice(row)


@router.post("/practice/{session_id}/submit", response_model=PracticeSessionResponse)
def submit_practice_session(
    session_id: int,
    payload: PracticeSubmitRequest,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> PracticeSessionResponse:
    row = (
        db.query(PracticeSession)
        .options(joinedload(PracticeSession.course))
        .filter(PracticeSession.id == session_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Practice session not found.")
    if row.student_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    if row.status == "submitted":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This practice session was already submitted.")

    questions = json.loads(row.questions_json or "[]")
    feedback, question_results, total_score, total_max, pct = evaluate_practice_submission(
        db=db,
        user=current_user,
        course=row.course,
        questions=questions,
        answers=payload.answers,
    )

    row.attempt_answers_json = json.dumps(payload.answers, ensure_ascii=False)
    row.feedback_json = json.dumps(feedback, ensure_ascii=False)
    row.score = total_score
    row.max_score = total_max
    row.percentage = pct
    row.status = "submitted"
    row.submitted_at = datetime.now(timezone.utc)

    # Persist each question result into StudentAttempt for Mistake Tracker & Study Planner
    for r in question_results:
        db.add(
            StudentAttempt(
                course_id=row.course_id,
                student_id=current_user.id,
                clo_code=r["clo_code"],
                source_type="practice",
                source_id=row.id,
                question_text=r["question"],
                student_answer=r["student_answer"],
                score=r["score"],
                max_score=r["max_score"],
                percentage=r["percentage"],
                is_correct=r["is_correct"],
                mistake_category=r.get("mistake_category"),
                mistake_summary=r.get("mistake_summary"),
                feedback_summary=r.get("feedback"),
            )
        )

    db.commit()
    db.refresh(row)
    return _serialize_practice(row)


@router.delete("/practice/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_practice_session(
    session_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Response:
    row = db.query(PracticeSession).filter(PracticeSession.id == session_id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Practice session not found.")
    if row.student_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# 2. Assignment Requirement Checker (RubricTrace)
# ---------------------------------------------------------------------------


def _get_published_assignment(db: Session, course_id: int, assignment_id: int) -> Assignment:
    assignment = (
        db.query(Assignment)
        .filter(
            Assignment.id == assignment_id,
            Assignment.course_id == course_id,
        )
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found in this course.")
    if assignment.status != "published":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only published assignments can be checked with RubricTrace.",
        )
    return assignment


@router.get("/courses/{course_id}/rubric-trace", response_model=list[RubricTraceReportResponse])
def list_rubric_trace_reports(
    course_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[RubricTraceReportResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    rows = (
        db.query(RubricTraceReport)
        .options(
            joinedload(RubricTraceReport.course),
            joinedload(RubricTraceReport.assignment),
        )
        .filter(
            RubricTraceReport.course_id == course_id,
            RubricTraceReport.student_id == current_user.id,
        )
        .order_by(RubricTraceReport.created_at.desc())
        .all()
    )
    return [_serialize_rubric_trace(r) for r in rows]


@router.post(
    "/courses/{course_id}/rubric-trace/text",
    response_model=RubricTraceReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def rubric_trace_from_text(
    course_id: int,
    payload: RubricTraceTextRequest,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> RubricTraceReportResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    assignment = _get_published_assignment(db, course_id, payload.assignment_id)

    report_data = run_rubric_trace_check(
        db=db,
        user=current_user,
        course=course,
        assignment=assignment,
        draft_text=payload.draft_text,
    )
    row = RubricTraceReport(
        course_id=course_id,
        student_id=current_user.id,
        assignment_id=assignment.id,
        submission_title=payload.submission_title.strip(),
        source_file_name=None,
        extracted_text=payload.draft_text[:60000],
        report_json=json.dumps(report_data, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    row.assignment = assignment
    return _serialize_rubric_trace(row)


@router.post(
    "/courses/{course_id}/rubric-trace/upload",
    response_model=RubricTraceReportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def rubric_trace_from_upload(
    course_id: int,
    assignment_id: int = Form(...),
    submission_title: str = Form(..., min_length=2, max_length=200),
    file: UploadFile = File(...),
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> RubricTraceReportResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    assignment = _get_published_assignment(db, course_id, assignment_id)

    original_name = Path((file.filename or "draft").replace("\\", "/")).name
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

    report_data = run_rubric_trace_check(
        db=db,
        user=current_user,
        course=course,
        assignment=assignment,
        draft_text=extraction.extracted_text,
    )
    row = RubricTraceReport(
        course_id=course_id,
        student_id=current_user.id,
        assignment_id=assignment.id,
        submission_title=submission_title.strip(),
        source_file_name=original_name[:200],
        extracted_text=extraction.extracted_text[:60000],
        report_json=json.dumps(report_data, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    row.assignment = assignment
    return _serialize_rubric_trace(row)


@router.patch("/rubric-trace/{report_id}/checklist", response_model=RubricTraceReportResponse)
def toggle_rubric_checklist_item(
    report_id: int,
    payload: RubricTraceChecklistToggleRequest,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> RubricTraceReportResponse:
    row = (
        db.query(RubricTraceReport)
        .options(
            joinedload(RubricTraceReport.course),
            joinedload(RubricTraceReport.assignment),
        )
        .filter(RubricTraceReport.id == report_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RubricTrace report not found.")
    if row.student_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    report_data = json.loads(row.report_json or "{}")
    checklist = list(report_data.get("correction_checklist") or [])
    if payload.index >= len(checklist):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid checklist index.")
    checklist[payload.index]["completed"] = payload.completed
    report_data["correction_checklist"] = checklist
    row.report_json = json.dumps(report_data, ensure_ascii=False)
    db.commit()
    db.refresh(row)
    return _serialize_rubric_trace(row)


@router.delete("/rubric-trace/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rubric_trace_report(
    report_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Response:
    row = db.query(RubricTraceReport).filter(RubricTraceReport.id == report_id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    if row.student_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# 3. Written Answer Evaluation Assistant
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/evaluations", response_model=list[AnswerEvaluationResponse])
def list_answer_evaluations(
    course_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[AnswerEvaluationResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    rows = (
        db.query(AnswerEvaluation)
        .options(joinedload(AnswerEvaluation.course))
        .filter(
            AnswerEvaluation.course_id == course_id,
            AnswerEvaluation.student_id == current_user.id,
        )
        .order_by(AnswerEvaluation.created_at.desc())
        .all()
    )
    return [_serialize_answer_eval(r) for r in rows]


@router.post(
    "/courses/{course_id}/evaluations",
    response_model=AnswerEvaluationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_answer_evaluation(
    course_id: int,
    payload: AnswerEvaluateRequest,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> AnswerEvaluationResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)

    scheme_label, score, pct, evaluation, sources = evaluate_written_answer(
        db=db,
        user=current_user,
        course=course,
        payload=payload,
    )
    resolved_clo = (payload.clo_code.strip().upper() if payload.clo_code else None) or evaluation.get("inferred_clo_code") or "GENERAL"

    row = AnswerEvaluation(
        course_id=course_id,
        student_id=current_user.id,
        assignment_id=payload.assignment_id,
        clo_code=resolved_clo,
        question_text=payload.question_text.strip(),
        student_answer=payload.student_answer.strip(),
        marking_scheme_source=scheme_label,
        score=score,
        max_score=round(float(payload.max_score), 2),
        percentage=pct,
        evaluation_json=json.dumps(evaluation, ensure_ascii=False),
        sources_json=json.dumps(sources, ensure_ascii=False),
    )
    db.add(row)
    db.flush()

    raw_cat = evaluation.get("mistake_category")
    mistake_cat = None if (pct >= 75.0 or not raw_cat or str(raw_cat).lower() == "none") else str(raw_cat)[:80]
    db.add(
        StudentAttempt(
            course_id=course_id,
            student_id=current_user.id,
            clo_code=resolved_clo,
            source_type="answer_evaluation",
            source_id=row.id,
            question_text=payload.question_text.strip(),
            student_answer=payload.student_answer.strip(),
            score=score,
            max_score=round(float(payload.max_score), 2),
            percentage=pct,
            is_correct=pct >= 70.0,
            mistake_category=mistake_cat,
            mistake_summary=evaluation.get("mistake_summary") if pct < 75.0 else None,
            feedback_summary=evaluation.get("summary"),
        )
    )

    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_answer_eval(row)


# ---------------------------------------------------------------------------
# 4. Personalized Study Planner
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/study-plans", response_model=list[StudyPlanResponse])
def list_study_plans(
    course_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[StudyPlanResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    rows = (
        db.query(StudyPlan)
        .options(joinedload(StudyPlan.course))
        .filter(
            StudyPlan.course_id == course_id,
            StudyPlan.student_id == current_user.id,
        )
        .order_by(StudyPlan.created_at.desc())
        .all()
    )
    return [_serialize_study_plan(r) for r in rows]


@router.post(
    "/courses/{course_id}/study-plans/generate",
    response_model=StudyPlanResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_study_plan(
    course_id: int,
    payload: StudyPlanGenerateRequest,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> StudyPlanResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)

    days_remaining, weak_clos, snapshot, plan_data = generate_personalized_study_plan(
        db=db,
        user=current_user,
        course=course,
        payload=payload,
    )
    row = StudyPlan(
        course_id=course_id,
        student_id=current_user.id,
        title=payload.title.strip(),
        exam_date=payload.exam_date.strip(),
        hours_per_week=payload.hours_per_week,
        days_remaining=days_remaining,
        weak_clos_json=json.dumps(weak_clos),
        performance_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
        plan_json=json.dumps(plan_data, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_study_plan(row)


@router.delete("/study-plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_study_plan(
    plan_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> Response:
    row = db.query(StudyPlan).filter(StudyPlan.id == plan_id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study plan not found.")
    if row.student_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# 5. AI Mistake Tracker & Revision Assistant
# ---------------------------------------------------------------------------


@router.get("/courses/{course_id}/mistakes", response_model=MistakeSummaryResponse)
def get_mistake_tracker_summary(
    course_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> MistakeSummaryResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    summary = build_mistake_summary(db=db, student_id=current_user.id, course=course)
    return MistakeSummaryResponse(**summary)


@router.get("/courses/{course_id}/revisions", response_model=list[MistakeRevisionSessionResponse])
def list_revision_sessions(
    course_id: int,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> list[MistakeRevisionSessionResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    rows = (
        db.query(MistakeRevisionSession)
        .options(joinedload(MistakeRevisionSession.course))
        .filter(
            MistakeRevisionSession.course_id == course_id,
            MistakeRevisionSession.student_id == current_user.id,
        )
        .order_by(MistakeRevisionSession.created_at.desc())
        .all()
    )
    return [_serialize_revision(r) for r in rows]


@router.post(
    "/courses/{course_id}/revisions/generate",
    response_model=MistakeRevisionSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_revision_session(
    course_id: int,
    payload: RevisionGenerateRequest,
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> MistakeRevisionSessionResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)

    target_clos, snapshot, questions = generate_mistake_revision_questions(
        db=db,
        user=current_user,
        course=course,
        payload=payload,
    )
    row = MistakeRevisionSession(
        course_id=course_id,
        student_id=current_user.id,
        target_clos_json=json.dumps(target_clos),
        mistake_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
        questions_json=json.dumps(questions, ensure_ascii=False),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row.course = course
    return _serialize_revision(row)
