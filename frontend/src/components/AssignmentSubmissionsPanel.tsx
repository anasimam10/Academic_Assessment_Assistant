"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch, getSubmissionDownloadUrl } from "@/lib/api";
import type {
  AssignmentSubmissionsRosterResponse,
  GradedQuestionItem,
  InstructorSubmissionDetail,
} from "@/lib/types";

interface AssignmentSubmissionsPanelProps {
  assignmentId: number;
  assignmentTitle: string;
  onClose: () => void;
}

export function AssignmentSubmissionsPanel({
  assignmentId,
  assignmentTitle,
  onClose,
}: AssignmentSubmissionsPanelProps) {
  const [roster, setRoster] = useState<AssignmentSubmissionsRosterResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [evaluatingId, setEvaluatingId] = useState<number | null>(null);
  const [activeDetail, setActiveDetail] = useState<InstructorSubmissionDetail | null>(null);
  const [editItems, setEditItems] = useState<GradedQuestionItem[]>([]);
  const [instructorComments, setInstructorComments] = useState("");
  const [savingReview, setSavingReview] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadRoster = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch<AssignmentSubmissionsRosterResponse>(
        `/api/assignments/${assignmentId}/submissions`
      );
      setRoster(res);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not load submissions.",
      });
    } finally {
      setLoading(false);
    }
  }, [assignmentId]);

  useEffect(() => {
    loadRoster();
  }, [loadRoster]);

  async function handleEvaluate(submissionId: number) {
    setEvaluatingId(submissionId);
    setNotice(null);
    try {
      const detail = await apiFetch<InstructorSubmissionDetail>(
        `/api/submissions/${submissionId}/evaluate`,
        { method: "POST", timeoutMs: 95_000 }
      );
      setNotice({
        type: "success",
        text: `AI evaluation complete for ${detail.student_name}: ${detail.ai_total_score}/${detail.ai_max_score} (${detail.ai_percentage}%). Status: Pending Instructor Review.`,
      });
      await loadRoster();
      openReview(detail);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "AI evaluation failed.",
      });
    } finally {
      setEvaluatingId(null);
    }
  }

  async function handleOpenReviewById(submissionId: number) {
    setNotice(null);
    try {
      const detail = await apiFetch<InstructorSubmissionDetail>(
        `/api/submissions/${submissionId}`
      );
      openReview(detail);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not load submission details.",
      });
    }
  }

  function openReview(detail: InstructorSubmissionDetail) {
    setActiveDetail(detail);
    const sourceReport = detail.final_evaluation ?? detail.ai_evaluation;
    setEditItems(sourceReport ? sourceReport.questions.map((q) => ({ ...q })) : []);
    setInstructorComments(detail.instructor_comments ?? "");
  }

  async function submitReview(release: boolean) {
    if (!activeDetail) return;
    setSavingReview(true);
    setNotice(null);
    try {
      const updated = await apiFetch<InstructorSubmissionDetail>(
        `/api/submissions/${activeDetail.id}/review`,
        {
          method: "PUT",
          body: JSON.stringify({
            question_adjustments: editItems.map((q) => ({
              question_id: q.question_id,
              awarded_marks: Number(q.awarded_marks),
              assessment: q.assessment,
              strengths: q.strengths,
              weaknesses: q.weaknesses,
              feedback: q.feedback,
            })),
            instructor_comments: instructorComments.trim() || null,
            release,
          }),
        }
      );
      setActiveDetail(updated);
      setEditItems((updated.final_evaluation?.questions ?? []).map((q) => ({ ...q })));
      setNotice({
        type: "success",
        text: release
          ? `Final grade released to ${updated.student_name} (${updated.final_total_score}/${updated.final_max_score}, ${updated.final_percentage}%). Mistake Tracker updated.`
          : "Instructor review saved (still hidden from student until released).",
      });
      await loadRoster();
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not save review.",
      });
    } finally {
      setSavingReview(false);
    }
  }

  const liveTotal = editItems.reduce((acc, q) => acc + Number(q.awarded_marks || 0), 0);
  const liveMax = editItems.reduce((acc, q) => acc + Number(q.max_marks || 0), 0);
  const livePct = liveMax > 0 ? Math.round((liveTotal / liveMax) * 10000) / 100 : 0;

  return (
    <section className="space-y-5 rounded-md border border-accent/40 bg-surface p-6">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-wider text-accent">
            Submissions &amp; AI Grading
          </p>
          <h3 className="font-serif text-xl font-semibold text-charcoal">{assignmentTitle}</h3>
          {roster && (
            <p className="mt-0.5 text-xs text-muted">
              Total Marks: {roster.total_marks} · Due: {roster.due_date || "TBD"}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-sm border border-border px-3 py-1 text-xs font-medium text-charcoal hover:border-charcoal"
        >
          Close Submissions
        </button>
      </div>

      {notice && (
        <div
          role={notice.type === "error" ? "alert" : "status"}
          className={`flex items-center justify-between gap-3 rounded-sm border px-4 py-2.5 text-xs ${
            notice.type === "success"
              ? "border-accent/30 bg-accent-soft text-accent"
              : "border-terracotta/40 bg-terracotta-soft text-terracotta"
          }`}
        >
          <span>{notice.text}</span>
          <button type="button" onClick={() => setNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      {loading || !roster ? (
        <p className="py-6 text-center text-xs text-muted">Loading submissions roster...</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <StatChip label="Submitted" value={roster.submitted_count} tone="accent" />
            <StatChip label="Pending" value={roster.pending_count} tone="neutral" />
            <StatChip label="Late" value={roster.late_count} tone="terracotta" />
            <StatChip label="AI Evaluated" value={roster.evaluated_count} tone="accent" />
            <StatChip label="Released" value={roster.released_count} tone="accent" />
          </div>

          <div className="space-y-2">
            <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
              Submitted Students ({roster.submissions.length})
            </h4>
            {roster.submissions.length === 0 ? (
              <p className="rounded-sm border border-border bg-canvas px-4 py-4 text-xs text-muted">
                No students have submitted this assignment yet.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-sm border border-border">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-sidebar uppercase text-muted">
                    <tr>
                      <th className="px-3 py-2.5">Student</th>
                      <th className="px-3 py-2.5">Submitted</th>
                      <th className="px-3 py-2.5">File / Comments</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5">AI Score</th>
                      <th className="px-3 py-2.5">Final Score</th>
                      <th className="px-3 py-2.5">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {roster.submissions.map((sub) => (
                      <tr key={sub.id} className="bg-surface">
                        <td className="px-3 py-2.5">
                          <p className="font-medium text-charcoal">{sub.student_name}</p>
                          <p className="text-[11px] text-muted">{sub.student_email}</p>
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <p>{new Date(sub.submitted_at).toLocaleString()}</p>
                          <span
                            className={`mt-0.5 inline-block rounded-sm px-1.5 py-0.5 text-[10px] font-medium ${
                              sub.is_late
                                ? "bg-terracotta-soft text-terracotta"
                                : "bg-accent-soft text-accent"
                            }`}
                          >
                            {sub.is_late ? "Late" : "On time"}
                            {sub.revision_count > 1 ? ` · v${sub.revision_count}` : ""}
                          </span>
                        </td>
                        <td className="max-w-[200px] px-3 py-2.5">
                          <a
                            href={getSubmissionDownloadUrl(sub.id)}
                            className="font-medium text-accent hover:underline"
                          >
                            {sub.original_file_name}
                          </a>
                          {sub.student_comments && (
                            <p className="mt-0.5 truncate text-[11px] text-muted" title={sub.student_comments}>
                              “{sub.student_comments}”
                            </p>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          <StatusBadge status={sub.evaluation_status} />
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5">
                          {sub.ai_total_score !== null
                            ? `${sub.ai_total_score}/${sub.ai_max_score} (${sub.ai_percentage}%)`
                            : "—"}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5 font-medium">
                          {sub.evaluation_status === "released" && sub.final_total_score !== null
                            ? `${sub.final_total_score}/${sub.final_max_score} (${sub.final_percentage}%)`
                            : "—"}
                        </td>
                        <td className="whitespace-nowrap px-3 py-2.5">
                          <div className="flex flex-col gap-1">
                            <button
                              type="button"
                              disabled={evaluatingId === sub.id}
                              onClick={() => handleEvaluate(sub.id)}
                              className="text-left font-medium text-accent hover:underline disabled:opacity-50"
                            >
                              {evaluatingId === sub.id
                                ? "Evaluating..."
                                : sub.ai_total_score !== null
                                ? "Re-run AI Eval"
                                : "Evaluate with AI"}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleOpenReviewById(sub.id)}
                              className="text-left text-charcoal hover:underline"
                            >
                              {sub.evaluation_status === "released"
                                ? "View / Adjust Grade"
                                : "Review & Release"}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {roster.pending_students.length > 0 && (
            <div className="space-y-2 border-t border-border pt-4">
              <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
                Not Yet Submitted ({roster.pending_students.length})
              </h4>
              <div className="flex flex-wrap gap-2">
                {roster.pending_students.map((st) => (
                  <span
                    key={st.student_id}
                    className="rounded-sm border border-border bg-canvas px-2.5 py-1 text-xs text-muted"
                  >
                    {st.student_name} ({st.student_email})
                  </span>
                ))}
              </div>
            </div>
          )}
        </>
      )}

      {activeDetail && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal/40 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-md border border-border bg-surface">
            <div className="flex items-start justify-between gap-4 border-b border-border px-6 py-4">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-accent">
                  Instructor Grade Review
                </p>
                <h4 className="font-serif text-xl font-semibold text-charcoal">
                  {activeDetail.student_name} — {activeDetail.original_file_name}
                </h4>
                <p className="mt-0.5 text-xs text-muted">
                  AI Assessment:{" "}
                  {activeDetail.ai_total_score !== null
                    ? `${activeDetail.ai_total_score}/${activeDetail.ai_max_score} (${activeDetail.ai_percentage}%)`
                    : "Not evaluated yet"}
                  {activeDetail.ai_model_id ? ` · Model: ${activeDetail.ai_model_id}` : ""}
                  {" · "}
                  Current Total: <strong className="text-charcoal">{Math.round(liveTotal * 100) / 100}/{liveMax} ({livePct}%)</strong>
                </p>
              </div>
              <button
                type="button"
                onClick={() => setActiveDetail(null)}
                className="rounded-sm border border-border px-2.5 py-1 text-xs font-medium text-charcoal hover:border-charcoal"
              >
                Close
              </button>
            </div>

            <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5 text-xs">
              {activeDetail.ai_evaluation?.validation_warnings &&
                activeDetail.ai_evaluation.validation_warnings.length > 0 && (
                  <div className="rounded-sm border border-terracotta/40 bg-terracotta-soft px-3 py-2 text-terracotta">
                    <p className="font-semibold">Validation Notes:</p>
                    <ul className="mt-1 list-disc pl-4">
                      {activeDetail.ai_evaluation.validation_warnings.map((w, idx) => (
                        <li key={idx}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

              {activeDetail.student_comments && (
                <div className="rounded-sm border border-border bg-canvas p-3">
                  <p className="font-semibold text-charcoal">Student Comments:</p>
                  <p className="mt-1 text-muted">{activeDetail.student_comments}</p>
                </div>
              )}

              {editItems.length === 0 ? (
                <div className="rounded-sm border border-border bg-canvas p-4 text-muted">
                  No evaluation report generated yet. Click <strong>Evaluate with AI</strong> on the
                  submissions table first.
                </div>
              ) : (
                <div className="space-y-3">
                  {editItems.map((q, idx) => (
                    <div key={q.question_id} className="space-y-2 rounded-sm border border-border bg-canvas p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <span className="font-semibold text-charcoal">
                            {q.label || q.question_id}
                          </span>
                          {q.clo_code && (
                            <span className="ml-2 rounded-sm bg-accent-soft px-1.5 py-0.5 text-[10px] font-medium text-accent">
                              {q.clo_code}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <label className="text-[11px] text-muted">
                            Marks (max {q.max_marks}):
                            <input
                              type="number"
                              min={0}
                              max={q.max_marks}
                              step={0.5}
                              value={q.awarded_marks}
                              onChange={(e) => {
                                const val = Number(e.target.value);
                                setEditItems((prev) =>
                                  prev.map((item, i) =>
                                    i === idx ? { ...item, awarded_marks: val } : item
                                  )
                                );
                              }}
                              className="ml-1.5 w-20 rounded-sm border border-border bg-surface px-2 py-1 text-xs text-charcoal"
                            />
                          </label>
                          <select
                            value={q.assessment}
                            onChange={(e) =>
                              setEditItems((prev) =>
                                prev.map((item, i) =>
                                  i === idx ? { ...item, assessment: e.target.value } : item
                                )
                              )
                            }
                            className="rounded-sm border border-border bg-surface px-2 py-1 text-xs text-charcoal"
                          >
                            <option value="Correct">Correct</option>
                            <option value="Partially Correct">Partially Correct</option>
                            <option value="Incorrect">Incorrect</option>
                          </select>
                        </div>
                      </div>

                      <p className="text-muted">{q.question}</p>

                      <div className="grid gap-2 sm:grid-cols-2">
                        <div className="rounded-sm bg-surface p-2">
                          <p className="font-medium text-accent">Strengths</p>
                          <p className="mt-0.5 text-muted">
                            {q.strengths.length > 0 ? q.strengths.join("; ") : "—"}
                          </p>
                        </div>
                        <div className="rounded-sm bg-surface p-2">
                          <p className="font-medium text-terracotta">Weaknesses</p>
                          <p className="mt-0.5 text-muted">
                            {q.weaknesses.length > 0 ? q.weaknesses.join("; ") : "—"}
                          </p>
                        </div>
                      </div>

                      <label className="block">
                        <span className="font-medium text-charcoal">Feedback (visible after release):</span>
                        <textarea
                          rows={2}
                          value={q.feedback}
                          onChange={(e) =>
                            setEditItems((prev) =>
                              prev.map((item, i) =>
                                i === idx ? { ...item, feedback: e.target.value } : item
                              )
                            )
                          }
                          className="mt-1 w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs text-charcoal"
                        />
                      </label>
                    </div>
                  ))}
                </div>
              )}

              <label className="block">
                <span className="font-medium text-charcoal">
                  Instructor Comments (visible to student after release)
                </span>
                <textarea
                  rows={2}
                  value={instructorComments}
                  onChange={(e) => setInstructorComments(e.target.value)}
                  placeholder="Optional overall instructor note or encouragement..."
                  className="mt-1 w-full rounded-sm border border-border bg-canvas px-3 py-2 text-xs text-charcoal"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-6 py-3">
              <a
                href={getSubmissionDownloadUrl(activeDetail.id)}
                className="text-xs font-medium text-accent hover:underline"
              >
                Download Original Submission
              </a>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={savingReview || editItems.length === 0}
                  onClick={() => submitReview(false)}
                  className="rounded-sm border border-border bg-surface px-4 py-1.5 text-xs font-medium text-charcoal hover:border-charcoal disabled:opacity-60"
                >
                  Save Review (Pending)
                </button>
                <button
                  type="button"
                  disabled={savingReview || editItems.length === 0}
                  onClick={() => submitReview(true)}
                  className="rounded-sm bg-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                >
                  {savingReview
                    ? "Releasing..."
                    : activeDetail.evaluation_status === "released"
                    ? "Update Released Grade"
                    : "Approve & Release Final Grade"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

function StatChip({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone: "accent" | "terracotta" | "neutral";
}) {
  const bg =
    tone === "accent"
      ? "bg-accent-soft text-accent"
      : tone === "terracotta"
      ? "bg-terracotta-soft text-terracotta"
      : "bg-sidebar text-charcoal";
  return (
    <div className={`rounded-sm px-3 py-2 text-center ${bg}`}>
      <p className="text-lg font-semibold leading-tight">{value}</p>
      <p className="text-[10px] font-medium uppercase tracking-wider">{label}</p>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  if (status === "released") {
    return (
      <span className="rounded-sm bg-accent-soft px-2 py-0.5 text-[10px] font-medium text-accent">
        Released
      </span>
    );
  }
  if (status === "ai_evaluated_pending_review") {
    return (
      <span className="rounded-sm bg-terracotta-soft px-2 py-0.5 text-[10px] font-medium text-terracotta">
        Pending Instructor Review
      </span>
    );
  }
  return (
    <span className="rounded-sm bg-sidebar px-2 py-0.5 text-[10px] font-medium text-muted">
      Submitted
    </span>
  );
}
