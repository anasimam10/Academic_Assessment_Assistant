"""High-level RAG indexing and permission-scoped semantic retrieval service."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models.course import Course
from app.models.document import AcademicDocument
from app.models.enrollment import CourseEnrollment
from app.models.user import User
from app.rag.chunking import chunk_academic_document
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.vector_store import ChromaVectorStore, get_vector_store
from app.schemas.rag import DocumentIndexResult, RagDiagnostic, RagSourceReference

logger = logging.getLogger(__name__)


def _accessible_course_ids(db: Session, user: User) -> list[int]:
    if user.role.name == "INSTRUCTOR":
        rows = db.query(Course.id).filter(Course.instructor_id == user.id).all()
    else:
        rows = (
            db.query(CourseEnrollment.course_id)
            .filter(
                CourseEnrollment.student_id == user.id,
                CourseEnrollment.status == "active",
            )
            .all()
        )
    return [int(r[0]) for r in rows]


def _format_citation(
    course_code: str,
    title: str,
    source_format: str,
    page_number: int | None,
    block_start: int | None,
    block_end: int | None,
    block_types: str | None,
) -> str:
    if source_format == "pdf" and page_number is not None:
        return f"{course_code} · {title} (Page {page_number})"
    if source_format == "docx" and block_start is not None:
        if block_end is not None and block_end != block_start:
            label = f"Blocks {block_start}–{block_end}"
        else:
            label = f"Block {block_start}"
        if block_types:
            return f"{course_code} · {title} ({label}, {block_types})"
        return f"{course_code} · {title} ({label})"
    return f"{course_code} · {title}"


def diagnose_rag_scope(
    db: Session,
    user: User,
    target_courses: list[int],
    vector_store: ChromaVectorStore | None = None,
    *,
    matched_count: int | None = None,
    had_filters: bool = False,
    retrieval_error: str | None = None,
) -> tuple[RagDiagnostic, dict[int, int], bool, str | None, int]:
    """Inspect SQLite document metadata and actual ChromaDB chunks for accurate diagnostics.

    Returns: (diagnostic, store_chunk_counts_by_doc_id, storage_available, storage_error, collection_total_chunks)
    """
    if not target_courses:
        return (
            RagDiagnostic(
                code="no_courses",
                message="You do not have access to any courses yet.",
            ),
            {},
            True,
            None,
            0,
        )

    all_course_docs = (
        db.query(AcademicDocument)
        .filter(AcademicDocument.course_id.in_(target_courses))
        .all()
    )
    if user.role.name == "STUDENT":
        accessible_docs = [d for d in all_course_docs if d.visibility == "course_members"]
        restricted_count = len(all_course_docs) - len(accessible_docs)
    else:
        accessible_docs = all_course_docs
        restricted_count = 0

    extracted_docs = [
        d
        for d in accessible_docs
        if d.extraction_status == "completed" and bool(d.extracted_text and d.extracted_text.strip())
    ]
    unextracted_count = len(accessible_docs) - len(extracted_docs)
    sql_indexed_docs = [d for d in extracted_docs if d.is_indexed]
    unindexed_extracted_count = len(extracted_docs) - len(sql_indexed_docs)

    storage_available = True
    storage_error: str | None = None
    collection_total = 0
    store_counts: dict[int, int] = {}

    try:
        store = vector_store or get_vector_store()
        storage_available, collection_total, storage_error = store.health_check()
        if storage_available and accessible_docs:
            store_counts = store.get_document_chunk_counts([d.id for d in accessible_docs])
    except Exception as exc:
        storage_available = False
        storage_error = f"{type(exc).__name__}: {exc}"
        logger.warning("RAG storage unavailable: %s", storage_error)

    if not storage_available:
        return (
            RagDiagnostic(
                code="storage_unavailable",
                message="ChromaDB vector storage is currently unavailable. Check backend storage configuration and logs.",
                accessible_documents=len(accessible_docs),
                extracted_documents=len(extracted_docs),
                indexed_documents=len(sql_indexed_docs),
                unextracted_documents=unextracted_count,
                unindexed_extracted_documents=unindexed_extracted_count,
                restricted_documents_in_course=restricted_count,
            ),
            store_counts,
            False,
            storage_error,
            collection_total,
        )

    out_of_sync_count = 0
    permitted_chunks = 0
    for d in accessible_docs:
        actual = store_counts.get(d.id, 0)
        if d.is_indexed:
            permitted_chunks += actual
            if actual == 0 or (d.chunk_count or 0) != actual:
                out_of_sync_count += 1
        elif actual > 0:
            # Stale vectors present in ChromaDB while SQLite says not indexed
            out_of_sync_count += 1

    base_kwargs = dict(
        accessible_documents=len(accessible_docs),
        extracted_documents=len(extracted_docs),
        indexed_documents=sum(1 for d in extracted_docs if d.is_indexed and store_counts.get(d.id, 0) > 0),
        permitted_chunks_in_store=permitted_chunks,
        unextracted_documents=unextracted_count,
        unindexed_extracted_documents=unindexed_extracted_count,
        out_of_sync_documents=out_of_sync_count,
        restricted_documents_in_course=restricted_count,
    )

    if retrieval_error:
        return (
            RagDiagnostic(
                code="retrieval_error",
                message=f"RAG retrieval failed: {retrieval_error}",
                **base_kwargs,
            ),
            store_counts,
            True,
            None,
            collection_total,
        )

    if matched_count is not None and matched_count > 0:
        msg = f"Retrieved {matched_count} verified source chunk(s)."
        if unindexed_extracted_count > 0 or out_of_sync_count > 0:
            msg += (
                f" Note: {unindexed_extracted_count} extracted document(s) are not yet indexed"
                f"{f' and {out_of_sync_count} need reindexing' if out_of_sync_count else ''}."
            )
        return (
            RagDiagnostic(code="ok", message=msg, **base_kwargs),
            store_counts,
            True,
            None,
            collection_total,
        )

    if not all_course_docs:
        return (
            RagDiagnostic(
                code="no_documents",
                message="No academic documents have been uploaded for the selected course scope.",
                **base_kwargs,
            ),
            store_counts,
            True,
            None,
            collection_total,
        )

    if not accessible_docs and restricted_count > 0:
        return (
            RagDiagnostic(
                code="permission_filtered",
                message=(
                    f"{restricted_count} document(s) exist in this course, but all are restricted "
                    "to the instructor. Only documents shared with students are searchable."
                ),
                **base_kwargs,
            ),
            store_counts,
            True,
            None,
            collection_total,
        )

    if not extracted_docs:
        return (
            RagDiagnostic(
                code="not_extracted",
                message=(
                    f"{len(accessible_docs)} accessible document(s) found, but none have completed "
                    "text extraction yet."
                ),
                **base_kwargs,
            ),
            store_counts,
            True,
            None,
            collection_total,
        )

    if not sql_indexed_docs:
        return (
            RagDiagnostic(
                code="extracted_not_indexed",
                message=(
                    f"{len(extracted_docs)} extracted document(s) are available but have not been "
                    "indexed into ChromaDB yet."
                ),
                **base_kwargs,
            ),
            store_counts,
            True,
            None,
            collection_total,
        )

    if permitted_chunks == 0:
        return (
            RagDiagnostic(
                code="index_out_of_sync",
                message=(
                    "SQLite marks document(s) as indexed, but ChromaDB contains 0 chunks for them. "
                    "Run Reindex All to restore vector search."
                ),
                **base_kwargs,
            ),
            store_counts,
            True,
            None,
            collection_total,
        )

    if matched_count == 0:
        filter_note = " with your selected document type or CLO filters" if had_filters else ""
        return (
            RagDiagnostic(
                code="no_matching_results",
                message=(
                    f"Searched {permitted_chunks} indexed chunk(s) across {base_kwargs['indexed_documents']} "
                    f"document(s), but no passages matched your query{filter_note}."
                ),
                **base_kwargs,
            ),
            store_counts,
            True,
            None,
            collection_total,
        )

    # Status check when no query has been executed yet.
    msg = (
        f"Ready: {base_kwargs['indexed_documents']} indexed document(s) "
        f"({permitted_chunks} chunks in ChromaDB)."
    )
    if out_of_sync_count > 0:
        msg += f" {out_of_sync_count} document(s) are out of sync with ChromaDB."
    elif unindexed_extracted_count > 0:
        msg += f" {unindexed_extracted_count} extracted document(s) are not yet indexed."
    return (
        RagDiagnostic(code="ok", message=msg, **base_kwargs),
        store_counts,
        True,
        None,
        collection_total,
    )


def index_document(
    db: Session,
    doc: AcademicDocument,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> DocumentIndexResult:
    """Chunk, embed, and upsert one extracted AcademicDocument into ChromaDB."""
    if doc.extraction_status != "completed" or not (doc.extracted_text and doc.extracted_text.strip()):
        return DocumentIndexResult(
            document_id=doc.id,
            title=doc.title,
            chunk_count=0,
            is_indexed=False,
            indexed_at=None,
            message="Skipped: document has no completed extracted text.",
        )

    course = doc.course or db.query(Course).filter(Course.id == doc.course_id).first()
    course_code = course.code if course else f"COURSE-{doc.course_id}"

    settings = get_settings()
    chunks = chunk_academic_document(
        doc,
        course_code=course_code,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    if not chunks:
        return DocumentIndexResult(
            document_id=doc.id,
            title=doc.title,
            chunk_count=0,
            is_indexed=False,
            indexed_at=None,
            message="Skipped: no chunks could be generated from extracted text.",
        )

    provider = embedding_provider or get_embedding_provider()
    store = vector_store or get_vector_store()

    embeddings = provider.embed_texts([c.text for c in chunks])
    store.upsert_document_chunks(doc.id, chunks, embeddings)

    actual_stored = store.count_document_chunks(doc.id)
    now = datetime.now(timezone.utc)
    doc.is_indexed = actual_stored > 0
    doc.chunk_count = actual_stored
    doc.indexed_at = now if actual_stored > 0 else None
    db.commit()
    db.refresh(doc)

    logger.info(
        "RAG indexed document_id=%s course=%s chunks=%d",
        doc.id,
        course_code,
        actual_stored,
    )
    return DocumentIndexResult(
        document_id=doc.id,
        title=doc.title,
        chunk_count=actual_stored,
        is_indexed=doc.is_indexed,
        indexed_at=doc.indexed_at,
        message=f"Indexed {actual_stored} chunk(s) into ChromaDB.",
    )


def delete_document_vectors(
    document_id: int,
    vector_store: ChromaVectorStore | None = None,
) -> None:
    """Best-effort cleanup of ChromaDB vectors when a document is deleted."""
    try:
        store = vector_store or get_vector_store()
        store.delete_document_chunks(document_id)
    except Exception as exc:
        logger.warning("Could not delete vectors for document %s: %s", document_id, exc)


def search_documents_with_diagnostics(
    db: Session,
    user: User,
    query: str,
    course_id: int | None = None,
    top_k: int = 5,
    document_type: str | None = None,
    clo_reference: str | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> tuple[list[RagSourceReference], RagDiagnostic]:
    """Perform permission-scoped semantic retrieval and return structured diagnostics."""
    allowed_courses = _accessible_course_ids(db, user)

    if course_id is not None:
        exists = db.query(Course.id).filter(Course.id == course_id).first()
        if not exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found.")
        if course_id not in allowed_courses:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to search documents in this course.",
            )
        target_courses = [course_id]
    else:
        target_courses = allowed_courses

    had_filters = bool((document_type and document_type.strip()) or (clo_reference and clo_reference.strip()))

    if not target_courses:
        diag, _, _, _, _ = diagnose_rag_scope(db, user, target_courses, vector_store=vector_store)
        return [], diag

    clauses: list[dict] = []
    if len(target_courses) == 1:
        clauses.append({"course_id": target_courses[0]})
    else:
        clauses.append({"course_id": {"$in": target_courses}})

    if user.role.name == "STUDENT":
        clauses.append({"visibility": "course_members"})

    if document_type and document_type.strip():
        clauses.append({"document_type": document_type.strip().lower()})

    where_filter = clauses[0] if len(clauses) == 1 else {"$and": clauses}

    try:
        store = vector_store or get_vector_store()
        ok, _, storage_err = store.health_check()
        if not ok:
            logger.warning("RAG search aborted: storage unavailable (%s)", storage_err)
            diag, _, _, _, _ = diagnose_rag_scope(
                db, user, target_courses, vector_store=store
            )
            return [], diag

        # Short-circuit BEFORE loading/running the local embedding model when no matching chunks exist.
        if store.count_chunks(where=where_filter) == 0:
            diag, _, _, _, _ = diagnose_rag_scope(
                db,
                user,
                target_courses,
                vector_store=store,
                matched_count=0,
                had_filters=had_filters,
            )
            return [], diag

        provider = embedding_provider or get_embedding_provider()
        query_embedding = provider.embed_query(query.strip())
        candidate_k = top_k * 4 if clo_reference else top_k * 2
        matches = store.query(query_embedding=query_embedding, top_k=candidate_k, where=where_filter)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("RAG retrieval error: %s: %s", type(exc).__name__, exc)
        diag, _, _, _, _ = diagnose_rag_scope(
            db,
            user,
            target_courses,
            vector_store=vector_store,
            retrieval_error=f"{type(exc).__name__}",
        )
        return [], diag

    if not matches:
        diag, _, _, _, _ = diagnose_rag_scope(
            db,
            user,
            target_courses,
            vector_store=store,
            matched_count=0,
            had_filters=had_filters,
        )
        return [], diag

    # Defense-in-depth: validate every returned chunk against live SQLite records & permissions.
    doc_ids = {int(m.metadata["document_id"]) for m in matches if "document_id" in m.metadata}
    live_docs = {
        d.id: d
        for d in db.query(AcademicDocument)
        .options(joinedload(AcademicDocument.course))
        .filter(AcademicDocument.id.in_(doc_ids))
        .all()
    }

    clo_filter = clo_reference.strip().lower() if clo_reference and clo_reference.strip() else None
    results: list[RagSourceReference] = []

    for match in matches:
        meta = match.metadata
        doc_id = int(meta.get("document_id", -1))
        live_doc = live_docs.get(doc_id)
        if not live_doc or not live_doc.is_indexed or live_doc.extraction_status != "completed":
            continue
        if live_doc.course_id not in target_courses:
            continue
        if user.role.name == "STUDENT" and live_doc.visibility != "course_members":
            continue
        if clo_filter:
            doc_clo = (live_doc.clo_reference or "").lower()
            if clo_filter not in doc_clo:
                continue

        source_format = str(meta.get("source_format", "docx"))
        page_num = int(meta["page_number"]) if source_format == "pdf" and "page_number" in meta else None
        block_start = int(meta["block_order_start"]) if "block_order_start" in meta else None
        block_end = int(meta["block_order_end"]) if "block_order_end" in meta else None
        block_types = str(meta["block_types"]) if "block_types" in meta else None
        course_code = live_doc.course.code if live_doc.course else str(meta.get("course_code", ""))

        citation = _format_citation(
            course_code=course_code,
            title=live_doc.title,
            source_format=source_format,
            page_number=page_num,
            block_start=block_start,
            block_end=block_end,
            block_types=block_types,
        )

        results.append(
            RagSourceReference(
                chunk_id=match.chunk_id,
                course_id=live_doc.course_id,
                course_code=course_code,
                document_id=live_doc.id,
                document_title=live_doc.title,
                file_name=live_doc.file_name,
                document_type=live_doc.document_type,
                visibility=live_doc.visibility,
                clo_reference=live_doc.clo_reference,
                source_format=source_format,
                chunk_index=int(meta.get("chunk_index", 0)),
                page_number=page_num,
                block_order_start=block_start,
                block_order_end=block_end,
                block_types=block_types,
                citation=citation,
                similarity_score=match.similarity_score,
                text=match.text,
            )
        )
        if len(results) >= top_k:
            break

    diag, _, _, _, _ = diagnose_rag_scope(
        db,
        user,
        target_courses,
        vector_store=store,
        matched_count=len(results),
        had_filters=had_filters,
    )
    return results, diag


def search_documents(
    db: Session,
    user: User,
    query: str,
    course_id: int | None = None,
    top_k: int = 5,
    document_type: str | None = None,
    clo_reference: str | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> list[RagSourceReference]:
    """Perform permission-scoped semantic retrieval with exact PDF/DOCX source references."""
    results, _ = search_documents_with_diagnostics(
        db=db,
        user=user,
        query=query,
        course_id=course_id,
        top_k=top_k,
        document_type=document_type,
        clo_reference=clo_reference,
        embedding_provider=embedding_provider,
        vector_store=vector_store,
    )
    return results
