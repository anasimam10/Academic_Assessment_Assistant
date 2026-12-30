"""Persistent in-app notification helpers for assignment publication events."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.assessment import Assignment
from app.models.course import Course
from app.models.enrollment import CourseEnrollment
from app.models.notification import Notification

logger = logging.getLogger(__name__)


def _format_due_date(due_date: str | None) -> str | None:
    if not due_date or not due_date.strip():
        return None
    raw = due_date.strip()
    try:
        dt = datetime.fromisoformat(raw[:10])
        return dt.strftime("%d %B %Y")
    except ValueError:
        return raw


def notify_course_students_assignment_published(
    db: Session,
    assignment: Assignment,
    course: Course,
) -> int:
    """Create persistent notifications for actively enrolled students ONCE per assignment publication.

    Guards against duplicates both in Python and via the DB UniqueConstraint
    (user_id, assignment_id, type). Editing or re-saving an already-published assignment
    will never trigger duplicate notifications.
    """
    enrollments = (
        db.query(CourseEnrollment.student_id)
        .filter(
            CourseEnrollment.course_id == course.id,
            CourseEnrollment.status == "active",
        )
        .distinct()
        .all()
    )
    student_ids = [int(row[0]) for row in enrollments]
    if not student_ids:
        return 0

    existing_rows = (
        db.query(Notification.user_id)
        .filter(
            Notification.assignment_id == assignment.id,
            Notification.type == "assignment_published",
            Notification.user_id.in_(student_ids),
        )
        .all()
    )
    already_notified = {int(row[0]) for row in existing_rows}

    due_label = _format_due_date(assignment.due_date)
    due_suffix = f" Due Date: {due_label}." if due_label else ""
    message = (
        f"{assignment.title} has been published for {course.code} — {course.title}."
        f"{due_suffix}"
    )

    created = 0
    for sid in student_ids:
        if sid in already_notified:
            continue
        db.add(
            Notification(
                user_id=sid,
                course_id=course.id,
                assignment_id=assignment.id,
                type="assignment_published",
                title="New Assignment Published",
                message=message,
                due_date=assignment.due_date,
                is_read=False,
                created_at=datetime.now(timezone.utc),
            )
        )
        created += 1

    if created:
        logger.info(
            "Created %d publication notification(s) for assignment_id=%s course=%s",
            created,
            assignment.id,
            course.code,
        )
    return created


def notify_student_grade_released(
    db: Session,
    student_id: int,
    assignment: Assignment,
    course: Course,
    final_total: float,
    final_max: float,
    final_pct: float,
) -> bool:
    """Create (or update if already present) the single grade_released notification for a student."""
    existing = (
        db.query(Notification)
        .filter(
            Notification.user_id == student_id,
            Notification.assignment_id == assignment.id,
            Notification.type == "grade_released",
        )
        .first()
    )
    message = (
        f"Your final grade for {assignment.title} ({course.code}) has been released: "
        f"{final_total:g}/{final_max:g} ({final_pct:g}%)."
    )
    if existing:
        existing.message = message
        existing.is_read = False
        existing.read_at = None
        existing.created_at = datetime.now(timezone.utc)
        return False

    db.add(
        Notification(
            user_id=student_id,
            course_id=course.id,
            assignment_id=assignment.id,
            type="grade_released",
            title="Assignment Grade Released",
            message=message,
            due_date=assignment.due_date,
            is_read=False,
            created_at=datetime.now(timezone.utc),
        )
    )
    return True
