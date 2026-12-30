"""Phase 6 SQLAlchemy models for Student Specialized Modules."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


class PracticeSession(Base):
    """CLO-based exam preparation practice set and submitted attempt."""

    __tablename__ = "practice_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    selected_clos_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    difficulty: Mapped[str] = mapped_column(String(24), default="Mixed", nullable=False)
    question_count: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    questions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    attempt_answers_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    feedback_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    # "generated" | "submitted"
    status: Mapped[str] = mapped_column(String(24), default="generated", nullable=False, index=True)
    sources_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    student: Mapped["User"] = relationship("User")  # noqa: F821


class StudentAttempt(Base):
    """Per-question / per-evaluation attempt history feeding Mistake Tracker & Study Planner."""

    __tablename__ = "student_attempts"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    clo_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # "practice" | "answer_evaluation" | "revision"
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    student_answer: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    max_score: Mapped[float] = mapped_column(Float, nullable=False)
    percentage: Mapped[float] = mapped_column(Float, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    mistake_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    mistake_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    feedback_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    student: Mapped["User"] = relationship("User")  # noqa: F821


class RubricTraceReport(Base):
    """Student assignment requirement check against a published instructor rubric."""

    __tablename__ = "rubric_trace_reports"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    submission_title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    student: Mapped["User"] = relationship("User")  # noqa: F821
    assignment: Mapped["Assignment"] = relationship("Assignment")  # noqa: F821


class AnswerEvaluation(Base):
    """Written answer evaluation against instructor marking schemes or course CLOs."""

    __tablename__ = "answer_evaluations"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assignment_id: Mapped[int | None] = mapped_column(
        ForeignKey("assignments.id", ondelete="SET NULL"), nullable=True
    )
    clo_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    student_answer: Mapped[str] = mapped_column(Text, nullable=False)
    marking_scheme_source: Mapped[str] = mapped_column(String(200), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    max_score: Mapped[float] = mapped_column(Float, nullable=False)
    percentage: Mapped[float] = mapped_column(Float, nullable=False)
    evaluation_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    sources_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    student: Mapped["User"] = relationship("User")  # noqa: F821


class StudyPlan(Base):
    """Personalized revision schedule factoring weak CLOs, exam date & available hours."""

    __tablename__ = "study_plans"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    exam_date: Mapped[str] = mapped_column(String(32), nullable=False)
    hours_per_week: Mapped[float] = mapped_column(Float, nullable=False)
    days_remaining: Mapped[int] = mapped_column(Integer, nullable=False)
    weak_clos_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    performance_snapshot_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    plan_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    student: Mapped["User"] = relationship("User")  # noqa: F821


class MistakeRevisionSession(Base):
    """Targeted revision questions & explanations generated from recurring student mistakes."""

    __tablename__ = "mistake_revision_sessions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_clos_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    mistake_snapshot_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    questions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    student: Mapped["User"] = relationship("User")  # noqa: F821
