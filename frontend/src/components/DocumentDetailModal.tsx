"use client";

import { getDocumentDownloadUrl } from "@/lib/api";
import { DOCUMENT_TYPE_OPTIONS, type DocumentDetail } from "@/lib/types";

interface DocumentDetailModalProps {
  document: DocumentDetail;
  onClose: () => void;
}

export function formatDocType(value: string): string {
  return DOCUMENT_TYPE_OPTIONS.find((opt) => opt.value === value)?.label ?? value;
}

export function formatFileSize(bytes: number | null): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DocumentDetailModal({ document: doc, onClose }: DocumentDetailModalProps) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal/40 p-4">
      <div className="flex max-h-[88vh] w-full max-w-3xl flex-col rounded-md border border-border bg-surface">
        <div className="flex items-start justify-between gap-4 border-b border-border px-6 py-4">
          <div className="min-w-0">
            <p className="text-xs font-medium uppercase tracking-wider text-accent">
              {doc.course_code ? `${doc.course_code} · ` : ""}
              {formatDocType(doc.document_type)}
            </p>
            <h3 className="mt-0.5 truncate font-serif text-xl font-semibold text-charcoal">
              {doc.title}
            </h3>
            <p className="mt-0.5 text-xs text-muted">{doc.file_name}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-sm border border-border px-2.5 py-1 text-xs font-medium text-charcoal hover:border-charcoal"
          >
            Close
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3 border-b border-border bg-sidebar px-6 py-3 text-xs sm:grid-cols-4">
          <div>
            <p className="text-muted">Extraction</p>
            <p className="font-medium capitalize text-charcoal">{doc.extraction_status}</p>
          </div>
          <div>
            <p className="text-muted">Page Count</p>
            <p className="font-medium text-charcoal">
              {doc.page_count !== null ? doc.page_count : "N/A (DOCX/unpaged)"}
            </p>
          </div>
          <div>
            <p className="text-muted">File Size</p>
            <p className="font-medium text-charcoal">{formatFileSize(doc.file_size_bytes)}</p>
          </div>
          <div>
            <p className="text-muted">Visibility</p>
            <p className="font-medium text-charcoal">
              {doc.visibility === "course_members" ? "Enrolled Students" : "Instructor Only"}
            </p>
          </div>
          <div>
            <p className="text-muted">CLO Reference</p>
            <p className="font-medium text-charcoal">{doc.clo_reference || "—"}</p>
          </div>
          <div>
            <p className="text-muted">RAG Indexed</p>
            <p className="font-medium text-charcoal">
              {doc.index_in_sync === false
                ? `Out of sync (DB: ${doc.chunk_count}, Store: ${doc.store_chunk_count ?? 0})`
                : doc.is_indexed
                ? `Yes (${doc.store_chunk_count ?? doc.chunk_count} chunks)`
                : "No (Not indexed)"}
            </p>
          </div>
          <div>
            <p className="text-muted">Uploaded By</p>
            <p className="font-medium text-charcoal">{doc.uploaded_by_name || "—"}</p>
          </div>
          <div>
            <p className="text-muted">Uploaded Date</p>
            <p className="font-medium text-charcoal">
              {new Date(doc.created_at).toLocaleDateString()}
            </p>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-4">
          {doc.extraction_error && (
            <div className="mb-4 rounded-sm border border-terracotta/40 bg-terracotta-soft px-3 py-2 text-xs text-terracotta">
              Extraction error: {doc.extraction_error}
            </div>
          )}

          <p className="mb-2 text-xs font-medium uppercase tracking-wider text-muted">
            Extracted Text Preview
          </p>
          {doc.extracted_text ? (
            <pre className="whitespace-pre-wrap rounded-sm border border-border bg-canvas p-4 font-sans text-xs leading-relaxed text-charcoal">
              {doc.extracted_text}
            </pre>
          ) : (
            <p className="rounded-sm border border-border bg-canvas p-4 text-xs text-muted">
              No extracted text is stored for this document record yet.
            </p>
          )}
        </div>

        <div className="flex items-center justify-end gap-3 border-t border-border px-6 py-3">
          <a
            href={getDocumentDownloadUrl(doc.id)}
            className="rounded-sm bg-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
          >
            Download File
          </a>
          <button
            type="button"
            onClick={onClose}
            className="rounded-sm border border-border px-4 py-1.5 text-xs font-medium text-charcoal hover:border-charcoal"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
