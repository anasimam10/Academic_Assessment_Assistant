from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


class AcademicDocument(Base):
    """Metadata and extracted text for academic documents (ready for Phase 3 RAG indexing)."""

    __tablename__ = "academic_documents"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploaded_by_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # e.g., course_outline, lecture_notes, reference_material, assignment_instructions,
    # exam_guidelines, marking_scheme, assignment_rubric, exam_paper
    document_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Relative path inside storage/ (e.g., "uploads/<uuid>.pdf"), never exposed directly to clients.
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clo_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Permissions scope for retrieval: "instructor_only" | "course_members"
    visibility: Mapped[str] = mapped_column(String(32), default="course_members", nullable=False)
    # Extraction tracking for Phase 2 -> Phase 3 RAG handoff
    extraction_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    extraction_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_content_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_indexed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=True
    )

    course: Mapped["Course"] = relationship("Course", back_populates="documents")  # noqa: F821
    uploaded_by: Mapped["User"] = relationship("User", back_populates="uploaded_documents")  # noqa: F821
    sourced_clos: Mapped[list["CLO"]] = relationship("CLO", back_populates="source_document")  # noqa: F821
