from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    semester: Mapped[str | None] = mapped_column(String(64), nullable=True)
    academic_year: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # "active" | "archived"
    status: Mapped[str] = mapped_column(String(24), default="active", nullable=False, index=True)
    instructor_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    instructor: Mapped["User"] = relationship(  # noqa: F821
        "User", back_populates="taught_courses", foreign_keys=[instructor_id]
    )
    enrollments: Mapped[list["CourseEnrollment"]] = relationship(  # noqa: F821
        "CourseEnrollment", back_populates="course", cascade="all, delete-orphan"
    )
    documents: Mapped[list["AcademicDocument"]] = relationship(  # noqa: F821
        "AcademicDocument", back_populates="course", cascade="all, delete-orphan"
    )
    clos: Mapped[list["CLO"]] = relationship(  # noqa: F821
        "CLO", back_populates="course", cascade="all, delete-orphan"
    )
