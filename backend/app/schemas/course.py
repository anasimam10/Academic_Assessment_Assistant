from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

CourseStatus = Literal["active", "archived"]


class CourseCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    title: str = Field(min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=2000)
    department: str | None = Field(default=None, max_length=120)
    semester: str | None = Field(default=None, max_length=64)
    academic_year: str | None = Field(default=None, max_length=32)


class CourseUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=32)
    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=2000)
    department: str | None = Field(default=None, max_length=120)
    semester: str | None = Field(default=None, max_length=64)
    academic_year: str | None = Field(default=None, max_length=32)
    status: CourseStatus | None = None


class CourseSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    title: str
    description: str | None = None
    department: str | None = None
    semester: str | None = None
    academic_year: str | None = None
    status: str = "active"
    instructor_id: int
    instructor_name: str
    clo_count: int = 0
    document_count: int = 0
    student_count: int = 0
    created_at: datetime
    updated_at: datetime | None = None


class EnrollmentCreate(BaseModel):
    email: EmailStr


class EnrollmentSummary(BaseModel):
    id: int
    course_id: int
    student_id: int
    student_name: str
    student_email: EmailStr
    status: str
    enrolled_at: datetime


class ModulePlaceholder(BaseModel):
    id: str
    title: str
    description: str
    status: str = "planned"
    target_phase: str


class InstructorDashboardResponse(BaseModel):
    user_name: str
    role: str
    courses_count: int
    students_count: int
    documents_count: int
    clos_count: int
    courses: list[CourseSummary]
    modules: list[ModulePlaceholder]


class StudentDashboardResponse(BaseModel):
    user_name: str
    role: str
    enrolled_courses_count: int
    clos_count: int
    materials_count: int
    courses: list[CourseSummary]
    modules: list[ModulePlaceholder]
