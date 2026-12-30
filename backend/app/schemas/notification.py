from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    course_code: str | None = None
    course_title: str | None = None
    assignment_id: int
    assignment_title: str | None = None
    assignment_source_type: str | None = None
    type: str
    title: str
    message: str
    due_date: str | None = None
    is_read: bool
    created_at: datetime
    read_at: datetime | None = None


class NotificationListResponse(BaseModel):
    unread_count: int
    total_count: int
    notifications: list[NotificationItem]
