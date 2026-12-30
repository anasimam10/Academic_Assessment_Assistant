"""Document chunking preserving PDF page numbers and DOCX body block order."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from app.models.document import AcademicDocument


@dataclass
class DocumentChunk:
    chunk_id: str
    text: str
    metadata: dict[str, str | int | float | bool]


def _split_text_with_overlap(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Split text cleanly along paragraph/sentence/word boundaries with character overlap."""
    cleaned = re.sub(r"\r\n?", "\n", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total_len = len(cleaned)
    safe_overlap = min(chunk_overlap, max(0, chunk_size // 3))

    while start < total_len:
        end = min(start + chunk_size, total_len)
        if end < total_len:
            # Prefer splitting on paragraph, newline, sentence, or whitespace boundary
            window = cleaned[start:end]
            split_at = -1
            for sep in ("\n\n", "\n", ". ", "; ", " "):
                pos = window.rfind(sep)
                if pos >= int(chunk_size * 0.45):
                    split_at = pos + len(sep)
                    break
            if split_at != -1:
                end = start + split_at

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total_len:
            break
        next_start = max(start + 1, end - safe_overlap)
        # Advance to next word boundary when stepping back for overlap
        if next_start < total_len and cleaned[next_start - 1].isalnum():
            space_pos = cleaned.find(" ", next_start, end)
            if space_pos != -1:
                next_start = space_pos + 1
        start = next_start

    return chunks


def _base_metadata(doc: AcademicDocument, course_code: str, source_format: str) -> dict[str, Any]:
    return {
        "course_id": int(doc.course_id),
        "course_code": course_code,
        "document_id": int(doc.id),
        "document_title": doc.title,
        "file_name": doc.file_name,
        "document_type": doc.document_type,
        "visibility": doc.visibility,
        "uploaded_by_id": int(doc.uploaded_by_id),
        "clo_reference": (doc.clo_reference or "").strip(),
        "source_format": source_format,
    }


def chunk_academic_document(
    doc: AcademicDocument,
    course_code: str,
    chunk_size: int = 750,
    chunk_overlap: int = 120,
) -> list[DocumentChunk]:
    """Convert an extracted AcademicDocument into metadata-rich RAG chunks."""
    if doc.extraction_status != "completed":
        return []

    parsed: dict[str, Any] | None = None
    if doc.extracted_content_json:
        try:
            parsed = json.loads(doc.extracted_content_json)
        except json.JSONDecodeError:
            parsed = None

    chunks: list[DocumentChunk] = []
    chunk_idx = 0

    if parsed and parsed.get("format") == "pdf" and isinstance(parsed.get("pages"), list):
        base_meta = _base_metadata(doc, course_code, "pdf")
        for page in parsed["pages"]:
            page_num = int(page.get("page_number", 0))
            page_text = (page.get("text") or "").strip()
            if not page_text or page_num <= 0:
                continue
            for piece in _split_text_with_overlap(page_text, chunk_size, chunk_overlap):
                meta = {
                    **base_meta,
                    "chunk_index": chunk_idx,
                    "page_number": page_num,
                }
                chunks.append(
                    DocumentChunk(
                        chunk_id=f"doc_{doc.id}_chunk_{chunk_idx}",
                        text=piece,
                        metadata=meta,
                    )
                )
                chunk_idx += 1
        return chunks

    if parsed and parsed.get("format") == "docx" and isinstance(parsed.get("blocks"), list):
        base_meta = _base_metadata(doc, course_code, "docx")
        # Group ordered paragraphs/tables into chunks without fabricating page numbers.
        buffer_parts: list[str] = []
        buffer_len = 0
        order_start: int | None = None
        order_end: int | None = None
        block_types: list[str] = []

        def flush_buffer() -> None:
            nonlocal buffer_parts, buffer_len, order_start, order_end, block_types, chunk_idx
            combined = "\n\n".join(buffer_parts).strip()
            if combined and order_start is not None and order_end is not None:
                unique_types = ",".join(dict.fromkeys(block_types))
                for piece in _split_text_with_overlap(combined, chunk_size, chunk_overlap):
                    meta = {
                        **base_meta,
                        "chunk_index": chunk_idx,
                        "block_order_start": int(order_start),
                        "block_order_end": int(order_end),
                        "block_types": unique_types,
                    }
                    chunks.append(
                        DocumentChunk(
                            chunk_id=f"doc_{doc.id}_chunk_{chunk_idx}",
                            text=piece,
                            metadata=meta,
                        )
                    )
                    chunk_idx += 1
            buffer_parts = []
            buffer_len = 0
            order_start = None
            order_end = None
            block_types = []

        for block in parsed["blocks"]:
            b_order = int(block.get("order", 0))
            b_type = str(block.get("type", "paragraph"))
            b_text = (block.get("text") or "").strip()
            if not b_text:
                continue
            formatted = f"[Table]\n{b_text}" if b_type == "table" else b_text
            if buffer_parts and buffer_len + len(formatted) + 2 > chunk_size:
                flush_buffer()
            if order_start is None:
                order_start = b_order
            order_end = b_order
            block_types.append(b_type)
            buffer_parts.append(formatted)
            buffer_len += len(formatted) + 2

        flush_buffer()
        return chunks

    # Fallback when only plain extracted_text is available.
    raw_text = (doc.extracted_text or "").strip()
    if not raw_text:
        return []

    source_format = "pdf" if doc.file_name.lower().endswith(".pdf") else "docx"
    base_meta = _base_metadata(doc, course_code, source_format)
    for piece in _split_text_with_overlap(raw_text, chunk_size, chunk_overlap):
        chunks.append(
            DocumentChunk(
                chunk_id=f"doc_{doc.id}_chunk_{chunk_idx}",
                text=piece,
                metadata={**base_meta, "chunk_index": chunk_idx},
            )
        )
        chunk_idx += 1
    return chunks
