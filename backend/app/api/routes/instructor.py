from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_instructor
from app.api.routes.courses import serialize_course
from app.core.database import get_db
from app.models.course import Course
from app.models.user import User
from app.schemas.course import InstructorDashboardResponse, ModulePlaceholder

router = APIRouter(prefix="/instructor", tags=["Instructor"])

INSTRUCTOR_MODULES: list[ModulePlaceholder] = [
    ModulePlaceholder(
        id="clo-analyzer",
        title="Course & CLO Analyzer",
        description="Extract course units, topics, and CLOs from uploaded outlines for review and saving.",
        status="active",
        target_phase="Phase 5",
    ),
    ModulePlaceholder(
        id="exam-blueprint",
        title="AI Exam Blueprint Generator",
        description="Configure CLOs, marks, duration, question types, and difficulty to build validated blueprints.",
        status="active",
        target_phase="Phase 5",
    ),
    ModulePlaceholder(
        id="exam-generator",
        title="ExamPaper Generator",
        description="Generate MCQs, short/long questions, answer keys, and marking schemes with PDF/DOCX export.",
        status="active",
        target_phase="Phase 5",
    ),
    ModulePlaceholder(
        id="paper-checker",
        title="Examination Paper Checker",
        description="Audit existing exam papers for CLO coverage, marks balance, duplicates, and out-of-syllabus items.",
        status="active",
        target_phase="Phase 5",
    ),
    ModulePlaceholder(
        id="assignment-rubric",
        title="Assignment & Rubric Creator",
        description="Generate, edit, validate, and publish CLO-mapped assignment instructions and marking rubrics.",
        status="active",
        target_phase="Phase 5",
    ),
]


@router.get("/dashboard", response_model=InstructorDashboardResponse)
def get_instructor_dashboard(
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> InstructorDashboardResponse:
    courses = (
        db.query(Course)
        .options(
            joinedload(Course.instructor),
            joinedload(Course.clos),
            joinedload(Course.documents),
            joinedload(Course.enrollments),
        )
        .filter(Course.instructor_id == current_user.id)
        .order_by(Course.code)
        .all()
    )

    unique_students = {
        enrollment.student_id
        for course in courses
        for enrollment in course.enrollments
        if enrollment.status == "active"
    }
    total_documents = sum(len(course.documents) for course in courses)
    total_clos = sum(len(course.clos) for course in courses)

    return InstructorDashboardResponse(
        user_name=current_user.full_name,
        role=current_user.role.name,
        courses_count=len(courses),
        students_count=len(unique_students),
        documents_count=total_documents,
        clos_count=total_clos,
        courses=[serialize_course(c) for c in courses],
        modules=INSTRUCTOR_MODULES,
    )
