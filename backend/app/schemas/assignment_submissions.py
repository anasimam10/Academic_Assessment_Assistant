"""Pydantic schemas for student assignment submissions, AI grading, and instructor review."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

EvaluationStatusLiteral = Literal["submitted", "ai_evaluated_pending_review", "released"]
AssessmentLabelLiteral = Literal["Correct", "Partially Correct", "Incorrect"]


class GradedQuestionItem(BaseModel):
    question_id: str
    label: str | None = None
    question: str
    clo_code: str | None = None
    max_marks: float = Field(gt=0)
    awarded_marks: float = Field(ge=0)
    assessment: str  # "Correct" | "Partially Correct" | "Incorrect"
    student_answer_excerpt: str | None = None
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    feedback: str = ""
    mistake_category: str | None = None


class EvaluationReportPayload(BaseModel):
    summary: str = ""
    questions: list[GradedQuestionItem] = Field(default_factory=list)
    total_score: float = 0.0
    max_score: float = 0.0
    percentage: float = 0.0
    overall_assessment: str = ""
    clo_performance: dict[str, dict[str, float]] = Field(default_factory=dict)
    weak_clos: list[str] = Field(default_factory=list)
    recommended_improvements: list[str] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    model_id: str | None = None


class StudentSubmissionResponse(BaseModel):
    """Student-safe view: hides AI pending evaluation, answer keys, and private notes."""

    id: int
    assignment_id: int
    course_id: int
    original_file_name: str
    mime_type: str
    file_size_bytes: int
    student_comments: str | None = None
    submitted_at: datetime
    updated_at: datetime
    revision_count: int
    is_late: bool
    evaluation_status: str  # "submitted" | "ai_evaluated_pending_review" | "released"
    # Populated ONLY when evaluation_status == "released"
    final_total_score: float | None = None
    final_max_score: float | None = None
    final_percentage: float | None = None
    instructor_comments: str | None = None
    released_at: datetime | None = None
    released_report: EvaluationReportPayload | None = None


class InstructorSubmissionSummary(BaseModel):
    id: int
    assignment_id: int
    course_id: int
    student_id: int
    student_name: str
    student_email: str
    original_file_name: str
    mime_type: str
    file_size_bytes: int
    student_comments: str | None = None
    submitted_at: datetime
    updated_at: datetime
    revision_count: int
    is_late: bool
    evaluation_status: str
    ai_total_score: float | None = None
    ai_max_score: float | None = None
    ai_percentage: float | None = None
    ai_evaluated_at: datetime | None = None
    ai_model_id: str | None = None
    final_total_score: float | None = None
    final_max_score: float | None = None
    final_percentage: float | None = None
    instructor_comments: str | None = None
    reviewed_at: datetime | None = None
    released_at: datetime | None = None
    mistake_tracker_synced: bool = False


class InstructorSubmissionDetail(InstructorSubmissionSummary):
    ai_evaluation: EvaluationReportPayload | None = None
    final_evaluation: EvaluationReportPayload | None = None
    extracted_text_preview: str | None = None


class PendingStudentItem(BaseModel):
    student_id: int
    student_name: str
    student_email: str


class AssignmentSubmissionsRosterResponse(BaseModel):
    assignment_id: int
    assignment_title: str
    due_date: str | None = None
    total_marks: float
    total_enrolled: int
    submitted_count: int
    pending_count: int
    late_count: int
    evaluated_count: int
    released_count: int
    submissions: list[InstructorSubmissionSummary]
    pending_students: list[PendingStudentItem]


class ReviewQuestionAdjustment(BaseModel):
    question_id: str = Field(min_length=1, max_length=40)
    awarded_marks: float = Field(ge=0)
    assessment: str | None = Field(default=None, max_length=40)
    strengths: list[str] | None = None
    weaknesses: list[str] | None = None
    feedback: str | None = Field(default=None, max_length=4000)


class SubmissionReviewRequest(BaseModel):
    question_adjustments: list[ReviewQuestionAdjustment] = Field(default_factory=list)
    instructor_comments: str | None = Field(default=None, max_length=4000)
    recommended_improvements: list[str] | None = None
    release: bool = False


class AnswerKeyGenerateResponse(BaseModel):
    assignment_id: int
    answers_approved: bool
    answer_key: list[dict[str, Any]]
    model_id: str
