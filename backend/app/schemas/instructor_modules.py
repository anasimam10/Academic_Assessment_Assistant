"""Pydantic schemas for all Phase 5 Instructor Specialized Modules."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

DifficultyLiteral = Literal["Medium", "Hard", "Mixed"]
BlueprintStatusLiteral = Literal["draft", "approved"]
AssignmentStatusLiteral = Literal["draft", "published"]


# ---------------------------------------------------------------------------
# 1. Course & CLO Analyzer
# ---------------------------------------------------------------------------


class CLOAnalyzeRequest(BaseModel):
    document_id: int


class ExtractedUnitItem(BaseModel):
    unit_number: str | None = None
    title: str
    topics: list[str] = Field(default_factory=list)
    mapped_clo_codes: list[str] = Field(default_factory=list)


class ExtractedCLOItem(BaseModel):
    code: str
    description: str
    bloom_level: str | None = None
    topic_references: str | None = None


class CLOAnalyzeResponse(BaseModel):
    course_id: int
    course_code: str
    document_id: int
    document_title: str
    summary: str
    units: list[ExtractedUnitItem]
    clos: list[ExtractedCLOItem]
    recommendations: list[str] = Field(default_factory=list)
    model_id: str


class CLOApplyItem(BaseModel):
    code: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=3, max_length=2000)
    bloom_level: str | None = Field(default=None, max_length=64)
    topic_references: str | None = Field(default=None, max_length=2000)


class CLOApplyRequest(BaseModel):
    document_id: int | None = None
    clos: list[CLOApplyItem] = Field(min_length=1)


class CLOApplyResponse(BaseModel):
    created_count: int
    updated_count: int
    total_clos: int


# ---------------------------------------------------------------------------
# 2. AI Exam Blueprint Generator
# ---------------------------------------------------------------------------


class QuestionTypeAllocationInput(BaseModel):
    mcq_count: int = Field(default=5, ge=0, le=50)
    mcq_marks_each: float = Field(default=2.0, gt=0)
    short_count: int = Field(default=4, ge=0, le=30)
    short_marks_each: float = Field(default=5.0, gt=0)
    long_count: int = Field(default=2, ge=0, le=15)
    long_marks_each: float = Field(default=10.0, gt=0)


class BlueprintGenerateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    selected_clo_codes: list[str] = Field(min_length=1)
    topics_text: str | None = Field(default=None, max_length=3000)
    total_marks: float = Field(gt=0, le=500)
    duration_minutes: int = Field(default=120, ge=15, le=360)
    difficulty: DifficultyLiteral = "Mixed"
    question_config: QuestionTypeAllocationInput = Field(
        default_factory=QuestionTypeAllocationInput
    )


class BlueprintSectionPlan(BaseModel):
    section_name: str
    question_type: str  # "mcq" | "short" | "long"
    question_count: int
    marks_per_question: float
    total_marks: float
    items: list[dict[str, Any]] = Field(default_factory=list)


class ExamBlueprintResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    title: str
    total_marks: float
    duration_minutes: int
    difficulty: str
    status: str
    selected_clos: list[str]
    topics_text: str | None = None
    question_config: dict[str, Any]
    blueprint: dict[str, Any]
    validation: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class BlueprintItemEdit(BaseModel):
    label: str = Field(default="Q1", min_length=1, max_length=64)
    clo_code: str = Field(default="", max_length=32)
    topic: str | None = Field(default=None, max_length=300)
    difficulty: str | None = Field(default="Medium", max_length=32)
    marks: float = Field(gt=0)


class BlueprintSectionEdit(BaseModel):
    section_name: str = Field(min_length=1, max_length=200)
    question_type: str = Field(min_length=1, max_length=32)
    question_count: int = Field(ge=0, le=100)
    marks_per_question: float = Field(ge=0)
    total_marks: float = Field(ge=0)
    items: list[BlueprintItemEdit] = Field(default_factory=list)


class BlueprintContentEdit(BaseModel):
    summary: str | None = Field(default=None, max_length=4000)
    sections: list[BlueprintSectionEdit] = Field(default_factory=list)
    difficulty_notes: str | None = Field(default=None, max_length=4000)
    recommendations: list[str] = Field(default_factory=list)


class BlueprintUpdateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    total_marks: float = Field(gt=0, le=500)
    duration_minutes: int = Field(default=120, ge=15, le=360)
    difficulty: DifficultyLiteral = "Mixed"
    selected_clos: list[str] = Field(default_factory=list)
    topics_text: str | None = Field(default=None, max_length=3000)
    blueprint: BlueprintContentEdit


class BlueprintStatusUpdateRequest(BaseModel):
    status: BlueprintStatusLiteral


# ---------------------------------------------------------------------------
# 3. Exam Paper Generator
# ---------------------------------------------------------------------------


class ExamPaperGenerateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    blueprint_id: int | None = None
    total_marks: float = Field(default=50.0, gt=0, le=500)
    duration_minutes: int = Field(default=120, ge=15, le=360)
    difficulty: DifficultyLiteral = "Mixed"
    selected_clo_codes: list[str] = Field(default_factory=list)
    topics_text: str | None = Field(default=None, max_length=3000)
    question_config: QuestionTypeAllocationInput | None = None
    instructions: str | None = Field(default=None, max_length=2000)


class ExamPaperResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    blueprint_id: int | None = None
    title: str
    total_marks: float
    duration_minutes: int
    difficulty: str
    instructions: str | None = None
    sections: dict[str, Any]
    validation: dict[str, Any]
    sources: list[dict[str, Any]]
    status: str
    created_at: datetime
    updated_at: datetime


class ExamPaperMCQEdit(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    options: list[str] = Field(default_factory=list)
    correct_answer: str = Field(default="", max_length=20)
    explanation: str | None = Field(default=None, max_length=4000)
    marks: float = Field(gt=0)
    clo_code: str | None = Field(default=None, max_length=32)
    difficulty: str | None = Field(default="Medium", max_length=32)


class ExamPaperTextQuestionEdit(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    answer_key: str | None = Field(default=None, max_length=8000)
    marking_scheme: str | None = Field(default=None, max_length=8000)
    marks: float = Field(gt=0)
    clo_code: str | None = Field(default=None, max_length=32)
    difficulty: str | None = Field(default="Medium", max_length=32)


class ExamPaperSectionsEdit(BaseModel):
    instructions: str | None = Field(default=None, max_length=4000)
    mcqs: list[ExamPaperMCQEdit] = Field(default_factory=list)
    short_questions: list[ExamPaperTextQuestionEdit] = Field(default_factory=list)
    long_questions: list[ExamPaperTextQuestionEdit] = Field(default_factory=list)


class ExamPaperUpdateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    total_marks: float = Field(gt=0, le=500)
    duration_minutes: int = Field(default=120, ge=15, le=360)
    difficulty: DifficultyLiteral = "Mixed"
    instructions: str | None = Field(default=None, max_length=4000)
    sections: ExamPaperSectionsEdit


class ExamPaperStatusUpdateRequest(BaseModel):
    status: Literal["draft", "finalized"]


# ---------------------------------------------------------------------------
# 4. Examination Paper Checker
# ---------------------------------------------------------------------------


class PaperCheckTextRequest(BaseModel):
    source_label: str = Field(min_length=2, max_length=200)
    exam_text: str = Field(min_length=15, max_length=50000)
    exam_paper_id: int | None = None
    expected_total_marks: float | None = Field(default=None, gt=0)


class PaperCheckReportResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    exam_paper_id: int | None = None
    source_label: str
    source_file_name: str | None = None
    report: dict[str, Any]
    created_at: datetime


# ---------------------------------------------------------------------------
# 5. Assignment & Rubric Creator
# ---------------------------------------------------------------------------


class RubricLevels(BaseModel):
    excellent: str = ""
    good: str = ""
    satisfactory: str = ""
    needs_improvement: str = ""


class RubricCriterion(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    criterion: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=2, max_length=1500)
    clo_code: str | None = Field(default=None, max_length=32)
    max_marks: float = Field(gt=0)
    levels: RubricLevels = Field(default_factory=RubricLevels)


class AssignmentQuestion(BaseModel):
    id: str = Field(min_length=1, max_length=40)
    label: str | None = Field(default=None, max_length=64)
    title: str | None = Field(default=None, max_length=200)
    section: str | None = Field(default=None, max_length=120)
    prompt: str = Field(min_length=3, max_length=4000)
    marks: float = Field(gt=0)
    clo_code: str | None = Field(default=None, max_length=32)


class AssignmentAnswerKeyItem(BaseModel):
    question_id: str = Field(min_length=1, max_length=40)
    model_answer: str = Field(default="", max_length=8000)
    solution_steps: str = Field(default="", max_length=8000)
    expected_outcomes: str = Field(default="", max_length=4000)
    marking_scheme: str = Field(default="", max_length=4000)
    max_marks: float | None = Field(default=None, gt=0)


class AssignmentGenerateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    topic: str = Field(min_length=2, max_length=1000)
    selected_clo_codes: list[str] = Field(min_length=1)
    total_marks: float = Field(default=20.0, gt=0, le=200)
    due_date: str | None = Field(default=None, max_length=32)
    difficulty: DifficultyLiteral = "Medium"
    extra_instructions: str | None = Field(default=None, max_length=1500)


class AssignmentSaveRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    objective: str | None = Field(default=None, max_length=4000)
    instructions: str = Field(default="", max_length=15000)
    total_marks: float = Field(gt=0, le=200)
    due_date: str | None = Field(default=None, max_length=32)
    status: AssignmentStatusLiteral = "draft"
    selected_clos: list[str] = Field(default_factory=list)
    questions: list[AssignmentQuestion] = Field(default_factory=list)
    rubric_criteria: list[RubricCriterion] = Field(default_factory=list)
    answer_key: list[AssignmentAnswerKeyItem] | None = None
    answers_approved: bool | None = None
    allow_late_submissions: bool | None = None
    allow_resubmission_before_due: bool | None = None
    instructor_notes: str | None = Field(default=None, max_length=5000)


class AssignmentStatusUpdateRequest(BaseModel):
    status: AssignmentStatusLiteral


class AssignmentResponse(BaseModel):
    id: int
    course_id: int
    course_code: str | None = None
    course_title: str | None = None
    title: str
    objective: str | None = None
    instructions: str
    total_marks: float
    rubric_marks_sum: float
    questions_marks_sum: float = 0.0
    is_marks_balanced: bool
    is_questions_balanced: bool = True
    due_date: str | None = None
    status: str
    source_type: str = "structured"
    original_file_name: str | None = None
    mime_type: str | None = None
    file_size_bytes: int | None = None
    has_uploaded_file: bool = False
    selected_clos: list[str] = Field(default_factory=list)
    questions: list[AssignmentQuestion] = Field(default_factory=list)
    rubric_criteria: list[RubricCriterion]
    allow_late_submissions: bool = False
    allow_resubmission_before_due: bool = True
    # Returned ONLY to owning instructors; ALWAYS hidden (None / empty / False) for students.
    answer_key: list[AssignmentAnswerKeyItem] = Field(default_factory=list)
    answers_approved: bool = False
    has_answer_key_file: bool = False
    answer_key_file_name: str | None = None
    instructor_notes: str | None = None
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
