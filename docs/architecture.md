# AI Academic Assessment Assistant — Architecture Notes (v1.0)

This document summarizes the final implemented architecture of the completed platform (Phases 1–7).

## System Overview

```text
Next.js 15 Frontend (TypeScript + Tailwind CSS)
   │  HttpOnly JWT Cookie / Bearer Auth (credentials: "include")
   ▼
FastAPI Backend (Python 3.13 + Pydantic v2 + SQLAlchemy 2.x)
   ├── Core Auth & RBAC (bcrypt + PyJWT, strict role & ownership checks)
   ├── Document Processing (PyMuPDF + python-docx extraction; ReportLab + python-docx export)
   ├── Local RAG Pipeline (all-MiniLM-L6-v2 + persistent ChromaDB in storage/chroma/)
   ├── Single Central AI Agent (LangGraph StateGraph + dynamic Gemini multi-model failover)
   │     ├── Deterministic `gather_context` node (one-call optimization + structured RAG diagnostics)
   │     ├── Closure-bound permission-checked RAG & CLO tools
   │     └── Deterministic Python math/coverage/duplicate/performance tools
   └── SQLite Database (16 tables in storage/academic_assistant.db)
```

## Core Design Principles

1. **Single Central AI Agent (`backend/app/ai/`)**: One LangGraph `StateGraph` (`START -> route_workflow -> gather_context -> agent_node <-> execute_tools -> validate_response -> END`) serves all 9 role-scoped workflows across both portals.
2. **Dynamic Gemini Multi-Model Failover (`backend/app/ai/llm.py`, `service.py`)**:
   - Primary & backup order configured purely via `backend/.env` (`GEMINI_MODEL_ID=gemini-helium`, `GEMINI_FALLBACK_MODEL_IDS=gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen`).
   - Model-aware thinking profiles (`gemini-helium`: `LOW`, `gemini-3.8-flash`: `LOW`, `gemini-3.5-flash-lite`: `MINIMAL`, `gemini-4-hydrogen`: `LOW`).
   - Failover occurs only on `503`, `504`/timeout, or model-specific `429` within `GEMINI_OVERALL_DEADLINE_SECONDS=85` (`GEMINI_TIMEOUT_SECONDS=30`, `GEMINI_MAX_RETRIES=1`, frontend `timeoutMs=95_000`).
   - `gather_context` pre-loads CLOs and RAG passages deterministically (short-circuiting empty ChromaDB before loading SentenceTransformers) and surfaces exact RAG diagnostics (`no_documents`, `not_extracted`, `extracted_not_indexed`, `index_out_of_sync`, `permission_filtered`, `storage_unavailable`, `no_matching_results`, `retrieval_error`).
   - Deterministic Python handles MCQ grading, marks totals, CLO coverage, duplicate question detection (Jaccard similarity), RubricTrace readiness scoring, and mistake aggregation (**0 Gemini quota**).
3. **Permission-Scoped RAG (`backend/app/rag/`)**:
   - PDF chunks preserve exact `page_number`; DOCX chunks preserve ordered `block_order_start..end` and `block_types` (never fabricate page numbers).
   - Dual-layer security: ChromaDB `$and` metadata filter + live SQLite `AcademicDocument` re-verification (`is_indexed`, `extraction_status`, `visibility`, `course_id`).
   - Vector store reconciliation compares SQLite `is_indexed`/`chunk_count` against actual ChromaDB chunk counts; `POST /api/courses/{id}/rag/index` automatically heals out-of-sync documents even when `reindex=false`.
   - Frontend document upload passes `auto_index=true` so newly uploaded documents are indexed immediately after extraction (non-fatal fallback with clear message if indexing fails).
   - Vector cleanup on document delete and atomic replacement on re-index.
4. **Assignment Paper Publishing, External Uploads & Notifications**:
   - `assignments` stores `objective`, `instructions`, structured `questions_json` (part/section, task label, optional task title, multi-paragraph prompt, marks, CLO), `rubric_criteria_json` (student-facing 4-level criteria), optional private `instructor_notes`, `source_type` (`"structured"` | `"uploaded"`), `original_file_name`, `file_path` (relative under `storage/assignments/`), `selected_clos_json`, and `published_at`.
   - `POST /api/courses/{course_id}/assignments/upload` validates extension + binary signature (15 MB cap, UUID filenames) and stores externally prepared PDF/DOCX assignments unchanged.
   - `PATCH /api/assignments/{id}/status` and `PUT /api/assignments/{id}` validate structured task marks sum against `total_marks` before publishing and trigger `notify_course_students_assignment_published()` strictly on non-published → published transition.
   - `notifications` table (`UniqueConstraint(user_id, assignment_id, type)`) persists one notification per actively enrolled student; endpoints under `/api/notifications` support listing, marking individual read, and marking all read.
   - `GET /api/assignments/{id}/export?format=pdf|docx` serves exact original uploaded bytes (`FileResponse`) for `uploaded` assignments, or renders the exact 7-section paper via ReportLab / `python-docx` for `structured` assignments. Drafts and unenrolled courses return `403`.
   - RubricTrace and Answer Evaluation (optional `assignment_id`) consume the exact same published `rubric_criteria_json` without duplicating rubric logic.
4. **Private Marking-Scheme Protection**:
   - When evaluating student answers, instructor-uploaded `marking_scheme` documents (`instructor_only`) guide scoring strictly inside the server-side prompt and are never leaked verbatim or by title/filename in API responses.
5. **Security Boundary**:
   - `GEMINI_API_KEY` stays strictly in `backend/.env` (never exposed to Next.js or API payloads).
   - File uploads enforce extension + binary signature checks, 15 MB cap, UUID server filenames, `.is_relative_to(uploads_root)` path-traversal protection, and rollback/cleanup on errors.
   - Answer key exports and instructor routes return `403` to students and non-owner instructors.
   - Students see only enrolled courses, `course_members` documents, `published` assignments, and their own personal records.

## Database Tables (17 SQLite Tables)

- **Core (Phases 1–3)**: `roles`, `users`, `courses`, `course_enrollments`, `academic_documents`, `clos`
- **Instructor & Notifications**: `exam_blueprints`, `exam_papers`, `paper_check_reports`, `assignments`, `notifications`
- **Student (Phase 6)**: `practice_sessions`, `student_attempts`, `rubric_trace_reports`, `answer_evaluations`, `study_plans`, `mistake_revision_sessions`
