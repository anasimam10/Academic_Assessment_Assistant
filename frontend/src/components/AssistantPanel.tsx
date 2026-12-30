"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { AgentMarkdown } from "@/components/AgentMarkdown";
import { ApiError, apiFetch } from "@/lib/api";
import type {
  AgentRunResponse,
  AgentStatusResponse,
  CourseSummary,
} from "@/lib/types";

interface AssistantPanelProps {
  courses: CourseSummary[];
}

const WORKFLOW_LABELS: Record<string, string> = {
  general_academic: "General Academic Q&A",
  clo_analysis: "CLO Analysis",
  exam_blueprint: "Exam Blueprint Planning",
  exam_generation: "Exam Question Generation",
  paper_checking: "Examination Paper Checking",
  rubric_analysis: "Assignment & Rubric Analysis",
  answer_evaluation: "Answer Evaluation",
  mistake_analysis: "Mistake Analysis & Revision",
  study_planning: "Personalized Study Planning",
};

export function AssistantPanel({ courses }: AssistantPanelProps) {
  const [status, setStatus] = useState<AgentStatusResponse | null>(null);
  const [message, setMessage] = useState("");
  const [workflow, setWorkflow] = useState<string>("");
  const [courseId, setCourseId] = useState<string>(courses[0] ? String(courses[0].id) : "all");
  const [includeRag, setIncludeRag] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AgentRunResponse | null>(null);
  const activeRequestRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let active = true;
    apiFetch<AgentStatusResponse>("/api/agent/status")
      .then((res) => {
        if (active) setStatus(res);
      })
      .catch(() => {
        // Keep silent if status fails transiently; user sees errors on submit.
      });
    return () => {
      active = false;
      activeRequestRef.current?.abort();
    };
  }, []);

  function handleCancel() {
    activeRequestRef.current?.abort();
    activeRequestRef.current = null;
    setRunning(false);
    setError("Agent request cancelled.");
  }

  async function handleRun(event: FormEvent) {
    event.preventDefault();
    if (message.trim().length < 2) {
      setError("Please enter a prompt of at least 2 characters.");
      return;
    }

    activeRequestRef.current?.abort();
    const controller = new AbortController();
    activeRequestRef.current = controller;

    setRunning(true);
    setError(null);
    setResult(null);

    try {
      const res = await apiFetch<AgentRunResponse>("/api/agent/run", {
        method: "POST",
        timeoutMs: 95_000,
        signal: controller.signal,
        body: JSON.stringify({
          message: message.trim(),
          workflow: workflow || null,
          course_id: courseId === "all" ? null : Number(courseId),
          include_rag: includeRag,
        }),
      });
      if (activeRequestRef.current === controller) {
        setResult(res);
      }
    } catch (err) {
      if (activeRequestRef.current !== controller) {
        return;
      }
      if (err instanceof ApiError && err.status === 499) {
        setError("Agent request cancelled.");
      } else {
        setError(err instanceof Error ? err.message : "Agent request failed.");
      }
    } finally {
      if (activeRequestRef.current === controller) {
        activeRequestRef.current = null;
        setRunning(false);
      }
    }
  }

  return (
    <section className="space-y-6">
      <div className="rounded-md border border-border bg-surface p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-medium uppercase tracking-wider text-accent">
              Single Central Agent · LangGraph
            </p>
            <h2 className="mt-1 font-serif text-xl font-semibold text-charcoal">
              {status?.agent_name ?? "Academic Assessment Agent"}
            </h2>
            <p className="mt-1 text-xs text-muted">
              Coordinates permitted RAG retrieval, CLO lookups, and deterministic Python calculation
              tools via one LangGraph workflow powered by Gemini Developer API (backend-only key).
            </p>
          </div>
          {status && (
            <div className="flex flex-col items-end gap-1 text-[11px]">
              <span
                className={`rounded-full px-2.5 py-0.5 font-medium ${
                  status.gemini_configured
                    ? "bg-accent-soft text-accent"
                    : "bg-terracotta-soft text-terracotta"
                }`}
              >
                {status.gemini_configured ? "Gemini configured" : "Awaiting GEMINI_API_KEY"}
              </span>
              <span className="text-muted">Primary: {status.model_id || "unset"}</span>
              {status.fallback_models && status.fallback_models.length > 0 && (
                <span className="text-[10px] text-muted">
                  Backups: {status.fallback_models.join(" → ")}
                </span>
              )}
            </div>
          )}
        </div>

        {status && !status.gemini_configured && (
          <div className="mt-4 rounded-sm border border-terracotta/40 bg-terracotta-soft px-4 py-3 text-xs text-terracotta">
            Live Gemini calls are disabled because <code>GEMINI_API_KEY</code> is not set in{" "}
            <code>backend/.env</code>. Add your free-tier key from Google AI Studio and restart the
            backend to run live agent prompts. Deterministic endpoints (RAG search, marks &amp; CLO
            validators) continue to work with zero API quota.
          </div>
        )}

        <form onSubmit={handleRun} className="mt-5 space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-xs">
              <span className="font-medium text-charcoal">Workflow (optional auto-route)</span>
              <select
                value={workflow}
                onChange={(e) => setWorkflow(e.target.value)}
                className="mt-1.5 w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal outline-none focus:border-accent"
              >
                <option value="">Auto-detect from prompt</option>
                {(status?.supported_workflows ?? ["general_academic"]).map((wf) => (
                  <option key={wf} value={wf}>
                    {WORKFLOW_LABELS[wf] ?? wf}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs">
              <span className="font-medium text-charcoal">Course Scope</span>
              <select
                value={courseId}
                onChange={(e) => setCourseId(e.target.value)}
                className="mt-1.5 w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal outline-none focus:border-accent"
              >
                <option value="all">All accessible courses</option>
                {courses.map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.code} — {c.title}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <label className="block text-xs">
            <span className="font-medium text-charcoal">Prompt</span>
            <textarea
              required
              rows={4}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="Ask the Academic Assessment Agent to analyze CLOs, check marks balance, explain a concept from course materials, or suggest a revision plan..."
              className="mt-1.5 w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal outline-none focus:border-accent"
            />
          </label>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-xs text-muted">
              <input
                type="checkbox"
                checked={includeRag}
                onChange={(e) => setIncludeRag(e.target.checked)}
              />
              Enable permission-scoped RAG retrieval tool
            </label>
            <div className="flex items-center gap-2">
              {running && (
                <button
                  type="button"
                  onClick={handleCancel}
                  className="rounded-sm border border-border bg-surface px-4 py-2 text-sm font-medium text-charcoal hover:border-charcoal"
                >
                  Cancel
                </button>
              )}
              <button
                type="submit"
                disabled={running}
                className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
              >
                {running ? "Running Agent..." : "Run Agent"}
              </button>
            </div>
          </div>
        </form>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-sm border border-terracotta/40 bg-terracotta-soft px-4 py-3 text-sm text-terracotta"
        >
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4 rounded-md border border-border bg-surface p-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-sm bg-accent-soft px-2 py-0.5 font-medium text-accent">
                Workflow: {WORKFLOW_LABELS[result.workflow] ?? result.workflow}
              </span>
              <span className="rounded-sm bg-sidebar px-2 py-0.5 text-muted">
                Model used: {result.model_id}
              </span>
              {result.fallback_used && (
                <span className="rounded-sm bg-terracotta-soft px-2 py-0.5 font-medium text-terracotta">
                  Fallback ({(result.attempted_models ?? []).join(" → ")})
                </span>
              )}
            </div>
            <span className="text-muted">Orchestrator: {result.orchestrator}</span>
          </div>

          {result.validation_warnings.length > 0 && (
            <div className="rounded-sm border border-terracotta/40 bg-terracotta-soft px-3 py-2 text-xs text-terracotta">
              <p className="font-medium">Validation Notes:</p>
              <ul className="mt-1 list-disc pl-4">
                {result.validation_warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          <AgentMarkdown content={result.answer} />

          {result.tool_executions.length > 0 && (
            <div className="border-t border-border pt-4">
              <p className="text-xs font-medium uppercase tracking-wider text-muted">
                Tools Executed ({result.tool_executions.length})
              </p>
              <div className="mt-2 space-y-1.5">
                {result.tool_executions.map((t, idx) => (
                  <div
                    key={`${t.tool_name}-${idx}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-sm bg-canvas px-3 py-2 text-xs"
                  >
                    <code className="font-medium text-accent">{t.tool_name}</code>
                    <span className="text-muted">{t.summary}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {result.sources.length > 0 && (
            <div className="border-t border-border pt-4">
              <p className="text-xs font-medium uppercase tracking-wider text-muted">
                Verified RAG Sources ({result.sources.length})
              </p>
              <div className="mt-2 space-y-2">
                {result.sources.map((src) => (
                  <div
                    key={src.chunk_id}
                    className="rounded-sm border border-border bg-canvas px-3 py-2 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium text-accent">{src.citation}</span>
                      <span className="text-muted">
                        Score: {(src.similarity_score * 100).toFixed(1)}%
                      </span>
                    </div>
                    <p className="mt-1 line-clamp-3 text-charcoal">{src.text}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {status && (
        <div className="rounded-md border border-border bg-sidebar p-4 text-xs text-muted">
          <p className="font-medium text-charcoal">Registered Agent Tools (Backend-Enforced)</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {status.available_tools.map((toolName) => (
              <code
                key={toolName}
                className="rounded-sm border border-border bg-surface px-2 py-0.5 text-[11px] text-charcoal"
              >
                {toolName}
              </code>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
