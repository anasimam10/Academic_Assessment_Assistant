const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

const DEFAULT_TIMEOUT_MS = 30_000;

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface ApiFetchOptions extends RequestInit {
  timeoutMs?: number;
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {}
): Promise<T> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, signal: externalSignal, ...fetchOptions } = options;

  const headers = new Headers(fetchOptions.headers);
  const isFormData =
    typeof FormData !== "undefined" && fetchOptions.body instanceof FormData;
  if (fetchOptions.body && !isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const controller = new AbortController();
  let timedOut = false;

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...fetchOptions,
      headers,
      signal: controller.signal,
      credentials: "include",
      cache: "no-store",
    });
  } catch (err) {
    if (timedOut) {
      throw new ApiError(
        "The request timed out while waiting for the backend server. Please try again.",
        504
      );
    }
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError("Request was cancelled.", 499);
    }
    throw err;
  } finally {
    clearTimeout(timer);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload?.detail) {
        message = payload.detail;
      }
    } catch {
      // Keep default status message when body is not JSON.
    }
    throw new ApiError(message, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function getDocumentDownloadUrl(documentId: number): string {
  return `${API_BASE_URL}/api/documents/${documentId}/download`;
}

export function getExamExportUrl(
  paperId: number,
  format: "pdf" | "docx",
  variant: "paper" | "answer_key"
): string {
  return `${API_BASE_URL}/api/exam-papers/${paperId}/export?format=${format}&variant=${variant}`;
}

export function getAssignmentExportUrl(
  assignmentId: number,
  format?: "pdf" | "docx",
  variant?: "student" | "instructor_master"
): string {
  const params = new URLSearchParams();
  if (format) params.set("format", format);
  if (variant) params.set("variant", variant);
  const qs = params.toString() ? `?${params.toString()}` : "";
  return `${API_BASE_URL}/api/assignments/${assignmentId}/export${qs}`;
}

export function getAssignmentAnswerKeyDownloadUrl(assignmentId: number): string {
  return `${API_BASE_URL}/api/assignments/${assignmentId}/answer-key/download`;
}

export function getSubmissionDownloadUrl(submissionId: number): string {
  return `${API_BASE_URL}/api/submissions/${submissionId}/download`;
}

export { API_BASE_URL };
