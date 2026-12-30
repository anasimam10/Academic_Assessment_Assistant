"use client";

import { FormEvent, useState } from "react";
import { formatDocType } from "@/components/DocumentDetailModal";
import { apiFetch } from "@/lib/api";
import {
  DOCUMENT_TYPE_OPTIONS,
  type CourseSummary,
  type RagDiagnostic,
  type RagSearchResponse,
  type RagSourceReference,
} from "@/lib/types";

interface RagSearchPanelProps {
  courses: CourseSummary[];
  fixedCourseId?: number | null;
  heading?: string;
  description?: string;
}

export function RagSearchPanel({
  courses,
  fixedCourseId = null,
  heading = "Semantic Knowledge Search (RAG)",
  description = "Search indexed academic documents using local Sentence Transformers embeddings and ChromaDB with exact source citations.",
}: RagSearchPanelProps) {
  const [query, setQuery] = useState("");
  const [courseFilter, setCourseFilter] = useState<string>(
    fixedCourseId !== null ? String(fixedCourseId) : "all"
  );
  const [docTypeFilter, setDocTypeFilter] = useState<string>("");
  const [cloFilter, setCloFilter] = useState<string>("");
  const [topK, setTopK] = useState<number>(5);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<RagSourceReference[] | null>(null);
  const [diagnostic, setDiagnostic] = useState<RagDiagnostic | null>(null);
  const [usedModel, setUsedModel] = useState<string | null>(null);

  async function handleSearch(event: FormEvent) {
    event.preventDefault();
    if (query.trim().length < 2) {
      setError("Enter at least 2 characters to search.");
      return;
    }

    setSearching(true);
    setError(null);

    const targetCourseId =
      fixedCourseId !== null
        ? fixedCourseId
        : courseFilter === "all"
        ? null
        : Number(courseFilter);

    try {
      const res = await apiFetch<RagSearchResponse>("/api/rag/search", {
        method: "POST",
        body: JSON.stringify({
          query: query.trim(),
          course_id: targetCourseId,
          top_k: topK,
          document_type: docTypeFilter || null,
          clo_reference: cloFilter.trim() || null,
        }),
      });
      setResults(res.results);
      setDiagnostic(res.diagnostic ?? null);
      setUsedModel(res.embedding_model);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Semantic search failed.");
      setResults(null);
      setDiagnostic(null);
    } finally {
      setSearching(false);
    }
  }

  return (
    <section className="space-y-5 rounded-md border border-border bg-surface p-6">
      <div>
        <h3 className="font-serif text-xl font-semibold text-charcoal">{heading}</h3>
        <p className="mt-1 text-xs text-muted">{description}</p>
      </div>

      <form onSubmit={handleSearch} className="space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            type="text"
            required
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g., What are the steps for database normalization into BCNF?"
            className="w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal outline-none focus:border-accent"
          />
          <button
            type="submit"
            disabled={searching}
            className="shrink-0 rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
          >
            {searching ? "Searching..." : "Search"}
          </button>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {fixedCourseId === null && (
            <label className="block text-xs">
              <span className="font-medium text-muted">Course Scope</span>
              <select
                value={courseFilter}
                onChange={(e) => setCourseFilter(e.target.value)}
                className="mt-1 w-full rounded-sm border border-border bg-canvas px-2.5 py-1.5 text-xs text-charcoal outline-none focus:border-accent"
              >
                <option value="all">All accessible courses</option>
                {courses.map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.code} — {c.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="block text-xs">
            <span className="font-medium text-muted">Document Type</span>
            <select
              value={docTypeFilter}
              onChange={(e) => setDocTypeFilter(e.target.value)}
              className="mt-1 w-full rounded-sm border border-border bg-canvas px-2.5 py-1.5 text-xs text-charcoal outline-none focus:border-accent"
            >
              <option value="">All types</option>
              {DOCUMENT_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-xs">
            <span className="font-medium text-muted">CLO Filter</span>
            <input
              type="text"
              value={cloFilter}
              onChange={(e) => setCloFilter(e.target.value)}
              placeholder="e.g., CLO-2"
              className="mt-1 w-full rounded-sm border border-border bg-canvas px-2.5 py-1.5 text-xs text-charcoal outline-none focus:border-accent"
            />
          </label>
          <label className="block text-xs">
            <span className="font-medium text-muted">Max Results</span>
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="mt-1 w-full rounded-sm border border-border bg-canvas px-2.5 py-1.5 text-xs text-charcoal outline-none focus:border-accent"
            >
              {[3, 5, 8, 10].map((k) => (
                <option key={k} value={k}>
                  Top {k}
                </option>
              ))}
            </select>
          </label>
        </div>
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-sm border border-terracotta/40 bg-terracotta-soft px-3 py-2 text-xs text-terracotta"
        >
          {error}
        </div>
      )}

      {results !== null && (
        <div className="space-y-3 border-t border-border pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
            <span>
              {results.length} matching source chunk{results.length === 1 ? "" : "s"} found
            </span>
            {usedModel && <span>Model: {usedModel}</span>}
          </div>

          {results.length === 0 ? (
            <div
              className={`rounded-sm border p-4 text-xs ${
                diagnostic &&
                ["storage_unavailable", "retrieval_error", "index_out_of_sync"].includes(
                  diagnostic.code
                )
                  ? "border-terracotta/40 bg-terracotta-soft text-terracotta"
                  : "border-border bg-canvas text-muted"
              }`}
            >
              <p className="font-medium text-charcoal">
                {diagnostic?.message ||
                  "No indexed chunks matched your query within your permitted documents."}
              </p>
              {diagnostic && diagnostic.code === "extracted_not_indexed" && (
                <p className="mt-1">
                  Instructors can index extracted documents from{" "}
                  <strong>Academic Documents → Index Unindexed Docs</strong>.
                </p>
              )}
              {diagnostic && diagnostic.code === "index_out_of_sync" && (
                <p className="mt-1">
                  Open <strong>Academic Documents → Reindex All</strong> to rebuild the ChromaDB vectors.
                </p>
              )}
              {diagnostic && diagnostic.code === "permission_filtered" && (
                <p className="mt-1">
                  Instructor-only documents are kept private and cannot be retrieved by student accounts.
                </p>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              {results.map((item) => (
                <div
                  key={item.chunk_id}
                  className="rounded-sm border border-border bg-canvas p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-accent">{item.citation}</p>
                    <div className="flex items-center gap-2 text-[11px]">
                      <span className="rounded-sm bg-sidebar px-2 py-0.5 text-muted">
                        {formatDocType(item.document_type)}
                      </span>
                      <span className="rounded-sm bg-accent-soft px-2 py-0.5 font-medium text-accent">
                        Score: {(item.similarity_score * 100).toFixed(1)}%
                      </span>
                    </div>
                  </div>
                  <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-charcoal">
                    {item.text}
                  </p>
                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
                    <span>File: {item.file_name}</span>
                    <span>
                      Source:{" "}
                      {item.source_format === "pdf" && item.page_number !== null
                        ? `PDF Page ${item.page_number}`
                        : `DOCX Blocks ${item.block_order_start ?? "?"}${
                            item.block_order_end && item.block_order_end !== item.block_order_start
                              ? `–${item.block_order_end}`
                              : ""
                          }`}
                    </span>
                    {item.clo_reference && <span>CLO: {item.clo_reference}</span>}
                    <span>
                      Access:{" "}
                      {item.visibility === "course_members" ? "Students & Instructor" : "Instructor only"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
