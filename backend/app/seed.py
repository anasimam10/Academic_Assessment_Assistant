"""Idempotent development database seed script.

Usage (from backend/ directory):
    python -m app.seed

Demo accounts created for local academic demonstrations only.
Passwords can be overridden via SEED_INSTRUCTOR_PASSWORD / SEED_STUDENT_PASSWORD.
All passwords are stored as salted bcrypt hashes.
"""

import os

from sqlalchemy.orm import Session

from app.core.database import SessionLocal, init_db
from app.core.security import hash_password
from app.models.clo import CLO
from app.models.course import Course
from app.models.document import AcademicDocument
from app.models.enrollment import CourseEnrollment
from app.models.role import Role
from app.models.user import User


def get_or_create_role(db: Session, name: str, description: str) -> Role:
    role = db.query(Role).filter(Role.name == name).first()
    if role:
        return role
    role = Role(name=name, description=description)
    db.add(role)
    db.flush()
    return role


def get_or_create_user(
    db: Session,
    email: str,
    full_name: str,
    password: str,
    role: Role,
) -> User:
    normalized = email.strip().lower()
    user = db.query(User).filter(User.email == normalized).first()
    if user:
        return user
    user = User(
        full_name=full_name,
        email=normalized,
        password_hash=hash_password(password),
        role_id=role.id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def seed_database(db: Session | None = None) -> dict[str, str]:
    """Initialize tables and populate foundational demo records idempotently."""
    init_db()
    owns_session = db is None
    session = db or SessionLocal()

    instructor_email = os.getenv("SEED_INSTRUCTOR_EMAIL", "instructor@university.edu")
    instructor_password = os.getenv("SEED_INSTRUCTOR_PASSWORD", "Instructor123!")
    student_email = os.getenv("SEED_STUDENT_EMAIL", "student@university.edu")
    student_password = os.getenv("SEED_STUDENT_PASSWORD", "Student123!")

    try:
        instructor_role = get_or_create_role(
            session, "INSTRUCTOR", "Course instructor with assessment authoring privileges."
        )
        student_role = get_or_create_role(
            session, "STUDENT", "Student enrolled in courses for practice and review."
        )

        instructor = get_or_create_user(
            session,
            email=instructor_email,
            full_name="Dr. Ayesha Khan",
            password=instructor_password,
            role=instructor_role,
        )
        student = get_or_create_user(
            session,
            email=student_email,
            full_name="Ali Raza",
            password=student_password,
            role=student_role,
        )

        course = session.query(Course).filter(Course.code == "CS-301").first()
        if not course:
            course = Course(
                code="CS-301",
                title="Software Engineering Fundamentals",
                description="Requirements engineering, architecture design, testing strategies, and project quality.",
                department="Computer Science",
                semester="Fall 2026",
                academic_year="2026-2027",
                status="active",
                instructor_id=instructor.id,
            )
            session.add(course)
            session.flush()

        course_2 = session.query(Course).filter(Course.code == "CS-314").first()
        if not course_2:
            course_2 = Course(
                code="CS-314",
                title="Database Management Systems",
                description="Relational modeling, SQL optimization, normalization, and transaction management.",
                department="Computer Science",
                semester="Fall 2026",
                academic_year="2026-2027",
                status="active",
                instructor_id=instructor.id,
            )
            session.add(course_2)
            session.flush()

        if not course.department:
            course.department = "Computer Science"
        if not course.academic_year:
            course.academic_year = "2026-2027"
        if not course_2.department:
            course_2.department = "Computer Science"
        if not course_2.academic_year:
            course_2.academic_year = "2026-2027"

        for c in (course, course_2):
            existing_enrollment = (
                session.query(CourseEnrollment)
                .filter(
                    CourseEnrollment.course_id == c.id,
                    CourseEnrollment.student_id == student.id,
                )
                .first()
            )
            if not existing_enrollment:
                session.add(CourseEnrollment(course_id=c.id, student_id=student.id))

        sample_docs = [
            (
                course,
                "CS-301 Course Outline",
                "course_outline",
                "cs301_course_outline_placeholder.pdf",
                "course_members",
            ),
            (
                course_2,
                "CS-314 Course Outline",
                "course_outline",
                "cs314_course_outline_placeholder.pdf",
                "course_members",
            ),
        ]
        doc_map: dict[str, AcademicDocument] = {}
        for target_course, title, doc_type, filename, visibility in sample_docs:
            doc = (
                session.query(AcademicDocument)
                .filter(
                    AcademicDocument.course_id == target_course.id,
                    AcademicDocument.title == title,
                )
                .first()
            )
            if not doc:
                doc = AcademicDocument(
                    course_id=target_course.id,
                    uploaded_by_id=instructor.id,
                    title=title,
                    document_type=doc_type,
                    file_name=filename,
                    file_path=f"uploads/{filename}",
                    mime_type="application/pdf",
                    file_size_bytes=0,
                    page_count=None,
                    clo_reference="CLO-1, CLO-2, CLO-3",
                    visibility=visibility,
                    is_indexed=False,
                )
                session.add(doc)
                session.flush()
            doc_map[target_course.code] = doc

        sample_clos = [
            (course, "CLO-1", "Elicit, specify, and validate functional and non-functional software requirements.", "Apply", 1),
            (course, "CLO-2", "Design modular software architectures using standard design principles and patterns.", "Analyze", 2),
            (course, "CLO-3", "Construct structured unit and integration test plans aligned with system requirements.", "Evaluate", 3),
            (course_2, "CLO-1", "Model real-world data domains using entity-relationship diagrams and relational schemas.", "Apply", 1),
            (course_2, "CLO-2", "Apply normalization theory to eliminate redundancy and update anomalies.", "Analyze", 2),
        ]
        for target_course, code, description, bloom, order_idx in sample_clos:
            exists = (
                session.query(CLO)
                .filter(CLO.course_id == target_course.id, CLO.code == code)
                .first()
            )
            if not exists:
                session.add(
                    CLO(
                        course_id=target_course.id,
                        code=code,
                        description=description,
                        bloom_level=bloom,
                        source_document_id=doc_map[target_course.code].id,
                        order_index=order_idx,
                    )
                )

        session.commit()
        return {
            "instructor_email": instructor_email,
            "student_email": student_email,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":
    import json
    from app.models.assessment import Assignment

    result = seed_database()

    # Backfill demo topic references and one published showcase assignment
    # exclusively in the CLI dev seed (never inside unit-test fixtures calling seed_database()).
    with SessionLocal() as session:
        topic_map = {
            ("CS-301", "CLO-1"): "Unit 1: Requirements Elicitation & SRS Specification",
            ("CS-301", "CLO-2"): "Unit 2: Modular Architecture & Design Patterns",
            ("CS-301", "CLO-3"): "Unit 3: Unit, Integration & System Testing",
            ("CS-314", "CLO-1"): "Unit 1: ER Modeling & Relational Schemas",
            ("CS-314", "CLO-2"): "Unit 2: 1NF, 2NF, 3NF & BCNF Normalization",
        }
        for (course_code, clo_code), topics in topic_map.items():
            course = session.query(Course).filter(Course.code == course_code).first()
            if not course:
                continue
            clo = (
                session.query(CLO)
                .filter(CLO.course_id == course.id, CLO.code == clo_code)
                .first()
            )
            if clo and not clo.topic_references:
                clo.topic_references = topics

        cs314 = session.query(Course).filter(Course.code == "CS-314").first()
        instr = (
            session.query(User)
            .filter(User.email == result["instructor_email"].strip().lower())
            .first()
        )
        if cs314 and instr:
            demo_title = "DBMS Schema Design & Normalization Assignment"
            exists = (
                session.query(Assignment)
                .filter(Assignment.course_id == cs314.id, Assignment.title == demo_title)
                .first()
            )
            if not exists:
                session.add(
                    Assignment(
                        course_id=cs314.id,
                        created_by_id=instr.id,
                        title=demo_title,
                        instructions=(
                            "Design a relational database schema for a university library system. "
                            "Deliverables: (1) Complete ER diagram with entities, attributes, primary/foreign keys, "
                            "and cardinalities; (2) Relational schema conversion; (3) Step-by-step functional "
                            "dependency analysis and normalization up to BCNF; (4) Three sample SQL queries "
                            "demonstrating joins and aggregations."
                        ),
                        total_marks=20.0,
                        due_date="2027-01-25",
                        status="published",
                        rubric_criteria_json=json.dumps(
                            [
                                {
                                    "id": "C1",
                                    "criterion": "ER Diagram & Schema Accuracy",
                                    "description": "Entities, relationships, keys, and cardinality constraints are correctly modeled.",
                                    "clo_code": "CLO-1",
                                    "max_marks": 10.0,
                                    "levels": {
                                        "excellent": "All entities, weak entities, keys, and cardinalities are complete and accurate.",
                                        "good": "Minor notation or cardinality issues that do not break schema integrity.",
                                        "satisfactory": "Core entities present but missing some constraints or keys.",
                                        "needs_improvement": "Incomplete or structurally inconsistent ER model.",
                                    },
                                },
                                {
                                    "id": "C2",
                                    "criterion": "Normalization & BCNF Proof",
                                    "description": "Functional dependencies listed clearly with step-by-step decomposition to BCNF.",
                                    "clo_code": "CLO-2",
                                    "max_marks": 10.0,
                                    "levels": {
                                        "excellent": "All FDs and candidate keys justified; lossless BCNF decomposition demonstrated.",
                                        "good": "Correct normalization with minor explanation gaps.",
                                        "satisfactory": "Reaches 3NF but lacks full BCNF verification.",
                                        "needs_improvement": "Missing functional dependencies or incorrect decomposition.",
                                    },
                                },
                            ]
                        ),
                    )
                )
        session.commit()

    print("Database initialized and demo data seeded successfully.")
    print(f"  Instructor account: {result['instructor_email']}")
    print(f"  Student account:    {result['student_email']}")
