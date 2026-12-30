import Link from "next/link";
import { HealthBadge } from "@/components/HealthBadge";

const INSTRUCTOR_MODULES = [
  "Course & CLO Analyzer",
  "AI Exam Blueprint Generator",
  "Exam Paper Generator (PDF / DOCX)",
  "Examination Paper Checker",
  "Assignment & Rubric Creator",
];

const STUDENT_MODULES = [
  "CLO-Based Exam Preparation",
  "Assignment Requirement Checker (RubricTrace)",
  "Written Answer Evaluation Assistant",
  "Personalized Study Planner",
  "AI Mistake Tracker & Revision Assistant",
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-canvas text-charcoal">
      <header className="border-b border-border bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <span className="inline-block h-3 w-3 rounded-sm bg-accent" />
            <span className="font-serif text-lg font-semibold text-charcoal">
              AI Academic Assessment Assistant
            </span>
          </div>
          <nav className="flex items-center gap-4">
            <Link
              href="/login"
              className="rounded-sm bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
            >
              Sign in
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-16">
        <section className="max-w-3xl">
          <div className="mb-5">
            <HealthBadge />
          </div>
          <h1 className="font-serif text-4xl font-semibold leading-tight text-charcoal sm:text-5xl">
            Structured assessment workflows for instructors and students.
          </h1>
          <p className="mt-5 text-base leading-relaxed text-muted">
            An academic platform powered by a single central{" "}
            <strong className="font-medium text-charcoal">
              Academic Assessment Agent
            </strong>{" "}
            (LangGraph + Gemini) and a permission-scoped local
            Retrieval-Augmented Generation (RAG) pipeline. Instructors organize
            Course Learning Outcomes (CLOs), generate and audit examinations,
            and publish rubrics. Students practice by CLO, check draft
            assignments with RubricTrace, evaluate written answers, and follow
            personalized revision plans.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link
              href="/login"
              className="rounded-sm bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-hover"
            >
              Open Portal Login
            </Link>
            <span className="text-xs text-muted">
              Instructor &amp; Student academic assessment workspace
            </span>
          </div>
        </section>

        <section className="mt-16 grid gap-6 md:grid-cols-2">
          <div className="rounded-md border border-border bg-surface p-6">
            <p className="text-xs font-medium uppercase tracking-wider text-accent">
              Instructor Portal
            </p>
            <h2 className="mt-1 font-serif text-2xl font-semibold text-charcoal">
              Curriculum, Blueprints &amp; Review
            </h2>
            <p className="mt-2 text-sm text-muted">
              Author CLO-aligned assessments, export formatted PDF/DOCX papers,
              audit existing exams, and publish marking rubrics.
            </p>
            <ul className="mt-5 divide-y divide-border border-t border-border">
              {INSTRUCTOR_MODULES.map((name, idx) => (
                <li
                  key={name}
                  className="flex items-center justify-between py-2.5 text-sm"
                >
                  <span>
                    <span className="mr-2 text-xs text-muted">0{idx + 1}.</span>
                    {name}
                  </span>
                  <span className="rounded-sm bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
                    Active
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="rounded-md border border-border bg-surface p-6">
            <p className="text-xs font-medium uppercase tracking-wider text-accent">
              Student Portal
            </p>
            <h2 className="mt-1 font-serif text-2xl font-semibold text-charcoal">
              Practice, Rubrics &amp; Revision
            </h2>
            <p className="mt-2 text-sm text-muted">
              Prepare by CLO, verify assignment drafts against published
              rubrics, receive structured feedback, and target weak areas.
            </p>
            <ul className="mt-5 divide-y divide-border border-t border-border">
              {STUDENT_MODULES.map((name, idx) => (
                <li
                  key={name}
                  className="flex items-center justify-between py-2.5 text-sm"
                >
                  <span>
                    <span className="mr-2 text-xs text-muted">0{idx + 1}.</span>
                    {name}
                  </span>
                  <span className="rounded-sm bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
                    Active
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="mt-12 rounded-md border border-border bg-sidebar p-6">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Platform Architecture
          </p>
          <div className="mt-2 grid gap-4 text-sm text-charcoal md:grid-cols-3">
            <div>
              <h3 className="font-medium">Central LangGraph Agent</h3>
              <p className="mt-1 text-xs leading-relaxed text-muted">
                One Academic Assessment Agent coordinates all workflows via
                Gemini Developer API (backend-only key) with deterministic
                Python validation tools.
              </p>
            </div>
            <div>
              <h3 className="font-medium">Local RAG Knowledge Layer</h3>
              <p className="mt-1 text-xs leading-relaxed text-muted">
                PyMuPDF and python-docx extraction, Sentence Transformers
                embeddings, and ChromaDB retrieval with exact PDF page and DOCX
                block citations.
              </p>
            </div>
            <div>
              <h3 className="font-medium">Role-Based Security</h3>
              <p className="mt-1 text-xs leading-relaxed text-muted">
                Salted bcrypt authentication, JWT HttpOnly sessions, strict
                course ownership checks, and private marking-scheme isolation.
              </p>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-border bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-5 text-xs text-muted">
          <span>AI Academic Assessment Assistant</span>
          <span>Academic Platform</span>
        </div>
      </footer>
    </div>
  );
}
