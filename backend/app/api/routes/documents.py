import json
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_instructor
from app.api.routes.courses import assert_course_access, assert_course_owner, get_course_with_relations
from app.core.config import get_settings
from app.core.database import get_db
from app.models.course import Course
from app.models.document import AcademicDocument
from app.models.user import User
from app.rag.service import delete_document_vectors, index_document
from app.rag.vector_store import get_vector_store
from app.schemas.document import (
    DOCUMENT_TYPES,
    VISIBILITY_OPTIONS,
    DocumentDetail,
    DocumentSummary,
    DocumentUploadResponse,
)
from app.services.document_extraction import (
    DocumentExtractionError,
    DocumentValidationError,
    extract_document,
    validate_file_extension,
)

router = APIRouter(tags=["Documents"])

_CHUNK_SIZE = 1024 * 1024  # 1 MB


def _uploads_root() -> Path:
    root = (get_settings().resolved_storage_dir / "uploads").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _sanitize_original_filename(filename: str | None) -> str:
    raw = (filename or "document").replace("\\", "/")
    base = Path(raw).name.strip()
    cleaned = re.sub(r"[^\w.\- ()]+", "_", base)
    return cleaned[:200] or "document"


def _resolve_safe_document_path(relative_path: str) -> Path:
    """Resolve stored relative path strictly inside storage/uploads/ to prevent traversal."""
    storage_root = get_settings().resolved_storage_dir.resolve()
    uploads_root = _uploads_root()
    candidate = (storage_root / relative_path).resolve()
    if not candidate.is_relative_to(uploads_root):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid document storage reference.",
        )
    return candidate


def _serialize_summary(
    doc: AcademicDocument,
    store_counts: dict[int, int] | None = None,
) -> DocumentSummary:
    actual_chunks = store_counts.get(doc.id, 0) if store_counts is not None else None
    if actual_chunks is not None:
        if doc.is_indexed:
            in_sync = actual_chunks > 0 and (doc.chunk_count or 0) == actual_chunks
        else:
            in_sync = actual_chunks == 0
    else:
        in_sync = True

    return DocumentSummary(
        id=doc.id,
        course_id=doc.course_id,
        course_code=doc.course.code if doc.course else None,
        title=doc.title,
        document_type=doc.document_type,
        file_name=doc.file_name,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        clo_reference=doc.clo_reference,
        visibility=doc.visibility,
        extraction_status=doc.extraction_status,
        extraction_error=doc.extraction_error,
        is_indexed=doc.is_indexed,
        chunk_count=doc.chunk_count or 0,
        store_chunk_count=actual_chunks,
        index_in_sync=in_sync,
        indexed_at=doc.indexed_at,
        has_extracted_text=bool(doc.extracted_text and doc.extracted_text.strip()),
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _get_authorized_document(db: Session, document_id: int, user: User) -> AcademicDocument:
    doc = (
        db.query(AcademicDocument)
        .options(
            joinedload(AcademicDocument.course),
            joinedload(AcademicDocument.uploaded_by),
        )
        .filter(AcademicDocument.id == document_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    assert_course_access(db, doc.course, user)
    if user.role.name == "STUDENT" and doc.visibility != "course_members":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This document is restricted to the course instructor.",
        )
    return doc


@router.get("/courses/{course_id}/documents", response_model=list[DocumentSummary])
def list_course_documents(
    course_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DocumentSummary]:
    course = get_course_with_relations(db, course_id)
    assert_course_access(db, course, current_user)

    query = (
        db.query(AcademicDocument)
        .options(joinedload(AcademicDocument.course))
        .filter(AcademicDocument.course_id == course_id)
    )
    if current_user.role.name == "STUDENT":
        query = query.filter(AcademicDocument.visibility == "course_members")

    docs = query.order_by(AcademicDocument.created_at.desc()).all()
    store_counts: dict[int, int] | None = None
    if docs:
        try:
            store = get_vector_store()
            ok, _, _ = store.health_check()
            if ok:
                store_counts = store.get_document_chunk_counts([d.id for d in docs])
        except Exception:
            store_counts = None
    return [_serialize_summary(d, store_counts=store_counts) for d in docs]


@router.post(
    "/courses/{course_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_course_document(
    course_id: int,
    title: str = Form(..., min_length=2, max_length=200),
    document_type: str = Form(...),
    visibility: str = Form("course_members"),
    clo_reference: str | None = Form(None),
    auto_index: bool = Form(False),
    file: UploadFile = File(...),
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> DocumentUploadResponse:
    course: Course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    clean_type = document_type.strip().lower()
    if clean_type not in DOCUMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid document type. Allowed values: {', '.join(sorted(DOCUMENT_TYPES))}.",
        )

    clean_visibility = visibility.strip().lower()
    if clean_visibility not in VISIBILITY_OPTIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid visibility. Choose 'instructor_only' or 'course_members'.",
        )

    original_filename = _sanitize_original_filename(file.filename)
    try:
        extension, canonical_mime = validate_file_extension(original_filename)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    settings = get_settings()
    max_bytes = settings.max_upload_size_bytes
    uploads_root = _uploads_root()

    server_filename = f"{uuid.uuid4().hex}{extension}"
    destination = (uploads_root / server_filename).resolve()
    if not destination.is_relative_to(uploads_root):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid destination filename.",
        )

    bytes_written = 0
    try:
        with destination.open("xb") as out:
            while True:
                chunk = await file.read(_CHUNK_SIZE)
                if not chunk:
                    break
                bytes_written += len(chunk)
                if bytes_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds the maximum upload limit of {max_bytes // (1024 * 1024)} MB.",
                    )
                out.write(chunk)

        if bytes_written == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )

        extraction = extract_document(destination, extension)

        doc = AcademicDocument(
            course_id=course.id,
            uploaded_by_id=current_user.id,
            title=title.strip(),
            document_type=clean_type,
            file_name=original_filename,
            file_path=f"uploads/{server_filename}",
            mime_type=extraction.mime_type or canonical_mime,
            file_size_bytes=bytes_written,
            page_count=extraction.page_count,
            clo_reference=(clo_reference.strip() or None) if clo_reference else None,
            visibility=clean_visibility,
            extraction_status="completed",
            extraction_error=None,
            extracted_text=extraction.extracted_text,
            extracted_content_json=json.dumps(extraction.structured_content, ensure_ascii=False),
            is_indexed=False,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        doc.course = course

        indexing_message: str | None = None
        store_counts: dict[int, int] | None = None
        if auto_index:
            try:
                idx_res = index_document(db, doc)
                indexing_message = idx_res.message
                store_counts = {doc.id: idx_res.chunk_count}
            except Exception as idx_exc:
                indexing_message = f"RAG indexing failed (you can retry from Academic Documents): {idx_exc}"
                store_counts = {doc.id: 0}

        return DocumentUploadResponse(
            message="Document uploaded successfully.",
            extraction_message="Text extraction completed.",
            indexing_message=indexing_message,
            document=_serialize_summary(doc, store_counts=store_counts),
        )
    except HTTPException:
        db.rollback()
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise
    except DocumentValidationError as exc:
        db.rollback()
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DocumentExtractionError as exc:
        db.rollback()
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Text extraction failed: {exc}",
        ) from exc
    except Exception as exc:
        db.rollback()
        if destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save and process the uploaded document.",
        ) from exc
    finally:
        await file.close()


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document_detail(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetail:
    doc = _get_authorized_document(db, document_id, current_user)
    summary = _serialize_summary(doc)
    parsed_content = None
    if doc.extracted_content_json:
        try:
            parsed_content = json.loads(doc.extracted_content_json)
        except json.JSONDecodeError:
            parsed_content = None

    return DocumentDetail(
        **summary.model_dump(),
        uploaded_by_name=doc.uploaded_by.full_name if doc.uploaded_by else None,
        extracted_text=doc.extracted_text,
        extracted_content=parsed_content,
    )


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    doc = _get_authorized_document(db, document_id, current_user)
    file_path = _resolve_safe_document_path(doc.file_path)
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document file is not available on disk.",
        )
    safe_download_name = _sanitize_original_filename(doc.file_name)
    return FileResponse(
        path=str(file_path),
        media_type=doc.mime_type or "application/octet-stream",
        filename=safe_download_name,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> Response:
    doc = (
        db.query(AcademicDocument)
        .options(joinedload(AcademicDocument.course))
        .filter(AcademicDocument.id == document_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    assert_course_owner(doc.course, current_user)

    file_path = _resolve_safe_document_path(doc.file_path)
    doc_id = doc.id
    db.delete(doc)
    db.commit()

    delete_document_vectors(doc_id)

    if file_path.exists() and file_path.is_file():
        file_path.unlink(missing_ok=True)

    return Response(status_code=status.HTTP_204_NO_CONTENT)
