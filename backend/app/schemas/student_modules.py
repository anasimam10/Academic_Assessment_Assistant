"""Pydantic schemas for all 5 Phase 6 Student Specialized Modules."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

DifficultyLiteral = Literal["Medium", "Hard", "Mixed"]


# ---------------------------------------------------------------------------
# 1. CLO-Based Exam Preparation
# ---------------------------------------------------------------------------


class PracticeGenerateRequest(BaseModel):
    title: str = Field(default="CLO Practice Session", min_length=2, max_length=200)
    selected_clo_codes: list[str] = Field(min_length=1)
    difficulty: DifficultyLiteral = "Mixed"
    question_count: int = Field(default=5, ge=1, le=15)
    mcq_count: int = Field(default=3, ge=0, le=15)
    short_count: int = Field(default=2, ge=0, le=10)
    topics_text: str | None = Field(default=None, max_length=2000)


class PracticeSubmitRequest(BaseModel):
    # Map question_id -> student answer string (e.g. {"Q1": "B", "Q4": "written answer..."})
    answers: dict[str, str] = Field(default_factory=dict)


class PracticeSessionResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    title: str
    selected_clos: list[str]
    difficulty: str
    question_count: int
    questions: list[dict[str, Any]]
    attempt_answers: dict[str, str]
    feedback: dict[str, Any]
    score: float | None = None
    max_score: float | None = None
    percentage: float | None = None
    status: str
    sources: list[dict[str, Any]]
    created_at: datetime
    submitted_at: datetime | None = None


# ---------------------------------------------------------------------------
# 2. Assignment Requirement Checker (RubricTrace)
# ---------------------------------------------------------------------------


class RubricTraceTextRequest(BaseModel):
    assignment_id: int
    submission_title: str = Field(min_length=2, max_length=200)
    draft_text: str = Field(min_length=15, max_length=60000)


class RubricTraceChecklistToggleRequest(BaseModel):
    index: int = Field(ge=0)
    completed: bool


class RubricTraceReportResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    assignment_id: int
    assignment_title: str | None = None
    submission_title: str
    source_file_name: str | None = None
    report: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------------------
# 3. Written Answer Evaluation Assistant
# ---------------------------------------------------------------------------


class AnswerEvaluateRequest(BaseModel):
    question_text: str = Field(min_length=5, max_length=5000)
    student_answer: str = Field(min_length=5, max_length=15000)
    max_score: float = Field(default=10.0, gt=0, le=100)
    clo_code: str | None = Field(default=None, max_length=32)
    assignment_id: int | None = None
    marking_scheme_text: str | None = Field(default=None, max_length=8000)


class AnswerEvaluationResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    assignment_id: int | None = None
    clo_code: str | None = None
    question_text: str
    student_answer: str
    marking_scheme_source: str
    score: float
    max_score: float
    percentage: float
    evaluation: dict[str, Any]
    sources: list[dict[str, Any]]
    created_at: datetime


# ---------------------------------------------------------------------------
# 4. Personalized Study Planner
# ---------------------------------------------------------------------------


class StudyPlanGenerateRequest(BaseModel):
    title: str = Field(default="Personalized Revision Plan", min_length=2, max_length=200)
    exam_date: str = Field(min_length=8, max_length=32)  # ISO YYYY-MM-DD
    hours_per_week: float = Field(gt=0, le=80)
    weak_threshold_percent: float = Field(default=65.0, ge=0, le=100)
    extra_notes: str | None = Field(default=None, max_length=1500)


class StudyPlanResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    title: str
    exam_date: str
    hours_per_week: float
    days_remaining: int
    weak_clos: list[str]
    performance_snapshot: dict[str, Any]
    plan: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------------------
# 5. AI Mistake Tracker & Revision Assistant
# ---------------------------------------------------------------------------


class MistakeSummaryResponse(BaseModel):
    course_id: int
    course_code: str
    total_attempts: int
    overall_percentage: float
    weak_threshold_percent: float
    clo_performance: dict[str, dict[str, float]]
    weak_clos: list[str]
    recurring_mistakes: list[dict[str, Any]]
    recent_attempts: list[dict[str, Any]]


class RevisionGenerateRequest(BaseModel):
    target_clo_codes: list[str] = Field(default_factory=list)
    question_count: int = Field(default=4, ge=1, le=10)
    difficulty: DifficultyLiteral = "Medium"


class MistakeRevisionSessionResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    target_clos: list[str]
    mistake_snapshot: dict[str, Any]
    questions: list[dict[str, Any]]
    created_at: datetime
