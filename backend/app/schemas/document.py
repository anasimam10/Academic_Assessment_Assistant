from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

DOCUMENT_TYPES = {
    "course_outline",
    "lecture_notes",
    "reference_material",
    "assignment_instructions",
    "exam_guidelines",
    "marking_scheme",
    "assignment_rubric",
    "exam_paper",
}

VISIBILITY_OPTIONS = {"instructor_only", "course_members"}


class DocumentSummary(BaseModel):
    """Document metadata safe to return to clients (never exposes internal disk path)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    course_code: str | None = None
    title: str
    document_type: str
    file_name: str
    mime_type: str | None = None
    file_size_bytes: int | None = None
    page_count: int | None = None
    clo_reference: str | None = None
    visibility: str
    extraction_status: str
    extraction_error: str | None = None
    is_indexed: bool
    chunk_count: int = 0
    store_chunk_count: int | None = None
    index_in_sync: bool = True
    indexed_at: datetime | None = None
    has_extracted_text: bool = False
    created_at: datetime
    updated_at: datetime | None = None


class DocumentDetail(DocumentSummary):
    uploaded_by_name: str | None = None
    extracted_text: str | None = None
    extracted_content: dict[str, Any] | None = None


class DocumentUploadResponse(BaseModel):
    message: str
    extraction_message: str
    indexing_message: str | None = None
    document: DocumentSummary
