"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AssignmentSubmissionsPanel } from "@/components/AssignmentSubmissionsPanel";
import {
  apiFetch,
  getAssignmentAnswerKeyDownloadUrl,
  getAssignmentExportUrl,
  getExamExportUrl,
} from "@/lib/api";
import {
  BLOOM_LEVEL_OPTIONS,
  type AssignmentAnswerKeyItem,
  type AssignmentQuestion,
  type AssignmentResponse,
  type CLOAnalyzeResponse,
  type CLOApplyResponse,
  type CLOResponse,
  type DocumentSummary,
  type ExamBlueprintResponse,
  type ExamDifficulty,
  type ExamPaperResponse,
  type ExtractedCLOItem,
  type MarksValidationData,
  type PaperCheckReportResponse,
  type RubricCriterion,
} from "@/lib/types";

const inputCls =
  "mt-1 w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal outline-none focus:border-accent";

function ValidationSummary({ data }: { data?: MarksValidationData | null }) {
  if (!data) return null;
  const cov = data.clo_coverage;
  return (
    <div className="space-y-2 rounded-sm border border-border bg-sidebar p-3 text-xs">
      <div className="flex flex-wrap gap-x-5 gap-y-1">
        <span>
          Total Marks:{" "}
          <strong className={data.is_total_valid ? "text-accent" : "text-terracotta"}>
            {data.actual_total_marks ?? 0} / {data.expected_total_marks ?? 0}
          </strong>{" "}
          ({data.is_total_valid ? "Balanced" : `Diff: ${data.difference}`})
        </span>
        {cov && (
          <span>
            CLO Coverage:{" "}
            <strong className={cov.is_fully_covered ? "text-accent" : "text-terracotta"}>
              {cov.coverage_percentage}%
            </strong>
            {cov.missing_clos.length > 0 && ` (Missing: ${cov.missing_clos.join(", ")})`}
          </span>
        )}
        {typeof data.total_questions === "number" && (
          <span>Questions: <strong>{data.total_questions}</strong></span>
        )}
      </div>

      {data.by_clo && Object.keys(data.by_clo).length > 0 && (
        <div className="flex flex-wrap gap-2">
          {Object.entries(data.by_clo).map(([clo, info]) => (
            <span key={clo} className="rounded-sm bg-surface px-2 py-0.5 text-[11px] text-charcoal">
              {clo}: {info.marks}m ({info.percentage}%)
            </span>
          ))}
        </div>
      )}

      {data.duplicate_warnings && data.duplicate_warnings.length > 0 && (
        <div className="rounded-sm border border-terracotta/30 bg-terracotta-soft px-2.5 py-1.5 text-terracotta">
          Possible duplicate pairs:{" "}
          {data.duplicate_warnings.map((d) => `${d.question_a}≈${d.question_b} (${Math.round(d.similarity * 100)}%)`).join(", ")}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 1. Course & CLO Analyzer
// ---------------------------------------------------------------------------

export function CloAnalyzerModule({
  courseId,
  onClosUpdated,
}: {
  courseId: number;
  onClosUpdated: () => Promise<void>;
}) {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>("");
  const [analyzing, setAnalyzing] = useState(false);
  const [applying, setApplying] = useState(false);
  const [result, setResult] = useState<CLOAnalyzeResponse | null>(null);
  const [editableClos, setEditableClos] = useState<ExtractedCLOItem[]>([]);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  useEffect(() => {
    apiFetch<DocumentSummary[]>(`/api/courses/${courseId}/documents`)
      .then((list) => {
        const extracted = list.filter((d) => d.extraction_status === "completed");
        setDocs(extracted);
        setSelectedDocId(extracted[0] ? String(extracted[0].id) : "");
      })
      .catch(() => setDocs([]));
  }, [courseId]);

  async function handleAnalyze(e: FormEvent) {
    e.preventDefault();
    if (!selectedDocId) return;
    setAnalyzing(true);
    setNotice(null);
    setResult(null);
    try {
      const res = await apiFetch<CLOAnalyzeResponse>(
        `/api/courses/${courseId}/clo-analyzer/analyze`,
        {
          method: "POST",
          timeoutMs: 95_000,
          body: JSON.stringify({ document_id: Number(selectedDocId) }),
        }
      );
      setResult(res);
      setEditableClos(res.clos);
      setNotice({
        type: "success",
        text: `Extracted ${res.units.length} unit(s) and ${res.clos.length} CLO(s) using ${res.model_id}. Review and apply below.`,
      });
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "CLO analysis failed." });
    } finally {
      setAnalyzing(false);
    }
  }

  async function handleApply() {
    const valid = editableClos.filter((c) => c.code.trim() && c.description.trim().length >= 3);
    if (valid.length === 0) {
      setNotice({ type: "error", text: "Add at least one valid CLO before saving." });
      return;
    }
    setApplying(true);
    setNotice(null);
    try {
      const res = await apiFetch<CLOApplyResponse>(
        `/api/courses/${courseId}/clo-analyzer/apply`,
        {
          method: "POST",
          body: JSON.stringify({
            document_id: selectedDocId ? Number(selectedDocId) : null,
            clos: valid,
          }),
        }
      );
      setNotice({
        type: "success",
        text: `Saved CLOs: ${res.created_count} created, ${res.updated_count} updated (${res.total_clos} total).`,
      });
      await onClosUpdated();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to save CLOs." });
    } finally {
      setApplying(false);
    }
  }

  function updateClo(idx: number, field: keyof ExtractedCLOItem, val: string) {
    setEditableClos((prev) => prev.map((c, i) => (i === idx ? { ...c, [field]: val } : c)));
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">Course &amp; CLO Analyzer</h2>
        <p className="mt-1 text-xs text-muted">
          Select an uploaded course outline or syllabus document with completed text extraction.
          The central Academic Assessment Agent extracts units, topics, and candidate CLOs for your review.
        </p>

        {docs.length === 0 ? (
          <p className="mt-4 rounded-sm border border-border bg-canvas px-4 py-3 text-xs text-muted">
            No extracted PDF/DOCX documents found for this course. Upload a course outline in Academic Documents first.
          </p>
        ) : (
          <form onSubmit={handleAnalyze} className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-end">
            <label className="block flex-1 text-xs">
              <span className="font-medium text-charcoal">Extracted Course Document</span>
              <select
                value={selectedDocId}
                onChange={(e) => setSelectedDocId(e.target.value)}
                className={inputCls}
              >
                {docs.map((d) => (
                  <option key={d.id} value={String(d.id)}>
                    {d.title} ({d.file_name})
                  </option>
                ))}
              </select>
            </label>
            <button
              type="submit"
              disabled={analyzing}
              className="shrink-0 rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
            >
              {analyzing ? "Analyzing Outline..." : "Analyze Units & CLOs"}
            </button>
          </form>
        )}
      </section>

      {result && (
        <div className="space-y-6">
          <section className="rounded-md border border-border bg-surface p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium uppercase tracking-wider text-accent">Extracted Structure</p>
              <span className="rounded-sm bg-sidebar px-2 py-0.5 text-[11px] text-muted">
                Model used: {result.model_id}
              </span>
            </div>
            <p className="mt-1 text-sm text-charcoal">{result.summary}</p>

            {result.units.length > 0 && (
              <div className="mt-4 grid gap-3 md:grid-cols-2">
                {result.units.map((u, idx) => (
                  <div key={idx} className="rounded-sm border border-border bg-canvas p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-charcoal">
                        {u.unit_number ? `${u.unit_number}: ` : ""}{u.title}
                      </strong>
                      {u.mapped_clo_codes.length > 0 && (
                        <span className="rounded-sm bg-accent-soft px-1.5 py-0.5 text-[10px] font-medium text-accent">
                          {u.mapped_clo_codes.join(", ")}
                        </span>
                      )}
                    </div>
                    <ul className="mt-2 list-disc space-y-0.5 pl-4 text-muted">
                      {u.topics.map((t, ti) => <li key={ti}>{t}</li>)}
                    </ul>
                  </div>
                ))}
              </div>
            )}

            {result.recommendations.length > 0 && (
              <div className="mt-4 rounded-sm bg-sidebar p-3 text-xs">
                <p className="font-medium text-charcoal">Recommendations</p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
                  {result.recommendations.map((r, i) => <li key={i}>{r}</li>)}
                </ul>
              </div>
            )}
          </section>

          <section className="rounded-md border border-border bg-surface p-6">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-serif text-lg font-semibold text-charcoal">
                Review &amp; Edit Candidate CLOs ({editableClos.length})
              </h3>
              <button
                type="button"
                onClick={() =>
                  setEditableClos((prev) => [
                    ...prev,
                    { code: `CLO-${prev.length + 1}`, description: "", bloom_level: "Understand", topic_references: "" },
                  ])
                }
                className="rounded-sm border border-border px-3 py-1 text-xs font-medium text-charcoal hover:border-charcoal"
              >
                + Add Row
              </button>
            </div>

            <div className="mt-4 space-y-3">
              {editableClos.map((clo, idx) => (
                <div key={idx} className="grid gap-2 rounded-sm border border-border bg-canvas p-3 sm:grid-cols-12">
                  <input
                    value={clo.code}
                    onChange={(e) => updateClo(idx, "code", e.target.value)}
                    placeholder="CLO-1"
                    className="rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-accent sm:col-span-2"
                  />
                  <select
                    value={clo.bloom_level ?? ""}
                    onChange={(e) => updateClo(idx, "bloom_level", e.target.value)}
                    className="rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs text-charcoal sm:col-span-2"
                  >
                    <option value="">Bloom level</option>
                    {BLOOM_LEVEL_OPTIONS.map((b) => <option key={b} value={b}>{b}</option>)}
                  </select>
                  <input
                    value={clo.topic_references ?? ""}
                    onChange={(e) => updateClo(idx, "topic_references", e.target.value)}
                    placeholder="Unit / Topic references"
                    className="rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs text-charcoal sm:col-span-7"
                  />
                  <button
                    type="button"
                    onClick={() => setEditableClos((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-xs text-terracotta hover:underline sm:col-span-1"
                  >
                    Remove
                  </button>
                  <textarea
                    rows={2}
                    value={clo.description}
                    onChange={(e) => updateClo(idx, "description", e.target.value)}
                    placeholder="CLO description"
                    className="rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs text-charcoal sm:col-span-12"
                  />
                </div>
              ))}
            </div>

            <div className="mt-4 flex justify-end">
              <button
                type="button"
                disabled={applying}
                onClick={handleApply}
                className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
              >
                {applying ? "Saving CLOs..." : "Confirm & Apply CLOs to Course"}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2. AI Exam Blueprint Generator
// ---------------------------------------------------------------------------

export function ExamBlueprintModule({ courseId }: { courseId: number }) {
  const [clos, setClos] = useState<CLOResponse[]>([]);
  const [blueprints, setBlueprints] = useState<ExamBlueprintResponse[]>([]);
  const [title, setTitle] = useState("Midterm Examination Blueprint");
  const [selectedClos, setSelectedClos] = useState<string[]>([]);
  const [topics, setTopics] = useState("");
  const [totalMarks, setTotalMarks] = useState(50);
  const [duration, setDuration] = useState(90);
  const [difficulty, setDifficulty] = useState<ExamDifficulty>("Mixed");
  const [mcqCount, setMcqCount] = useState(5);
  const [mcqMarks, setMcqMarks] = useState(2);
  const [shortCount, setShortCount] = useState(4);
  const [shortMarks, setShortMarks] = useState(5);
  const [longCount, setLongCount] = useState(2);
  const [longMarks, setLongMarks] = useState(10);
  const [generating, setGenerating] = useState(false);
  const [editingBpId, setEditingBpId] = useState<number | null>(null);
  const [bpDraft, setBpDraft] = useState<{
    title: string;
    total_marks: number;
    duration_minutes: number;
    difficulty: ExamDifficulty;
    selected_clos: string[];
    topics_text: string;
    summary: string;
    difficulty_notes: string;
    sections: Array<{
      section_name: string;
      question_type: string;
      question_count: number;
      marks_per_question: number;
      total_marks: number;
      items: Array<{
        label: string;
        clo_code: string;
        topic: string;
        difficulty: string;
        marks: number;
      }>;
    }>;
  } | null>(null);
  const [savingBp, setSavingBp] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [cloList, bpList] = await Promise.all([
      apiFetch<CLOResponse[]>(`/api/courses/${courseId}/clos`),
      apiFetch<ExamBlueprintResponse[]>(`/api/courses/${courseId}/blueprints`),
    ]);
    setClos(cloList);
    setSelectedClos((prev) => (prev.length > 0 ? prev.filter((c) => cloList.some((x) => x.code === c)) : cloList.map((c) => c.code)));
    setBlueprints(bpList);
  }, [courseId]);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  const computedSum = mcqCount * mcqMarks + shortCount * shortMarks + longCount * longMarks;

  async function handleGenerate(e: FormEvent) {
    e.preventDefault();
    if (selectedClos.length === 0) {
      setNotice({ type: "error", text: "Select at least one CLO." });
      return;
    }
    setGenerating(true);
    setNotice(null);
    try {
      await apiFetch<ExamBlueprintResponse>(`/api/courses/${courseId}/blueprints/generate`, {
        method: "POST",
        timeoutMs: 95_000,
        body: JSON.stringify({
          title: title.trim(),
          selected_clo_codes: selectedClos,
          topics_text: topics.trim() || null,
          total_marks: Number(totalMarks),
          duration_minutes: Number(duration),
          difficulty,
          question_config: {
            mcq_count: mcqCount,
            mcq_marks_each: mcqMarks,
            short_count: shortCount,
            short_marks_each: shortMarks,
            long_count: longCount,
            long_marks_each: longMarks,
          },
        }),
      });
      setNotice({ type: "success", text: "Exam blueprint generated and validated." });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Blueprint generation failed." });
    } finally {
      setGenerating(false);
    }
  }

  async function toggleStatus(bp: ExamBlueprintResponse) {
    const next = bp.status === "approved" ? "draft" : "approved";
    try {
      await apiFetch(`/api/blueprints/${bp.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: next }),
      });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Status update failed." });
    }
  }

  async function handleDelete(bp: ExamBlueprintResponse) {
    if (!window.confirm(`Delete blueprint "${bp.title}"?`)) return;
    await apiFetch(`/api/blueprints/${bp.id}`, { method: "DELETE" });
    if (editingBpId === bp.id) {
      setEditingBpId(null);
      setBpDraft(null);
    }
    await loadData();
  }

  function startEditBp(bp: ExamBlueprintResponse) {
    setNotice(null);
    setEditingBpId(bp.id);
    setBpDraft({
      title: bp.title,
      total_marks: bp.total_marks,
      duration_minutes: bp.duration_minutes,
      difficulty: (bp.difficulty as ExamDifficulty) || "Mixed",
      selected_clos: [...(bp.selected_clos || [])],
      topics_text: bp.topics_text || "",
      summary: bp.blueprint.summary || "",
      difficulty_notes: bp.blueprint.difficulty_notes || "",
      sections: (bp.blueprint.sections || []).map((s) => ({
        section_name: s.section_name,
        question_type: s.question_type || "short",
        question_count: s.question_count ?? (s.items?.length || 0),
        marks_per_question: s.marks_per_question ?? 0,
        total_marks: s.total_marks ?? 0,
        items: (s.items || []).map((it) => ({
          label: it.label || "Q",
          clo_code: it.clo_code || "",
          topic: it.topic || "",
          difficulty: it.difficulty || "Medium",
          marks: Number(it.marks) || 1,
        })),
      })),
    });
  }

  function cancelEditBp() {
    setEditingBpId(null);
    setBpDraft(null);
  }

  async function handleSaveBp(e: FormEvent, bpId: number) {
    e.preventDefault();
    if (!bpDraft) return;
    setSavingBp(true);
    setNotice(null);
    try {
      await apiFetch<ExamBlueprintResponse>(`/api/blueprints/${bpId}`, {
        method: "PUT",
        body: JSON.stringify({
          title: bpDraft.title.trim(),
          total_marks: Number(bpDraft.total_marks),
          duration_minutes: Number(bpDraft.duration_minutes),
          difficulty: bpDraft.difficulty,
          selected_clos: bpDraft.selected_clos,
          topics_text: bpDraft.topics_text.trim() || null,
          blueprint: {
            summary: bpDraft.summary.trim() || null,
            difficulty_notes: bpDraft.difficulty_notes.trim() || null,
            sections: bpDraft.sections.map((s) => ({
              section_name: s.section_name.trim() || "Section",
              question_type: s.question_type.trim() || "short",
              question_count: s.items.length > 0 ? s.items.length : Number(s.question_count),
              marks_per_question: Number(s.marks_per_question) || 0,
              total_marks:
                s.items.length > 0
                  ? s.items.reduce((acc, it) => acc + (Number(it.marks) || 0), 0)
                  : Number(s.total_marks) || Number(s.question_count) * Number(s.marks_per_question),
              items: s.items.map((it) => ({
                label: it.label.trim() || "Q",
                clo_code: it.clo_code.trim().toUpperCase(),
                topic: it.topic.trim() || null,
                difficulty: it.difficulty.trim() || "Medium",
                marks: Math.max(0.5, Number(it.marks) || 1),
              })),
            })),
          },
        }),
      });
      setNotice({ type: "success", text: "Blueprint updated and re-validated." });
      setEditingBpId(null);
      setBpDraft(null);
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to save blueprint." });
    } finally {
      setSavingBp(false);
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">AI Exam Blueprint Generator</h2>
        <p className="mt-1 text-xs text-muted">
          Configure CLOs, marks, duration, question types, and difficulty. Deterministic Python validation checks total marks and CLO coverage.
        </p>

        <form onSubmit={handleGenerate} className="mt-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-4">
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">Blueprint Title *</span>
              <input required value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls} />
            </label>
            <label className="text-xs">
              <span className="font-medium text-charcoal">Total Marks *</span>
              <input type="number" min={1} value={totalMarks} onChange={(e) => setTotalMarks(Number(e.target.value))} className={inputCls} />
            </label>
            <label className="text-xs">
              <span className="font-medium text-charcoal">Duration (min)</span>
              <input type="number" min={15} value={duration} onChange={(e) => setDuration(Number(e.target.value))} className={inputCls} />
            </label>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-sm border border-border bg-canvas p-3 text-xs">
              <p className="font-medium text-charcoal">MCQs</p>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <label>Count<input type="number" min={0} value={mcqCount} onChange={(e) => setMcqCount(Number(e.target.value))} className={inputCls} /></label>
                <label>Marks ea.<input type="number" min={0.5} step={0.5} value={mcqMarks} onChange={(e) => setMcqMarks(Number(e.target.value))} className={inputCls} /></label>
              </div>
            </div>
            <div className="rounded-sm border border-border bg-canvas p-3 text-xs">
              <p className="font-medium text-charcoal">Short Questions</p>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <label>Count<input type="number" min={0} value={shortCount} onChange={(e) => setShortCount(Number(e.target.value))} className={inputCls} /></label>
                <label>Marks ea.<input type="number" min={0.5} step={0.5} value={shortMarks} onChange={(e) => setShortMarks(Number(e.target.value))} className={inputCls} /></label>
              </div>
            </div>
            <div className="rounded-sm border border-border bg-canvas p-3 text-xs">
              <p className="font-medium text-charcoal">Long Questions</p>
              <div className="mt-2 grid grid-cols-2 gap-2">
                <label>Count<input type="number" min={0} value={longCount} onChange={(e) => setLongCount(Number(e.target.value))} className={inputCls} /></label>
                <label>Marks ea.<input type="number" min={1} step={0.5} value={longMarks} onChange={(e) => setLongMarks(Number(e.target.value))} className={inputCls} /></label>
              </div>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs">
              <span className="font-medium text-charcoal">Difficulty</span>
              <select value={difficulty} onChange={(e) => setDifficulty(e.target.value as ExamDifficulty)} className={inputCls}>
                <option value="Medium">Medium</option>
                <option value="Hard">Hard</option>
                <option value="Mixed">Mixed</option>
              </select>
            </label>
            <label className="text-xs">
              <span className="font-medium text-charcoal">Topics Focus (optional)</span>
              <input value={topics} onChange={(e) => setTopics(e.target.value)} placeholder="e.g., Normalization, SQL Joins, Transactions" className={inputCls} />
            </label>
          </div>

          <div className="text-xs">
            <p className="mb-1.5 font-medium text-charcoal">Select CLOs *</p>
            <div className="flex flex-wrap gap-2">
              {clos.length === 0 ? (
                <span className="text-muted">No CLOs defined yet — add CLOs first.</span>
              ) : (
                clos.map((clo) => {
                  const checked = selectedClos.includes(clo.code);
                  return (
                    <label key={clo.id} className={`cursor-pointer rounded-sm border px-2.5 py-1 ${checked ? "border-accent bg-accent-soft text-accent" : "border-border bg-canvas text-charcoal"}`}>
                      <input
                        type="checkbox"
                        className="mr-1.5"
                        checked={checked}
                        onChange={() =>
                          setSelectedClos((prev) =>
                            checked ? prev.filter((c) => c !== clo.code) : [...prev, clo.code]
                          )
                        }
                      />
                      {clo.code}
                    </label>
                  );
                })
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className={`text-xs ${computedSum === totalMarks ? "text-accent" : "text-terracotta"}`}>
              Configured question sum: <strong>{computedSum}</strong> / {totalMarks} marks
            </span>
            <button
              type="submit"
              disabled={generating || clos.length === 0}
              className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
            >
              {generating ? "Generating Blueprint..." : "Generate Blueprint"}
            </button>
          </div>
        </form>
      </section>

      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-charcoal">Saved Blueprints ({blueprints.length})</h3>
        {blueprints.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No blueprints generated yet for this course.</p>
        ) : (
          blueprints.map((bp) => {
            const isEditing = editingBpId === bp.id && bpDraft !== null;
            const draftSum = isEditing
              ? bpDraft.sections.reduce(
                  (acc, s) =>
                    acc +
                    (s.items.length > 0
                      ? s.items.reduce((ia, it) => ia + (Number(it.marks) || 0), 0)
                      : Number(s.total_marks) || 0),
                  0
                )
              : 0;
            return (
            <div key={bp.id} className="space-y-3 rounded-md border border-border bg-surface p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="font-serif text-lg font-semibold text-charcoal">{bp.title}</h4>
                  <p className="text-xs text-muted">
                    {bp.total_marks} marks · {bp.duration_minutes} min · {bp.difficulty} · CLOs: {bp.selected_clos.join(", ")}
                  </p>
                </div>
                <div className="flex items-center gap-2 text-xs">
                  <span className={`rounded-sm px-2 py-0.5 font-medium capitalize ${bp.status === "approved" ? "bg-accent-soft text-accent" : "bg-sidebar text-muted"}`}>
                    {bp.status}
                  </span>
                  {!isEditing && (
                    <button
                      type="button"
                      onClick={() => startEditBp(bp)}
                      className="rounded-sm border border-accent px-2.5 py-1 text-accent hover:bg-accent-soft"
                    >
                      Edit
                    </button>
                  )}
                  <button type="button" onClick={() => toggleStatus(bp)} className="rounded-sm border border-border px-2.5 py-1 hover:border-charcoal">
                    {bp.status === "approved" ? "Move to Draft" : "Approve Blueprint"}
                  </button>
                  <button type="button" onClick={() => handleDelete(bp)} className="text-terracotta hover:underline">Delete</button>
                </div>
              </div>

              {isEditing ? (
                <form onSubmit={(e) => handleSaveBp(e, bp.id)} className="space-y-4 border-t border-border pt-3 text-xs">
                  <div className="grid gap-3 sm:grid-cols-4">
                    <label className="sm:col-span-2">
                      <span className="font-medium text-charcoal">Blueprint Title *</span>
                      <input
                        required
                        value={bpDraft.title}
                        onChange={(e) => setBpDraft({ ...bpDraft, title: e.target.value })}
                        className={inputCls}
                      />
                    </label>
                    <label>
                      <span className="font-medium text-charcoal">Total Marks *</span>
                      <input
                        type="number"
                        min={1}
                        step={0.5}
                        required
                        value={bpDraft.total_marks}
                        onChange={(e) => setBpDraft({ ...bpDraft, total_marks: Number(e.target.value) })}
                        className={inputCls}
                      />
                    </label>
                    <label>
                      <span className="font-medium text-charcoal">Duration (min)</span>
                      <input
                        type="number"
                        min={15}
                        max={360}
                        required
                        value={bpDraft.duration_minutes}
                        onChange={(e) => setBpDraft({ ...bpDraft, duration_minutes: Number(e.target.value) })}
                        className={inputCls}
                      />
                    </label>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-2">
                    <label>
                      <span className="font-medium text-charcoal">Difficulty</span>
                      <select
                        value={bpDraft.difficulty}
                        onChange={(e) => setBpDraft({ ...bpDraft, difficulty: e.target.value as ExamDifficulty })}
                        className={inputCls}
                      >
                        <option value="Medium">Medium</option>
                        <option value="Hard">Hard</option>
                        <option value="Mixed">Mixed</option>
                      </select>
                    </label>
                    <label>
                      <span className="font-medium text-charcoal">Topics Focus</span>
                      <input
                        value={bpDraft.topics_text}
                        onChange={(e) => setBpDraft({ ...bpDraft, topics_text: e.target.value })}
                        className={inputCls}
                      />
                    </label>
                  </div>

                  <label className="block">
                    <span className="font-medium text-charcoal">Summary</span>
                    <textarea
                      rows={2}
                      value={bpDraft.summary}
                      onChange={(e) => setBpDraft({ ...bpDraft, summary: e.target.value })}
                      className={inputCls}
                    />
                  </label>

                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-charcoal">Blueprint Sections ({bpDraft.sections.length})</span>
                      <button
                        type="button"
                        onClick={() =>
                          setBpDraft({
                            ...bpDraft,
                            sections: [
                              ...bpDraft.sections,
                              {
                                section_name: `Section ${String.fromCharCode(65 + bpDraft.sections.length)}`,
                                question_type: "short",
                                question_count: 1,
                                marks_per_question: 5,
                                total_marks: 5,
                                items: [{ label: `Q${bpDraft.sections.length + 1}`, clo_code: clos[0]?.code || "CLO-1", topic: "", difficulty: "Medium", marks: 5 }],
                              },
                            ],
                          })
                        }
                        className="rounded-sm border border-accent px-2.5 py-1 text-accent hover:bg-accent-soft"
                      >
                        + Add Section
                      </button>
                    </div>

                    {bpDraft.sections.map((sec, sIdx) => (
                      <div key={sIdx} className="space-y-2 rounded-sm border border-border bg-canvas p-3">
                        <div className="grid gap-2 sm:grid-cols-6">
                          <label className="sm:col-span-2">
                            <span className="text-[11px] font-medium text-muted">Section Name</span>
                            <input
                              required
                              value={sec.section_name}
                              onChange={(e) => {
                                const next = [...bpDraft.sections];
                                next[sIdx] = { ...sec, section_name: e.target.value };
                                setBpDraft({ ...bpDraft, sections: next });
                              }}
                              className={inputCls}
                            />
                          </label>
                          <label>
                            <span className="text-[11px] font-medium text-muted">Type</span>
                            <select
                              value={sec.question_type}
                              onChange={(e) => {
                                const next = [...bpDraft.sections];
                                next[sIdx] = { ...sec, question_type: e.target.value };
                                setBpDraft({ ...bpDraft, sections: next });
                              }}
                              className={inputCls}
                            >
                              <option value="mcq">MCQ</option>
                              <option value="short">Short</option>
                              <option value="long">Long</option>
                            </select>
                          </label>
                          <label>
                            <span className="text-[11px] font-medium text-muted">Questions</span>
                            <input
                              type="number"
                              min={0}
                              disabled={sec.items.length > 0}
                              value={sec.items.length > 0 ? sec.items.length : sec.question_count}
                              onChange={(e) => {
                                const qc = Number(e.target.value);
                                const next = [...bpDraft.sections];
                                next[sIdx] = { ...sec, question_count: qc, total_marks: qc * Number(sec.marks_per_question || 0) };
                                setBpDraft({ ...bpDraft, sections: next });
                              }}
                              className={inputCls}
                            />
                          </label>
                          <label>
                            <span className="text-[11px] font-medium text-muted">Marks Each</span>
                            <input
                              type="number"
                              min={0}
                              step={0.5}
                              disabled={sec.items.length > 0}
                              value={
                                sec.items.length > 0
                                  ? Math.round((sec.items.reduce((a, it) => a + (Number(it.marks) || 0), 0) / sec.items.length) * 100) / 100
                                  : sec.marks_per_question
                              }
                              onChange={(e) => {
                                const mpq = Number(e.target.value);
                                const next = [...bpDraft.sections];
                                next[sIdx] = { ...sec, marks_per_question: mpq, total_marks: Number(sec.question_count || 0) * mpq };
                                setBpDraft({ ...bpDraft, sections: next });
                              }}
                              className={inputCls}
                            />
                          </label>
                          <div className="flex items-end justify-end">
                            <button
                              type="button"
                              onClick={() =>
                                setBpDraft({
                                  ...bpDraft,
                                  sections: bpDraft.sections.filter((_, idx) => idx !== sIdx),
                                })
                              }
                              className="px-2 py-2 text-terracotta hover:underline"
                            >
                              Remove
                            </button>
                          </div>
                        </div>

                        <div className="space-y-1.5 border-t border-border/60 pt-2">
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-medium text-muted">Question Slots ({sec.items.length})</span>
                            <button
                              type="button"
                              onClick={() => {
                                const next = [...bpDraft.sections];
                                next[sIdx] = {
                                  ...sec,
                                  items: [
                                    ...sec.items,
                                    {
                                      label: `Q${sec.items.length + 1}`,
                                      clo_code: clos[0]?.code || "CLO-1",
                                      topic: "",
                                      difficulty: "Medium",
                                      marks: Number(sec.marks_per_question) > 0 ? Number(sec.marks_per_question) : 2,
                                    },
                                  ],
                                };
                                setBpDraft({ ...bpDraft, sections: next });
                              }}
                              className="text-[11px] font-medium text-accent hover:underline"
                            >
                              + Add Slot
                            </button>
                          </div>

                          {sec.items.map((it, iIdx) => (
                            <div key={iIdx} className="grid gap-2 sm:grid-cols-12">
                              <input
                                value={it.label}
                                placeholder="Label"
                                onChange={(e) => {
                                  const next = [...bpDraft.sections];
                                  const items = [...sec.items];
                                  items[iIdx] = { ...it, label: e.target.value };
                                  next[sIdx] = { ...sec, items };
                                  setBpDraft({ ...bpDraft, sections: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs sm:col-span-2"
                              />
                              <input
                                value={it.clo_code}
                                placeholder="CLO-1"
                                onChange={(e) => {
                                  const next = [...bpDraft.sections];
                                  const items = [...sec.items];
                                  items[iIdx] = { ...it, clo_code: e.target.value };
                                  next[sIdx] = { ...sec, items };
                                  setBpDraft({ ...bpDraft, sections: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs sm:col-span-2"
                              />
                              <input
                                value={it.topic}
                                placeholder="Topic"
                                onChange={(e) => {
                                  const next = [...bpDraft.sections];
                                  const items = [...sec.items];
                                  items[iIdx] = { ...it, topic: e.target.value };
                                  next[sIdx] = { ...sec, items };
                                  setBpDraft({ ...bpDraft, sections: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs sm:col-span-4"
                              />
                              <select
                                value={it.difficulty}
                                onChange={(e) => {
                                  const next = [...bpDraft.sections];
                                  const items = [...sec.items];
                                  items[iIdx] = { ...it, difficulty: e.target.value };
                                  next[sIdx] = { ...sec, items };
                                  setBpDraft({ ...bpDraft, sections: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs sm:col-span-2"
                              >
                                <option value="Easy">Easy</option>
                                <option value="Medium">Medium</option>
                                <option value="Hard">Hard</option>
                              </select>
                              <input
                                type="number"
                                min={0.5}
                                step={0.5}
                                value={it.marks}
                                onChange={(e) => {
                                  const next = [...bpDraft.sections];
                                  const items = [...sec.items];
                                  items[iIdx] = { ...it, marks: Number(e.target.value) };
                                  next[sIdx] = { ...sec, items };
                                  setBpDraft({ ...bpDraft, sections: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs sm:col-span-1"
                              />
                              <button
                                type="button"
                                onClick={() => {
                                  const next = [...bpDraft.sections];
                                  next[sIdx] = { ...sec, items: sec.items.filter((_, idx) => idx !== iIdx) };
                                  setBpDraft({ ...bpDraft, sections: next });
                                }}
                                className="text-center text-terracotta hover:underline sm:col-span-1"
                                title="Remove slot"
                              >
                                ×
                              </button>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
                    <span className={Math.abs(draftSum - Number(bpDraft.total_marks)) < 1e-6 ? "text-accent" : "text-terracotta"}>
                      Section marks sum: <strong>{Math.round(draftSum * 100) / 100}</strong> / {bpDraft.total_marks} marks
                    </span>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={cancelEditBp}
                        className="rounded-sm border border-border px-3 py-1.5 hover:border-charcoal"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={savingBp}
                        className="rounded-sm bg-accent px-4 py-1.5 font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                      >
                        {savingBp ? "Saving..." : "Save Changes"}
                      </button>
                    </div>
                  </div>
                </form>
              ) : (
                <>
                  <ValidationSummary data={bp.validation} />

                  {bp.blueprint.summary && <p className="text-xs text-muted">{bp.blueprint.summary}</p>}

                  {bp.blueprint.sections && bp.blueprint.sections.length > 0 && (
                    <div className="overflow-x-auto rounded-sm border border-border">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-border bg-sidebar uppercase text-muted">
                          <tr>
                            <th className="px-3 py-2">Section</th>
                            <th className="px-3 py-2">Type</th>
                            <th className="px-3 py-2">Questions</th>
                            <th className="px-3 py-2">Marks Each</th>
                            <th className="px-3 py-2">Total</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border">
                          {bp.blueprint.sections.map((s, idx) => (
                            <tr key={idx}>
                              <td className="px-3 py-2 font-medium">{s.section_name}</td>
                              <td className="px-3 py-2 uppercase">{s.question_type}</td>
                              <td className="px-3 py-2">{s.question_count}</td>
                              <td className="px-3 py-2">{s.marks_per_question}</td>
                              <td className="px-3 py-2 font-medium">{s.total_marks}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </>
              )}
            </div>
            );
          })
        )}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 3. Exam Paper Generator (PDF / DOCX Export)
// ---------------------------------------------------------------------------

export function ExamPaperModule({ courseId }: { courseId: number }) {
  const [blueprints, setBlueprints] = useState<ExamBlueprintResponse[]>([]);
  const [clos, setClos] = useState<CLOResponse[]>([]);
  const [papers, setPapers] = useState<ExamPaperResponse[]>([]);
  const [title, setTitle] = useState("Midterm Examination");
  const [selectedBpId, setSelectedBpId] = useState<string>("");
  const [difficulty, setDifficulty] = useState<ExamDifficulty>("Mixed");
  const [totalMarks, setTotalMarks] = useState(50);
  const [duration, setDuration] = useState(90);
  const [topics, setTopics] = useState("");
  const [generating, setGenerating] = useState(false);
  const [viewMode, setViewMode] = useState<Record<number, "paper" | "answer_key">>({});
  const [editingPaperId, setEditingPaperId] = useState<number | null>(null);
  const [paperDraft, setPaperDraft] = useState<{
    title: string;
    total_marks: number;
    duration_minutes: number;
    difficulty: ExamDifficulty;
    instructions: string;
    mcqs: Array<{
      question: string;
      options: string[];
      correct_answer: string;
      explanation: string;
      marks: number;
      clo_code: string;
      difficulty: string;
    }>;
    short_questions: Array<{
      question: string;
      answer_key: string;
      marking_scheme: string;
      marks: number;
      clo_code: string;
      difficulty: string;
    }>;
    long_questions: Array<{
      question: string;
      answer_key: string;
      marking_scheme: string;
      marks: number;
      clo_code: string;
      difficulty: string;
    }>;
  } | null>(null);
  const [savingPaper, setSavingPaper] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [bpList, cloList, paperList] = await Promise.all([
      apiFetch<ExamBlueprintResponse[]>(`/api/courses/${courseId}/blueprints`),
      apiFetch<CLOResponse[]>(`/api/courses/${courseId}/clos`),
      apiFetch<ExamPaperResponse[]>(`/api/courses/${courseId}/exam-papers`),
    ]);
    setBlueprints(bpList);
    setClos(cloList);
    setPapers(paperList);
  }, [courseId]);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  async function handleGenerate(e: FormEvent) {
    e.preventDefault();
    setGenerating(true);
    setNotice(null);
    try {
      await apiFetch<ExamPaperResponse>(`/api/courses/${courseId}/exam-papers/generate`, {
        method: "POST",
        timeoutMs: 95_000,
        body: JSON.stringify({
          title: title.trim(),
          blueprint_id: selectedBpId ? Number(selectedBpId) : null,
          total_marks: Number(totalMarks),
          duration_minutes: Number(duration),
          difficulty,
          selected_clo_codes: clos.map((c) => c.code),
          topics_text: topics.trim() || null,
        }),
      });
      setNotice({ type: "success", text: "Exam paper, answer key, and marking scheme generated." });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Exam paper generation failed." });
    } finally {
      setGenerating(false);
    }
  }

  async function handleDelete(paper: ExamPaperResponse) {
    if (!window.confirm(`Delete exam paper "${paper.title}"?`)) return;
    await apiFetch(`/api/exam-papers/${paper.id}`, { method: "DELETE" });
    if (editingPaperId === paper.id) {
      setEditingPaperId(null);
      setPaperDraft(null);
    }
    await loadData();
  }

  function startEditPaper(paper: ExamPaperResponse) {
    setNotice(null);
    setEditingPaperId(paper.id);
    setPaperDraft({
      title: paper.title,
      total_marks: paper.total_marks,
      duration_minutes: paper.duration_minutes,
      difficulty: (paper.difficulty as ExamDifficulty) || "Mixed",
      instructions: paper.instructions || paper.sections.instructions || "",
      mcqs: (paper.sections.mcqs || []).map((q) => ({
        question: q.question || "",
        options: Array.isArray(q.options) && q.options.length > 0 ? [...q.options] : ["", "", "", ""],
        correct_answer: q.correct_answer || "A",
        explanation: q.explanation || "",
        marks: Number(q.marks) || 1,
        clo_code: q.clo_code || "",
        difficulty: q.difficulty || "Medium",
      })),
      short_questions: (paper.sections.short_questions || []).map((q) => ({
        question: q.question || "",
        answer_key: q.answer_key || "",
        marking_scheme: q.marking_scheme || "",
        marks: Number(q.marks) || 5,
        clo_code: q.clo_code || "",
        difficulty: q.difficulty || "Medium",
      })),
      long_questions: (paper.sections.long_questions || []).map((q) => ({
        question: q.question || "",
        answer_key: q.answer_key || "",
        marking_scheme: q.marking_scheme || "",
        marks: Number(q.marks) || 10,
        clo_code: q.clo_code || "",
        difficulty: q.difficulty || "Medium",
      })),
    });
  }

  function cancelEditPaper() {
    setEditingPaperId(null);
    setPaperDraft(null);
  }

  async function handleSavePaper(e: FormEvent, paperId: number) {
    e.preventDefault();
    if (!paperDraft) return;
    setSavingPaper(true);
    setNotice(null);
    try {
      await apiFetch<ExamPaperResponse>(`/api/exam-papers/${paperId}`, {
        method: "PUT",
        body: JSON.stringify({
          title: paperDraft.title.trim(),
          total_marks: Number(paperDraft.total_marks),
          duration_minutes: Number(paperDraft.duration_minutes),
          difficulty: paperDraft.difficulty,
          instructions: paperDraft.instructions.trim() || null,
          sections: {
            instructions: paperDraft.instructions.trim() || null,
            mcqs: paperDraft.mcqs.map((q) => ({
              question: q.question.trim(),
              options: q.options.map((o) => o.trim()),
              correct_answer: q.correct_answer.trim().toUpperCase(),
              explanation: q.explanation.trim() || null,
              marks: Math.max(0.5, Number(q.marks) || 1),
              clo_code: q.clo_code.trim().toUpperCase() || null,
              difficulty: q.difficulty.trim() || "Medium",
            })),
            short_questions: paperDraft.short_questions.map((q) => ({
              question: q.question.trim(),
              answer_key: q.answer_key.trim() || null,
              marking_scheme: q.marking_scheme.trim() || null,
              marks: Math.max(0.5, Number(q.marks) || 1),
              clo_code: q.clo_code.trim().toUpperCase() || null,
              difficulty: q.difficulty.trim() || "Medium",
            })),
            long_questions: paperDraft.long_questions.map((q) => ({
              question: q.question.trim(),
              answer_key: q.answer_key.trim() || null,
              marking_scheme: q.marking_scheme.trim() || null,
              marks: Math.max(0.5, Number(q.marks) || 1),
              clo_code: q.clo_code.trim().toUpperCase() || null,
              difficulty: q.difficulty.trim() || "Medium",
            })),
          },
        }),
      });
      setNotice({ type: "success", text: "Exam paper updated and re-validated. PDF/DOCX exports now reflect your edits." });
      setEditingPaperId(null);
      setPaperDraft(null);
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to save exam paper." });
    } finally {
      setSavingPaper(false);
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">Exam Paper Generator</h2>
        <p className="mt-1 text-xs text-muted">
          Generates MCQs, short questions, long questions, answer keys, and marking schemes grounded in your indexed course material (RAG). Export as PDF (ReportLab) or DOCX.
        </p>
        <form onSubmit={handleGenerate} className="mt-4 grid gap-3 sm:grid-cols-2">
          <label className="text-xs">
            <span className="font-medium text-charcoal">Paper Title *</span>
            <input required value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls} />
          </label>
          <label className="text-xs">
            <span className="font-medium text-charcoal">Follow Blueprint (optional)</span>
            <select value={selectedBpId} onChange={(e) => setSelectedBpId(e.target.value)} className={inputCls}>
              <option value="">No blueprint (use fields below)</option>
              {blueprints.map((bp) => (
                <option key={bp.id} value={String(bp.id)}>
                  [{bp.status.toUpperCase()}] {bp.title} ({bp.total_marks}m)
                </option>
              ))}
            </select>
          </label>
          {!selectedBpId && (
            <>
              <label className="text-xs">
                <span className="font-medium text-charcoal">Total Marks</span>
                <input type="number" min={1} value={totalMarks} onChange={(e) => setTotalMarks(Number(e.target.value))} className={inputCls} />
              </label>
              <label className="text-xs">
                <span className="font-medium text-charcoal">Duration (min) &amp; Difficulty</span>
                <div className="mt-1 flex gap-2">
                  <input type="number" min={15} value={duration} onChange={(e) => setDuration(Number(e.target.value))} className="w-1/2 rounded-sm border border-border bg-canvas px-2 py-2 text-sm" />
                  <select value={difficulty} onChange={(e) => setDifficulty(e.target.value as ExamDifficulty)} className="w-1/2 rounded-sm border border-border bg-canvas px-2 py-2 text-sm">
                    <option value="Medium">Medium</option>
                    <option value="Hard">Hard</option>
                    <option value="Mixed">Mixed</option>
                  </select>
                </div>
              </label>
            </>
          )}
          <label className="text-xs sm:col-span-2">
            <span className="font-medium text-charcoal">Topics Focus (optional)</span>
            <input value={topics} onChange={(e) => setTopics(e.target.value)} placeholder="Approved syllabus units or topics" className={inputCls} />
          </label>
          <div className="sm:col-span-2">
            <button
              type="submit"
              disabled={generating}
              className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
            >
              {generating ? "Generating Exam Paper..." : "Generate Exam Paper & Answer Key"}
            </button>
          </div>
        </form>
      </section>

      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-charcoal">Generated Exam Papers ({papers.length})</h3>
        {papers.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No exam papers generated yet.</p>
        ) : (
          papers.map((paper) => {
            const mode = viewMode[paper.id] ?? "paper";
            const mcqs = paper.sections.mcqs ?? [];
            const shortQs = paper.sections.short_questions ?? [];
            const longQs = paper.sections.long_questions ?? [];
            const isEditing = editingPaperId === paper.id && paperDraft !== null;
            const draftSum = isEditing
              ? paperDraft.mcqs.reduce((a, q) => a + (Number(q.marks) || 0), 0) +
                paperDraft.short_questions.reduce((a, q) => a + (Number(q.marks) || 0), 0) +
                paperDraft.long_questions.reduce((a, q) => a + (Number(q.marks) || 0), 0)
              : 0;
            return (
              <div key={paper.id} className="space-y-3 rounded-md border border-border bg-surface p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h4 className="font-serif text-lg font-semibold text-charcoal">{paper.title}</h4>
                    <p className="text-xs text-muted">
                      {paper.total_marks} marks · {paper.duration_minutes} min · {paper.difficulty} · {paper.sources.length} RAG source(s)
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2 text-xs">
                    {!isEditing && (
                      <button
                        type="button"
                        onClick={() => startEditPaper(paper)}
                        className="rounded-sm border border-accent px-2.5 py-1 font-medium text-accent hover:bg-accent-soft"
                      >
                        Edit Paper
                      </button>
                    )}
                    <a href={getExamExportUrl(paper.id, "pdf", "paper")} className="rounded-sm bg-accent px-2.5 py-1 text-white hover:bg-accent-hover">Paper PDF</a>
                    <a href={getExamExportUrl(paper.id, "docx", "paper")} className="rounded-sm border border-accent px-2.5 py-1 text-accent hover:bg-accent-soft">Paper DOCX</a>
                    <a href={getExamExportUrl(paper.id, "pdf", "answer_key")} className="rounded-sm border border-border px-2.5 py-1 hover:border-charcoal">Key PDF</a>
                    <a href={getExamExportUrl(paper.id, "docx", "answer_key")} className="rounded-sm border border-border px-2.5 py-1 hover:border-charcoal">Key DOCX</a>
                    <button type="button" onClick={() => handleDelete(paper)} className="px-1.5 text-terracotta hover:underline">Delete</button>
                  </div>
                </div>

                {isEditing ? (
                  <form onSubmit={(e) => handleSavePaper(e, paper.id)} className="space-y-5 border-t border-border pt-4 text-xs">
                    <div className="grid gap-3 sm:grid-cols-4">
                      <label className="sm:col-span-2">
                        <span className="font-medium text-charcoal">Paper Title *</span>
                        <input
                          required
                          value={paperDraft.title}
                          onChange={(e) => setPaperDraft({ ...paperDraft, title: e.target.value })}
                          className={inputCls}
                        />
                      </label>
                      <label>
                        <span className="font-medium text-charcoal">Total Marks *</span>
                        <input
                          type="number"
                          min={1}
                          step={0.5}
                          required
                          value={paperDraft.total_marks}
                          onChange={(e) => setPaperDraft({ ...paperDraft, total_marks: Number(e.target.value) })}
                          className={inputCls}
                        />
                      </label>
                      <label>
                        <span className="font-medium text-charcoal">Duration (min) &amp; Difficulty</span>
                        <div className="mt-1 flex gap-1.5">
                          <input
                            type="number"
                            min={15}
                            max={360}
                            required
                            value={paperDraft.duration_minutes}
                            onChange={(e) => setPaperDraft({ ...paperDraft, duration_minutes: Number(e.target.value) })}
                            className="w-1/2 rounded-sm border border-border bg-canvas px-2 py-2 text-sm"
                          />
                          <select
                            value={paperDraft.difficulty}
                            onChange={(e) => setPaperDraft({ ...paperDraft, difficulty: e.target.value as ExamDifficulty })}
                            className="w-1/2 rounded-sm border border-border bg-canvas px-2 py-2 text-sm"
                          >
                            <option value="Medium">Medium</option>
                            <option value="Hard">Hard</option>
                            <option value="Mixed">Mixed</option>
                          </select>
                        </div>
                      </label>
                    </div>

                    <label className="block">
                      <span className="font-medium text-charcoal">General Instructions</span>
                      <textarea
                        rows={2}
                        value={paperDraft.instructions}
                        onChange={(e) => setPaperDraft({ ...paperDraft, instructions: e.target.value })}
                        className={inputCls}
                      />
                    </label>

                    {/* Section A — MCQs */}
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between">
                        <p className="font-semibold text-accent">Section A — MCQs ({paperDraft.mcqs.length})</p>
                        <button
                          type="button"
                          onClick={() =>
                            setPaperDraft({
                              ...paperDraft,
                              mcqs: [
                                ...paperDraft.mcqs,
                                {
                                  question: "",
                                  options: ["Option A", "Option B", "Option C", "Option D"],
                                  correct_answer: "A",
                                  explanation: "",
                                  marks: 2,
                                  clo_code: clos[0]?.code || "CLO-1",
                                  difficulty: "Medium",
                                },
                              ],
                            })
                          }
                          className="rounded-sm border border-accent px-2 py-0.5 text-accent hover:bg-accent-soft"
                        >
                          + Add MCQ
                        </button>
                      </div>
                      {paperDraft.mcqs.map((q, idx) => (
                        <div key={idx} className="space-y-2 rounded-sm border border-border bg-canvas p-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-charcoal">Q{idx + 1}</span>
                            <div className="flex items-center gap-2">
                              <input
                                type="number"
                                min={0.5}
                                step={0.5}
                                required
                                value={q.marks}
                                onChange={(e) => {
                                  const next = [...paperDraft.mcqs];
                                  next[idx] = { ...q, marks: Number(e.target.value) };
                                  setPaperDraft({ ...paperDraft, mcqs: next });
                                }}
                                className="w-16 rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                                title="Marks"
                              />
                              <input
                                value={q.clo_code}
                                placeholder="CLO-1"
                                onChange={(e) => {
                                  const next = [...paperDraft.mcqs];
                                  next[idx] = { ...q, clo_code: e.target.value };
                                  setPaperDraft({ ...paperDraft, mcqs: next });
                                }}
                                className="w-20 rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                                title="CLO"
                              />
                              <select
                                value={q.difficulty}
                                onChange={(e) => {
                                  const next = [...paperDraft.mcqs];
                                  next[idx] = { ...q, difficulty: e.target.value };
                                  setPaperDraft({ ...paperDraft, mcqs: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                              >
                                <option value="Easy">Easy</option>
                                <option value="Medium">Medium</option>
                                <option value="Hard">Hard</option>
                              </select>
                              <button
                                type="button"
                                onClick={() => setPaperDraft({ ...paperDraft, mcqs: paperDraft.mcqs.filter((_, i) => i !== idx) })}
                                className="text-terracotta hover:underline"
                              >
                                Remove
                              </button>
                            </div>
                          </div>
                          <textarea
                            required
                            rows={2}
                            placeholder="MCQ question text"
                            value={q.question}
                            onChange={(e) => {
                              const next = [...paperDraft.mcqs];
                              next[idx] = { ...q, question: e.target.value };
                              setPaperDraft({ ...paperDraft, mcqs: next });
                            }}
                            className="w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs"
                          />
                          <div className="grid gap-1.5 sm:grid-cols-2">
                            {q.options.map((opt, oi) => (
                              <div key={oi} className="flex items-center gap-1.5">
                                <span className="w-4 font-semibold text-muted">{String.fromCharCode(65 + oi)}.</span>
                                <input
                                  value={opt}
                                  placeholder={`Option ${String.fromCharCode(65 + oi)}`}
                                  onChange={(e) => {
                                    const next = [...paperDraft.mcqs];
                                    const opts = [...q.options];
                                    opts[oi] = e.target.value;
                                    next[idx] = { ...q, options: opts };
                                    setPaperDraft({ ...paperDraft, mcqs: next });
                                  }}
                                  className="w-full rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                                />
                              </div>
                            ))}
                          </div>
                          <div className="grid gap-2 sm:grid-cols-4">
                            <label>
                              <span className="text-[11px] text-muted">Correct Answer</span>
                              <select
                                value={q.correct_answer || "A"}
                                onChange={(e) => {
                                  const next = [...paperDraft.mcqs];
                                  next[idx] = { ...q, correct_answer: e.target.value };
                                  setPaperDraft({ ...paperDraft, mcqs: next });
                                }}
                                className="mt-0.5 w-full rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                              >
                                {q.options.map((_, oi) => {
                                  const letter = String.fromCharCode(65 + oi);
                                  return <option key={letter} value={letter}>{letter}</option>;
                                })}
                              </select>
                            </label>
                            <label className="sm:col-span-3">
                              <span className="text-[11px] text-muted">Explanation (Answer Key)</span>
                              <input
                                value={q.explanation}
                                onChange={(e) => {
                                  const next = [...paperDraft.mcqs];
                                  next[idx] = { ...q, explanation: e.target.value };
                                  setPaperDraft({ ...paperDraft, mcqs: next });
                                }}
                                className="mt-0.5 w-full rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                              />
                            </label>
                          </div>
                        </div>
                      ))}
                    </div>

                    {/* Section B — Short Questions */}
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between">
                        <p className="font-semibold text-accent">Section B — Short Questions ({paperDraft.short_questions.length})</p>
                        <button
                          type="button"
                          onClick={() =>
                            setPaperDraft({
                              ...paperDraft,
                              short_questions: [
                                ...paperDraft.short_questions,
                                {
                                  question: "",
                                  answer_key: "",
                                  marking_scheme: "",
                                  marks: 5,
                                  clo_code: clos[0]?.code || "CLO-1",
                                  difficulty: "Medium",
                                },
                              ],
                            })
                          }
                          className="rounded-sm border border-accent px-2 py-0.5 text-accent hover:bg-accent-soft"
                        >
                          + Add Short Question
                        </button>
                      </div>
                      {paperDraft.short_questions.map((q, idx) => (
                        <div key={idx} className="space-y-2 rounded-sm border border-border bg-canvas p-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-charcoal">Q{paperDraft.mcqs.length + idx + 1}</span>
                            <div className="flex items-center gap-2">
                              <input
                                type="number"
                                min={0.5}
                                step={0.5}
                                required
                                value={q.marks}
                                onChange={(e) => {
                                  const next = [...paperDraft.short_questions];
                                  next[idx] = { ...q, marks: Number(e.target.value) };
                                  setPaperDraft({ ...paperDraft, short_questions: next });
                                }}
                                className="w-16 rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                                title="Marks"
                              />
                              <input
                                value={q.clo_code}
                                placeholder="CLO-1"
                                onChange={(e) => {
                                  const next = [...paperDraft.short_questions];
                                  next[idx] = { ...q, clo_code: e.target.value };
                                  setPaperDraft({ ...paperDraft, short_questions: next });
                                }}
                                className="w-20 rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                                title="CLO"
                              />
                              <select
                                value={q.difficulty}
                                onChange={(e) => {
                                  const next = [...paperDraft.short_questions];
                                  next[idx] = { ...q, difficulty: e.target.value };
                                  setPaperDraft({ ...paperDraft, short_questions: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                              >
                                <option value="Easy">Easy</option>
                                <option value="Medium">Medium</option>
                                <option value="Hard">Hard</option>
                              </select>
                              <button
                                type="button"
                                onClick={() =>
                                  setPaperDraft({
                                    ...paperDraft,
                                    short_questions: paperDraft.short_questions.filter((_, i) => i !== idx),
                                  })
                                }
                                className="text-terracotta hover:underline"
                              >
                                Remove
                              </button>
                            </div>
                          </div>
                          <textarea
                            required
                            rows={2}
                            placeholder="Short question text"
                            value={q.question}
                            onChange={(e) => {
                              const next = [...paperDraft.short_questions];
                              next[idx] = { ...q, question: e.target.value };
                              setPaperDraft({ ...paperDraft, short_questions: next });
                            }}
                            className="w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs"
                          />
                          <div className="grid gap-2 sm:grid-cols-2">
                            <textarea
                              rows={2}
                              placeholder="Model answer (Key only)"
                              value={q.answer_key}
                              onChange={(e) => {
                                const next = [...paperDraft.short_questions];
                                next[idx] = { ...q, answer_key: e.target.value };
                                setPaperDraft({ ...paperDraft, short_questions: next });
                              }}
                              className="w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs"
                            />
                            <textarea
                              rows={2}
                              placeholder="Marking scheme (Key only)"
                              value={q.marking_scheme}
                              onChange={(e) => {
                                const next = [...paperDraft.short_questions];
                                next[idx] = { ...q, marking_scheme: e.target.value };
                                setPaperDraft({ ...paperDraft, short_questions: next });
                              }}
                              className="w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs"
                            />
                          </div>
                        </div>
                      ))}
                    </div>

                    {/* Section C — Long Questions */}
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between">
                        <p className="font-semibold text-accent">Section C — Long Questions ({paperDraft.long_questions.length})</p>
                        <button
                          type="button"
                          onClick={() =>
                            setPaperDraft({
                              ...paperDraft,
                              long_questions: [
                                ...paperDraft.long_questions,
                                {
                                  question: "",
                                  answer_key: "",
                                  marking_scheme: "",
                                  marks: 10,
                                  clo_code: clos[0]?.code || "CLO-1",
                                  difficulty: "Medium",
                                },
                              ],
                            })
                          }
                          className="rounded-sm border border-accent px-2 py-0.5 text-accent hover:bg-accent-soft"
                        >
                          + Add Long Question
                        </button>
                      </div>
                      {paperDraft.long_questions.map((q, idx) => (
                        <div key={idx} className="space-y-2 rounded-sm border border-border bg-canvas p-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-charcoal">
                              Q{paperDraft.mcqs.length + paperDraft.short_questions.length + idx + 1}
                            </span>
                            <div className="flex items-center gap-2">
                              <input
                                type="number"
                                min={0.5}
                                step={0.5}
                                required
                                value={q.marks}
                                onChange={(e) => {
                                  const next = [...paperDraft.long_questions];
                                  next[idx] = { ...q, marks: Number(e.target.value) };
                                  setPaperDraft({ ...paperDraft, long_questions: next });
                                }}
                                className="w-16 rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                                title="Marks"
                              />
                              <input
                                value={q.clo_code}
                                placeholder="CLO-1"
                                onChange={(e) => {
                                  const next = [...paperDraft.long_questions];
                                  next[idx] = { ...q, clo_code: e.target.value };
                                  setPaperDraft({ ...paperDraft, long_questions: next });
                                }}
                                className="w-20 rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                                title="CLO"
                              />
                              <select
                                value={q.difficulty}
                                onChange={(e) => {
                                  const next = [...paperDraft.long_questions];
                                  next[idx] = { ...q, difficulty: e.target.value };
                                  setPaperDraft({ ...paperDraft, long_questions: next });
                                }}
                                className="rounded-sm border border-border bg-surface px-2 py-1 text-xs"
                              >
                                <option value="Easy">Easy</option>
                                <option value="Medium">Medium</option>
                                <option value="Hard">Hard</option>
                              </select>
                              <button
                                type="button"
                                onClick={() =>
                                  setPaperDraft({
                                    ...paperDraft,
                                    long_questions: paperDraft.long_questions.filter((_, i) => i !== idx),
                                  })
                                }
                                className="text-terracotta hover:underline"
                              >
                                Remove
                              </button>
                            </div>
                          </div>
                          <textarea
                            required
                            rows={3}
                            placeholder="Long question text"
                            value={q.question}
                            onChange={(e) => {
                              const next = [...paperDraft.long_questions];
                              next[idx] = { ...q, question: e.target.value };
                              setPaperDraft({ ...paperDraft, long_questions: next });
                            }}
                            className="w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs"
                          />
                          <div className="grid gap-2 sm:grid-cols-2">
                            <textarea
                              rows={2}
                              placeholder="Model answer (Key only)"
                              value={q.answer_key}
                              onChange={(e) => {
                                const next = [...paperDraft.long_questions];
                                next[idx] = { ...q, answer_key: e.target.value };
                                setPaperDraft({ ...paperDraft, long_questions: next });
                              }}
                              className="w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs"
                            />
                            <textarea
                              rows={2}
                              placeholder="Marking scheme (Key only)"
                              value={q.marking_scheme}
                              onChange={(e) => {
                                const next = [...paperDraft.long_questions];
                                next[idx] = { ...q, marking_scheme: e.target.value };
                                setPaperDraft({ ...paperDraft, long_questions: next });
                              }}
                              className="w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs"
                            />
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
                      <span className={Math.abs(draftSum - Number(paperDraft.total_marks)) < 1e-6 ? "text-accent" : "text-terracotta"}>
                        Edited questions sum: <strong>{Math.round(draftSum * 100) / 100}</strong> / {paperDraft.total_marks} marks
                      </span>
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={cancelEditPaper}
                          className="rounded-sm border border-border px-3 py-1.5 hover:border-charcoal"
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          disabled={savingPaper}
                          className="rounded-sm bg-accent px-4 py-1.5 font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                        >
                          {savingPaper ? "Saving..." : "Save Changes"}
                        </button>
                      </div>
                    </div>
                  </form>
                ) : (
                  <>
                    <ValidationSummary data={paper.validation} />

                    <div className="flex gap-2 border-b border-border text-xs">
                      <button
                        type="button"
                        onClick={() => setViewMode((p) => ({ ...p, [paper.id]: "paper" }))}
                        className={`border-b-2 px-3 py-1.5 font-medium ${mode === "paper" ? "border-accent text-accent" : "border-transparent text-muted"}`}
                      >
                        Question Paper
                      </button>
                      <button
                        type="button"
                        onClick={() => setViewMode((p) => ({ ...p, [paper.id]: "answer_key" }))}
                        className={`border-b-2 px-3 py-1.5 font-medium ${mode === "answer_key" ? "border-accent text-accent" : "border-transparent text-muted"}`}
                      >
                        Answer Key &amp; Marking Scheme
                      </button>
                    </div>

                    <div className="space-y-3 text-xs">
                      {mcqs.length > 0 && (
                        <div>
                          <p className="font-semibold text-accent">Section A — MCQs ({mcqs.length})</p>
                          <ul className="mt-1.5 space-y-2">
                            {mcqs.map((q, i) => (
                              <li key={i} className="rounded-sm bg-canvas p-2.5">
                                <p className="font-medium text-charcoal">Q{i + 1}. {q.question} <span className="text-muted">[{q.marks}m{q.clo_code ? ` · ${q.clo_code}` : ""}]</span></p>
                                <p className="mt-1 text-muted">{q.options.map((o, oi) => `${String.fromCharCode(65 + oi)}. ${o}`).join("   ")}</p>
                                {mode === "answer_key" && (
                                  <p className="mt-1 text-accent"><strong>Answer: {q.correct_answer}</strong>{q.explanation ? ` — ${q.explanation}` : ""}</p>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {shortQs.length > 0 && (
                        <div>
                          <p className="font-semibold text-accent">Section B — Short Questions ({shortQs.length})</p>
                          <ul className="mt-1.5 space-y-2">
                            {shortQs.map((q, i) => (
                              <li key={i} className="rounded-sm bg-canvas p-2.5">
                                <p className="font-medium text-charcoal">Q{mcqs.length + i + 1}. {q.question} <span className="text-muted">[{q.marks}m{q.clo_code ? ` · ${q.clo_code}` : ""}]</span></p>
                                {mode === "answer_key" && (
                                  <div className="mt-1 space-y-0.5 text-muted">
                                    {q.answer_key && <p><strong className="text-accent">Model Answer:</strong> {q.answer_key}</p>}
                                    {q.marking_scheme && <p><strong className="text-accent">Marking Scheme:</strong> {q.marking_scheme}</p>}
                                  </div>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {longQs.length > 0 && (
                        <div>
                          <p className="font-semibold text-accent">Section C — Long Questions ({longQs.length})</p>
                          <ul className="mt-1.5 space-y-2">
                            {longQs.map((q, i) => (
                              <li key={i} className="rounded-sm bg-canvas p-2.5">
                                <p className="font-medium text-charcoal">Q{mcqs.length + shortQs.length + i + 1}. {q.question} <span className="text-muted">[{q.marks}m{q.clo_code ? ` · ${q.clo_code}` : ""}]</span></p>
                                {mode === "answer_key" && (
                                  <div className="mt-1 space-y-0.5 text-muted">
                                    {q.answer_key && <p><strong className="text-accent">Model Answer:</strong> {q.answer_key}</p>}
                                    {q.marking_scheme && <p><strong className="text-accent">Marking Scheme:</strong> {q.marking_scheme}</p>}
                                  </div>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
            );
          })
        )}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 4. Examination Paper Checker
// ---------------------------------------------------------------------------

export function PaperCheckerModule({ courseId }: { courseId: number }) {
  const [reports, setReports] = useState<PaperCheckReportResponse[]>([]);
  const [mode, setMode] = useState<"upload" | "paste">("upload");
  const [label, setLabel] = useState("Midterm Draft Review");
  const [expectedMarks, setExpectedMarks] = useState<string>("");
  const [examText, setExamText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [checking, setChecking] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadReports = useCallback(async () => {
    const list = await apiFetch<PaperCheckReportResponse[]>(`/api/courses/${courseId}/paper-checks`);
    setReports(list);
  }, [courseId]);

  useEffect(() => {
    loadReports().catch(() => {});
  }, [loadReports]);

  async function handleCheck(e: FormEvent) {
    e.preventDefault();
    setChecking(true);
    setNotice(null);
    try {
      if (mode === "upload") {
        if (!file) {
          setNotice({ type: "error", text: "Choose a PDF or DOCX exam paper to check." });
          setChecking(false);
          return;
        }
        const fd = new FormData();
        fd.append("source_label", label.trim());
        if (expectedMarks.trim()) fd.append("expected_total_marks", expectedMarks.trim());
        fd.append("file", file);
        await apiFetch<PaperCheckReportResponse>(`/api/courses/${courseId}/paper-checks/upload`, {
          method: "POST",
          timeoutMs: 95_000,
          body: fd,
        });
      } else {
        await apiFetch<PaperCheckReportResponse>(`/api/courses/${courseId}/paper-checks/text`, {
          method: "POST",
          timeoutMs: 95_000,
          body: JSON.stringify({
            source_label: label.trim(),
            exam_text: examText.trim(),
            expected_total_marks: expectedMarks.trim() ? Number(expectedMarks) : null,
          }),
        });
      }
      setNotice({ type: "success", text: "Examination paper audit completed." });
      setExamText("");
      setFile(null);
      await loadReports();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Paper check failed." });
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">Examination Paper Checker</h2>
        <p className="mt-1 text-xs text-muted">
          Upload an existing PDF/DOCX paper or paste exam text to audit CLO coverage, marks balance, duplicate questions, ambiguity, out-of-syllabus items, and difficulty balance.
        </p>

        <div className="mt-4 flex gap-2 text-xs">
          <button type="button" onClick={() => setMode("upload")} className={`rounded-sm px-3 py-1.5 font-medium ${mode === "upload" ? "bg-accent text-white" : "border border-border text-charcoal"}`}>Upload PDF/DOCX</button>
          <button type="button" onClick={() => setMode("paste")} className={`rounded-sm px-3 py-1.5 font-medium ${mode === "paste" ? "bg-accent text-white" : "border border-border text-charcoal"}`}>Paste Exam Text</button>
        </div>

        <form onSubmit={handleCheck} className="mt-4 grid gap-3 sm:grid-cols-2">
          <label className="text-xs">
            <span className="font-medium text-charcoal">Report Label *</span>
            <input required value={label} onChange={(e) => setLabel(e.target.value)} className={inputCls} />
          </label>
          <label className="text-xs">
            <span className="font-medium text-charcoal">Expected Total Marks (optional)</span>
            <input type="number" min={1} value={expectedMarks} onChange={(e) => setExpectedMarks(e.target.value)} className={inputCls} />
          </label>
          {mode === "upload" ? (
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">Exam Paper File (PDF / DOCX) *</span>
              <input type="file" accept=".pdf,.docx" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} className={inputCls} />
            </label>
          ) : (
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">Exam Paper Text *</span>
              <textarea required rows={6} value={examText} onChange={(e) => setExamText(e.target.value)} placeholder="Paste the full examination questions and marks..." className={inputCls} />
            </label>
          )}
          <div className="sm:col-span-2">
            <button type="submit" disabled={checking} className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60">
              {checking ? "Checking Paper..." : "Run Quality Audit"}
            </button>
          </div>
        </form>
      </section>

      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-charcoal">Audit Reports ({reports.length})</h3>
        {reports.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No paper checks run yet.</p>
        ) : (
          reports.map((rep) => (
            <div key={rep.id} className="space-y-3 rounded-md border border-border bg-surface p-5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="font-serif text-lg font-semibold text-charcoal">{rep.source_label}</h4>
                  <p className="text-muted">
                    {rep.source_file_name ? `File: ${rep.source_file_name} · ` : ""}
                    {new Date(rep.created_at).toLocaleString()}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    await apiFetch(`/api/paper-checks/${rep.id}`, { method: "DELETE" });
                    await loadReports();
                  }}
                  className="text-terracotta hover:underline"
                >
                  Delete
                </button>
              </div>
              <p className="text-sm text-charcoal">{rep.report.summary}</p>
              <ValidationSummary data={rep.report.marks_distribution} />

              {rep.report.duplicate_questions && rep.report.duplicate_questions.length > 0 && (
                <div className="rounded-sm border border-terracotta/40 bg-terracotta-soft p-3 text-terracotta">
                  <p className="font-medium">Duplicate / Similar Questions</p>
                  <ul className="mt-1 list-disc pl-4">
                    {rep.report.duplicate_questions.map((d, i) => (
                      <li key={i}>{d.question_a} &amp; {d.question_b}: {d.reason}</li>
                    ))}
                  </ul>
                </div>
              )}

              {rep.report.ambiguous_questions && rep.report.ambiguous_questions.length > 0 && (
                <div className="rounded-sm bg-canvas p-3">
                  <p className="font-medium text-charcoal">Ambiguous Questions</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
                    {rep.report.ambiguous_questions.map((a, i) => (
                      <li key={i}><strong>{a.label}:</strong> {a.issue}{a.suggestion ? ` → ${a.suggestion}` : ""}</li>
                    ))}
                  </ul>
                </div>
              )}

              {rep.report.out_of_syllabus_questions && rep.report.out_of_syllabus_questions.length > 0 && (
                <div className="rounded-sm border border-terracotta/40 bg-terracotta-soft p-3 text-terracotta">
                  <p className="font-medium">Out-of-Syllabus Flags</p>
                  <ul className="mt-1 list-disc pl-4">
                    {rep.report.out_of_syllabus_questions.map((o, i) => (
                      <li key={i}><strong>{o.label}:</strong> {o.reason}</li>
                    ))}
                  </ul>
                </div>
              )}

              {rep.report.difficulty_assessment && (
                <p className="text-muted"><strong className="text-charcoal">Difficulty Balance:</strong> {rep.report.difficulty_assessment}</p>
              )}

              {rep.report.recommendations && rep.report.recommendations.length > 0 && (
                <div className="rounded-sm bg-sidebar p-3">
                  <p className="font-medium text-charcoal">Recommendations</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
                    {rep.report.recommendations.map((r, i) => <li key={i}>{r}</li>)}
                  </ul>
                </div>
              )}
            </div>
          ))
        )}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 5. Assignment & Rubric Creator
// ---------------------------------------------------------------------------

export function AssignmentRubricModule({ courseId }: { courseId: number }) {
  const [clos, setClos] = useState<CLOResponse[]>([]);
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [panel, setPanel] = useState<"create" | "upload" | "drafts" | "published">("create");

  // AI / Manual create fields
  const [title, setTitle] = useState("Assignment 1 — Schema Design");
  const [topic, setTopic] = useState("Entity-Relationship Modeling and Normalization");
  const [selectedClos, setSelectedClos] = useState<string[]>([]);
  const [totalMarks, setTotalMarks] = useState(20);
  const [dueDate, setDueDate] = useState("");
  const [generating, setGenerating] = useState(false);

  // External PDF/DOCX upload fields
  const [upTitle, setUpTitle] = useState("");
  const [upTotalMarks, setUpTotalMarks] = useState(20);
  const [upDueDate, setUpDueDate] = useState("");
  const [upObjective, setUpObjective] = useState("");
  const [upInstructions, setUpInstructions] = useState("");
  const [upClos, setUpClos] = useState<string[]>([]);
  const [upNotes, setUpNotes] = useState("");
  const [upFile, setUpFile] = useState<File | null>(null);
  const [upFileKey, setUpFileKey] = useState(0);
  const [uploading, setUploading] = useState(false);

  // Shared editor state
  const [editing, setEditing] = useState<AssignmentResponse | null>(null);
  const [isNewManual, setIsNewManual] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editObjective, setEditObjective] = useState("");
  const [editInstructions, setEditInstructions] = useState("");
  const [editTotal, setEditTotal] = useState(20);
  const [editDueDate, setEditDueDate] = useState("");
  const [editSelectedClos, setEditSelectedClos] = useState<string[]>([]);
  const [editQuestions, setEditQuestions] = useState<AssignmentQuestion[]>([]);
  const [editCriteria, setEditCriteria] = useState<RubricCriterion[]>([]);
  const [editAnswerKey, setEditAnswerKey] = useState<AssignmentAnswerKeyItem[]>([]);
  const [editAnswersApproved, setEditAnswersApproved] = useState(false);
  const [editAllowLate, setEditAllowLate] = useState(false);
  const [editAllowResubmit, setEditAllowResubmit] = useState(true);
  const [editInstructorNotes, setEditInstructorNotes] = useState("");
  const [akFile, setAkFile] = useState<File | null>(null);
  const [akUploading, setAkUploading] = useState(false);
  const [akGenerating, setAkGenerating] = useState(false);
  const [viewingSubmissionsFor, setViewingSubmissionsFor] = useState<AssignmentResponse | null>(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [cloList, aList] = await Promise.all([
      apiFetch<CLOResponse[]>(`/api/courses/${courseId}/clos`),
      apiFetch<AssignmentResponse[]>(`/api/courses/${courseId}/assignments`),
    ]);
    setClos(cloList);
    setSelectedClos((prev) =>
      prev.length > 0 ? prev.filter((c) => cloList.some((x) => x.code === c)) : cloList.map((c) => c.code)
    );
    setAssignments(aList);
  }, [courseId]);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  function openEditor(a: AssignmentResponse) {
    setIsNewManual(false);
    setEditing(a);
    setEditTitle(a.title);
    setEditObjective(a.objective ?? "");
    setEditInstructions(a.instructions);
    setEditTotal(a.total_marks);
    setEditDueDate(a.due_date ?? "");
    setEditSelectedClos(a.selected_clos ?? []);
    setEditQuestions(a.questions ?? []);
    setEditCriteria(a.rubric_criteria);
    setEditAnswerKey(a.answer_key ?? []);
    setEditAnswersApproved(Boolean(a.answers_approved));
    setEditAllowLate(Boolean(a.allow_late_submissions));
    setEditAllowResubmit(a.allow_resubmission_before_due ?? true);
    setEditInstructorNotes(a.instructor_notes ?? "");
    setAkFile(null);
  }

  function updateAnswerKeyField(
    questionId: string,
    field: keyof AssignmentAnswerKeyItem,
    value: string,
    maxMarks?: number
  ) {
    setEditAnswerKey((prev) => {
      const idx = prev.findIndex((k) => k.question_id === questionId);
      if (idx === -1) {
        return [
          ...prev,
          {
            question_id: questionId,
            model_answer: field === "model_answer" ? value : "",
            solution_steps: field === "solution_steps" ? value : "",
            expected_outcomes: field === "expected_outcomes" ? value : "",
            marking_scheme: field === "marking_scheme" ? value : "",
            max_marks: maxMarks ?? null,
          },
        ];
      }
      return prev.map((k, i) => (i === idx ? { ...k, [field]: value } : k));
    });
  }

  async function handleUploadAnswerKeyFile() {
    if (!editing || !akFile) return;
    setAkUploading(true);
    setNotice(null);
    const fd = new FormData();
    fd.append("file", akFile);
    try {
      const res = await apiFetch<{ answer_key_file_name: string }>(
        `/api/assignments/${editing.id}/answer-key/upload`,
        { method: "POST", body: fd }
      );
      setNotice({
        type: "success",
        text: `Answer key file "${res.answer_key_file_name}" uploaded and approved (instructor-only).`,
      });
      setAkFile(null);
      setEditAnswersApproved(true);
      await loadData();
      const refreshed = await apiFetch<AssignmentResponse>(`/api/assignments/${editing.id}`);
      openEditor(refreshed);
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Answer key upload failed." });
    } finally {
      setAkUploading(false);
    }
  }

  async function handleGenerateDraftAnswerKey() {
    if (!editing) return;
    setAkGenerating(true);
    setNotice(null);
    try {
      const res = await apiFetch<{ answer_key: AssignmentAnswerKeyItem[]; model_id: string }>(
        `/api/assignments/${editing.id}/answer-key/generate`,
        { method: "POST", timeoutMs: 95_000 }
      );
      setEditAnswerKey(res.answer_key);
      setEditAnswersApproved(false);
      setNotice({
        type: "success",
        text: `Draft suggested answer key generated (${res.model_id}). Review and approve before relying on it for grading.`,
      });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not generate suggested answers." });
    } finally {
      setAkGenerating(false);
    }
  }

  function startBlankManualAssignment() {
    setIsNewManual(true);
    setEditing({
      id: 0,
      course_id: courseId,
      course_code: null,
      title: "",
      objective: "",
      instructions: "",
      total_marks: Number(totalMarks) || 20,
      rubric_marks_sum: 0,
      questions_marks_sum: 0,
      is_marks_balanced: false,
      due_date: dueDate || null,
      status: "draft",
      source_type: "structured",
      selected_clos: selectedClos,
      questions: [],
      rubric_criteria: [],
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    setEditTitle(title.trim());
    setEditObjective("");
    setEditInstructions("");
    setEditTotal(Number(totalMarks) || 20);
    setEditDueDate(dueDate);
    setEditSelectedClos(selectedClos);
    setEditQuestions([
      {
        id: "T1",
        label: "Task 1",
        title: "",
        section: "Part A — Analysis",
        prompt: "",
        marks: Number(totalMarks) || 20,
        clo_code: selectedClos[0] ?? clos[0]?.code ?? null,
      },
    ]);
    setEditCriteria([
      {
        id: "C1",
        criterion: "Overall Quality & Alignment",
        description: "Accuracy, completeness, and clarity addressing the assigned tasks.",
        clo_code: selectedClos[0] ?? clos[0]?.code ?? null,
        max_marks: Number(totalMarks) || 20,
        levels: { excellent: "", good: "", satisfactory: "", needs_improvement: "" },
      },
    ]);
    setEditAnswerKey([]);
    setEditAnswersApproved(false);
    setEditAllowLate(false);
    setEditAllowResubmit(true);
    setEditInstructorNotes("");
    setNotice(null);
  }

  async function handleGenerate(e: FormEvent) {
    e.preventDefault();
    if (selectedClos.length === 0) {
      setNotice({ type: "error", text: "Select at least one CLO." });
      return;
    }
    setGenerating(true);
    setNotice(null);
    try {
      const created = await apiFetch<AssignmentResponse>(`/api/courses/${courseId}/assignments/generate`, {
        method: "POST",
        timeoutMs: 95_000,
        body: JSON.stringify({
          title: title.trim(),
          topic: topic.trim(),
          selected_clo_codes: selectedClos,
          total_marks: Number(totalMarks),
          due_date: dueDate.trim() || null,
          difficulty: "Medium",
        }),
      });
      setNotice({
        type: "success",
        text: "Draft assignment generated. Review objective, questions, and rubric below before publishing.",
      });
      await loadData();
      openEditor(created);
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Assignment generation failed." });
    } finally {
      setGenerating(false);
    }
  }

  async function handleUploadExternal(targetStatus: "draft" | "published") {
    if (!upTitle.trim()) {
      setNotice({ type: "error", text: "Enter an assignment title before uploading." });
      return;
    }
    if (!upFile) {
      setNotice({ type: "error", text: "Select a PDF or DOCX assignment file to upload." });
      return;
    }
    setUploading(true);
    setNotice(null);
    const fd = new FormData();
    fd.append("title", upTitle.trim());
    fd.append("total_marks", String(Number(upTotalMarks)));
    if (upDueDate.trim()) fd.append("due_date", upDueDate.trim());
    if (upObjective.trim()) fd.append("objective", upObjective.trim());
    if (upInstructions.trim()) fd.append("instructions", upInstructions.trim());
    if (upClos.length > 0) fd.append("selected_clo_codes", upClos.join(","));
    if (upNotes.trim()) fd.append("instructor_notes", upNotes.trim());
    fd.append("status", targetStatus);
    fd.append("file", upFile);

    try {
      const created = await apiFetch<AssignmentResponse>(`/api/courses/${courseId}/assignments/upload`, {
        method: "POST",
        body: fd,
      });
      setUpTitle("");
      setUpObjective("");
      setUpInstructions("");
      setUpNotes("");
      setUpFile(null);
      setUpFileKey((k) => k + 1);
      setNotice({
        type: "success",
        text:
          targetStatus === "published"
            ? `Uploaded and published "${created.title}". Enrolled students have been notified.`
            : `Uploaded "${created.title}" as a draft. Preview or publish it from Draft Assignments.`,
      });
      await loadData();
      setPanel(targetStatus === "published" ? "published" : "drafts");
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Assignment upload failed." });
    } finally {
      setUploading(false);
    }
  }

  async function saveEditor(targetStatus: "draft" | "published"): Promise<AssignmentResponse | null> {
    if (!editing) return null;
    const isUploaded = editing.source_type === "uploaded";

    if (!editTitle.trim() || editTitle.trim().length < 2) {
      setNotice({ type: "error", text: "Assignment title must be at least 2 characters." });
      return null;
    }

    if (!isUploaded) {
      if (editInstructions.trim().length < 5) {
        setNotice({ type: "error", text: "Assignment instructions must be at least 5 characters." });
        return null;
      }
      const invalidTask = editQuestions.find((q) => q.prompt.trim().length < 3);
      if (invalidTask) {
        setNotice({
          type: "error",
          text: `Task "${invalidTask.label || invalidTask.id}" needs a complete question description before saving.`,
        });
        return null;
      }
      if (targetStatus === "published" && editQuestions.length > 0) {
        const qSum = editQuestions.reduce((acc, q) => acc + Number(q.marks || 0), 0);
        if (Math.abs(qSum - Number(editTotal)) > 1e-6) {
          setNotice({
            type: "error",
            text: `Task marks sum (${qSum}) must equal total marks (${editTotal}) before publishing.`,
          });
          return null;
        }
      }
      if (targetStatus === "published" && editCriteria.length === 0) {
        setNotice({ type: "error", text: "Add at least one rubric criterion before publishing." });
        return null;
      }
    }

    setSaving(true);
    setNotice(null);
    const body = JSON.stringify({
      title: editTitle.trim(),
      objective: editObjective.trim() || null,
      instructions: editInstructions.trim(),
      total_marks: Number(editTotal),
      due_date: editDueDate.trim() || null,
      status: targetStatus,
      selected_clos: editSelectedClos,
      questions: isUploaded ? [] : editQuestions.map((q) => ({ ...q, prompt: q.prompt.trim() })),
      rubric_criteria: editCriteria,
      answer_key: editAnswerKey,
      answers_approved: editAnswersApproved,
      allow_late_submissions: editAllowLate,
      allow_resubmission_before_due: editAllowResubmit,
      instructor_notes: editInstructorNotes.trim() || null,
    });

    try {
      const saved = isNewManual
        ? await apiFetch<AssignmentResponse>(`/api/courses/${courseId}/assignments`, {
            method: "POST",
            body,
          })
        : await apiFetch<AssignmentResponse>(`/api/assignments/${editing.id}`, {
            method: "PUT",
            body,
          });
      setIsNewManual(false);
      setEditing(saved);
      setNotice({
        type: "success",
        text:
          targetStatus === "published"
            ? editing.status === "published"
              ? "Published assignment updated (no duplicate notifications sent)."
              : "Assignment published! Enrolled students have been notified."
            : "Draft saved successfully with all tasks and details.",
      });
      await loadData();
      return saved;
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to save assignment." });
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveAndPreview(
    format: "pdf" | "docx",
    variant: "student" | "instructor_master" = "student"
  ) {
    if (!editing) return;
    if (editing.source_type === "uploaded" && variant === "student") {
      window.open(getAssignmentExportUrl(editing.id), "_blank", "noopener,noreferrer");
      return;
    }
    const saved = await saveEditor(editing.status);
    if (saved) {
      window.open(getAssignmentExportUrl(saved.id, format, variant), "_blank", "noopener,noreferrer");
    }
  }

  async function handleQuickPublish(a: AssignmentResponse) {
    setNotice(null);
    try {
      await apiFetch<AssignmentResponse>(`/api/assignments/${a.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: "published" }),
      });
      setNotice({
        type: "success",
        text: `Published "${a.title}". Actively enrolled students have been notified.`,
      });
      await loadData();
      setPanel("published");
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not publish assignment." });
    }
  }

  const draftAssignments = assignments.filter((a) => a.status === "draft");
  const publishedAssignments = assignments.filter((a) => a.status === "published");
  const editMarksSum = editCriteria.reduce((acc, c) => acc + Number(c.max_marks || 0), 0);
  const editQuestionsSum = editQuestions.reduce((acc, q) => acc + Number(q.marks || 0), 0);

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <div className="flex flex-wrap gap-2 border-b border-border pb-3">
        {(
          [
            { id: "create", label: "Create Assignment" },
            { id: "upload", label: "Upload Existing Assignment" },
            { id: "drafts", label: `Draft Assignments (${draftAssignments.length})` },
            { id: "published", label: `Published Assignments (${publishedAssignments.length})` },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setPanel(tab.id)}
            className={`rounded-sm px-3.5 py-1.5 text-xs font-medium transition-colors ${
              panel === tab.id
                ? "bg-accent text-white"
                : "border border-border bg-surface text-charcoal hover:border-charcoal"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {panel === "create" && (
        <section className="rounded-md border border-border bg-surface p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="font-serif text-xl font-semibold text-charcoal">Create Assignment</h2>
              <p className="mt-1 text-xs text-muted">
                Generate a structured assignment and rubric with AI, or create a blank assignment manually to enter your own parts, tasks, marks, and CLOs.
              </p>
            </div>
            <button
              type="button"
              onClick={startBlankManualAssignment}
              className="rounded-sm border border-accent px-3.5 py-1.5 text-xs font-medium text-accent hover:bg-accent-soft"
            >
              + New Blank Assignment
            </button>
          </div>

          <form onSubmit={handleGenerate} className="mt-4 grid gap-3 sm:grid-cols-2">
            <label className="text-xs">
              <span className="font-medium text-charcoal">Assignment Title *</span>
              <input required value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls} />
            </label>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <label>
                <span className="font-medium text-charcoal">Total Marks *</span>
                <input type="number" min={1} value={totalMarks} onChange={(e) => setTotalMarks(Number(e.target.value))} className={inputCls} />
              </label>
              <label>
                <span className="font-medium text-charcoal">Due Date</span>
                <input type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} className={inputCls} />
              </label>
            </div>
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">Topic / Scope *</span>
              <input required value={topic} onChange={(e) => setTopic(e.target.value)} className={inputCls} />
            </label>
            <div className="text-xs sm:col-span-2">
              <p className="mb-1.5 font-medium text-charcoal">Target CLOs *</p>
              <div className="flex flex-wrap gap-2">
                {clos.map((clo) => {
                  const checked = selectedClos.includes(clo.code);
                  return (
                    <label key={clo.id} className={`cursor-pointer rounded-sm border px-2.5 py-1 ${checked ? "border-accent bg-accent-soft text-accent" : "border-border bg-canvas"}`}>
                      <input
                        type="checkbox"
                        className="mr-1.5"
                        checked={checked}
                        onChange={() => setSelectedClos((p) => (checked ? p.filter((c) => c !== clo.code) : [...p, clo.code]))}
                      />
                      {clo.code}
                    </label>
                  );
                })}
              </div>
            </div>
            <div className="sm:col-span-2">
              <button type="submit" disabled={generating || clos.length === 0} className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60">
                {generating ? "Generating Assignment..." : "Generate Assignment & Rubric"}
              </button>
            </div>
          </form>
        </section>
      )}

      {panel === "upload" && (
        <section className="rounded-md border border-border bg-surface p-6">
          <h2 className="font-serif text-xl font-semibold text-charcoal">Upload Existing Assignment</h2>
          <p className="mt-1 text-xs text-muted">
            Upload an externally prepared PDF or DOCX assignment (max 15 MB). The original file and formatting are preserved unchanged for instructor preview and student download.
          </p>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <label className="text-xs">
              <span className="font-medium text-charcoal">Assignment Title *</span>
              <input value={upTitle} onChange={(e) => setUpTitle(e.target.value)} placeholder="e.g., Assignment 2 — Neural Networks" className={inputCls} />
            </label>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <label>
                <span className="font-medium text-charcoal">Total Marks *</span>
                <input type="number" min={1} max={200} value={upTotalMarks} onChange={(e) => setUpTotalMarks(Number(e.target.value))} className={inputCls} />
              </label>
              <label>
                <span className="font-medium text-charcoal">Due Date</span>
                <input type="date" value={upDueDate} onChange={(e) => setUpDueDate(e.target.value)} className={inputCls} />
              </label>
            </div>
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">Assignment Objective (optional)</span>
              <input value={upObjective} onChange={(e) => setUpObjective(e.target.value)} placeholder="Brief student-facing objective..." className={inputCls} />
            </label>
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">Submission Summary / Instructions (optional)</span>
              <textarea rows={2} value={upInstructions} onChange={(e) => setUpInstructions(e.target.value)} placeholder="Optional brief note shown next to the download link..." className={inputCls} />
            </label>
            <div className="text-xs sm:col-span-2">
              <p className="mb-1.5 font-medium text-charcoal">Associated CLOs (optional)</p>
              <div className="flex flex-wrap gap-2">
                {clos.map((clo) => {
                  const checked = upClos.includes(clo.code);
                  return (
                    <label key={clo.id} className={`cursor-pointer rounded-sm border px-2.5 py-1 ${checked ? "border-accent bg-accent-soft text-accent" : "border-border bg-canvas"}`}>
                      <input
                        type="checkbox"
                        className="mr-1.5"
                        checked={checked}
                        onChange={() => setUpClos((p) => (checked ? p.filter((c) => c !== clo.code) : [...p, clo.code]))}
                      />
                      {clo.code}
                    </label>
                  );
                })}
              </div>
            </div>
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">PDF or DOCX File *</span>
              <input
                key={upFileKey}
                type="file"
                accept=".pdf,.docx"
                onChange={(e) => setUpFile(e.target.files?.[0] ?? null)}
                className="mt-1.5 block w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal file:mr-4 file:rounded-sm file:border-0 file:bg-accent-soft file:px-3 file:py-1 file:text-xs file:font-medium file:text-accent"
              />
            </label>
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">
                Private Instructor Notes <span className="font-normal text-muted">(never visible to students)</span>
              </span>
              <textarea rows={2} value={upNotes} onChange={(e) => setUpNotes(e.target.value)} className={inputCls} />
            </label>
            <div className="flex flex-wrap gap-3 sm:col-span-2">
              <button
                type="button"
                disabled={uploading}
                onClick={() => handleUploadExternal("draft")}
                className="rounded-sm border border-border bg-surface px-4 py-2 text-xs font-medium text-charcoal hover:border-charcoal disabled:opacity-60"
              >
                {uploading ? "Uploading..." : "Save as Draft"}
              </button>
              <button
                type="button"
                disabled={uploading}
                onClick={() => handleUploadExternal("published")}
                className="rounded-sm bg-accent px-5 py-2 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-60"
              >
                {uploading ? "Uploading..." : "Upload & Publish"}
              </button>
            </div>
          </div>
        </section>
      )}

      {(panel === "drafts" || panel === "published") && (
        <section className="space-y-3">
          <h3 className="font-serif text-lg font-semibold text-charcoal">
            {panel === "drafts" ? "Draft Assignments" : "Published Assignments"} (
            {(panel === "drafts" ? draftAssignments : publishedAssignments).length})
          </h3>
          {(panel === "drafts" ? draftAssignments : publishedAssignments).length === 0 ? (
            <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">
              {panel === "drafts" ? "No draft assignments." : "No published assignments yet."}
            </p>
          ) : (
            (panel === "drafts" ? draftAssignments : publishedAssignments).map((a) => (
              <div key={a.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-surface p-4 text-xs">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-serif text-base font-semibold text-charcoal">{a.title}</p>
                    <span className="rounded-sm bg-sidebar px-2 py-0.5 text-[10px] font-medium uppercase text-muted">
                      {a.source_type === "uploaded" ? "Uploaded File" : "Structured"}
                    </span>
                  </div>
                  <p className="mt-0.5 text-muted">
                    {a.source_type === "uploaded"
                      ? `${a.original_file_name ?? "Original file"} · ${a.total_marks} marks`
                      : `${a.questions?.length ?? 0} tasks (${a.questions_marks_sum ?? 0}/${a.total_marks}m) · ${a.rubric_criteria.length} rubric criteria`}
                    {a.due_date ? ` · Due ${a.due_date}` : ""}
                    {a.selected_clos && a.selected_clos.length > 0 ? ` · ${a.selected_clos.join(", ")}` : ""}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <span className={`rounded-sm px-2 py-0.5 font-medium capitalize ${a.status === "published" ? "bg-accent-soft text-accent" : "bg-sidebar text-muted"}`}>
                    {a.status}
                  </span>
                  {a.source_type === "uploaded" ? (
                    <a href={getAssignmentExportUrl(a.id, undefined, "student")} className="text-charcoal hover:underline">
                      Student File
                    </a>
                  ) : (
                    <>
                      <a href={getAssignmentExportUrl(a.id, "pdf", "student")} className="text-charcoal hover:underline">
                        Student PDF
                      </a>
                      <a href={getAssignmentExportUrl(a.id, "pdf", "instructor_master")} className="text-terracotta hover:underline">
                        Master PDF
                      </a>
                      <a href={getAssignmentExportUrl(a.id, "docx", "student")} className="text-charcoal hover:underline">
                        DOCX
                      </a>
                    </>
                  )}
                  {a.status === "published" && (
                    <button
                      type="button"
                      onClick={() => setViewingSubmissionsFor(a)}
                      className="rounded-sm bg-accent-soft px-2 py-0.5 font-medium text-accent hover:bg-accent hover:text-white"
                    >
                      View Submissions
                    </button>
                  )}
                  <button type="button" onClick={() => openEditor(a)} className="text-accent hover:underline">
                    Edit / Preview
                  </button>
                  {a.status === "draft" && (
                    <button type="button" onClick={() => handleQuickPublish(a)} className="font-medium text-accent hover:underline">
                      Publish
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={async () => {
                      if (!window.confirm(`Delete assignment "${a.title}"?`)) return;
                      await apiFetch(`/api/assignments/${a.id}`, { method: "DELETE" });
                      if (editing?.id === a.id) setEditing(null);
                      await loadData();
                    }}
                    className="text-terracotta hover:underline"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))
          )}
        </section>
      )}

      {editing && (
        <section className="space-y-4 rounded-md border border-accent/40 bg-surface p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-serif text-lg font-semibold text-charcoal">
                {isNewManual
                  ? "New Structured Assignment"
                  : editing.source_type === "uploaded"
                  ? "Edit Uploaded Assignment Details"
                  : "Edit / Preview Assignment"}
              </h3>
              <p className="text-xs text-muted">
                Status: <strong className="capitalize text-charcoal">{editing.status}</strong>
                {editing.source_type === "uploaded" && editing.original_file_name
                  ? ` · Original file preserved: ${editing.original_file_name}`
                  : ""}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setEditing(null);
                setIsNewManual(false);
              }}
              className="text-xs text-muted hover:text-charcoal"
            >
              Close Editor
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-4 text-xs">
            <label className="sm:col-span-2">Title<input value={editTitle} onChange={(e) => setEditTitle(e.target.value)} className={inputCls} /></label>
            <label>Total Marks<input type="number" min={1} max={200} value={editTotal} onChange={(e) => setEditTotal(Number(e.target.value))} className={inputCls} /></label>
            <label>Due Date<input type="date" value={editDueDate} onChange={(e) => setEditDueDate(e.target.value)} className={inputCls} /></label>
          </div>

          <label className="block text-xs">
            Assignment Instructions
            <textarea rows={3} value={editInstructions} onChange={(e) => setEditInstructions(e.target.value)} className={inputCls} />
          </label>

          <label className="block text-xs">
            Assignment Objective <span className="font-normal text-muted">(printed as section 4 in PDF/DOCX exports)</span>
            <textarea rows={2} value={editObjective} onChange={(e) => setEditObjective(e.target.value)} placeholder="Describe what students should demonstrate through this assignment..." className={inputCls} />
          </label>

          {editing.source_type !== "uploaded" && (
            <>
              <div className="space-y-2 border-t border-border pt-4">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className={editQuestions.length === 0 || Math.abs(editQuestionsSum - editTotal) < 1e-6 ? "text-accent" : "text-terracotta"}>
                    Assignment Questions / Tasks Sum: <strong>{editQuestionsSum}</strong> / {editTotal} marks
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setEditQuestions((prev) => [
                        ...prev,
                        {
                          id: `T${prev.length + 1}`,
                          label: `Task ${prev.length + 1}`,
                          title: "",
                          section: "",
                          prompt: "",
                          marks: 5,
                          clo_code: clos[0]?.code ?? null,
                        },
                      ])
                    }
                    className="rounded-sm border border-border px-2.5 py-1 hover:border-charcoal"
                  >
                    + Add Question / Task
                  </button>
                </div>
                {editQuestions.length === 0 ? (
                  <p className="rounded-sm border border-border bg-canvas px-3 py-2 text-xs text-muted">
                    No tasks added yet. Click &ldquo;+ Add Question / Task&rdquo; so they appear in both the Student Portal preview and downloaded PDF/DOCX.
                  </p>
                ) : (
                  editQuestions.map((q, idx) => (
                    <div key={idx} className="grid gap-2 rounded-sm border border-border bg-canvas p-3 text-xs sm:grid-cols-12">
                      <input value={q.label ?? ""} onChange={(e) => setEditQuestions((p) => p.map((x, i) => (i === idx ? { ...x, label: e.target.value } : x)))} placeholder="Task 1" className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-2" />
                      <input value={q.title ?? ""} onChange={(e) => setEditQuestions((p) => p.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x)))} placeholder="Task title (optional)" className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-4" />
                      <input value={q.section ?? ""} onChange={(e) => setEditQuestions((p) => p.map((x, i) => (i === idx ? { ...x, section: e.target.value } : x)))} placeholder="Part A — Heading" className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-3" />
                      <input value={q.clo_code ?? ""} onChange={(e) => setEditQuestions((p) => p.map((x, i) => (i === idx ? { ...x, clo_code: e.target.value || null } : x)))} placeholder="CLO-1" className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-1" />
                      <input type="number" min={0.5} step={0.5} value={q.marks} onChange={(e) => setEditQuestions((p) => p.map((x, i) => (i === idx ? { ...x, marks: Number(e.target.value) } : x)))} className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-1" />
                      <button type="button" onClick={() => setEditQuestions((p) => p.filter((_, i) => i !== idx))} className="text-terracotta hover:underline sm:col-span-1">Remove</button>
                      <textarea rows={3} value={q.prompt} onChange={(e) => setEditQuestions((p) => p.map((x, i) => (i === idx ? { ...x, prompt: e.target.value } : x)))} placeholder="Complete student-facing question description..." className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-12" />
                      {(() => {
                        const ans = editAnswerKey.find((k) => k.question_id === q.id);
                        return (
                          <div className="space-y-2 rounded-sm border border-terracotta/30 bg-terracotta-soft/40 p-2.5 sm:col-span-12">
                            <p className="text-[11px] font-semibold text-terracotta">
                              Instructor Answer Key (Private — Master Copy &amp; AI Grading Only)
                            </p>
                            <textarea
                              rows={2}
                              value={ans?.model_answer ?? ""}
                              onChange={(e) => updateAnswerKeyField(q.id, "model_answer", e.target.value, q.marks)}
                              placeholder="Model answer / expected solution..."
                              className="w-full rounded-sm border border-border bg-surface px-2 py-1"
                            />
                            <div className="grid gap-2 sm:grid-cols-2">
                              <input
                                value={ans?.solution_steps ?? ""}
                                onChange={(e) => updateAnswerKeyField(q.id, "solution_steps", e.target.value, q.marks)}
                                placeholder="Suggested solution steps (optional)"
                                className="rounded-sm border border-border bg-surface px-2 py-1"
                              />
                              <input
                                value={ans?.expected_outcomes ?? ""}
                                onChange={(e) => updateAnswerKeyField(q.id, "expected_outcomes", e.target.value, q.marks)}
                                placeholder="Expected outcomes (optional)"
                                className="rounded-sm border border-border bg-surface px-2 py-1"
                              />
                            </div>
                            <input
                              value={ans?.marking_scheme ?? ""}
                              onChange={(e) => updateAnswerKeyField(q.id, "marking_scheme", e.target.value, q.marks)}
                              placeholder="Detailed marking scheme / marks breakdown for this question..."
                              className="w-full rounded-sm border border-border bg-surface px-2 py-1"
                            />
                          </div>
                        );
                      })()}
                    </div>
                  ))
                )}
              </div>

              <div className="space-y-2 border-t border-border pt-4">
                <div className="flex items-center justify-between text-xs">
                  <span className={Math.abs(editMarksSum - editTotal) < 1e-6 ? "text-accent" : "text-terracotta"}>
                    Rubric Criteria Sum: <strong>{editMarksSum}</strong> / {editTotal} marks
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setEditCriteria((prev) => [
                        ...prev,
                        {
                          id: `C${prev.length + 1}`,
                          criterion: "New Criterion",
                          description: "Describe expected evidence",
                          clo_code: clos[0]?.code ?? null,
                          max_marks: 5,
                          levels: { excellent: "", good: "", satisfactory: "", needs_improvement: "" },
                        },
                      ])
                    }
                    className="rounded-sm border border-border px-2.5 py-1 hover:border-charcoal"
                  >
                    + Add Criterion
                  </button>
                </div>
                {editCriteria.map((c, idx) => (
                  <div key={idx} className="grid gap-2 rounded-sm border border-border bg-canvas p-3 text-xs sm:grid-cols-12">
                    <input value={c.criterion} onChange={(e) => setEditCriteria((p) => p.map((x, i) => (i === idx ? { ...x, criterion: e.target.value } : x)))} placeholder="Criterion" className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-5" />
                    <input value={c.clo_code ?? ""} onChange={(e) => setEditCriteria((p) => p.map((x, i) => (i === idx ? { ...x, clo_code: e.target.value || null } : x)))} placeholder="CLO-1" className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-3" />
                    <input type="number" min={0.5} step={0.5} value={c.max_marks} onChange={(e) => setEditCriteria((p) => p.map((x, i) => (i === idx ? { ...x, max_marks: Number(e.target.value) } : x)))} className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-2" />
                    <button type="button" onClick={() => setEditCriteria((p) => p.filter((_, i) => i !== idx))} className="text-terracotta hover:underline sm:col-span-2">Remove</button>
                    <input value={c.description} onChange={(e) => setEditCriteria((p) => p.map((x, i) => (i === idx ? { ...x, description: e.target.value } : x)))} placeholder="Description" className="rounded-sm border border-border bg-surface px-2 py-1 sm:col-span-12" />
                  </div>
                ))}
              </div>
            </>
          )}

          <div className="space-y-3 border-t border-border pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <label className="flex items-center gap-2 font-medium text-charcoal">
                <input
                  type="checkbox"
                  checked={editAnswersApproved}
                  onChange={(e) => setEditAnswersApproved(e.target.checked)}
                />
                Approve Answer Key (used for Instructor Master Copy &amp; AI Grading)
              </label>
              {!isNewManual && (
                <button
                  type="button"
                  disabled={akGenerating}
                  onClick={handleGenerateDraftAnswerKey}
                  className="rounded-sm border border-accent px-2.5 py-1 text-xs font-medium text-accent hover:bg-accent-soft disabled:opacity-60"
                >
                  {akGenerating ? "Generating..." : "AI Suggest Draft Answer Key"}
                </button>
              )}
            </div>

            {editing.source_type === "uploaded" && !isNewManual && (
              <div className="flex flex-wrap items-center gap-3 rounded-sm border border-border bg-canvas p-3 text-xs">
                <div className="flex-1 min-w-[200px]">
                  <p className="font-medium text-charcoal">
                    Separate Answer Key File (PDF/DOCX, Instructor-Only)
                  </p>
                  {editing.has_answer_key_file && editing.answer_key_file_name && (
                    <a
                      href={getAssignmentAnswerKeyDownloadUrl(editing.id)}
                      className="mt-0.5 inline-block text-accent hover:underline"
                    >
                      Download saved: {editing.answer_key_file_name}
                    </a>
                  )}
                  <input
                    type="file"
                    accept=".pdf,.docx"
                    onChange={(e) => setAkFile(e.target.files?.[0] ?? null)}
                    className="mt-1.5 block w-full text-xs"
                  />
                </div>
                <button
                  type="button"
                  disabled={!akFile || akUploading}
                  onClick={handleUploadAnswerKeyFile}
                  className="rounded-sm bg-accent px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                >
                  {akUploading ? "Uploading..." : "Upload Answer Key"}
                </button>
              </div>
            )}

            <div className="flex flex-wrap gap-5 text-xs text-charcoal">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={editAllowResubmit}
                  onChange={(e) => setEditAllowResubmit(e.target.checked)}
                />
                Allow students to replace submission before due date
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={editAllowLate}
                  onChange={(e) => setEditAllowLate(e.target.checked)}
                />
                Allow late submissions after due date
              </label>
            </div>

            <label className="block text-xs">
              <span className="font-medium text-charcoal">
                Private Instructor Notes <span className="font-normal text-muted">(never visible to students or exported in downloads)</span>
              </span>
              <textarea rows={2} value={editInstructorNotes} onChange={(e) => setEditInstructorNotes(e.target.value)} className={inputCls} />
            </label>
          </div>

          <div className="flex flex-wrap justify-end gap-2.5">
            {editing.source_type === "uploaded" ? (
              <>
                <a
                  href={getAssignmentExportUrl(editing.id, undefined, "student")}
                  className="rounded-sm border border-border px-3.5 py-2 text-xs font-medium text-charcoal hover:border-charcoal"
                >
                  Student Original File
                </a>
                {!isNewManual && (
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() => handleSaveAndPreview("pdf", "instructor_master")}
                    className="rounded-sm border border-terracotta/50 px-3.5 py-2 text-xs font-medium text-terracotta hover:bg-terracotta-soft disabled:opacity-60"
                  >
                    Instructor Master PDF
                  </button>
                )}
              </>
            ) : (
              <>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => handleSaveAndPreview("pdf", "student")}
                  className="rounded-sm border border-border px-3.5 py-2 text-xs font-medium text-charcoal hover:border-charcoal disabled:opacity-60"
                >
                  Student PDF
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => handleSaveAndPreview("pdf", "instructor_master")}
                  className="rounded-sm border border-terracotta/50 px-3.5 py-2 text-xs font-medium text-terracotta hover:bg-terracotta-soft disabled:opacity-60"
                >
                  Instructor Master PDF
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => handleSaveAndPreview("docx", "student")}
                  className="rounded-sm border border-border px-3.5 py-2 text-xs font-medium text-charcoal hover:border-charcoal disabled:opacity-60"
                >
                  Student DOCX
                </button>
              </>
            )}
            <button
              type="button"
              disabled={saving}
              onClick={() => saveEditor("draft")}
              className="rounded-sm border border-border px-4 py-2 text-xs font-medium text-charcoal hover:border-charcoal disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Draft"}
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => saveEditor("published")}
              className="rounded-sm bg-accent px-5 py-2 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-60"
            >
              {saving ? "Publishing..." : editing.status === "published" ? "Update Published" : "Publish Assignment"}
            </button>
          </div>
        </section>
      )}

      {viewingSubmissionsFor && (
        <AssignmentSubmissionsPanel
          assignmentId={viewingSubmissionsFor.id}
          assignmentTitle={viewingSubmissionsFor.title}
          onClose={() => setViewingSubmissionsFor(null)}
        />
      )}
    </div>
  );
}

function NoticeBanner({
  notice,
  onClose,
}: {
  notice: { type: "success" | "error"; text: string };
  onClose: () => void;
}) {
  return (
    <div
      role={notice.type === "error" ? "alert" : "status"}
      className={`flex items-center justify-between gap-4 rounded-sm border px-4 py-3 text-sm ${
        notice.type === "success"
          ? "border-accent/30 bg-accent-soft text-accent"
          : "border-terracotta/40 bg-terracotta-soft text-terracotta"
      }`}
    >
      <span>{notice.text}</span>
      <button type="button" onClick={onClose} className="text-xs underline">
        Dismiss
      </button>
    </div>
  );
}
