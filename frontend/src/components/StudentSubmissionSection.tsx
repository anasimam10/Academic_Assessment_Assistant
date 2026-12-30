"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { apiFetch, getSubmissionDownloadUrl } from "@/lib/api";
import type { AssignmentResponse, StudentSubmissionResponse } from "@/lib/types";

interface StudentSubmissionSectionProps {
  assignment: AssignmentResponse;
}

export function StudentSubmissionSection({ assignment }: StudentSubmissionSectionProps) {
  const [submission, setSubmission] = useState<StudentSubmissionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [comments, setComments] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const loadSubmission = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiFetch<StudentSubmissionResponse | null>(
        `/api/assignments/${assignment.id}/my-submission`
      );
      setSubmission(res);
      if (res?.student_comments) setComments(res.student_comments);
    } catch {
      setSubmission(null);
    } finally {
      setLoading(false);
    }
  }, [assignment.id]);

  useEffect(() => {
    loadSubmission();
  }, [loadSubmission]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!file) {
      setNotice({ type: "error", text: "Please select your completed PDF or DOCX file." });
      return;
    }
    setSubmitting(true);
    setNotice(null);
    const fd = new FormData();
    fd.append("file", file);
    if (comments.trim()) fd.append("student_comments", comments.trim());

    try {
      const res = await apiFetch<StudentSubmissionResponse>(
        `/api/assignments/${assignment.id}/submissions`,
        { method: "POST", body: fd }
      );
      setSubmission(res);
      setFile(null);
      setFileKey((k) => k + 1);
      setNotice({
        type: "success",
        text:
          res.revision_count > 1
            ? `Submission replaced successfully (version ${res.revision_count}).`
            : "Assignment submitted successfully. Your instructor can now review and evaluate it.",
      });
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Assignment submission failed.",
      });
    } finally {
      setSubmitting(false);
    }
  }

  const isReleased = submission?.evaluation_status === "released";
  const canSubmit = !isReleased;
  const pastDue = (() => {
    if (!assignment.due_date) return false;
    const dueStr = assignment.due_date.slice(0, 10);
    const todayStr = new Date().toISOString().slice(0, 10);
    return todayStr > dueStr;
  })();
  const blockedByDeadline = pastDue && !assignment.allow_late_submissions;

  return (
    <div className="space-y-4 border-t border-border pt-5">
      <div>
        <h4 className="text-xs font-medium uppercase tracking-wider text-accent">
          Formal Assignment Submission
        </h4>
        <p className="mt-1 text-xs text-muted">
          Upload your completed assignment (PDF or DOCX, max 15 MB) to deliver it formally to your
          instructor. Use <strong>RubricTrace</strong> beforehand if you want to check a draft.
        </p>
      </div>

      {notice && (
        <div
          role={notice.type === "error" ? "alert" : "status"}
          className={`rounded-sm border px-3 py-2 text-xs ${
            notice.type === "success"
              ? "border-accent/30 bg-accent-soft text-accent"
              : "border-terracotta/40 bg-terracotta-soft text-terracotta"
          }`}
        >
          {notice.text}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-muted">Checking submission status...</p>
      ) : (
        <>
          {submission && (
            <div className="rounded-sm border border-border bg-canvas p-3.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-semibold text-charcoal">Submitted File: </span>
                  <a
                    href={getSubmissionDownloadUrl(submission.id)}
                    className="font-medium text-accent hover:underline"
                  >
                    {submission.original_file_name}
                  </a>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded-sm px-2 py-0.5 text-[10px] font-medium ${
                      submission.is_late
                        ? "bg-terracotta-soft text-terracotta"
                        : "bg-accent-soft text-accent"
                    }`}
                  >
                    {submission.is_late ? "Late" : "On time"}
                  </span>
                  <span
                    className={`rounded-sm px-2 py-0.5 text-[10px] font-medium ${
                      isReleased ? "bg-accent text-white" : "bg-sidebar text-charcoal"
                    }`}
                  >
                    {isReleased
                      ? `Graded · ${submission.final_total_score}/${submission.final_max_score}`
                      : submission.evaluation_status === "ai_evaluated_pending_review"
                      ? "Under Instructor Review"
                      : "Submitted"}
                  </span>
                </div>
              </div>
              <p className="mt-1 text-[11px] text-muted">
                Submitted: {new Date(submission.updated_at).toLocaleString()}
                {submission.revision_count > 1 ? ` · Revision ${submission.revision_count}` : ""}
              </p>
              {submission.student_comments && (
                <p className="mt-1 text-muted">Your comment: “{submission.student_comments}”</p>
              )}
            </div>
          )}

          {isReleased && submission?.released_report && (
            <div className="space-y-3 rounded-sm border border-accent/40 bg-accent-soft/30 p-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-accent/20 pb-2">
                <div>
                  <p className="font-serif text-base font-semibold text-charcoal">
                    Official Grade &amp; Feedback
                  </p>
                  <p className="text-[11px] text-muted">
                    Released:{" "}
                    {submission.released_at
                      ? new Date(submission.released_at).toLocaleString()
                      : "—"}
                    {" · "}
                    Overall: <strong className="text-charcoal">{submission.released_report.overall_assessment}</strong>
                  </p>
                </div>
                <span className="rounded-sm bg-accent px-3 py-1 text-sm font-semibold text-white">
                  {submission.final_total_score}/{submission.final_max_score} ({submission.final_percentage}%)
                </span>
              </div>

              {submission.instructor_comments && (
                <div className="rounded-sm bg-surface p-3">
                  <p className="font-semibold text-charcoal">Instructor Comments</p>
                  <p className="mt-1 text-charcoal">{submission.instructor_comments}</p>
                </div>
              )}

              <div className="overflow-x-auto rounded-sm border border-border bg-surface">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-sidebar uppercase text-muted">
                    <tr>
                      <th className="px-3 py-2">Question</th>
                      <th className="px-3 py-2">CLO</th>
                      <th className="px-3 py-2">Marks</th>
                      <th className="px-3 py-2">Assessment</th>
                      <th className="px-3 py-2">Feedback</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {submission.released_report.questions.map((q) => (
                      <tr key={q.question_id}>
                        <td className="px-3 py-2 font-medium text-charcoal">
                          {q.label || q.question_id}
                        </td>
                        <td className="px-3 py-2 text-muted">{q.clo_code || "—"}</td>
                        <td className="whitespace-nowrap px-3 py-2 font-semibold">
                          {q.awarded_marks}/{q.max_marks}
                        </td>
                        <td className="px-3 py-2">{q.assessment}</td>
                        <td className="px-3 py-2 text-muted">
                          {q.feedback || "—"}
                          {q.strengths.length > 0 && (
                            <p className="mt-0.5 text-[11px] text-accent">
                              <strong>Strengths:</strong> {q.strengths.join("; ")}
                            </p>
                          )}
                          {q.weaknesses.length > 0 && (
                            <p className="mt-0.5 text-[11px] text-terracotta">
                              <strong>Weaknesses:</strong> {q.weaknesses.join("; ")}
                            </p>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {Object.keys(submission.released_report.clo_performance).length > 0 && (
                <div>
                  <p className="font-semibold text-charcoal">CLO-wise Performance</p>
                  <div className="mt-1.5 flex flex-wrap gap-2">
                    {Object.entries(submission.released_report.clo_performance).map(
                      ([clo, stats]) => (
                        <span
                          key={clo}
                          className={`rounded-sm px-2.5 py-1 text-[11px] font-medium ${
                            stats.percentage >= 65
                              ? "bg-accent-soft text-accent"
                              : "bg-terracotta-soft text-terracotta"
                          }`}
                        >
                          {clo}: {stats.score}/{stats.max_score} ({stats.percentage}%)
                        </span>
                      )
                    )}
                  </div>
                </div>
              )}

              {submission.released_report.recommended_improvements.length > 0 && (
                <div>
                  <p className="font-semibold text-charcoal">Recommended Improvements</p>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
                    {submission.released_report.recommended_improvements.map((tip, i) => (
                      <li key={i}>{tip}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {canSubmit && blockedByDeadline ? (
            <div className="rounded-sm border border-terracotta/40 bg-terracotta-soft px-3 py-2 text-xs text-terracotta">
              The due date has passed and late submissions are disabled for this assignment.
            </div>
          ) : canSubmit && submission && !assignment.allow_resubmission_before_due && !pastDue ? (
            <p className="text-xs text-muted">
              Submission received. Replacing an existing submission is disabled by your instructor.
            </p>
          ) : (
            canSubmit && (
              <form onSubmit={handleSubmit} className="space-y-3 rounded-sm border border-border bg-canvas p-4 text-xs">
                <label className="block">
                  <span className="font-medium text-charcoal">
                    {submission ? "Replace Submission (PDF/DOCX)" : "Completed Assignment File (PDF/DOCX) *"}
                  </span>
                  <input
                    key={fileKey}
                    type="file"
                    required
                    accept=".pdf,.docx"
                    onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                    className="mt-1.5 block w-full rounded-sm border border-border bg-surface px-3 py-1.5 text-xs text-charcoal file:mr-3 file:rounded-sm file:border-0 file:bg-accent-soft file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-accent"
                  />
                </label>
                <label className="block">
                  <span className="font-medium text-charcoal">Submission Comments (optional)</span>
                  <textarea
                    rows={2}
                    value={comments}
                    onChange={(e) => setComments(e.target.value)}
                    placeholder="Optional note for your instructor..."
                    className="mt-1 w-full rounded-sm border border-border bg-surface px-2.5 py-1.5 text-xs text-charcoal"
                  />
                </label>
                <button
                  type="submit"
                  disabled={submitting}
                  className="rounded-sm bg-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                >
                  {submitting
                    ? "Uploading..."
                    : submission
                    ? "Replace Submission"
                    : "Submit Assignment"}
                </button>
              </form>
            )
          )}
        </>
      )}
    </div>
  );
}
