from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utc_now


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    role: Mapped["Role"] = relationship("Role", back_populates="users")  # noqa: F821
    taught_courses: Mapped[list["Course"]] = relationship(  # noqa: F821
        "Course",
        back_populates="instructor",
        foreign_keys="Course.instructor_id",
    )
    enrollments: Mapped[list["CourseEnrollment"]] = relationship(  # noqa: F821
        "CourseEnrollment",
        back_populates="student",
        cascade="all, delete-orphan",
    )
    uploaded_documents: Mapped[list["AcademicDocument"]] = relationship(  # noqa: F821
        "AcademicDocument",
        back_populates="uploaded_by",
    )
