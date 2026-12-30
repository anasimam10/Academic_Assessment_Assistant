"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AssistantPanel } from "@/components/AssistantPanel";
import {
  DocumentDetailModal,
  formatDocType,
} from "@/components/DocumentDetailModal";
import { ModuleCard } from "@/components/ModuleCard";
import { NotificationBell } from "@/components/NotificationBell";
import { PortalShell, type NavItem } from "@/components/PortalShell";
import { RagSearchPanel } from "@/components/RagSearchPanel";
import {
  AnswerEvaluationModule,
  CloExamPrepModule,
  MistakeTrackerModule,
  RubricTraceModule,
  StudyPlannerModule,
} from "@/components/StudentModules";
import { StudentSubmissionSection } from "@/components/StudentSubmissionSection";
import { ApiError, apiFetch, getAssignmentExportUrl, getDocumentDownloadUrl } from "@/lib/api";
import type {
  AssignmentResponse,
  CLOResponse,
  CourseSummary,
  DocumentDetail,
  DocumentSummary,
  NotificationItem,
  StudentDashboardResponse,
} from "@/lib/types";

type StudentTab =
  | "courses"
  | "details"
  | "clo-exam-prep"
  | "rubric-trace"
  | "answer-evaluation"
  | "study-planner"
  | "mistake-tracker"
  | "agent";

const STUDENT_NAV: NavItem[] = [
  { id: "courses", label: "My Courses" },
  { id: "details", label: "Course Details" },
  { id: "clo-exam-prep", label: "CLO Exam Prep" },
  { id: "rubric-trace", label: "RubricTrace" },
  { id: "answer-evaluation", label: "Answer Evaluator" },
  { id: "study-planner", label: "Study Planner" },
  { id: "mistake-tracker", label: "Mistake Tracker" },
  { id: "agent", label: "AI Agent" },
];

export default function StudentDashboardPage() {
  const router = useRouter();
  const [data, setData] = useState<StudentDashboardResponse | null>(null);
  const [authError, setAuthError] = useState<{ status?: number; message: string } | null>(null);
  const [loading, setLoading] = useState(true);

  const [activeTab, setActiveTab] = useState<StudentTab>("courses");
  const [selectedCourse, setSelectedCourse] = useState<CourseSummary | null>(null);
  const [clos, setClos] = useState<CLOResponse[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [assignments, setAssignments] = useState<AssignmentResponse[]>([]);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [activeDocDetail, setActiveDocDetail] = useState<DocumentDetail | null>(null);
  const [previewAssignment, setPreviewAssignment] = useState<AssignmentResponse | null>(null);

  useEffect(() => {
    let active = true;
    apiFetch<StudentDashboardResponse>("/api/student/dashboard")
      .then((res) => {
        if (!active) return;
        setData(res);
        setSelectedCourse(res.courses[0] ?? null);
      })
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
  }, [router]);

  const loadCourseDetail = useCallback(async (course: CourseSummary) => {
    setLoadingDetail(true);
    setErrorMsg(null);
    try {
      const [courseClos, courseDocs, courseAsgs] = await Promise.all([
        apiFetch<CLOResponse[]>(`/api/courses/${course.id}/clos`),
        apiFetch<DocumentSummary[]>(`/api/courses/${course.id}/documents`),
        apiFetch<AssignmentResponse[]>(`/api/courses/${course.id}/assignments`),
      ]);
      setClos(courseClos);
      setDocuments(courseDocs);
      setAssignments(courseAsgs);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to load course materials."
      );
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    if (activeTab === "details" && selectedCourse) {
      loadCourseDetail(selectedCourse);
    }
  }, [activeTab, selectedCourse, loadCourseDetail]);

  function openCourse(course: CourseSummary) {
    setSelectedCourse(course);
    setActiveTab("details");
  }

  async function handleViewDoc(doc: DocumentSummary) {
    setErrorMsg(null);
    try {
      const detail = await apiFetch<DocumentDetail>(`/api/documents/${doc.id}`);
      setActiveDocDetail(detail);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not open document.");
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-sm text-muted">
        Loading student portal...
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
              ? "Student account required"
              : "Could not load Student Dashboard"}
          </h1>
          <p className="mt-2 text-sm text-muted">{authError.message}</p>
          <div className="mt-5">
            <Link
              href={authError.status === 403 ? "/instructor" : "/login"}
              className="rounded-sm bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
            >
              {authError.status === 403 ? "Go to Instructor Portal" : "Return to Login"}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (!data) return null;

  async function handleViewAssignmentFromNotification(notif: NotificationItem) {
    setErrorMsg(null);
    if (data) {
      const targetCourse = data.courses.find((c) => c.id === notif.course_id);
      if (targetCourse) {
        setSelectedCourse(targetCourse);
        setActiveTab("details");
      }
    }
    try {
      const detail = await apiFetch<AssignmentResponse>(`/api/assignments/${notif.assignment_id}`);
      setPreviewAssignment(detail);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not open the published assignment.");
    }
  }

  return (
    <PortalShell
      role="STUDENT"
      userName={data.user_name}
      modules={data.modules}
      navItems={STUDENT_NAV}
      activeNav={activeTab}
      onSelectNav={(id) => {
        setErrorMsg(null);
        setActiveTab(id as StudentTab);
      }}
      headerRight={<NotificationBell onViewAssignment={handleViewAssignmentFromNotification} />}
    >
      {errorMsg && (
        <div
          role="alert"
          className="mb-6 rounded-sm border border-terracotta/40 bg-terracotta-soft px-4 py-3 text-sm text-terracotta"
        >
          {errorMsg}
        </div>
      )}

      {activeTab === "courses" && (
        <>
          <section className="grid gap-4 sm:grid-cols-3">
            <StatBox label="Enrolled Courses" value={data.enrolled_courses_count} />
            <StatBox label="Course CLOs" value={data.clos_count} />
            <StatBox label="Shared Materials" value={data.materials_count} />
          </section>

          <section className="mt-8">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-serif text-xl font-semibold text-charcoal">
                My Enrolled Courses
              </h2>
              <span className="text-xs text-muted">Select a course to view CLOs &amp; materials</span>
            </div>
            <div className="overflow-x-auto rounded-md border border-border bg-surface">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                  <tr>
                    <th className="px-4 py-3 font-medium">Code</th>
                    <th className="px-4 py-3 font-medium">Course Title</th>
                    <th className="px-4 py-3 font-medium">Instructor</th>
                    <th className="px-4 py-3 font-medium">Term</th>
                    <th className="px-4 py-3 font-medium">CLOs</th>
                    <th className="px-4 py-3 font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data.courses.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-6 text-center text-muted">
                        You are not enrolled in any courses yet.
                      </td>
                    </tr>
                  ) : (
                    data.courses.map((course) => (
                      <tr key={course.id}>
                        <td className="px-4 py-3 font-medium text-accent">{course.code}</td>
                        <td className="px-4 py-3">{course.title}</td>
                        <td className="px-4 py-3 text-muted">{course.instructor_name}</td>
                        <td className="px-4 py-3 text-muted">
                          {[course.semester, course.academic_year].filter(Boolean).join(" · ") || "—"}
                        </td>
                        <td className="px-4 py-3">{course.clo_count}</td>
                        <td className="px-4 py-3">
                          <button
                            type="button"
                            onClick={() => openCourse(course)}
                            className="rounded-sm border border-accent px-3 py-1 text-xs font-medium text-accent hover:bg-accent-soft"
                          >
                            Open Course
                          </button>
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
                Student Learning &amp; Revision Modules
              </h2>
              <p className="mt-1 text-sm text-muted">
                All five student workflows are active and integrated with your enrolled courses, CLOs, published rubrics, and central Academic Assessment Agent.
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {data.modules.map((mod, idx) => (
                <ModuleCard
                  key={mod.id}
                  module={mod}
                  index={idx}
                  onOpen={(id) => setActiveTab(id as StudentTab)}
                />
              ))}
            </div>
          </section>
        </>
      )}

      {activeTab === "details" && (
        <div className="space-y-8">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border bg-sidebar px-4 py-3">
            <div className="flex flex-wrap items-center gap-3">
              <label
                htmlFor="student-course-select"
                className="text-xs font-medium uppercase tracking-wider text-muted"
              >
                Course
              </label>
              <select
                id="student-course-select"
                value={selectedCourse?.id ?? ""}
                onChange={(e) => {
                  const found = data.courses.find((c) => c.id === Number(e.target.value)) ?? null;
                  setSelectedCourse(found);
                }}
                className="rounded-sm border border-border bg-surface px-3 py-1.5 text-sm text-charcoal outline-none focus:border-accent"
              >
                {data.courses.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.code} — {c.title}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              onClick={() => setActiveTab("courses")}
              className="text-xs text-accent hover:underline"
            >
              Back to My Courses
            </button>
          </div>

          {!selectedCourse ? (
            <div className="rounded-md border border-border bg-surface p-6 text-sm text-muted">
              No enrolled course selected.
            </div>
          ) : (
            <>
              <section className="rounded-md border border-border bg-surface p-6">
                <p className="text-xs font-medium uppercase tracking-wider text-accent">
                  {selectedCourse.code}
                  {selectedCourse.department ? ` · ${selectedCourse.department}` : ""}
                </p>
                <h2 className="mt-1 font-serif text-2xl font-semibold text-charcoal">
                  {selectedCourse.title}
                </h2>
                <p className="mt-2 text-sm text-muted">
                  {selectedCourse.description || "No course description provided."}
                </p>
                <p className="mt-3 text-xs text-muted">
                  Instructor: <span className="text-charcoal">{selectedCourse.instructor_name}</span>
                  {selectedCourse.semester ? ` · ${selectedCourse.semester}` : ""}
                  {selectedCourse.academic_year ? ` · ${selectedCourse.academic_year}` : ""}
                </p>
              </section>

              <section>
                <h3 className="mb-3 font-serif text-xl font-semibold text-charcoal">
                  Course Learning Outcomes (CLOs)
                </h3>
                <div className="overflow-x-auto rounded-md border border-border bg-surface">
                  <table className="w-full text-left text-sm">
                    <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                      <tr>
                        <th className="px-4 py-3 font-medium">CLO</th>
                        <th className="px-4 py-3 font-medium">Description</th>
                        <th className="px-4 py-3 font-medium">Topic References</th>
                        <th className="px-4 py-3 font-medium">Bloom Level</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {loadingDetail ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-6 text-center text-muted">
                            Loading CLOs...
                          </td>
                        </tr>
                      ) : clos.length === 0 ? (
                        <tr>
                          <td colSpan={4} className="px-4 py-6 text-center text-muted">
                            No CLOs published for this course yet.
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
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </section>

              <section>
                <h3 className="mb-3 font-serif text-xl font-semibold text-charcoal">
                  Available Course Documents
                </h3>
                <div className="overflow-x-auto rounded-md border border-border bg-surface">
                  <table className="w-full text-left text-sm">
                    <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                      <tr>
                        <th className="px-4 py-3 font-medium">Document</th>
                        <th className="px-4 py-3 font-medium">Type</th>
                        <th className="px-4 py-3 font-medium">File</th>
                        <th className="px-4 py-3 font-medium">Pages</th>
                        <th className="px-4 py-3 font-medium">Uploaded</th>
                        <th className="px-4 py-3 font-medium">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {loadingDetail ? (
                        <tr>
                          <td colSpan={6} className="px-4 py-6 text-center text-muted">
                            Loading documents...
                          </td>
                        </tr>
                      ) : documents.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="px-4 py-6 text-center text-muted">
                            No shared documents available for this course yet.
                          </td>
                        </tr>
                      ) : (
                        documents.map((doc) => (
                          <tr key={doc.id}>
                            <td className="px-4 py-3 font-medium text-charcoal">{doc.title}</td>
                            <td className="px-4 py-3 text-xs text-muted">
                              {formatDocType(doc.document_type)}
                            </td>
                            <td className="max-w-[180px] truncate px-4 py-3 text-xs text-muted">
                              {doc.file_name}
                            </td>
                            <td className="px-4 py-3 text-xs">
                              {doc.page_count !== null ? doc.page_count : "—"}
                            </td>
                            <td className="px-4 py-3 text-xs text-muted">
                              {new Date(doc.created_at).toLocaleDateString()}
                            </td>
                            <td className="whitespace-nowrap px-4 py-3">
                              <div className="flex gap-3 text-xs">
                                <button
                                  type="button"
                                  onClick={() => handleViewDoc(doc)}
                                  className="text-accent hover:underline"
                                >
                                  Details
                                </button>
                                <a
                                  href={getDocumentDownloadUrl(doc.id)}
                                  className="text-charcoal hover:underline"
                                >
                                  Download
                                </a>
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </section>

              <section>
                <h3 className="mb-3 font-serif text-xl font-semibold text-charcoal">
                  Published Assignments
                </h3>
                <div className="overflow-x-auto rounded-md border border-border bg-surface">
                  <table className="w-full text-left text-sm">
                    <thead className="border-b border-border bg-sidebar text-xs uppercase tracking-wider text-muted">
                      <tr>
                        <th className="px-4 py-3 font-medium">Title</th>
                        <th className="px-4 py-3 font-medium">Marks</th>
                        <th className="px-4 py-3 font-medium">Criteria</th>
                        <th className="px-4 py-3 font-medium">Due Date</th>
                        <th className="px-4 py-3 font-medium">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {assignments.length === 0 ? (
                        <tr>
                          <td colSpan={5} className="px-4 py-5 text-center text-xs text-muted">
                            No published assignments yet.
                          </td>
                        </tr>
                      ) : (
                        assignments.map((a) => (
                          <tr key={a.id}>
                            <td className="px-4 py-3">
                              <div className="flex flex-wrap items-center gap-2">
                                <p className="font-medium text-charcoal">{a.title}</p>
                                {a.source_type === "uploaded" && (
                                  <span className="rounded-sm bg-sidebar px-1.5 py-0.5 text-[10px] font-medium uppercase text-muted">
                                    File
                                  </span>
                                )}
                              </div>
                              <p className="mt-0.5 line-clamp-1 text-xs text-muted">
                                {a.source_type === "uploaded"
                                  ? a.original_file_name || a.instructions
                                  : a.instructions}
                              </p>
                            </td>
                            <td className="px-4 py-3">{a.total_marks}</td>
                            <td className="px-4 py-3 text-xs text-muted">
                              {a.source_type === "uploaded"
                                ? a.original_file_name
                                  ? a.original_file_name.toLowerCase().endsWith(".pdf")
                                    ? "Uploaded PDF"
                                    : "Uploaded DOCX"
                                  : "Uploaded File"
                                : `${a.questions?.length ?? 0} tasks · ${a.rubric_criteria.length} criteria`}
                            </td>
                            <td className="px-4 py-3 text-xs text-muted">{a.due_date || "—"}</td>
                            <td className="whitespace-nowrap px-4 py-3">
                              <div className="flex flex-wrap gap-3 text-xs">
                                <button
                                  type="button"
                                  onClick={() => setPreviewAssignment(a)}
                                  className="font-medium text-charcoal hover:underline"
                                >
                                  Preview
                                </button>
                                {a.source_type === "uploaded" ? (
                                  <a
                                    href={getAssignmentExportUrl(a.id)}
                                    className="font-medium text-accent hover:underline"
                                  >
                                    Download File
                                  </a>
                                ) : (
                                  <>
                                    <a
                                      href={getAssignmentExportUrl(a.id, "pdf")}
                                      className="text-accent hover:underline"
                                    >
                                      PDF
                                    </a>
                                    <a
                                      href={getAssignmentExportUrl(a.id, "docx")}
                                      className="text-accent hover:underline"
                                    >
                                      DOCX
                                    </a>
                                  </>
                                )}
                                {a.rubric_criteria.length > 0 && (
                                  <button
                                    type="button"
                                    onClick={() => setActiveTab("rubric-trace")}
                                    className="font-medium text-accent hover:underline"
                                  >
                                    Check Draft →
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

              <RagSearchPanel
                key={selectedCourse.id}
                courses={[selectedCourse]}
                fixedCourseId={selectedCourse.id}
                heading={`Search ${selectedCourse.code} Materials (RAG)`}
                description="Retrieve relevant passages with source citations from shared course documents only (instructor-only files remain private)."
              />
            </>
          )}
        </div>
      )}

      {/* PHASE 6 SPECIALIZED STUDENT MODULES */}
      {(activeTab === "clo-exam-prep" ||
        activeTab === "rubric-trace" ||
        activeTab === "answer-evaluation" ||
        activeTab === "study-planner" ||
        activeTab === "mistake-tracker") && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center gap-3 rounded-md border border-border bg-sidebar px-4 py-3">
            <label htmlFor="student-mod-course" className="text-xs font-medium uppercase tracking-wider text-muted">
              Active Course
            </label>
            <select
              id="student-mod-course"
              value={selectedCourse?.id ?? ""}
              onChange={(e) => {
                const found = data.courses.find((c) => c.id === Number(e.target.value)) ?? null;
                setSelectedCourse(found);
              }}
              className="rounded-sm border border-border bg-surface px-3 py-1.5 text-sm text-charcoal outline-none focus:border-accent"
            >
              {data.courses.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code} — {c.title}
                </option>
              ))}
            </select>
          </div>

          {!selectedCourse ? (
            <div className="rounded-md border border-border bg-surface p-6 text-sm text-muted">
              Enroll in a course to use student learning modules.
            </div>
          ) : (
            <>
              {activeTab === "clo-exam-prep" && <CloExamPrepModule courseId={selectedCourse.id} />}
              {activeTab === "rubric-trace" && <RubricTraceModule courseId={selectedCourse.id} />}
              {activeTab === "answer-evaluation" && <AnswerEvaluationModule courseId={selectedCourse.id} />}
              {activeTab === "study-planner" && <StudyPlannerModule courseId={selectedCourse.id} />}
              {activeTab === "mistake-tracker" && <MistakeTrackerModule courseId={selectedCourse.id} />}
            </>
          )}
        </div>
      )}

      {activeTab === "agent" && <AssistantPanel courses={data.courses} />}

      {activeDocDetail && (
        <DocumentDetailModal
          document={activeDocDetail}
          onClose={() => setActiveDocDetail(null)}
        />
      )}

      {previewAssignment && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal/40 p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="flex max-h-[90vh] w-full max-w-3xl flex-col rounded-md border border-border bg-surface">
            <div className="flex items-start justify-between gap-4 border-b border-border px-6 py-4">
              <div className="min-w-0">
                <p className="text-xs font-medium uppercase tracking-wider text-accent">
                  {previewAssignment.course_code ? `${previewAssignment.course_code} · ` : ""}
                  Published Assignment
                </p>
                <h3 className="mt-0.5 font-serif text-xl font-semibold text-charcoal">
                  {previewAssignment.title}
                </h3>
                <p className="mt-1 text-xs text-muted">
                  Total Marks: {previewAssignment.total_marks} · Due:{" "}
                  {previewAssignment.due_date || "TBD"}
                  {previewAssignment.selected_clos && previewAssignment.selected_clos.length > 0
                    ? ` · CLOs: ${previewAssignment.selected_clos.join(", ")}`
                    : ""}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setPreviewAssignment(null)}
                className="rounded-sm border border-border px-2.5 py-1 text-xs font-medium text-charcoal hover:border-charcoal"
              >
                Close
              </button>
            </div>

            <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5 text-sm">
              {previewAssignment.source_type === "uploaded" && (
                <div className="rounded-sm border border-accent/30 bg-accent-soft/40 p-4 text-xs">
                  <p className="font-semibold text-charcoal">Externally Prepared Assignment File</p>
                  <p className="mt-1 text-muted">
                    Original file: <strong className="text-charcoal">{previewAssignment.original_file_name}</strong>
                  </p>
                </div>
              )}

              <div>
                <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
                  Assignment Instructions
                </h4>
                <p className="mt-2 whitespace-pre-wrap leading-relaxed text-charcoal">
                  {previewAssignment.instructions}
                </p>
              </div>

              {previewAssignment.objective && (
                <div>
                  <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
                    Assignment Objective
                  </h4>
                  <p className="mt-2 whitespace-pre-wrap leading-relaxed text-charcoal">
                    {previewAssignment.objective}
                  </p>
                </div>
              )}

              {previewAssignment.source_type !== "uploaded" &&
                previewAssignment.questions &&
                previewAssignment.questions.length > 0 && (
                  <>
                    <div>
                      <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
                        Assignment Questions &amp; Tasks ({previewAssignment.questions.length})
                      </h4>
                      <div className="mt-2 space-y-3">
                        {previewAssignment.questions.map((q, idx) => {
                          const prevSection = idx > 0 ? previewAssignment.questions?.[idx - 1]?.section : null;
                          const showPart = q.section && q.section !== prevSection;
                          return (
                            <div key={q.id || idx}>
                              {showPart && (
                                <p className="mb-1.5 mt-3 text-xs font-semibold text-accent">
                                  {q.section}
                                </p>
                              )}
                              <div className="rounded-sm border border-border bg-canvas p-3.5">
                                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                  <span className="font-semibold text-charcoal">
                                    {q.label || `Task ${idx + 1}`}
                                    {q.title ? `: ${q.title}` : ""}
                                  </span>
                                  <span className="text-muted">
                                    {q.marks} mark{q.marks === 1 ? "" : "s"}
                                    {q.clo_code ? ` · ${q.clo_code}` : ""}
                                  </span>
                                </div>
                                <p className="mt-1.5 whitespace-pre-wrap text-xs leading-relaxed text-charcoal">
                                  {q.prompt}
                                </p>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    <div>
                      <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
                        Marks Distribution
                      </h4>
                      <div className="mt-2 overflow-x-auto rounded-sm border border-border">
                        <table className="w-full text-left text-xs">
                          <thead className="border-b border-border bg-sidebar uppercase text-muted">
                            <tr>
                              <th className="px-3 py-2">Part / Task</th>
                              <th className="px-3 py-2">CLO</th>
                              <th className="px-3 py-2 text-right">Marks</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border">
                            {previewAssignment.questions.map((q, idx) => (
                              <tr key={q.id || idx}>
                                <td className="px-3 py-2 text-charcoal">
                                  {q.section ? `${q.section} — ` : ""}
                                  {q.label || `Task ${idx + 1}`}
                                  {q.title ? `: ${q.title}` : ""}
                                </td>
                                <td className="px-3 py-2 text-muted">{q.clo_code || "—"}</td>
                                <td className="px-3 py-2 text-right font-medium text-charcoal">
                                  {q.marks}
                                </td>
                              </tr>
                            ))}
                            <tr className="bg-sidebar font-semibold">
                              <td className="px-3 py-2">Total Marks</td>
                              <td className="px-3 py-2" />
                              <td className="px-3 py-2 text-right">
                                {previewAssignment.questions.reduce((acc, q) => acc + Number(q.marks || 0), 0)}
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </>
                )}

              {previewAssignment.rubric_criteria.length > 0 && (
                <div>
                  <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
                    Assessment Rubric (Student-Facing Criteria — {previewAssignment.rubric_marks_sum}/
                    {previewAssignment.total_marks} marks)
                  </h4>
                  <div className="mt-2 overflow-x-auto rounded-sm border border-border">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-sidebar uppercase text-muted">
                        <tr>
                          <th className="px-3 py-2">Criterion</th>
                          <th className="px-3 py-2">Expectations</th>
                          <th className="px-3 py-2">CLO</th>
                          <th className="px-3 py-2 text-right">Marks</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {previewAssignment.rubric_criteria.map((c) => (
                          <tr key={c.id}>
                            <td className="px-3 py-2 font-medium text-charcoal">{c.criterion}</td>
                            <td className="px-3 py-2 text-muted">{c.description}</td>
                            <td className="px-3 py-2 text-muted">{c.clo_code || "—"}</td>
                            <td className="px-3 py-2 text-right font-medium text-charcoal">
                              {c.max_marks}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <StudentSubmissionSection assignment={previewAssignment} />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-6 py-3">
              <div className="flex gap-2">
                {previewAssignment.source_type === "uploaded" ? (
                  <a
                    href={getAssignmentExportUrl(previewAssignment.id)}
                    className="rounded-sm bg-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
                  >
                    Download Original ({previewAssignment.original_file_name?.toLowerCase().endsWith(".pdf") ? "PDF" : "DOCX"})
                  </a>
                ) : (
                  <>
                    <a
                      href={getAssignmentExportUrl(previewAssignment.id, "pdf")}
                      className="rounded-sm bg-accent px-4 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
                    >
                      Download PDF
                    </a>
                    <a
                      href={getAssignmentExportUrl(previewAssignment.id, "docx")}
                      className="rounded-sm border border-border px-4 py-1.5 text-xs font-medium text-charcoal hover:border-charcoal"
                    >
                      Download DOCX
                    </a>
                  </>
                )}
              </div>
              {previewAssignment.rubric_criteria.length > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setPreviewAssignment(null);
                    setActiveTab("rubric-trace");
                  }}
                  className="text-xs font-medium text-accent hover:underline"
                >
                  Check Draft with RubricTrace →
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </PortalShell>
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
