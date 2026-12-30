from datetime import datetime

from pydantic import BaseModel, Field


class RagDiagnostic(BaseModel):
    """Structured diagnostic explaining RAG retrieval outcomes without leaking private docs."""

    code: str  # ok | no_courses | no_documents | not_extracted | extracted_not_indexed | index_out_of_sync | permission_filtered | storage_unavailable | no_matching_results | retrieval_error
    message: str
    accessible_documents: int = 0
    extracted_documents: int = 0
    indexed_documents: int = 0
    permitted_chunks_in_store: int = 0
    unextracted_documents: int = 0
    unindexed_extracted_documents: int = 0
    out_of_sync_documents: int = 0
    restricted_documents_in_course: int = 0


class RagStatusResponse(BaseModel):
    embedding_model: str
    collection_name: str
    total_accessible_documents: int
    extracted_documents: int
    indexed_documents: int
    total_chunks_in_store: int
    storage_available: bool = True
    storage_error: str | None = None
    collection_total_chunks: int = 0
    unextracted_documents: int = 0
    unindexed_extracted_documents: int = 0
    out_of_sync_documents: int = 0
    diagnostic_code: str = "ok"
    diagnostic_message: str = ""


class DocumentIndexResult(BaseModel):
    document_id: int
    title: str
    chunk_count: int
    is_indexed: bool
    indexed_at: datetime | None = None
    message: str


class CourseIndexResponse(BaseModel):
    course_id: int
    indexed_count: int
    skipped_count: int
    failed_count: int
    total_chunks_added: int
    results: list[DocumentIndexResult]


class RagSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    course_id: int | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    document_type: str | None = None
    clo_reference: str | None = None


class RagSourceReference(BaseModel):
    chunk_id: str
    course_id: int
    course_code: str
    document_id: int
    document_title: str
    file_name: str
    document_type: str
    visibility: str
    clo_reference: str | None = None
    source_format: str
    chunk_index: int
    # Exact PDF page number when format == "pdf"; None for DOCX (never fabricated).
    page_number: int | None = None
    # Ordered body block range for DOCX documents.
    block_order_start: int | None = None
    block_order_end: int | None = None
    block_types: str | None = None
    citation: str
    similarity_score: float
    text: str


class RagSearchResponse(BaseModel):
    query: str
    course_id: int | None = None
    embedding_model: str
    result_count: int
    results: list[RagSourceReference]
    diagnostic: RagDiagnostic | None = None
