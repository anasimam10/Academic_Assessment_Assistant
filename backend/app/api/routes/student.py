from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_student
from app.api.routes.courses import serialize_course
from app.core.database import get_db
from app.models.course import Course
from app.models.enrollment import CourseEnrollment
from app.models.user import User
from app.schemas.course import ModulePlaceholder, StudentDashboardResponse

router = APIRouter(prefix="/student", tags=["Student"])

STUDENT_MODULES: list[ModulePlaceholder] = [
    ModulePlaceholder(
        id="clo-exam-prep",
        title="CLO-Based Exam Preparation",
        description="Select courses and CLOs, generate difficulty-adjusted practice questions, and track CLO feedback.",
        status="active",
        target_phase="Phase 6",
    ),
    ModulePlaceholder(
        id="rubric-trace",
        title="Assignment Requirement Checker (RubricTrace)",
        description="Upload a draft assignment against a published instructor rubric to uncover missing or incomplete criteria.",
        status="active",
        target_phase="Phase 6",
    ),
    ModulePlaceholder(
        id="answer-evaluation",
        title="Answer Evaluation Assistant",
        description="Submit written answers for feedback against marking schemes with strengths and missing concepts.",
        status="active",
        target_phase="Phase 6",
    ),
    ModulePlaceholder(
        id="study-planner",
        title="Personalized Study Planner",
        description="Build a revision schedule from weak CLOs, exam dates, and available weekly study hours.",
        status="active",
        target_phase="Phase 6",
    ),
    ModulePlaceholder(
        id="mistake-tracker",
        title="AI Mistake Tracker & Revision Assistant",
        description="Review recurring mistakes, repeatedly weak CLOs, and targeted revision questions.",
        status="active",
        target_phase="Phase 6",
    ),
]


@router.get("/dashboard", response_model=StudentDashboardResponse)
def get_student_dashboard(
    current_user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> StudentDashboardResponse:
    courses = (
        db.query(Course)
        .options(
            joinedload(Course.instructor),
            joinedload(Course.clos),
            joinedload(Course.documents),
            joinedload(Course.enrollments),
        )
        .join(CourseEnrollment, CourseEnrollment.course_id == Course.id)
        .filter(
            CourseEnrollment.student_id == current_user.id,
            CourseEnrollment.status == "active",
        )
        .order_by(Course.code)
        .all()
    )

    visible_materials = sum(
        1
        for course in courses
        for doc in course.documents
        if doc.visibility == "course_members"
    )
    total_clos = sum(len(course.clos) for course in courses)

    return StudentDashboardResponse(
        user_name=current_user.full_name,
        role=current_user.role.name,
        enrolled_courses_count=len(courses),
        clos_count=total_clos,
        materials_count=visible_materials,
        courses=[serialize_course(c) for c in courses],
        modules=STUDENT_MODULES,
    )
