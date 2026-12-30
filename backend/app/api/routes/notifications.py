"""Authenticated REST endpoints for persistent in-app student notifications."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import NotificationItem, NotificationListResponse

router = APIRouter(prefix="/notifications", tags=["Notifications"])


def _serialize(n: Notification) -> NotificationItem:
    return NotificationItem(
        id=n.id,
        course_id=n.course_id,
        course_code=n.course.code if n.course else None,
        course_title=n.course.title if n.course else None,
        assignment_id=n.assignment_id,
        assignment_title=n.assignment.title if n.assignment else None,
        assignment_source_type=n.assignment.source_type if n.assignment else None,
        type=n.type,
        title=n.title,
        message=n.message,
        due_date=n.due_date,
        is_read=n.is_read,
        created_at=n.created_at,
        read_at=n.read_at,
    )


@router.get("", response_model=NotificationListResponse)
def list_my_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    rows = (
        db.query(Notification)
        .options(
            joinedload(Notification.course),
            joinedload(Notification.assignment),
        )
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .all()
    )
    unread_count = sum(1 for r in rows if not r.is_read)
    return NotificationListResponse(
        unread_count=unread_count,
        total_count=len(rows),
        notifications=[_serialize(r) for r in rows],
    )


@router.patch("/{notification_id}/read", response_model=NotificationItem)
def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationItem:
    row = (
        db.query(Notification)
        .options(
            joinedload(Notification.course),
            joinedload(Notification.assignment),
        )
        .filter(Notification.id == notification_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    if row.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    if not row.is_read:
        row.is_read = True
        row.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)

    return _serialize(row)


@router.post("/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    updated = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .update({"is_read": True, "read_at": now}, synchronize_session=False)
    )
    db.commit()
    return {"marked_read": int(updated)}
