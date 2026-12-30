from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


class ExamBlueprint(Base):
    """Approved or draft examination blueprint linked to a course."""

    __tablename__ = "exam_blueprints"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    total_marks: Mapped[float] = mapped_column(Float, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(24), default="Mixed", nullable=False)
    # "draft" | "approved"
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False, index=True)
    selected_clos_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    topics_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    question_config_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    blueprint_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    validation_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    created_by: Mapped["User"] = relationship("User")  # noqa: F821


class ExamPaper(Base):
    """Generated examination paper with answer key and marking scheme."""

    __tablename__ = "exam_papers"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    blueprint_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_blueprints.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    total_marks: Mapped[float] = mapped_column(Float, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(24), default="Mixed", nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    sections_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    validation_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    sources_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    # "draft" | "finalized"
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    blueprint: Mapped["ExamBlueprint | None"] = relationship("ExamBlueprint")
    created_by: Mapped["User"] = relationship("User")  # noqa: F821


class PaperCheckReport(Base):
    """Quality-audit report produced by the Examination Paper Checker."""

    __tablename__ = "paper_check_reports"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    exam_paper_id: Mapped[int | None] = mapped_column(
        ForeignKey("exam_papers.id", ondelete="SET NULL"), nullable=True
    )
    source_label: Mapped[str] = mapped_column(String(200), nullable=False)
    source_file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    created_by: Mapped["User"] = relationship("User")  # noqa: F821


class Assignment(Base):
    """Instructor-authored assignment and CLO-mapped rubric (consumed by Phase 6 RubricTrace)."""

    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    objective: Mapped[str | None] = mapped_column(Text, nullable=True)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    total_marks: Mapped[float] = mapped_column(Float, nullable=False)
    due_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # "draft" | "published"
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False, index=True)
    # "structured" | "uploaded"
    source_type: Mapped[str] = mapped_column(String(24), default="structured", nullable=False)
    original_file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Relative path inside storage/ (e.g. "assignments/<uuid>.pdf"); never exposed directly.
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    selected_clos_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    questions_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    rubric_criteria_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    # Private instructor-only answer key & notes (NEVER serialized to students or student PDFs)
    answer_key_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    answers_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    answer_key_file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    answer_key_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    answer_key_mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    answer_key_extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    instructor_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Submission policy controls
    allow_late_submissions: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_resubmission_before_due: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    created_by: Mapped["User"] = relationship("User")  # noqa: F821


class AssignmentSubmission(Base):
    """Formal student submission and separate AI vs. instructor-approved grading records."""

    __tablename__ = "assignment_submissions"
    __table_args__ = (
        UniqueConstraint("assignment_id", "student_id", name="uq_submission_assignment_student"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    original_file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Relative path inside storage/ (e.g. "submissions/<uuid>.pdf"); never exposed directly.
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    student_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )
    revision_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_late: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # "submitted" | "ai_evaluated_pending_review" | "released"
    evaluation_status: Mapped[str] = mapped_column(
        String(40), default="submitted", nullable=False, index=True
    )

    # Immutable AI evaluation snapshot (instructor-only until reviewed & released)
    ai_evaluation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_max_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    ai_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ai_model_id: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Instructor-reviewed / official released grade (separate from AI snapshot)
    final_evaluation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_total_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_max_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    instructor_comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Guards against duplicate StudentAttempt insertion into Mistake Tracker / Study Planner
    mistake_tracker_synced: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    assignment: Mapped["Assignment"] = relationship("Assignment")
    course: Mapped["Course"] = relationship("Course")  # noqa: F821
    student: Mapped["User"] = relationship("User", foreign_keys=[student_id])  # noqa: F821
    reviewed_by: Mapped["User | None"] = relationship("User", foreign_keys=[reviewed_by_id])  # noqa: F821
