"""Deterministic PDF and DOCX text extraction service for Phase 2 -> Phase 3 RAG."""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf as fitz  # PyMuPDF
from docx import Document as DocxDocument
from docx.document import Document as DocxDocumentType
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph


class DocumentValidationError(Exception):
    """Raised when an uploaded file fails format or integrity validation."""


class DocumentExtractionError(Exception):
    """Raised when text extraction fails or yields no usable text."""


@dataclass
class ExtractionResult:
    file_format: str  # "pdf" | "docx"
    mime_type: str
    page_count: int | None
    extracted_text: str
    structured_content: dict[str, Any]


ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def validate_file_extension(filename: str) -> tuple[str, str]:
    """Validate extension and return (lowercase_ext, canonical_mime_type)."""
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(
            "Unsupported file type. Only PDF (.pdf) and Word (.docx) documents are allowed."
        )
    return suffix, ALLOWED_EXTENSIONS[suffix]


def validate_file_content(file_path: Path, extension: str) -> None:
    """Verify actual binary signature matches the declared extension."""
    if not file_path.exists() or file_path.stat().st_size == 0:
        raise DocumentValidationError("Uploaded file is empty.")

    if extension == ".pdf":
        with file_path.open("rb") as fh:
            header = fh.read(5)
        if header != b"%PDF-":
            raise DocumentValidationError(
                "Invalid PDF file: file content does not match PDF format."
            )
    elif extension == ".docx":
        if not zipfile.is_zipfile(file_path):
            raise DocumentValidationError(
                "Invalid DOCX file: file is not a valid Word OOXML archive."
            )
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                names = set(zf.namelist())
                if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                    raise DocumentValidationError(
                        "Invalid DOCX file: missing required Word document structure."
                    )
        except zipfile.BadZipFile as exc:
            raise DocumentValidationError("Invalid or corrupted DOCX archive.") from exc


def _extract_pdf(file_path: Path) -> ExtractionResult:
    try:
        doc = fitz.open(file_path)
    except Exception as exc:
        raise DocumentExtractionError(f"Could not open PDF document: {exc}") from exc

    try:
        if doc.is_encrypted:
            raise DocumentExtractionError(
                "Encrypted or password-protected PDF files cannot be extracted."
            )

        page_count = doc.page_count
        pages: list[dict[str, Any]] = []
        full_parts: list[str] = []

        for idx in range(page_count):
            page = doc.load_page(idx)
            page_text = page.get_text("text").strip()
            pages.append({"page_number": idx + 1, "text": page_text})
            if page_text:
                full_parts.append(f"[Page {idx + 1}]\n{page_text}")

        extracted_text = "\n\n".join(full_parts).strip()
        if not extracted_text:
            raise DocumentExtractionError(
                "No extractable text was found in this PDF (it may contain scanned images only)."
            )

        return ExtractionResult(
            file_format="pdf",
            mime_type=ALLOWED_EXTENSIONS[".pdf"],
            page_count=page_count,
            extracted_text=extracted_text,
            structured_content={
                "format": "pdf",
                "page_count": page_count,
                "pages": pages,
            },
        )
    finally:
        doc.close()


def _iter_docx_blocks(parent: DocxDocumentType):
    """Yield Paragraph and Table objects in actual body document order."""
    body = parent.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, parent)
        elif isinstance(child, CT_Tbl):
            yield Table(child, parent)


def _extract_docx(file_path: Path) -> ExtractionResult:
    try:
        doc = DocxDocument(str(file_path))
    except Exception as exc:
        raise DocumentExtractionError(f"Could not open DOCX document: {exc}") from exc

    blocks: list[dict[str, Any]] = []
    full_parts: list[str] = []
    order = 0

    for item in _iter_docx_blocks(doc):
        if isinstance(item, Paragraph):
            text = item.text.strip()
            if text:
                order += 1
                blocks.append({"order": order, "type": "paragraph", "text": text})
                full_parts.append(text)
        elif isinstance(item, Table):
            rows_text: list[str] = []
            for row in item.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    rows_text.append(" | ".join(cells))
            if rows_text:
                order += 1
                table_text = "\n".join(rows_text)
                blocks.append({"order": order, "type": "table", "text": table_text})
                full_parts.append(f"[Table]\n{table_text}")

    extracted_text = "\n\n".join(full_parts).strip()
    if not extracted_text:
        raise DocumentExtractionError(
            "No extractable text was found in this DOCX document."
        )

    # Do NOT fabricate page numbers for DOCX; python-docx does not compute layout pagination.
    return ExtractionResult(
        file_format="docx",
        mime_type=ALLOWED_EXTENSIONS[".docx"],
        page_count=None,
        extracted_text=extracted_text,
        structured_content={
            "format": "docx",
            "page_count": None,
            "blocks": blocks,
        },
    )


def extract_document(file_path: Path, extension: str) -> ExtractionResult:
    """Validate and extract structured text from a PDF or DOCX file."""
    validate_file_content(file_path, extension)
    if extension == ".pdf":
        return _extract_pdf(file_path)
    if extension == ".docx":
        return _extract_docx(file_path)
    raise DocumentValidationError(f"Unsupported file extension: {extension}")
