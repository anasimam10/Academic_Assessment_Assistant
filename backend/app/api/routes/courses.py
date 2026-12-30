from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_instructor
from app.core.database import get_db
from app.models.clo import CLO
from app.models.course import Course
from app.models.document import AcademicDocument
from app.models.enrollment import CourseEnrollment
from app.models.role import Role
from app.models.user import User
from app.schemas.clo import CLOCreate, CLOResponse, CLOUpdate
from app.schemas.course import (
    CourseCreate,
    CourseSummary,
    CourseUpdate,
    EnrollmentCreate,
    EnrollmentSummary,
)

router = APIRouter(prefix="/courses", tags=["Courses"])


def serialize_course(course: Course) -> CourseSummary:
    return CourseSummary(
        id=course.id,
        code=course.code,
        title=course.title,
        description=course.description,
        department=course.department,
        semester=course.semester,
        academic_year=course.academic_year,
        status=course.status,
        instructor_id=course.instructor_id,
        instructor_name=course.instructor.full_name,
        clo_count=len(course.clos),
        document_count=len(course.documents),
        student_count=sum(1 for e in course.enrollments if e.status == "active"),
        created_at=course.created_at,
        updated_at=course.updated_at,
    )


def get_course_with_relations(db: Session, course_id: int) -> Course:
    course = (
        db.query(Course)
        .options(
            joinedload(Course.instructor),
            joinedload(Course.clos),
            joinedload(Course.documents),
            joinedload(Course.enrollments),
        )
        .filter(Course.id == course_id)
        .first()
    )
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found.")
    return course


def assert_course_owner(course: Course, user: User) -> None:
    if user.role.name != "INSTRUCTOR" or course.instructor_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the course instructor can perform this action.",
        )


def assert_course_access(db: Session, course: Course, user: User) -> None:
    if user.role.name == "INSTRUCTOR":
        if course.instructor_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this course.",
            )
        return

    enrollment = (
        db.query(CourseEnrollment)
        .filter(
            CourseEnrollment.course_id == course.id,
            CourseEnrollment.student_id == user.id,
            CourseEnrollment.status == "active",
        )
        .first()
    )
    if not enrollment:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not enrolled in this course.",
        )


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _validate_source_document(db: Session, course_id: int, source_document_id: int | None) -> None:
    if source_document_id is None:
        return
    doc = (
        db.query(AcademicDocument)
        .filter(
            AcademicDocument.id == source_document_id,
            AcademicDocument.course_id == course_id,
        )
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Referenced source document does not belong to this course.",
        )


# ---------------------------------------------------------------------------
# Course Management
# ---------------------------------------------------------------------------


@router.get("", response_model=list[CourseSummary])
def list_courses(
    include_archived: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CourseSummary]:
    query = db.query(Course).options(
        joinedload(Course.instructor),
        joinedload(Course.clos),
        joinedload(Course.documents),
        joinedload(Course.enrollments),
    )
    if current_user.role.name == "INSTRUCTOR":
        query = query.filter(Course.instructor_id == current_user.id)
        if not include_archived:
            query = query.filter(Course.status == "active")
        courses = query.order_by(Course.code).all()
    else:
        courses = (
            query.join(CourseEnrollment, CourseEnrollment.course_id == Course.id)
            .filter(
                CourseEnrollment.student_id == current_user.id,
                CourseEnrollment.status == "active",
            )
            .order_by(Course.code)
            .all()
        )
    return [serialize_course(c) for c in courses]


@router.post("", response_model=CourseSummary, status_code=status.HTTP_201_CREATED)
def create_course(
    payload: CourseCreate,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CourseSummary:
    normalized_code = payload.code.strip().upper()
    existing = db.query(Course).filter(func.upper(Course.code) == normalized_code).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A course with code '{normalized_code}' already exists.",
        )

    course = Course(
        code=normalized_code,
        title=payload.title.strip(),
        description=_normalize_optional_text(payload.description),
        department=_normalize_optional_text(payload.department),
        semester=_normalize_optional_text(payload.semester),
        academic_year=_normalize_optional_text(payload.academic_year),
        status="active",
        instructor_id=current_user.id,
    )
    db.add(course)
    db.commit()
    return serialize_course(get_course_with_relations(db, course.id))


@router.get("/{course_id}", response_model=CourseSummary)
def get_course(
    course_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CourseSummary:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    return serialize_course(course)


@router.put("/{course_id}", response_model=CourseSummary)
def update_course(
    course_id: int,
    payload: CourseUpdate,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CourseSummary:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    if payload.code is not None:
        normalized_code = payload.code.strip().upper()
        if normalized_code != course.code.upper():
            duplicate = (
                db.query(Course)
                .filter(func.upper(Course.code) == normalized_code, Course.id != course.id)
                .first()
            )
            if duplicate:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"A course with code '{normalized_code}' already exists.",
                )
        course.code = normalized_code

    if payload.title is not None:
        course.title = payload.title.strip()
    if payload.description is not None:
        course.description = _normalize_optional_text(payload.description)
    if payload.department is not None:
        course.department = _normalize_optional_text(payload.department)
    if payload.semester is not None:
        course.semester = _normalize_optional_text(payload.semester)
    if payload.academic_year is not None:
        course.academic_year = _normalize_optional_text(payload.academic_year)
    if payload.status is not None:
        course.status = payload.status

    db.commit()
    return serialize_course(get_course_with_relations(db, course.id))


@router.post("/{course_id}/archive", response_model=CourseSummary)
def archive_course(
    course_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CourseSummary:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)
    course.status = "archived"
    db.commit()
    return serialize_course(get_course_with_relations(db, course.id))


# ---------------------------------------------------------------------------
# CLO Management
# ---------------------------------------------------------------------------


@router.get("/{course_id}/clos", response_model=list[CLOResponse])
def list_course_clos(
    course_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CLOResponse]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)
    clos = (
        db.query(CLO)
        .filter(CLO.course_id == course_id)
        .order_by(CLO.order_index, CLO.code)
        .all()
    )
    return [CLOResponse.model_validate(c) for c in clos]


@router.post("/{course_id}/clos", response_model=CLOResponse, status_code=status.HTTP_201_CREATED)
def create_clo(
    course_id: int,
    payload: CLOCreate,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CLOResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    normalized_code = payload.code.strip().upper()
    duplicate = (
        db.query(CLO)
        .filter(CLO.course_id == course_id, func.upper(CLO.code) == normalized_code)
        .first()
    )
    if duplicate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"CLO '{normalized_code}' already exists in this course.",
        )

    _validate_source_document(db, course_id, payload.source_document_id)

    order_index = payload.order_index
    if order_index == 0:
        max_order = (
            db.query(func.max(CLO.order_index)).filter(CLO.course_id == course_id).scalar() or 0
        )
        order_index = max_order + 1

    clo = CLO(
        course_id=course_id,
        code=normalized_code,
        description=payload.description.strip(),
        topic_references=_normalize_optional_text(payload.topic_references),
        bloom_level=_normalize_optional_text(payload.bloom_level),
        source_document_id=payload.source_document_id,
        order_index=order_index,
    )
    db.add(clo)
    db.commit()
    db.refresh(clo)
    return CLOResponse.model_validate(clo)


@router.put("/{course_id}/clos/{clo_id}", response_model=CLOResponse)
def update_clo(
    course_id: int,
    clo_id: int,
    payload: CLOUpdate,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CLOResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    clo = db.query(CLO).filter(CLO.id == clo_id, CLO.course_id == course_id).first()
    if not clo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="CLO not found.")

    if payload.code is not None:
        normalized_code = payload.code.strip().upper()
        if normalized_code != clo.code.upper():
            duplicate = (
                db.query(CLO)
                .filter(
                    CLO.course_id == course_id,
                    func.upper(CLO.code) == normalized_code,
                    CLO.id != clo.id,
                )
                .first()
            )
            if duplicate:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"CLO '{normalized_code}' already exists in this course.",
                )
        clo.code = normalized_code

    if payload.description is not None:
        clo.description = payload.description.strip()
    if payload.topic_references is not None:
        clo.topic_references = _normalize_optional_text(payload.topic_references)
    if payload.bloom_level is not None:
        clo.bloom_level = _normalize_optional_text(payload.bloom_level)
    if payload.order_index is not None:
        clo.order_index = payload.order_index
    if "source_document_id" in payload.model_fields_set:
        _validate_source_document(db, course_id, payload.source_document_id)
        clo.source_document_id = payload.source_document_id

    db.commit()
    db.refresh(clo)
    return CLOResponse.model_validate(clo)


@router.delete("/{course_id}/clos/{clo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_clo(
    course_id: int,
    clo_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> Response:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    clo = db.query(CLO).filter(CLO.id == clo_id, CLO.course_id == course_id).first()
    if not clo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="CLO not found.")

    db.delete(clo)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Student Course Enrollments
# ---------------------------------------------------------------------------


@router.get("/{course_id}/enrollments", response_model=list[EnrollmentSummary])
def list_enrollments(
    course_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> list[EnrollmentSummary]:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    enrollments = (
        db.query(CourseEnrollment)
        .options(joinedload(CourseEnrollment.student))
        .filter(CourseEnrollment.course_id == course_id)
        .order_by(CourseEnrollment.enrolled_at.desc())
        .all()
    )
    return [
        EnrollmentSummary(
            id=e.id,
            course_id=e.course_id,
            student_id=e.student_id,
            student_name=e.student.full_name,
            student_email=e.student.email,
            status=e.status,
            enrolled_at=e.enrolled_at,
        )
        for e in enrollments
    ]


@router.post(
    "/{course_id}/enrollments",
    response_model=EnrollmentSummary,
    status_code=status.HTTP_201_CREATED,
)
def enroll_student(
    course_id: int,
    payload: EnrollmentCreate,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> EnrollmentSummary:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    normalized_email = payload.email.strip().lower()
    student = (
        db.query(User)
        .join(Role, User.role_id == Role.id)
        .filter(
            func.lower(User.email) == normalized_email,
            Role.name == "STUDENT",
            User.is_active.is_(True),
        )
        .first()
    )
    if not student:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active student account found with that email address.",
        )

    existing = (
        db.query(CourseEnrollment)
        .filter(
            CourseEnrollment.course_id == course_id,
            CourseEnrollment.student_id == student.id,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This student is already enrolled in the course.",
        )

    enrollment = CourseEnrollment(
        course_id=course_id,
        student_id=student.id,
        status="active",
    )
    db.add(enrollment)
    db.commit()
    db.refresh(enrollment)

    return EnrollmentSummary(
        id=enrollment.id,
        course_id=enrollment.course_id,
        student_id=student.id,
        student_name=student.full_name,
        student_email=student.email,
        status=enrollment.status,
        enrolled_at=enrollment.enrolled_at,
    )


@router.delete(
    "/{course_id}/enrollments/{enrollment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_enrollment(
    course_id: int,
    enrollment_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> Response:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    enrollment = (
        db.query(CourseEnrollment)
        .filter(
            CourseEnrollment.id == enrollment_id,
            CourseEnrollment.course_id == course_id,
        )
        .first()
    )
    if not enrollment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enrollment not found.")

    db.delete(enrollment)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
