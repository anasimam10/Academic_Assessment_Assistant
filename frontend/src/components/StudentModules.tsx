"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import type {
  AnswerEvaluationResponse,
  AssignmentResponse,
  CLOResponse,
  ExamDifficulty,
  MistakeRevisionSessionResponse,
  MistakeSummaryResponse,
  PracticeSessionResponse,
  RubricTraceReportResponse,
  StudyPlanResponse,
} from "@/lib/types";

const inputCls =
  "mt-1 w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal outline-none focus:border-accent";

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

// ---------------------------------------------------------------------------
// 1. CLO-Based Exam Preparation
// ---------------------------------------------------------------------------

export function CloExamPrepModule({ courseId }: { courseId: number }) {
  const [clos, setClos] = useState<CLOResponse[]>([]);
  const [sessions, setSessions] = useState<PracticeSessionResponse[]>([]);
  const [title, setTitle] = useState("CLO Practice Set");
  const [selectedClos, setSelectedClos] = useState<string[]>([]);
  const [difficulty, setDifficulty] = useState<ExamDifficulty>("Mixed");
  const [mcqCount, setMcqCount] = useState(3);
  const [shortCount, setShortCount] = useState(2);
  const [topics, setTopics] = useState("");
  const [generating, setGenerating] = useState(false);

  const [activeSession, setActiveSession] = useState<PracticeSessionResponse | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [cloList, sessList] = await Promise.all([
      apiFetch<CLOResponse[]>(`/api/courses/${courseId}/clos`),
      apiFetch<PracticeSessionResponse[]>(`/api/student/courses/${courseId}/practice`),
    ]);
    setClos(cloList);
    setSelectedClos((prev) =>
      prev.length > 0 ? prev.filter((c) => cloList.some((x) => x.code === c)) : cloList.map((c) => c.code)
    );
    setSessions(sessList);
  }, [courseId]);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  async function handleGenerate(e: FormEvent) {
    e.preventDefault();
    if (selectedClos.length === 0) {
      setNotice({ type: "error", text: "Select at least one CLO." });
      return;
    }
    setGenerating(true);
    setNotice(null);
    try {
      const created = await apiFetch<PracticeSessionResponse>(
        `/api/student/courses/${courseId}/practice/generate`,
        {
          method: "POST",
          timeoutMs: 95_000,
          body: JSON.stringify({
            title: title.trim(),
            selected_clo_codes: selectedClos,
            difficulty,
            question_count: Math.max(1, mcqCount + shortCount),
            mcq_count: mcqCount,
            short_count: shortCount,
            topics_text: topics.trim() || null,
          }),
        }
      );
      setActiveSession(created);
      setAnswers({});
      setNotice({ type: "success", text: `Generated ${created.question_count} practice question(s). Attempt and submit below.` });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to generate practice questions." });
    } finally {
      setGenerating(false);
    }
  }

  async function handleSubmit() {
    if (!activeSession) return;
    setSubmitting(true);
    setNotice(null);
    try {
      const graded = await apiFetch<PracticeSessionResponse>(
        `/api/student/practice/${activeSession.id}/submit`,
        {
          method: "POST",
          timeoutMs: 95_000,
          body: JSON.stringify({ answers }),
        }
      );
      setActiveSession(graded);
      setNotice({
        type: "success",
        text: `Submitted! Score: ${graded.score}/${graded.max_score} (${graded.percentage}%). CLO mastery updated.`,
      });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Submission failed." });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">CLO-Based Exam Preparation</h2>
        <p className="mt-1 text-xs text-muted">
          Generate practice MCQs and short-answer questions aligned to your course CLOs. MCQs are graded instantly in Python; short answers receive feedback and feed your Mistake Tracker.
        </p>

        <form onSubmit={handleGenerate} className="mt-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-4">
            <label className="text-xs sm:col-span-2">
              <span className="font-medium text-charcoal">Session Title</span>
              <input required value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls} />
            </label>
            <label className="text-xs">
              <span className="font-medium text-charcoal">Difficulty</span>
              <select value={difficulty} onChange={(e) => setDifficulty(e.target.value as ExamDifficulty)} className={inputCls}>
                <option value="Medium">Medium</option>
                <option value="Hard">Hard</option>
                <option value="Mixed">Mixed</option>
              </select>
            </label>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <label>MCQs<input type="number" min={0} max={10} value={mcqCount} onChange={(e) => setMcqCount(Number(e.target.value))} className={inputCls} /></label>
              <label>Short<input type="number" min={0} max={6} value={shortCount} onChange={(e) => setShortCount(Number(e.target.value))} className={inputCls} /></label>
            </div>
          </div>

          <label className="block text-xs">
            <span className="font-medium text-charcoal">Topics Focus (optional)</span>
            <input value={topics} onChange={(e) => setTopics(e.target.value)} placeholder="e.g., BCNF, SQL Joins, ACID" className={inputCls} />
          </label>

          <div className="text-xs">
            <p className="mb-1.5 font-medium text-charcoal">Select CLOs *</p>
            <div className="flex flex-wrap gap-2">
              {clos.length === 0 ? (
                <span className="text-muted">No CLOs published yet for this course.</span>
              ) : (
                clos.map((clo) => {
                  const checked = selectedClos.includes(clo.code);
                  return (
                    <label key={clo.id} className={`cursor-pointer rounded-sm border px-2.5 py-1 ${checked ? "border-accent bg-accent-soft text-accent" : "border-border bg-canvas"}`}>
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

          <button type="submit" disabled={generating || clos.length === 0} className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60">
            {generating ? "Generating Questions..." : "Generate Practice Set"}
          </button>
        </form>
      </section>

      {activeSession && (
        <section className="space-y-4 rounded-md border border-accent/40 bg-surface p-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-serif text-lg font-semibold text-charcoal">{activeSession.title}</h3>
              <p className="text-xs text-muted">
                {activeSession.difficulty} · CLOs: {activeSession.selected_clos.join(", ")} · Status: {activeSession.status}
              </p>
            </div>
            <button type="button" onClick={() => setActiveSession(null)} className="text-xs text-muted hover:text-charcoal">Close</button>
          </div>

          {activeSession.status === "submitted" && activeSession.feedback.clo_performance && (
            <div className="space-y-2 rounded-sm border border-border bg-sidebar p-3 text-xs">
              <p className="font-semibold text-charcoal">
                Overall Score: <span className="text-accent">{activeSession.score} / {activeSession.max_score} ({activeSession.percentage}%)</span>
              </p>
              <div className="flex flex-wrap gap-2">
                {Object.entries(activeSession.feedback.clo_performance).map(([clo, info]) => (
                  <span
                    key={clo}
                    className={`rounded-sm px-2 py-0.5 font-medium ${
                      info.percentage < 65 ? "bg-terracotta-soft text-terracotta" : "bg-accent-soft text-accent"
                    }`}
                  >
                    {clo}: {info.score}/{info.max_score} ({info.percentage}%)
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-3">
            {activeSession.questions.map((q, idx) => {
              const feedbackItem = activeSession.feedback.question_results?.find((r) => r.question_id === q.id);
              return (
                <div key={q.id} className="space-y-2 rounded-sm border border-border bg-canvas p-4 text-xs">
                  <p className="font-medium text-charcoal">
                    Q{idx + 1}. {q.question}{" "}
                    <span className="text-muted">[{q.clo_code} · {q.marks}m · {q.difficulty}]</span>
                  </p>

                  {q.type === "mcq" && q.options ? (
                    <div className="space-y-1 pl-2">
                      {q.options.map((opt, oi) => {
                        const letter = String.fromCharCode(65 + oi);
                        return (
                          <label key={letter} className="flex items-center gap-2">
                            <input
                              type="radio"
                              name={`ans-${activeSession.id}-${q.id}`}
                              disabled={activeSession.status === "submitted"}
                              checked={(answers[q.id] ?? activeSession.attempt_answers[q.id] ?? "") === letter}
                              onChange={() => setAnswers((p) => ({ ...p, [q.id]: letter }))}
                            />
                            <span><strong>{letter}.</strong> {opt}</span>
                          </label>
                        );
                      })}
                    </div>
                  ) : (
                    <textarea
                      rows={3}
                      disabled={activeSession.status === "submitted"}
                      value={answers[q.id] ?? activeSession.attempt_answers[q.id] ?? ""}
                      onChange={(e) => setAnswers((p) => ({ ...p, [q.id]: e.target.value }))}
                      placeholder="Write your answer here..."
                      className={inputCls}
                    />
                  )}

                  {feedbackItem && (
                    <div className={`rounded-sm border p-2.5 ${feedbackItem.is_correct ? "border-accent/30 bg-accent-soft text-accent" : "border-terracotta/40 bg-terracotta-soft text-terracotta"}`}>
                      <p className="font-semibold">
                        {feedbackItem.score}/{feedbackItem.max_score} marks ({feedbackItem.percentage}%)
                      </p>
                      <p className="mt-0.5 text-charcoal">{feedbackItem.feedback}</p>
                      {feedbackItem.mistake_summary && (
                        <p className="mt-0.5 text-[11px]">Gap noted: {feedbackItem.mistake_summary}</p>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {activeSession.status === "generated" && (
            <div className="flex justify-end">
              <button type="button" disabled={submitting} onClick={handleSubmit} className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60">
                {submitting ? "Grading Answers..." : "Submit Practice Answers"}
              </button>
            </div>
          )}
        </section>
      )}

      <section className="space-y-3">
        <h3 className="font-serif text-lg font-semibold text-charcoal">Practice History ({sessions.length})</h3>
        {sessions.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No practice sessions yet.</p>
        ) : (
          sessions.map((s) => (
            <div key={s.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-surface p-4 text-xs">
              <div>
                <p className="font-serif text-base font-semibold text-charcoal">{s.title}</p>
                <p className="text-muted">
                  {s.question_count} questions · {s.difficulty} · {s.selected_clos.join(", ")}
                  {s.status === "submitted" && s.percentage !== null ? ` · Score: ${s.score}/${s.max_score} (${s.percentage}%)` : ""}
                </p>
              </div>
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setActiveSession(s);
                    setAnswers(s.attempt_answers || {});
                  }}
                  className="text-accent hover:underline"
                >
                  {s.status === "submitted" ? "Review Feedback" : "Attempt Now"}
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    await apiFetch(`/api/student/practice/${s.id}`, { method: "DELETE" });
                    if (activeSession?.id === s.id) setActiveSession(null);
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
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2. Assignment Requirement Checker (RubricTrace)
// ---------------------------------------------------------------------------

export function RubricTraceModule({ courseId }: { courseId: number }) {
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [reports, setReports] = useState<RubricTraceReportResponse[]>([]);
  const [selectedAssignmentId, setSelectedAssignmentId] = useState<string>("");
  const [submissionTitle, setSubmissionTitle] = useState("Draft Submission v1");
  const [mode, setMode] = useState<"upload" | "paste">("upload");
  const [draftText, setDraftText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [checking, setChecking] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [asgList, repList] = await Promise.all([
      apiFetch<AssignmentResponse[]>(`/api/courses/${courseId}/assignments`),
      apiFetch<RubricTraceReportResponse[]>(`/api/student/courses/${courseId}/rubric-trace`),
    ]);
    const withRubric = asgList.filter((a) => a.rubric_criteria.length > 0);
    setAssignments(withRubric);
    setSelectedAssignmentId((prev) =>
      prev && withRubric.some((a) => String(a.id) === prev)
        ? prev
        : withRubric[0]
        ? String(withRubric[0].id)
        : ""
    );
    setReports(repList);
  }, [courseId]);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  async function handleRun(e: FormEvent) {
    e.preventDefault();
    if (!selectedAssignmentId) {
      setNotice({ type: "error", text: "No published assignment selected." });
      return;
    }
    setChecking(true);
    setNotice(null);
    try {
      if (mode === "upload") {
        if (!file) {
          setNotice({ type: "error", text: "Please select a PDF or DOCX draft file." });
          setChecking(false);
          return;
        }
        const fd = new FormData();
        fd.append("assignment_id", selectedAssignmentId);
        fd.append("submission_title", submissionTitle.trim());
        fd.append("file", file);
        await apiFetch<RubricTraceReportResponse>(`/api/student/courses/${courseId}/rubric-trace/upload`, {
          method: "POST",
          timeoutMs: 95_000,
          body: fd,
        });
      } else {
        await apiFetch<RubricTraceReportResponse>(`/api/student/courses/${courseId}/rubric-trace/text`, {
          method: "POST",
          timeoutMs: 95_000,
          body: JSON.stringify({
            assignment_id: Number(selectedAssignmentId),
            submission_title: submissionTitle.trim(),
            draft_text: draftText.trim(),
          }),
        });
      }
      setDraftText("");
      setFile(null);
      setNotice({ type: "success", text: "RubricTrace analysis complete. Review missing requirements below." });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "RubricTrace check failed." });
    } finally {
      setChecking(false);
    }
  }

  async function toggleChecklist(reportId: number, idx: number, completed: boolean) {
    try {
      const updated = await apiFetch<RubricTraceReportResponse>(
        `/api/student/rubric-trace/${reportId}/checklist`,
        {
          method: "PATCH",
          body: JSON.stringify({ index: idx, completed }),
        }
      );
      setReports((prev) => prev.map((r) => (r.id === reportId ? updated : r)));
    } catch {
      // ignore transient toggle error
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">Assignment Requirement Checker (RubricTrace)</h2>
        <p className="mt-1 text-xs text-muted">
          Upload your draft assignment (PDF/DOCX) or paste draft text to verify every criterion of an instructor-published rubric before submitting.
        </p>

        {assignments.length === 0 ? (
          <p className="mt-4 rounded-sm border border-border bg-canvas px-4 py-3 text-xs text-muted">
            No published assignments with rubrics are available for this course yet.
          </p>
        ) : (
          <form onSubmit={handleRun} className="mt-4 space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs">
                <span className="font-medium text-charcoal">Published Assignment &amp; Rubric *</span>
                <select value={selectedAssignmentId} onChange={(e) => setSelectedAssignmentId(e.target.value)} className={inputCls}>
                  {assignments.map((a) => (
                    <option key={a.id} value={String(a.id)}>
                      {a.title} ({a.total_marks}m · {a.rubric_criteria.length} criteria)
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-xs">
                <span className="font-medium text-charcoal">Draft Label *</span>
                <input required value={submissionTitle} onChange={(e) => setSubmissionTitle(e.target.value)} className={inputCls} />
              </label>
            </div>

            <div className="flex gap-2 text-xs">
              <button type="button" onClick={() => setMode("upload")} className={`rounded-sm px-3 py-1.5 font-medium ${mode === "upload" ? "bg-accent text-white" : "border border-border text-charcoal"}`}>Upload PDF/DOCX</button>
              <button type="button" onClick={() => setMode("paste")} className={`rounded-sm px-3 py-1.5 font-medium ${mode === "paste" ? "bg-accent text-white" : "border border-border text-charcoal"}`}>Paste Draft Text</button>
            </div>

            {mode === "upload" ? (
              <input type="file" accept=".pdf,.docx" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} className={inputCls} />
            ) : (
              <textarea required rows={6} value={draftText} onChange={(e) => setDraftText(e.target.value)} placeholder="Paste your assignment draft content..." className={inputCls} />
            )}

            <button type="submit" disabled={checking} className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60">
              {checking ? "Checking Against Rubric..." : "Run RubricTrace Check"}
            </button>
          </form>
        )}
      </section>

      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-charcoal">RubricTrace Reports ({reports.length})</h3>
        {reports.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No RubricTrace checks yet.</p>
        ) : (
          reports.map((rep) => (
            <div key={rep.id} className="space-y-3 rounded-md border border-border bg-surface p-5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="font-serif text-lg font-semibold text-charcoal">{rep.submission_title}</h4>
                  <p className="text-muted">Assignment: {rep.assignment_title ?? `#${rep.assignment_id}`}{rep.source_file_name ? ` · ${rep.source_file_name}` : ""}</p>
                </div>
                <span className="rounded-sm bg-accent-soft px-2.5 py-1 font-semibold text-accent">
                  Readiness: {rep.report.overall_readiness_percent ?? 0}%
                </span>
              </div>
              <p className="text-sm text-charcoal">{rep.report.summary}</p>

              {rep.report.criteria_checks && rep.report.criteria_checks.length > 0 && (
                <div className="overflow-x-auto rounded-sm border border-border">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border bg-sidebar uppercase text-muted">
                      <tr>
                        <th className="px-3 py-2">Criterion</th>
                        <th className="px-3 py-2">CLO</th>
                        <th className="px-3 py-2">Status</th>
                        <th className="px-3 py-2">Missing / Feedback</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {rep.report.criteria_checks.map((c, idx) => (
                        <tr key={idx}>
                          <td className="px-3 py-2 font-medium">{c.criterion}</td>
                          <td className="px-3 py-2">{c.clo_code || "—"}</td>
                          <td className="px-3 py-2">
                            <span className={`rounded-sm px-2 py-0.5 font-medium capitalize ${c.status === "met" ? "bg-accent-soft text-accent" : c.status === "partial" ? "bg-sidebar text-charcoal" : "bg-terracotta-soft text-terracotta"}`}>
                              {c.status}
                            </span>
                          </td>
                          <td className="px-3 py-2 text-muted">{c.missing_details || c.evidence || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {rep.report.correction_checklist && rep.report.correction_checklist.length > 0 && (
                <div className="rounded-sm bg-sidebar p-3">
                  <p className="font-medium text-charcoal">Correction Checklist</p>
                  <ul className="mt-2 space-y-1.5">
                    {rep.report.correction_checklist.map((item, idx) => (
                      <li key={idx} className="flex items-start gap-2">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={Boolean(item.completed)}
                          onChange={(e) => toggleChecklist(rep.id, idx, e.target.checked)}
                        />
                        <span className={item.completed ? "line-through text-muted" : "text-charcoal"}>
                          <strong className="uppercase text-[10px] text-terracotta">[{item.priority}]</strong>{" "}
                          {item.criterion ? `${item.criterion}: ` : ""}
                          {item.item}
                        </span>
                      </li>
                    ))}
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
// 3. Written Answer Evaluation Assistant
// ---------------------------------------------------------------------------

export function AnswerEvaluationModule({ courseId }: { courseId: number }) {
  const [clos, setClos] = useState<CLOResponse[]>([]);
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [evaluations, setEvaluations] = useState<AnswerEvaluationResponse[]>([]);
  const [selectedAssignmentId, setSelectedAssignmentId] = useState("");
  const [questionText, setQuestionText] = useState("");
  const [studentAnswer, setStudentAnswer] = useState("");
  const [cloCode, setCloCode] = useState("");
  const [maxScore, setMaxScore] = useState(10);
  const [markingCriteria, setMarkingCriteria] = useState("");
  const [evaluating, setEvaluating] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [cloList, asgList, evalList] = await Promise.all([
      apiFetch<CLOResponse[]>(`/api/courses/${courseId}/clos`),
      apiFetch<AssignmentResponse[]>(`/api/courses/${courseId}/assignments`),
      apiFetch<AnswerEvaluationResponse[]>(`/api/student/courses/${courseId}/evaluations`),
    ]);
    setClos(cloList);
    setAssignments(asgList);
    setEvaluations(evalList);
  }, [courseId]);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  async function handleEvaluate(e: FormEvent) {
    e.preventDefault();
    setEvaluating(true);
    setNotice(null);
    try {
      const res = await apiFetch<AnswerEvaluationResponse>(
        `/api/student/courses/${courseId}/evaluations`,
        {
          method: "POST",
          timeoutMs: 95_000,
          body: JSON.stringify({
            assignment_id: selectedAssignmentId ? Number(selectedAssignmentId) : null,
            question_text: questionText.trim(),
            student_answer: studentAnswer.trim(),
            max_score: Number(maxScore),
            clo_code: cloCode || null,
            marking_scheme_text: markingCriteria.trim() || null,
          }),
        }
      );
      setQuestionText("");
      setStudentAnswer("");
      setMarkingCriteria("");
      setNotice({
        type: "success",
        text: `Evaluated: ${res.score}/${res.max_score} (${res.percentage}%). Logged in Mistake Tracker.`,
      });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Evaluation failed." });
    } finally {
      setEvaluating(false);
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">Written Answer Evaluation Assistant</h2>
        <p className="mt-1 text-xs text-muted">
          Submit a written answer for structured evaluation against instructor marking schemes (when available) or course CLOs and authorized materials. Private marking documents remain confidential on the server.
        </p>

        <form onSubmit={handleEvaluate} className="mt-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="text-xs">
              <span className="font-medium text-charcoal">Related CLO (optional)</span>
              <select value={cloCode} onChange={(e) => setCloCode(e.target.value)} className={inputCls}>
                <option value="">Auto-detect from course CLOs</option>
                {clos.map((c) => <option key={c.id} value={c.code}>{c.code}</option>)}
              </select>
            </label>
            <label className="text-xs">
              <span className="font-medium text-charcoal">Published Rubric (optional)</span>
              <select value={selectedAssignmentId} onChange={(e) => setSelectedAssignmentId(e.target.value)} className={inputCls}>
                <option value="">Course marking scheme / CLOs</option>
                {assignments.map((a) => (
                  <option key={a.id} value={String(a.id)}>
                    {a.title} ({a.total_marks}m)
                  </option>
                ))}
              </select>
            </label>
            <label className="text-xs">
              <span className="font-medium text-charcoal">Maximum Marks</span>
              <input type="number" min={1} max={100} value={maxScore} onChange={(e) => setMaxScore(Number(e.target.value))} className={inputCls} />
            </label>
          </div>
          <label className="block text-xs">
            <span className="font-medium text-charcoal">Question *</span>
            <textarea required rows={2} value={questionText} onChange={(e) => setQuestionText(e.target.value)} placeholder="Paste the exam or practice question..." className={inputCls} />
          </label>
          <label className="block text-xs">
            <span className="font-medium text-charcoal">Your Written Answer *</span>
            <textarea required rows={5} value={studentAnswer} onChange={(e) => setStudentAnswer(e.target.value)} placeholder="Write or paste your full answer..." className={inputCls} />
          </label>
          <label className="block text-xs">
            <span className="font-medium text-charcoal">Optional Marking Criteria</span>
            <textarea rows={2} value={markingCriteria} onChange={(e) => setMarkingCriteria(e.target.value)} placeholder="Leave blank to use instructor-provided course marking scheme automatically..." className={inputCls} />
          </label>
          <button type="submit" disabled={evaluating} className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60">
            {evaluating ? "Evaluating Answer..." : "Evaluate Written Answer"}
          </button>
        </form>
      </section>

      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-charcoal">Evaluation History ({evaluations.length})</h3>
        {evaluations.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No written answers evaluated yet.</p>
        ) : (
          evaluations.map((ev) => (
            <div key={ev.id} className="space-y-3 rounded-md border border-border bg-surface p-5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-medium text-charcoal">{ev.question_text}</p>
                  <p className="mt-0.5 text-muted">CLO: {ev.clo_code} · Graded using: {ev.marking_scheme_source}</p>
                </div>
                <span className={`rounded-sm px-2.5 py-1 font-semibold ${ev.percentage >= 70 ? "bg-accent-soft text-accent" : "bg-terracotta-soft text-terracotta"}`}>
                  {ev.score}/{ev.max_score} ({ev.percentage}%)
                </span>
              </div>
              <p className="text-sm text-charcoal">{ev.evaluation.summary}</p>
              <div className="grid gap-3 md:grid-cols-3">
                <FeedbackList title="Strengths" items={ev.evaluation.strengths} tone="accent" />
                <FeedbackList title="Weaknesses" items={ev.evaluation.weaknesses} tone="terracotta" />
                <FeedbackList title="Missing Concepts" items={ev.evaluation.missing_concepts} tone="terracotta" />
              </div>
            </div>
          ))
        )}
      </section>
    </div>
  );
}

function FeedbackList({
  title,
  items,
  tone,
}: {
  title: string;
  items?: string[];
  tone: "accent" | "terracotta";
}) {
  return (
    <div className="rounded-sm bg-canvas p-3">
      <p className={`font-medium ${tone === "accent" ? "text-accent" : "text-terracotta"}`}>{title}</p>
      {items && items.length > 0 ? (
        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
          {items.map((x, i) => <li key={i}>{x}</li>)}
        </ul>
      ) : (
        <p className="mt-1 text-muted">None noted.</p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 4. Personalized Study Planner
// ---------------------------------------------------------------------------

export function StudyPlannerModule({ courseId }: { courseId: number }) {
  const [plans, setPlans] = useState<StudyPlanResponse[]>([]);
  const [title, setTitle] = useState("Final Exam Revision Plan");
  const [examDate, setExamDate] = useState("");
  const [hoursPerWeek, setHoursPerWeek] = useState(8);
  const [notes, setNotes] = useState("");
  const [generating, setGenerating] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadPlans = useCallback(async () => {
    const list = await apiFetch<StudyPlanResponse[]>(`/api/student/courses/${courseId}/study-plans`);
    setPlans(list);
  }, [courseId]);

  useEffect(() => {
    loadPlans().catch(() => {});
  }, [loadPlans]);

  async function handleGenerate(e: FormEvent) {
    e.preventDefault();
    setGenerating(true);
    setNotice(null);
    try {
      await apiFetch<StudyPlanResponse>(`/api/student/courses/${courseId}/study-plans/generate`, {
        method: "POST",
        timeoutMs: 95_000,
        body: JSON.stringify({
          title: title.trim(),
          exam_date: examDate,
          hours_per_week: Number(hoursPerWeek),
          extra_notes: notes.trim() || null,
        }),
      });
      setNotice({ type: "success", text: "Personalized study plan generated from your CLO mastery." });
      await loadPlans();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not generate study plan." });
    } finally {
      setGenerating(false);
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="rounded-md border border-border bg-surface p-6">
        <h2 className="font-serif text-xl font-semibold text-charcoal">Personalized Study Planner</h2>
        <p className="mt-1 text-xs text-muted">
          Builds a prioritized revision schedule factoring in your weak CLOs from saved practice and evaluation attempts, upcoming exam date, and weekly study hours.
        </p>

        <form onSubmit={handleGenerate} className="mt-4 grid gap-3 sm:grid-cols-3">
          <label className="text-xs">
            <span className="font-medium text-charcoal">Plan Title *</span>
            <input required value={title} onChange={(e) => setTitle(e.target.value)} className={inputCls} />
          </label>
          <label className="text-xs">
            <span className="font-medium text-charcoal">Exam Date *</span>
            <input required type="date" value={examDate} onChange={(e) => setExamDate(e.target.value)} className={inputCls} />
          </label>
          <label className="text-xs">
            <span className="font-medium text-charcoal">Hours / Week *</span>
            <input required type="number" min={1} max={80} value={hoursPerWeek} onChange={(e) => setHoursPerWeek(Number(e.target.value))} className={inputCls} />
          </label>
          <label className="text-xs sm:col-span-3">
            <span className="font-medium text-charcoal">Preferences / Notes (optional)</span>
            <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g., Prefer short weekday sessions and mock tests on weekends" className={inputCls} />
          </label>
          <div className="sm:col-span-3">
            <button type="submit" disabled={generating} className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60">
              {generating ? "Generating Schedule..." : "Generate Revision Schedule"}
            </button>
          </div>
        </form>
      </section>

      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-charcoal">Saved Study Plans ({plans.length})</h3>
        {plans.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No study plans generated yet.</p>
        ) : (
          plans.map((p) => (
            <div key={p.id} className="space-y-3 rounded-md border border-border bg-surface p-5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="font-serif text-lg font-semibold text-charcoal">{p.title}</h4>
                  <p className="text-muted">
                    Exam: {p.exam_date} ({p.days_remaining} days left) · {p.hours_per_week} hrs/week
                    {p.weak_clos.length > 0 ? ` · Focus weak CLOs: ${p.weak_clos.join(", ")}` : ""}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    await apiFetch(`/api/student/study-plans/${p.id}`, { method: "DELETE" });
                    await loadPlans();
                  }}
                  className="text-terracotta hover:underline"
                >
                  Delete
                </button>
              </div>
              <p className="text-sm text-charcoal">{p.plan.summary}</p>
              {p.plan.schedule && p.plan.schedule.length > 0 && (
                <div className="space-y-2">
                  {p.plan.schedule.map((block, i) => (
                    <div key={i} className="rounded-sm border border-border bg-canvas p-3">
                      <div className="flex flex-wrap justify-between gap-2">
                        <strong className="text-accent">{block.period}</strong>
                        <span className="text-muted">{block.hours} hrs · {(block.focus_clos || []).join(", ")}</span>
                      </div>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-charcoal">
                        {(block.tasks || []).map((t, ti) => <li key={ti}>{t}</li>)}
                      </ul>
                      {block.milestone && <p className="mt-1 text-[11px] text-muted">Milestone: {block.milestone}</p>}
                    </div>
                  ))}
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
// 5. AI Mistake Tracker & Revision Assistant
// ---------------------------------------------------------------------------

export function MistakeTrackerModule({ courseId }: { courseId: number }) {
  const [summary, setSummary] = useState<MistakeSummaryResponse | null>(null);
  const [revisions, setRevisions] = useState<MistakeRevisionSessionResponse[]>([]);
  const [generating, setGenerating] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [sum, revs] = await Promise.all([
      apiFetch<MistakeSummaryResponse>(`/api/student/courses/${courseId}/mistakes`),
      apiFetch<MistakeRevisionSessionResponse[]>(`/api/student/courses/${courseId}/revisions`),
    ]);
    setSummary(sum);
    setRevisions(revs);
  }, [courseId]);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  async function handleGenerateRevision() {
    setGenerating(true);
    setNotice(null);
    try {
      await apiFetch<MistakeRevisionSessionResponse>(
        `/api/student/courses/${courseId}/revisions/generate`,
        {
          method: "POST",
          timeoutMs: 95_000,
          body: JSON.stringify({
            target_clo_codes: summary?.weak_clos ?? [],
            question_count: 4,
            difficulty: "Medium",
          }),
        }
      );
      setNotice({ type: "success", text: "Targeted revision questions generated from your weak CLOs." });
      await loadData();
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Could not generate revision questions." });
    } finally {
      setGenerating(false);
    }
  }

  return (
    <div className="space-y-6">
      {notice && <NoticeBanner notice={notice} onClose={() => setNotice(null)} />}

      <section className="space-y-4 rounded-md border border-border bg-surface p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif text-xl font-semibold text-charcoal">AI Mistake Tracker &amp; Revision Assistant</h2>
            <p className="mt-1 text-xs text-muted">
              Tracks your practice and written answer attempts, highlights recurring mistakes and weak CLOs, and generates targeted revision exercises.
            </p>
          </div>
          <button
            type="button"
            disabled={generating}
            onClick={handleGenerateRevision}
            className="rounded-sm bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-60"
          >
            {generating ? "Generating Revision..." : "Generate Targeted Revision"}
          </button>
        </div>

        {summary && (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3 text-xs">
              <div className="rounded-sm bg-sidebar p-3">
                <p className="uppercase text-muted">Total Attempts</p>
                <p className="mt-0.5 font-serif text-xl font-semibold text-charcoal">{summary.total_attempts}</p>
              </div>
              <div className="rounded-sm bg-sidebar p-3">
                <p className="uppercase text-muted">Overall Mastery</p>
                <p className="mt-0.5 font-serif text-xl font-semibold text-accent">{summary.overall_percentage}%</p>
              </div>
              <div className="rounded-sm bg-sidebar p-3">
                <p className="uppercase text-muted">Weak CLOs (&lt;{summary.weak_threshold_percent}%)</p>
                <p className="mt-0.5 font-serif text-base font-semibold text-terracotta">
                  {summary.weak_clos.length > 0 ? summary.weak_clos.join(", ") : "None flagged yet"}
                </p>
              </div>
            </div>

            {summary.recurring_mistakes.length > 0 && (
              <div>
                <p className="mb-2 text-xs font-medium uppercase tracking-wider text-muted">Recurring Mistake Patterns</p>
                <div className="space-y-1.5 text-xs">
                  {summary.recurring_mistakes.map((m, idx) => (
                    <div key={idx} className="rounded-sm border border-terracotta/30 bg-terracotta-soft px-3 py-2 text-terracotta">
                      <strong>{m.clo_code} · {m.category}</strong> ({m.count}×)
                      {m.example_summary ? ` — ${m.example_summary}` : ""}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {summary.total_attempts === 0 && (
              <p className="rounded-sm border border-border bg-canvas p-4 text-xs text-muted">
                No attempts recorded yet for this course. Complete a CLO Practice set or Written Answer Evaluation to populate your mistake history.
              </p>
            )}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <h3 className="font-serif text-lg font-semibold text-charcoal">Targeted Revision Sets ({revisions.length})</h3>
        {revisions.length === 0 ? (
          <p className="rounded-md border border-border bg-surface p-5 text-xs text-muted">No targeted revision sets generated yet.</p>
        ) : (
          revisions.map((rev) => (
            <div key={rev.id} className="space-y-3 rounded-md border border-border bg-surface p-5 text-xs">
              <p className="font-medium text-accent">Target CLOs: {rev.target_clos.join(", ")}</p>
              <div className="space-y-2.5">
                {rev.questions.map((q, idx) => (
                  <div key={idx} className="rounded-sm border border-border bg-canvas p-3">
                    <p className="font-medium text-charcoal">
                      R{idx + 1}. {q.question}{" "}
                      <span className="text-muted">[{q.clo_code} · {q.targets_mistake || q.difficulty}]</span>
                    </p>
                    {q.model_answer && <p className="mt-1 text-accent"><strong>Model Answer:</strong> {q.model_answer}</p>}
                    {q.explanation && <p className="mt-1 text-muted">{q.explanation}</p>}
                    {q.revision_tip && <p className="mt-1 text-[11px] text-charcoal"><em>Tip:</em> {q.revision_tip}</p>}
                  </div>
                ))}
              </div>
            </div>
          ))
        )}
      </section>
    </div>
  );
}
