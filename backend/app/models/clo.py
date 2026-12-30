from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


class CLO(Base):
    """Course Learning Outcome linked to a specific course."""

    __tablename__ = "clos"
    __table_args__ = (UniqueConstraint("course_id", "code", name="uq_course_clo_code"),)

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    topic_references: Mapped[str | None] = mapped_column(Text, nullable=True)
    bloom_level: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_documents.id", ondelete="SET NULL"), nullable=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    course: Mapped["Course"] = relationship("Course", back_populates="clos")  # noqa: F821
    source_document: Mapped["AcademicDocument | None"] = relationship(  # noqa: F821
        "AcademicDocument", back_populates="sourced_clos"
    )
