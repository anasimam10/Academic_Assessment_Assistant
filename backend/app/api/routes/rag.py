from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_instructor
from app.api.routes.courses import assert_course_owner, get_course_with_relations
from app.core.config import get_settings
from app.core.database import get_db
from app.models.course import Course
from app.models.document import AcademicDocument
from app.models.user import User
from app.rag.service import (
    _accessible_course_ids,
    diagnose_rag_scope,
    index_document,
    search_documents_with_diagnostics,
)
from app.rag.vector_store import get_vector_store
from app.schemas.rag import (
    CourseIndexResponse,
    DocumentIndexResult,
    RagSearchRequest,
    RagSearchResponse,
    RagStatusResponse,
)

router = APIRouter(tags=["RAG Retrieval"])


@router.get("/rag/status", response_model=RagStatusResponse)
def get_rag_status(
    course_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RagStatusResponse:
    settings = get_settings()
    allowed_courses = _accessible_course_ids(db, current_user)

    if course_id is not None:
        exists = db.query(Course.id).filter(Course.id == course_id).first()
        if not exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found.")
        if course_id not in allowed_courses:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to view RAG status for this course.",
            )
        target_courses = [course_id]
    else:
        target_courses = allowed_courses

    diag, _, storage_ok, storage_err, collection_total = diagnose_rag_scope(
        db=db,
        user=current_user,
        target_courses=target_courses,
    )

    return RagStatusResponse(
        embedding_model=settings.embedding_model_name,
        collection_name=settings.chroma_collection_name,
        total_accessible_documents=diag.accessible_documents,
        extracted_documents=diag.extracted_documents,
        indexed_documents=diag.indexed_documents,
        total_chunks_in_store=diag.permitted_chunks_in_store,
        storage_available=storage_ok,
        storage_error=storage_err,
        collection_total_chunks=collection_total if current_user.role.name == "INSTRUCTOR" else diag.permitted_chunks_in_store,
        unextracted_documents=diag.unextracted_documents,
        unindexed_extracted_documents=diag.unindexed_extracted_documents,
        out_of_sync_documents=diag.out_of_sync_documents,
        diagnostic_code=diag.code,
        diagnostic_message=diag.message,
    )


@router.post("/documents/{document_id}/rag/index", response_model=DocumentIndexResult)
def index_single_document(
    document_id: int,
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> DocumentIndexResult:
    doc = (
        db.query(AcademicDocument)
        .options(joinedload(AcademicDocument.course))
        .filter(AcademicDocument.id == document_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    assert_course_owner(doc.course, current_user)

    if doc.extraction_status != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document must have completed text extraction before indexing.",
        )

    return index_document(db, doc)


@router.post("/courses/{course_id}/rag/index", response_model=CourseIndexResponse)
def index_course_documents(
    course_id: int,
    reindex: bool = Query(default=False),
    current_user: User = Depends(require_instructor),
    db: Session = Depends(get_db),
) -> CourseIndexResponse:
    course = get_course_with_relations(db, course_id)
    assert_course_owner(course, current_user)

    docs = (
        db.query(AcademicDocument)
        .options(joinedload(AcademicDocument.course))
        .filter(AcademicDocument.course_id == course_id)
        .order_by(AcademicDocument.id)
        .all()
    )

    store_counts: dict[int, int] = {}
    try:
        store = get_vector_store()
        ok, _, err = store.health_check()
        if not ok:
            raise RuntimeError(err or "ChromaDB unavailable")
        if docs:
            store_counts = store.get_document_chunk_counts([d.id for d in docs])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"ChromaDB vector storage is unavailable: {exc}",
        ) from exc

    results: list[DocumentIndexResult] = []
    indexed_count = 0
    skipped_count = 0
    failed_count = 0
    total_chunks = 0

    for doc in docs:
        if doc.extraction_status != "completed":
            skipped_count += 1
            results.append(
                DocumentIndexResult(
                    document_id=doc.id,
                    title=doc.title,
                    chunk_count=0,
                    is_indexed=doc.is_indexed,
                    indexed_at=doc.indexed_at,
                    message="Skipped: extraction not completed.",
                )
            )
            continue

        actual_chunks = store_counts.get(doc.id, 0)
        in_sync = doc.is_indexed and actual_chunks > 0 and (doc.chunk_count or 0) == actual_chunks
        if in_sync and not reindex:
            skipped_count += 1
            results.append(
                DocumentIndexResult(
                    document_id=doc.id,
                    title=doc.title,
                    chunk_count=actual_chunks,
                    is_indexed=True,
                    indexed_at=doc.indexed_at,
                    message="Already indexed and in sync with ChromaDB (use reindex=true to rebuild).",
                )
            )
            continue
        try:
            res = index_document(db, doc, vector_store=store)
            results.append(res)
            if res.is_indexed:
                indexed_count += 1
                total_chunks += res.chunk_count
            else:
                skipped_count += 1
        except Exception as exc:
            failed_count += 1
            results.append(
                DocumentIndexResult(
                    document_id=doc.id,
                    title=doc.title,
                    chunk_count=0,
                    is_indexed=False,
                    indexed_at=None,
                    message=f"Indexing failed: {exc}",
                )
            )

    return CourseIndexResponse(
        course_id=course_id,
        indexed_count=indexed_count,
        skipped_count=skipped_count,
        failed_count=failed_count,
        total_chunks_added=total_chunks,
        results=results,
    )


@router.post("/rag/search", response_model=RagSearchResponse)
def rag_search(
    payload: RagSearchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RagSearchResponse:
    settings = get_settings()
    results, diagnostic = search_documents_with_diagnostics(
        db=db,
        user=current_user,
        query=payload.query,
        course_id=payload.course_id,
        top_k=payload.top_k,
        document_type=payload.document_type,
        clo_reference=payload.clo_reference,
    )
    return RagSearchResponse(
        query=payload.query,
        course_id=payload.course_id,
        embedding_model=settings.embedding_model_name,
        result_count=len(results),
        results=results,
        diagnostic=diagnostic,
    )
