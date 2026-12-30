"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { AssistantPanel } from "@/components/AssistantPanel";
import {
  DocumentDetailModal,
  formatDocType,
} from "@/components/DocumentDetailModal";
import {
  AssignmentRubricModule,
  CloAnalyzerModule,
  ExamBlueprintModule,
  ExamPaperModule,
  PaperCheckerModule,
} from "@/components/InstructorModules";
import { ModuleCard } from "@/components/ModuleCard";
import { PortalShell, type NavItem } from "@/components/PortalShell";
import { RagSearchPanel } from "@/components/RagSearchPanel";
import { ApiError, apiFetch, getDocumentDownloadUrl } from "@/lib/api";
import {
  BLOOM_LEVEL_OPTIONS,
  DOCUMENT_TYPE_OPTIONS,
  type CLOResponse,
  type CourseIndexResponse,
  type CourseSummary,
  type DocumentDetail,
  type DocumentIndexResult,
  type DocumentSummary,
  type DocumentUploadResponse,
  type DocumentVisibility,
  type EnrollmentSummary,
  type InstructorDashboardResponse,
} from "@/lib/types";

type TabId =
  | "overview"
  | "courses"
  | "clos"
  | "enrollments"
  | "documents"
  | "search"
  | "agent"
  | "clo-analyzer"
  | "exam-blueprint"
  | "exam-generator"
  | "paper-checker"
  | "assignment-rubric";

const INSTRUCTOR_NAV: NavItem[] = [
  { id: "overview", label: "Overview" },
  { id: "courses", label: "Courses" },
  { id: "clos", label: "CLO Management" },
  { id: "enrollments", label: "Enrollments" },
  { id: "documents", label: "Academic Documents" },
  { id: "clo-analyzer", label: "CLO Analyzer" },
  { id: "exam-blueprint", label: "Exam Blueprint" },
  { id: "exam-generator", label: "Exam Generator" },
  { id: "paper-checker", label: "Paper Checker" },
  { id: "assignment-rubric", label: "Assignments & Rubrics" },
  { id: "search", label: "Knowledge Search" },
  { id: "agent", label: "AI Agent" },
];

export default function InstructorDashboardPage() {
  const router = useRouter();
  const [dashboard, setDashboard] = useState<InstructorDashboardResponse | null>(null);
  const [authError, setAuthError] = useState<{ status?: number; message: string } | null>(null);
  const [loading, setLoading] = useState(true);

  const [activeTab, setActiveTab] = useState<TabId>("overview");
  const [selectedCourseId, setSelectedCourseId] = useState<number | null>(null);
  const [showArchived, setShowArchived] = useState(true);

  // Per-tab feedback banner
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Course CRUD state
  const [editingCourse, setEditingCourse] = useState<CourseSummary | null>(null);
  const [courseCode, setCourseCode] = useState("");
  const [courseTitle, setCourseTitle] = useState("");
  const [courseDepartment, setCourseDepartment] = useState("");
  const [courseSemester, setCourseSemester] = useState("");
  const [courseYear, setCourseYear] = useState("");
  const [courseDesc, setCourseDesc] = useState("");
  const [savingCourse, setSavingCourse] = useState(false);

  // CLO CRUD state
  const [clos, setClos] = useState<CLOResponse[]>([]);
  const [loadingClos, setLoadingClos] = useState(false);
  const [editingClo, setEditingClo] = useState<CLOResponse | null>(null);
  const [cloCode, setCloCode] = useState("");
  const [cloDesc, setCloDesc] = useState("");
  const [cloTopics, setCloTopics] = useState("");
  const [cloBloom, setCloBloom] = useState("");
  const [savingClo, setSavingClo] = useState(false);

  // Enrollment state
  const [enrollments, setEnrollments] = useState<EnrollmentSummary[]>([]);
  const [loadingEnrollments, setLoadingEnrollments] = useState(false);
  const [enrollEmail, setEnrollEmail] = useState("");
  const [enrolling, setEnrolling] = useState(false);

  // Document state
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(false);
  const [docTitle, setDocTitle] = useState("");
  const [docType, setDocType] = useState<string>("course_outline");
  const [docVisibility, setDocVisibility] = useState<DocumentVisibility>("course_members");
  const [docCloRef, setDocCloRef] = useState("");
  const [docFile, setDocFile] = useState<File | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [indexingCourse, setIndexingCourse] = useState(false);
  const [indexingDocId, setIndexingDocId] = useState<number | null>(null);
  const [activeDocDetail, setActiveDocDetail] = useState<DocumentDetail | null>(null);

  const loadDashboard = useCallback(async () => {
    const res = await apiFetch<InstructorDashboardResponse>("/api/instructor/dashboard");
    setDashboard(res);
    setSelectedCourseId((prev) => {
      if (prev && res.courses.some((c) => c.id === prev)) return prev;
      return res.courses[0]?.id ?? null;
    });
  }, []);

  useEffect(() => {
    let active = true;
    loadDashboard()
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login");
          return;
        }
        setAuthError({
          status: err instanceof ApiError ? err.status : undefined,
          message: err instanceof Error ? err.message : "Failed to load dashboard.",
        });
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [loadDashboard, router]);

  const loadClos = useCallback(async (courseId: number) => {
    setLoadingClos(true);
    try {
      const list = await apiFetch<CLOResponse[]>(`/api/courses/${courseId}/clos`);
      setClos(list);
    } catch (err) {
      setNotice({ type: "error", text: err instanceof Error ? err.message : "Failed to load CLOs." });
    } finally {
      setLoadingClos(false);
    }
  }, []);

  const loadEnrollments = useCallback(async (courseId: number) => {
    setLoadingEnrollments(true);
    try {
      const list = await apiFetch<EnrollmentSummary[]>(`/api/courses/${courseId}/enrollments`);
      setEnrollments(list);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to load enrollments.",
      });
    } finally {
      setLoadingEnrollments(false);
    }
  }, []);

  const loadDocuments = useCallback(async (courseId: number) => {
    setLoadingDocs(true);
    try {
      const list = await apiFetch<DocumentSummary[]>(`/api/courses/${courseId}/documents`);
      setDocuments(list);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Failed to load documents.",
      });
    } finally {
      setLoadingDocs(false);
    }
  }, []);

  useEffect(() => {
    if (!selectedCourseId) return;
    if (activeTab === "clos") loadClos(selectedCourseId);
    if (activeTab === "enrollments") loadEnrollments(selectedCourseId);
    if (activeTab === "documents") loadDocuments(selectedCourseId);
  }, [activeTab, selectedCourseId, loadClos, loadEnrollments, loadDocuments]);

  function switchTab(tab: string) {
    setNotice(null);
    setActiveTab(tab as TabId);
  }

  function jumpToCourseSection(courseId: number, tab: TabId) {
    setSelectedCourseId(courseId);
    setNotice(null);
    setActiveTab(tab);
  }

  function resetCourseForm() {
    setEditingCourse(null);
    setCourseCode("");
    setCourseTitle("");
    setCourseDepartment("");
    setCourseSemester("");
    setCourseYear("");
    setCourseDesc("");
  }

  function startEditCourse(course: CourseSummary) {
    setEditingCourse(course);
    setCourseCode(course.code);
    setCourseTitle(course.title);
    setCourseDepartment(course.department ?? "");
    setCourseSemester(course.semester ?? "");
    setCourseYear(course.academic_year ?? "");
    setCourseDesc(course.description ?? "");
    setNotice(null);
  }

  async function handleSaveCourse(event: FormEvent) {
    event.preventDefault();
    setSavingCourse(true);
    setNotice(null);
    const payload = {
      code: courseCode.trim(),
      title: courseTitle.trim(),
      department: courseDepartment.trim() || null,
      semester: courseSemester.trim() || null,
      academic_year: courseYear.trim() || null,
      description: courseDesc.trim() || null,
    };

    try {
      if (editingCourse) {
        await apiFetch<CourseSummary>(`/api/courses/${editingCourse.id}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        setNotice({ type: "success", text: "Course updated successfully." });
      } else {
        const created = await apiFetch<CourseSummary>("/api/courses", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setSelectedCourseId(created.id);
        setNotice({ type: "success", text: `Course ${created.code} created successfully.` });
      }
      resetCourseForm();
      await loadDashboard();
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not save course.",
      });
    } finally {
      setSavingCourse(false);
    }
  }

  async function handleArchiveCourse(course: CourseSummary) {
    if (!window.confirm(`Archive course ${course.code} — ${course.title}?`)) return;
    setNotice(null);
    try {
      await apiFetch<CourseSummary>(`/api/courses/${course.id}/archive`, { method: "POST" });
      setNotice({ type: "success", text: `Course ${course.code} archived.` });
      await loadDashboard();
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not archive course.",
      });
    }
  }

  function resetCloForm() {
    setEditingClo(null);
    setCloCode("");
    setCloDesc("");
    setCloTopics("");
    setCloBloom("");
  }

  function startEditClo(clo: CLOResponse) {
    setEditingClo(clo);
    setCloCode(clo.code);
    setCloDesc(clo.description);
    setCloTopics(clo.topic_references ?? "");
    setCloBloom(clo.bloom_level ?? "");
    setNotice(null);
  }

  async function handleSaveClo(event: FormEvent) {
    event.preventDefault();
    if (!selectedCourseId) return;
    setSavingClo(true);
    setNotice(null);

    const payload = {
      code: cloCode.trim(),
      description: cloDesc.trim(),
      topic_references: cloTopics.trim() || null,
      bloom_level: cloBloom || null,
    };

    try {
      if (editingClo) {
        await apiFetch<CLOResponse>(`/api/courses/${selectedCourseId}/clos/${editingClo.id}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        setNotice({ type: "success", text: "CLO updated successfully." });
      } else {
        await apiFetch<CLOResponse>(`/api/courses/${selectedCourseId}/clos`, {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setNotice({ type: "success", text: "CLO created successfully." });
      }
      resetCloForm();
      await Promise.all([loadClos(selectedCourseId), loadDashboard()]);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not save CLO.",
      });
    } finally {
      setSavingClo(false);
    }
  }

  async function handleDeleteClo(clo: CLOResponse) {
    if (!selectedCourseId) return;
    if (!window.confirm(`Delete ${clo.code}? This action cannot be undone.`)) return;
    setNotice(null);
    try {
      await apiFetch(`/api/courses/${selectedCourseId}/clos/${clo.id}`, {
        method: "DELETE",
      });
      setNotice({ type: "success", text: `${clo.code} deleted.` });
      await Promise.all([loadClos(selectedCourseId), loadDashboard()]);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not delete CLO.",
      });
    }
  }

  async function handleEnrollStudent(event: FormEvent) {
    event.preventDefault();
    if (!selectedCourseId) return;
    setEnrolling(true);
    setNotice(null);
    try {
      const enrolled = await apiFetch<EnrollmentSummary>(
        `/api/courses/${selectedCourseId}/enrollments`,
        {
          method: "POST",
          body: JSON.stringify({ email: enrollEmail.trim() }),
        }
      );
      setEnrollEmail("");
      setNotice({
        type: "success",
        text: `${enrolled.student_name} (${enrolled.student_email}) enrolled successfully.`,
      });
      await Promise.all([loadEnrollments(selectedCourseId), loadDashboard()]);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not enroll student.",
      });
    } finally {
      setEnrolling(false);
    }
  }

  async function handleRemoveEnrollment(enrollment: EnrollmentSummary) {
    if (!selectedCourseId) return;
    if (
      !window.confirm(
        `Remove ${enrollment.student_name} (${enrollment.student_email}) from this course?`
      )
    ) {
      return;
    }
    setNotice(null);
    try {
      await apiFetch(`/api/courses/${selectedCourseId}/enrollments/${enrollment.id}`, {
        method: "DELETE",
      });
      setNotice({ type: "success", text: "Enrollment removed." });
      await Promise.all([loadEnrollments(selectedCourseId), loadDashboard()]);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not remove enrollment.",
      });
    }
  }

  async function handleUploadDocument(event: FormEvent) {
    event.preventDefault();
    if (!selectedCourseId) return;
    if (!docFile) {
      setNotice({ type: "error", text: "Please select a PDF or DOCX file to upload." });
      return;
    }

    setUploading(true);
    setNotice(null);

    const formData = new FormData();
    formData.append("title", docTitle.trim());
    formData.append("document_type", docType);
    formData.append("visibility", docVisibility);
    if (docCloRef.trim()) formData.append("clo_reference", docCloRef.trim());
    formData.append("file", docFile);
    formData.append("auto_index", "true");

    try {
      const res = await apiFetch<DocumentUploadResponse>(
        `/api/courses/${selectedCourseId}/documents`,
        {
          method: "POST",
          timeoutMs: 90_000,
          body: formData,
        }
      );
      setDocTitle("");
      setDocCloRef("");
      setDocFile(null);
      setFileInputKey((k) => k + 1);
      setNotice({
        type: "success",
        text: [res.message, res.extraction_message, res.indexing_message]
          .filter(Boolean)
          .join(" "),
      });
      await Promise.all([loadDocuments(selectedCourseId), loadDashboard()]);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Document upload failed.",
      });
    } finally {
      setUploading(false);
    }
  }

  async function handleViewDocument(doc: DocumentSummary) {
    setNotice(null);
    try {
      const detail = await apiFetch<DocumentDetail>(`/api/documents/${doc.id}`);
      setActiveDocDetail(detail);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not load document details.",
      });
    }
  }

  async function handleDeleteDocument(doc: DocumentSummary) {
    if (!selectedCourseId) return;
    if (!window.confirm(`Delete "${doc.title}" (${doc.file_name})?`)) return;
    setNotice(null);
    try {
      await apiFetch(`/api/documents/${doc.id}`, { method: "DELETE" });
      setNotice({ type: "success", text: "Document deleted." });
      await Promise.all([loadDocuments(selectedCourseId), loadDashboard()]);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Could not delete document.",
      });
    }
  }

  async function handleIndexDocument(doc: DocumentSummary) {
    if (!selectedCourseId) return;
    setIndexingDocId(doc.id);
    setNotice(null);
    try {
      const res = await apiFetch<DocumentIndexResult>(`/api/documents/${doc.id}/rag/index`, {
        method: "POST",
      });
      setNotice({ type: "success", text: `${doc.title}: ${res.message}` });
      await loadDocuments(selectedCourseId);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Document indexing failed.",
      });
    } finally {
      setIndexingDocId(null);
    }
  }

  async function handleIndexCourseDocs(reindex = false) {
    if (!selectedCourseId) return;
    setIndexingCourse(true);
    setNotice(null);
    try {
      const res = await apiFetch<CourseIndexResponse>(
        `/api/courses/${selectedCourseId}/rag/index?reindex=${reindex ? "true" : "false"}`,
        { method: "POST" }
      );
      setNotice({
        type: res.failed_count > 0 ? "error" : "success",
        text: `RAG indexing finished: ${res.indexed_count} indexed (${res.total_chunks_added} chunks), ${res.skipped_count} skipped, ${res.failed_count} failed.`,
      });
      await loadDocuments(selectedCourseId);
    } catch (err) {
      setNotice({
        type: "error",
        text: err instanceof Error ? err.message : "Course indexing failed.",
      });
    } finally {
      setIndexingCourse(false);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-sm text-muted">
        Loading instructor portal...
      </div>
    );
  }

  if (authError) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-6">
        <div className="max-w-md rounded-md border border-border bg-surface p-6">
          <p className="text-xs font-medium uppercase tracking-wider text-terracotta">
            {authError.status === 403 ? "Access Restricted" : "Error"}
          </p>
          <h1 className="mt-1 font-serif text-xl font-semibold text-charcoal">
            {authError.status === 403
              ? "Instructor account required"
              : "Could not load Instructor Dashboard"}
          </h1>
          <p className="mt-2 text-sm text-muted">{authError.message}</p>
          <div className="mt-5">
            <Link
              href={authError.status === 403 ? "/student" : "/login"}
              className="rounded-sm bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
            >
              {authError.status === 403 ? "Go to Student Portal" : "Return to Login"}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (!dashboard) return null;

  const visibleCourses = showArchived
    ? dashboard.courses
    : dashboard.courses.filter((c) => c.status === "active");

  return (
    <PortalShell
      role="INSTRUCTOR"
      userName={dashboard.user_name}
      modules={dashboard.modules}
      navItems={INSTRUCTOR_NAV}
      activeNav={activeTab}
      onSelectNav={switchTab}
    >
      {notice && (
        <div
          role={notice.type === "error" ? "alert" : "status"}
          className={`mb-6 flex items-center justify-between gap-4 rounded-sm border px-4 py-3 text-sm ${
            notice.type === "success"
              ? "border-accent/30 bg-accent-soft text-accent"
              : "border-terracotta/40 bg-terracotta-soft text-terracotta"
          }`}
        >
          <span>{notice.text}</span>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="text-xs underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* OVERVIEW */}
      {activeTab === "overview" && (
        <>
          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatBox label="Courses" value={dashboard.courses_count} />
            <StatBox label="Enrolled Students" value={dashboard.students_count} />
            <StatBox label="Defined CLOs" value={dashboard.clos_count} />
            <StatBox label="Document Records" value={dashboard.documents_count} />
          </section>

          <section className="mt-8">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-serif text-xl font-semibold text-charcoal">
                Your Courses
              </h2>
              <button
                type="button"
                onClick={() => switchTab("courses")}
                className="rounded-sm bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
              >
                Manage Courses
              </button>
            </div>
            <div className="overflow-x-auto rounded-md border border-border bg-surface">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                  <tr>
                    <th className="px-4 py-3 font-medium">Code</th>
                    <th className="px-4 py-3 font-medium">Course Title</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">CLOs</th>
                    <th className="px-4 py-3 font-medium">Docs</th>
                    <th className="px-4 py-3 font-medium">Students</th>
                    <th className="px-4 py-3 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {dashboard.courses.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-6 text-center text-muted">
                        No courses yet. Open the Courses section to create one.
                      </td>
                    </tr>
                  ) : (
                    dashboard.courses.map((course) => (
                      <tr key={course.id}>
                        <td className="px-4 py-3 font-medium text-accent">{course.code}</td>
                        <td className="px-4 py-3">{course.title}</td>
                        <td className="px-4 py-3">
                          <StatusBadge status={course.status} />
                        </td>
                        <td className="px-4 py-3">{course.clo_count}</td>
                        <td className="px-4 py-3">{course.document_count}</td>
                        <td className="px-4 py-3">{course.student_count}</td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-2 text-xs">
                            <button
                              type="button"
                              onClick={() => jumpToCourseSection(course.id, "clos")}
                              className="text-accent hover:underline"
                            >
                              CLOs
                            </button>
                            <button
                              type="button"
                              onClick={() => jumpToCourseSection(course.id, "enrollments")}
                              className="text-accent hover:underline"
                            >
                              Students
                            </button>
                            <button
                              type="button"
                              onClick={() => jumpToCourseSection(course.id, "documents")}
                              className="text-accent hover:underline"
                            >
                              Docs
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="mt-10">
            <div className="mb-4">
              <h2 className="font-serif text-xl font-semibold text-charcoal">
                Instructor Assessment Modules
              </h2>
              <p className="mt-1 text-sm text-muted">
                All five specialized instructor workflows are active and powered by the central
                Academic Assessment Agent, RAG pipeline, and deterministic validation tools.
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {dashboard.modules.map((mod, idx) => (
                <ModuleCard
                  key={mod.id}
                  module={mod}
                  index={idx}
                  onOpen={(id) => switchTab(id)}
                />
              ))}
            </div>
          </section>
        </>
      )}

      {/* COURSES */}
      {activeTab === "courses" && (
        <div className="space-y-8">
          <section className="rounded-md border border-border bg-surface p-6">
            <div className="flex items-center justify-between">
              <h2 className="font-serif text-xl font-semibold text-charcoal">
                {editingCourse ? `Edit Course: ${editingCourse.code}` : "Create New Course"}
              </h2>
              {editingCourse && (
                <button
                  type="button"
                  onClick={resetCourseForm}
                  className="text-xs text-muted hover:text-charcoal"
                >
                  Cancel edit
                </button>
              )}
            </div>
            <form onSubmit={handleSaveCourse} className="mt-4 grid gap-4 sm:grid-cols-2">
              <Field label="Course Code *">
                <input
                  required
                  value={courseCode}
                  onChange={(e) => setCourseCode(e.target.value)}
                  placeholder="CSC301"
                  className={inputCls}
                />
              </Field>
              <Field label="Course Title *">
                <input
                  required
                  value={courseTitle}
                  onChange={(e) => setCourseTitle(e.target.value)}
                  placeholder="Database Management Systems"
                  className={inputCls}
                />
              </Field>
              <Field label="Department">
                <input
                  value={courseDepartment}
                  onChange={(e) => setCourseDepartment(e.target.value)}
                  placeholder="Computer Science"
                  className={inputCls}
                />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Semester">
                  <input
                    value={courseSemester}
                    onChange={(e) => setCourseSemester(e.target.value)}
                    placeholder="Fall 2026"
                    className={inputCls}
                  />
                </Field>
                <Field label="Academic Year">
                  <input
                    value={courseYear}
                    onChange={(e) => setCourseYear(e.target.value)}
                    placeholder="2026-2027"
                    className={inputCls}
                  />
                </Field>
              </div>
              <div className="sm:col-span-2">
                <Field label="Description">
                  <textarea
                    rows={2}
                    value={courseDesc}
                    onChange={(e) => setCourseDesc(e.target.value)}
                    placeholder="Brief course overview and scope..."
                    className={inputCls}
                  />
                </Field>
              </div>
              <div className="flex gap-3 sm:col-span-2">
                <button
                  type="submit"
                  disabled={savingCourse}
                  className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                >
                  {savingCourse
                    ? "Saving..."
                    : editingCourse
                    ? "Save Changes"
                    : "Create Course"}
                </button>
                {editingCourse && (
                  <button
                    type="button"
                    onClick={resetCourseForm}
                    className="rounded-sm border border-border px-4 py-2 text-sm text-charcoal hover:border-charcoal"
                  >
                    Cancel
                  </button>
                )}
              </div>
            </form>
          </section>

          <section>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-serif text-xl font-semibold text-charcoal">
                Managed Courses ({visibleCourses.length})
              </h2>
              <label className="flex items-center gap-2 text-xs text-muted">
                <input
                  type="checkbox"
                  checked={showArchived}
                  onChange={(e) => setShowArchived(e.target.checked)}
                />
                Show archived courses
              </label>
            </div>
            <div className="overflow-x-auto rounded-md border border-border bg-surface">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                  <tr>
                    <th className="px-4 py-3 font-medium">Code</th>
                    <th className="px-4 py-3 font-medium">Title</th>
                    <th className="px-4 py-3 font-medium">Department</th>
                    <th className="px-4 py-3 font-medium">Term</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {visibleCourses.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-6 text-center text-muted">
                        No courses match the current filter.
                      </td>
                    </tr>
                  ) : (
                    visibleCourses.map((c) => (
                      <tr key={c.id}>
                        <td className="px-4 py-3 font-medium text-accent">{c.code}</td>
                        <td className="px-4 py-3">
                          <p className="font-medium text-charcoal">{c.title}</p>
                          {c.description && (
                            <p className="mt-0.5 line-clamp-1 text-xs text-muted">
                              {c.description}
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-3 text-muted">{c.department || "—"}</td>
                        <td className="px-4 py-3 text-muted">
                          {[c.semester, c.academic_year].filter(Boolean).join(" · ") || "—"}
                        </td>
                        <td className="px-4 py-3">
                          <StatusBadge status={c.status} />
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-wrap gap-2 text-xs">
                            <button
                              type="button"
                              onClick={() => startEditCourse(c)}
                              className="text-accent hover:underline"
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => jumpToCourseSection(c.id, "clos")}
                              className="text-charcoal hover:underline"
                            >
                              CLOs ({c.clo_count})
                            </button>
                            <button
                              type="button"
                              onClick={() => jumpToCourseSection(c.id, "enrollments")}
                              className="text-charcoal hover:underline"
                            >
                              Students ({c.student_count})
                            </button>
                            <button
                              type="button"
                              onClick={() => jumpToCourseSection(c.id, "documents")}
                              className="text-charcoal hover:underline"
                            >
                              Docs ({c.document_count})
                            </button>
                            {c.status === "active" && (
                              <button
                                type="button"
                                onClick={() => handleArchiveCourse(c)}
                                className="text-terracotta hover:underline"
                              >
                                Archive
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {/* CLO MANAGEMENT */}
      {activeTab === "clos" && (
        <div className="space-y-6">
          <CourseSelector
            courses={dashboard.courses}
            selectedCourseId={selectedCourseId}
            onChange={(id) => {
              setSelectedCourseId(id);
              resetCloForm();
            }}
          />

          {selectedCourseId && (
            <>
              <section className="rounded-md border border-border bg-surface p-6">
                <div className="flex items-center justify-between">
                  <h2 className="font-serif text-xl font-semibold text-charcoal">
                    {editingClo ? `Edit ${editingClo.code}` : "Add Course Learning Outcome"}
                  </h2>
                  {editingClo && (
                    <button
                      type="button"
                      onClick={resetCloForm}
                      className="text-xs text-muted hover:text-charcoal"
                    >
                      Cancel edit
                    </button>
                  )}
                </div>
                <form onSubmit={handleSaveClo} className="mt-4 grid gap-4 sm:grid-cols-2">
                  <Field label="CLO Identifier *">
                    <input
                      required
                      value={cloCode}
                      onChange={(e) => setCloCode(e.target.value)}
                      placeholder="CLO-1"
                      className={inputCls}
                    />
                  </Field>
                  <Field label="Bloom's Taxonomy Level">
                    <select
                      value={cloBloom}
                      onChange={(e) => setCloBloom(e.target.value)}
                      className={inputCls}
                    >
                      <option value="">Not specified</option>
                      {BLOOM_LEVEL_OPTIONS.map((lvl) => (
                        <option key={lvl} value={lvl}>
                          {lvl}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <div className="sm:col-span-2">
                    <Field label="CLO Description *">
                      <textarea
                        required
                        rows={2}
                        value={cloDesc}
                        onChange={(e) => setCloDesc(e.target.value)}
                        placeholder="Analyze database normalization problems."
                        className={inputCls}
                      />
                    </Field>
                  </div>
                  <div className="sm:col-span-2">
                    <Field label="Topic / Unit References (instructor-confirmed)">
                      <input
                        value={cloTopics}
                        onChange={(e) => setCloTopics(e.target.value)}
                        placeholder="Unit 3: Functional Dependencies, BCNF, 3NF"
                        className={inputCls}
                      />
                    </Field>
                  </div>
                  <div className="sm:col-span-2">
                    <button
                      type="submit"
                      disabled={savingClo}
                      className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                    >
                      {savingClo ? "Saving..." : editingClo ? "Update CLO" : "Add CLO"}
                    </button>
                  </div>
                </form>
              </section>

              <section className="overflow-x-auto rounded-md border border-border bg-surface">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                    <tr>
                      <th className="px-4 py-3 font-medium">CLO</th>
                      <th className="px-4 py-3 font-medium">Description</th>
                      <th className="px-4 py-3 font-medium">Topic References</th>
                      <th className="px-4 py-3 font-medium">Bloom Level</th>
                      <th className="px-4 py-3 font-medium">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {loadingClos ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-6 text-center text-muted">
                          Loading CLOs...
                        </td>
                      </tr>
                    ) : clos.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-6 text-center text-muted">
                          No CLOs defined for this course yet.
                        </td>
                      </tr>
                    ) : (
                      clos.map((clo) => (
                        <tr key={clo.id}>
                          <td className="whitespace-nowrap px-4 py-3 font-medium text-accent">
                            {clo.code}
                          </td>
                          <td className="px-4 py-3">{clo.description}</td>
                          <td className="px-4 py-3 text-xs text-muted">
                            {clo.topic_references || "—"}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3 text-xs">
                            {clo.bloom_level ? (
                              <span className="rounded-sm bg-accent-soft px-2 py-0.5 text-accent">
                                {clo.bloom_level}
                              </span>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="whitespace-nowrap px-4 py-3">
                            <div className="flex gap-3 text-xs">
                              <button
                                type="button"
                                onClick={() => startEditClo(clo)}
                                className="text-accent hover:underline"
                              >
                                Edit
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteClo(clo)}
                                className="text-terracotta hover:underline"
                              >
                                Delete
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </section>
            </>
          )}
        </div>
      )}

      {/* ENROLLMENTS */}
      {activeTab === "enrollments" && (
        <div className="space-y-6">
          <CourseSelector
            courses={dashboard.courses}
            selectedCourseId={selectedCourseId}
            onChange={(id) => setSelectedCourseId(id)}
          />

          {selectedCourseId && (
            <>
              <section className="rounded-md border border-border bg-surface p-6">
                <h2 className="font-serif text-xl font-semibold text-charcoal">
                  Enroll Existing Student
                </h2>
                <p className="mt-1 text-xs text-muted">
                  Enter the registered email address of an active student account.
                </p>
                <form
                  onSubmit={handleEnrollStudent}
                  className="mt-4 flex flex-col gap-3 sm:flex-row"
                >
                  <input
                    required
                    type="email"
                    value={enrollEmail}
                    onChange={(e) => setEnrollEmail(e.target.value)}
                    placeholder="student@university.edu"
                    className={`${inputCls} sm:max-w-sm`}
                  />
                  <button
                    type="submit"
                    disabled={enrolling}
                    className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                  >
                    {enrolling ? "Enrolling..." : "Enroll Student"}
                  </button>
                </form>
              </section>

              <section className="overflow-x-auto rounded-md border border-border bg-surface">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                    <tr>
                      <th className="px-4 py-3 font-medium">Student</th>
                      <th className="px-4 py-3 font-medium">Email</th>
                      <th className="px-4 py-3 font-medium">Status</th>
                      <th className="px-4 py-3 font-medium">Enrolled Date</th>
                      <th className="px-4 py-3 font-medium">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {loadingEnrollments ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-6 text-center text-muted">
                          Loading enrollments...
                        </td>
                      </tr>
                    ) : enrollments.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-6 text-center text-muted">
                          No students enrolled in this course yet.
                        </td>
                      </tr>
                    ) : (
                      enrollments.map((enr) => (
                        <tr key={enr.id}>
                          <td className="px-4 py-3 font-medium">{enr.student_name}</td>
                          <td className="px-4 py-3 text-muted">{enr.student_email}</td>
                          <td className="px-4 py-3">
                            <StatusBadge status={enr.status} />
                          </td>
                          <td className="px-4 py-3 text-xs text-muted">
                            {new Date(enr.enrolled_at).toLocaleDateString()}
                          </td>
                          <td className="px-4 py-3">
                            <button
                              type="button"
                              onClick={() => handleRemoveEnrollment(enr)}
                              className="text-xs text-terracotta hover:underline"
                            >
                              Remove
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </section>
            </>
          )}
        </div>
      )}

      {/* DOCUMENTS */}
      {activeTab === "documents" && (
        <div className="space-y-6">
          <CourseSelector
            courses={dashboard.courses}
            selectedCourseId={selectedCourseId}
            onChange={(id) => setSelectedCourseId(id)}
          />

          {selectedCourseId && (
            <>
              <section className="rounded-md border border-border bg-surface p-6">
                <h2 className="font-serif text-xl font-semibold text-charcoal">
                  Upload Academic Document
                </h2>
                <p className="mt-1 text-xs text-muted">
                  Supported formats: PDF and DOCX (max 15 MB). Text is extracted and automatically
                  indexed into ChromaDB for semantic search and source-grounded assessments.
                </p>
                <form
                  onSubmit={handleUploadDocument}
                  className="mt-4 grid gap-4 sm:grid-cols-2"
                >
                  <Field label="Document Title *">
                    <input
                      required
                      value={docTitle}
                      onChange={(e) => setDocTitle(e.target.value)}
                      placeholder="Week 1 Lecture Notes"
                      className={inputCls}
                    />
                  </Field>
                  <Field label="Document Type *">
                    <select
                      value={docType}
                      onChange={(e) => setDocType(e.target.value)}
                      className={inputCls}
                    >
                      {DOCUMENT_TYPE_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Visibility *">
                    <select
                      value={docVisibility}
                      onChange={(e) => setDocVisibility(e.target.value as DocumentVisibility)}
                      className={inputCls}
                    >
                      <option value="course_members">Available to enrolled students</option>
                      <option value="instructor_only">Instructor only</option>
                    </select>
                  </Field>
                  <Field label="CLO References (optional)">
                    <input
                      value={docCloRef}
                      onChange={(e) => setDocCloRef(e.target.value)}
                      placeholder="CLO-1, CLO-2"
                      className={inputCls}
                    />
                  </Field>
                  <div className="sm:col-span-2">
                    <Field label="PDF or DOCX File *">
                      <input
                        key={fileInputKey}
                        required
                        type="file"
                        accept=".pdf,.docx"
                        onChange={(e) => setDocFile(e.target.files?.[0] ?? null)}
                        className="mt-1.5 block w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal file:mr-4 file:rounded-sm file:border-0 file:bg-accent-soft file:px-3 file:py-1 file:text-xs file:font-medium file:text-accent"
                      />
                    </Field>
                  </div>
                  <div className="sm:col-span-2">
                    <button
                      type="submit"
                      disabled={uploading}
                      className="rounded-sm bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                    >
                      {uploading ? "Uploading & Extracting..." : "Upload & Extract Text"}
                    </button>
                  </div>
                </form>
              </section>

              <section className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="text-xs text-muted">
                    Index extracted documents into ChromaDB to enable semantic search with source citations.
                  </p>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={indexingCourse}
                      onClick={() => handleIndexCourseDocs(false)}
                      className="rounded-sm bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-60"
                    >
                      {indexingCourse ? "Indexing..." : "Index Unindexed Docs"}
                    </button>
                    <button
                      type="button"
                      disabled={indexingCourse}
                      onClick={() => handleIndexCourseDocs(true)}
                      className="rounded-sm border border-border bg-surface px-3.5 py-1.5 text-xs font-medium text-charcoal hover:border-charcoal disabled:opacity-60"
                    >
                      Reindex All
                    </button>
                  </div>
                </div>

                <div className="overflow-x-auto rounded-md border border-border bg-surface">
                  <table className="w-full text-left text-sm">
                    <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                      <tr>
                        <th className="px-4 py-3 font-medium">Document</th>
                        <th className="px-4 py-3 font-medium">Type</th>
                        <th className="px-4 py-3 font-medium">Original File</th>
                        <th className="px-4 py-3 font-medium">Pages</th>
                        <th className="px-4 py-3 font-medium">Extraction</th>
                        <th className="px-4 py-3 font-medium">RAG Index</th>
                        <th className="px-4 py-3 font-medium">Visibility</th>
                        <th className="px-4 py-3 font-medium">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {loadingDocs ? (
                        <tr>
                          <td colSpan={8} className="px-4 py-6 text-center text-muted">
                            Loading documents...
                          </td>
                        </tr>
                      ) : documents.length === 0 ? (
                        <tr>
                          <td colSpan={8} className="px-4 py-6 text-center text-muted">
                            No documents uploaded for this course yet.
                          </td>
                        </tr>
                      ) : (
                        documents.map((doc) => (
                          <tr key={doc.id}>
                            <td className="px-4 py-3 font-medium text-charcoal">{doc.title}</td>
                            <td className="px-4 py-3 text-xs text-muted">
                              {formatDocType(doc.document_type)}
                            </td>
                            <td className="max-w-[160px] truncate px-4 py-3 text-xs text-muted">
                              {doc.file_name}
                            </td>
                            <td className="px-4 py-3 text-xs">
                              {doc.page_count !== null ? doc.page_count : "—"}
                            </td>
                            <td className="px-4 py-3">
                              <StatusBadge status={doc.extraction_status} />
                            </td>
                            <td className="whitespace-nowrap px-4 py-3 text-xs">
                              {doc.index_in_sync === false ? (
                                <span
                                  className="rounded-sm bg-terracotta-soft px-2 py-0.5 font-medium text-terracotta"
                                  title={`SQLite shows ${doc.chunk_count} chunks, ChromaDB has ${doc.store_chunk_count ?? 0}. Click Reindex.`}
                                >
                                  Out of sync ({doc.store_chunk_count ?? 0})
                                </span>
                              ) : doc.is_indexed ? (
                                <span className="rounded-sm bg-accent-soft px-2 py-0.5 font-medium text-accent">
                                  Indexed ({doc.store_chunk_count ?? doc.chunk_count})
                                </span>
                              ) : (
                                <span className="rounded-sm bg-sidebar px-2 py-0.5 text-muted">
                                  Not indexed
                                </span>
                              )}
                            </td>
                            <td className="px-4 py-3 text-xs">
                              {doc.visibility === "course_members" ? "Students" : "Instructor only"}
                            </td>
                            <td className="whitespace-nowrap px-4 py-3">
                              <div className="flex gap-2.5 text-xs">
                                {doc.extraction_status === "completed" && (
                                  <button
                                    type="button"
                                    disabled={indexingDocId === doc.id}
                                    onClick={() => handleIndexDocument(doc)}
                                    className="text-accent hover:underline disabled:opacity-50"
                                  >
                                    {indexingDocId === doc.id
                                      ? "Indexing..."
                                      : doc.is_indexed
                                      ? "Reindex"
                                      : "Index"}
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => handleViewDocument(doc)}
                                  className="text-charcoal hover:underline"
                                >
                                  Details
                                </button>
                                <a
                                  href={getDocumentDownloadUrl(doc.id)}
                                  className="text-charcoal hover:underline"
                                >
                                  Download
                                </a>
                                <button
                                  type="button"
                                  onClick={() => handleDeleteDocument(doc)}
                                  className="text-terracotta hover:underline"
                                >
                                  Delete
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}
        </div>
      )}

      {/* RAG KNOWLEDGE SEARCH */}
      {activeTab === "search" && (
        <RagSearchPanel
          courses={dashboard.courses}
          heading="Knowledge Base Semantic Search (RAG)"
          description="Query across your indexed course materials (including instructor-only documents) with exact PDF page and DOCX block source citations. Powered locally by Sentence Transformers & ChromaDB."
        />
      )}

      {/* CENTRAL AI AGENT */}
      {activeTab === "agent" && <AssistantPanel courses={dashboard.courses} />}

      {/* PHASE 5 SPECIALIZED INSTRUCTOR MODULES */}
      {activeTab === "clo-analyzer" && (
        <div className="space-y-6">
          <CourseSelector courses={dashboard.courses} selectedCourseId={selectedCourseId} onChange={setSelectedCourseId} />
          {selectedCourseId && (
            <CloAnalyzerModule courseId={selectedCourseId} onClosUpdated={loadDashboard} />
          )}
        </div>
      )}

      {activeTab === "exam-blueprint" && (
        <div className="space-y-6">
          <CourseSelector courses={dashboard.courses} selectedCourseId={selectedCourseId} onChange={setSelectedCourseId} />
          {selectedCourseId && <ExamBlueprintModule courseId={selectedCourseId} />}
        </div>
      )}

      {activeTab === "exam-generator" && (
        <div className="space-y-6">
          <CourseSelector courses={dashboard.courses} selectedCourseId={selectedCourseId} onChange={setSelectedCourseId} />
          {selectedCourseId && <ExamPaperModule courseId={selectedCourseId} />}
        </div>
      )}

      {activeTab === "paper-checker" && (
        <div className="space-y-6">
          <CourseSelector courses={dashboard.courses} selectedCourseId={selectedCourseId} onChange={setSelectedCourseId} />
          {selectedCourseId && <PaperCheckerModule courseId={selectedCourseId} />}
        </div>
      )}

      {activeTab === "assignment-rubric" && (
        <div className="space-y-6">
          <CourseSelector courses={dashboard.courses} selectedCourseId={selectedCourseId} onChange={setSelectedCourseId} />
          {selectedCourseId && <AssignmentRubricModule courseId={selectedCourseId} />}
        </div>
      )}

      {activeDocDetail && (
        <DocumentDetailModal
          document={activeDocDetail}
          onClose={() => setActiveDocDetail(null)}
        />
      )}
    </PortalShell>
  );
}

const inputCls =
  "mt-1.5 w-full rounded-sm border border-border bg-canvas px-3 py-2 text-sm text-charcoal outline-none focus:border-accent";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="text-xs font-medium text-charcoal">{label}</span>
      {children}
    </label>
  );
}

function CourseSelector({
  courses,
  selectedCourseId,
  onChange,
}: {
  courses: CourseSummary[];
  selectedCourseId: number | null;
  onChange: (id: number) => void;
}) {
  if (courses.length === 0) {
    return (
      <div className="rounded-md border border-border bg-surface p-5 text-sm text-muted">
        Create a course first in the Courses section.
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-md border border-border bg-sidebar px-4 py-3">
      <label htmlFor="course-select" className="text-xs font-medium uppercase tracking-wider text-muted">
        Active Course
      </label>
      <select
        id="course-select"
        value={selectedCourseId ?? ""}
        onChange={(e) => onChange(Number(e.target.value))}
        className="rounded-sm border border-border bg-surface px-3 py-1.5 text-sm text-charcoal outline-none focus:border-accent"
      >
        {courses.map((c) => (
          <option key={c.id} value={c.id}>
            {c.code} — {c.title} {c.status === "archived" ? "(Archived)" : ""}
          </option>
        ))}
      </select>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const isGood = status === "active" || status === "completed";
  const isWarn = status === "failed";
  const cls = isGood
    ? "bg-accent-soft text-accent"
    : isWarn
    ? "bg-terracotta-soft text-terracotta"
    : "bg-sidebar text-muted";
  return (
    <span className={`inline-block rounded-sm px-2 py-0.5 text-[11px] font-medium capitalize ${cls}`}>
      {status}
    </span>
  );
}

function StatBox({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-md border border-border bg-surface px-5 py-4">
      <p className="text-xs font-medium uppercase tracking-wider text-muted">{label}</p>
      <p className="mt-1 font-serif text-2xl font-semibold text-charcoal">{value}</p>
    </div>
  );
}
