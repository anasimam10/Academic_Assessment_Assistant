# PROJECT_CONTEXT — AI Academic Assessment Assistant

## Final Status

- **Ready for University Demonstration** (all 7 phases complete + dynamic Gemini failover + final RAG, assignment paper export, UI polish, and sign-out confirmation fixes verified).
- **Live SQLite Database**: `storage/academic_assistant.db` (17 tables, `PRAGMA foreign_keys=ON`, forward-compatible migrations in `backend/app/core/database.py` including `assignments.{objective,source_type,original_file_name,file_path,mime_type,file_size_bytes,selected_clos_json,questions_json,instructor_notes,published_at}` and `notifications` with `UniqueConstraint(user_id, assignment_id, type)`).
- **Live ChromaDB Vector Store**: `storage/chroma/` (collection `academic_documents`; existing `CIC201` course outline `doc_id=3` indexed with **`15` chunks** and verified persistent across fresh backend processes).

## Key Technical Configuration

- **System**: Windows, Python `3.13.14`, Node `v20.17.0`, npm `10.8.2`
- **Backend API**: FastAPI `0.168.4` (`version="1.0.0"`, `phase=7`)
- **Frontend**: Next.js `15.5.31`, React `19.3.1`, TypeScript `5.9.3`, Tailwind CSS `3.4.19`
- **RAG**: `chromadb==1.5.9`, `sentence-transformers==6.3.0` (`all-MiniLM-L6-v2`)
  - Structured diagnostics (`backend/app/rag/service.py` -> `diagnose_rag_scope`, `search_documents_with_diagnostics`): `ok`, `no_courses`, `no_documents`, `not_extracted`, `extracted_not_indexed`, `index_out_of_sync`, `permission_filtered`, `storage_unavailable`, `no_matching_results`, `retrieval_error`.
  - `POST /api/courses/{course_id}/rag/index` reconciles against actual ChromaDB chunk counts (auto-heals drifted docs even when `reindex=false`).
  - Frontend upload passes `auto_index=true` by default (API default remains `auto_index=false` to preserve Phase 2/3 test expectations).
  - `ChromaVectorStore` supports `health_check()`, `count_document_chunks()`, `get_document_chunk_counts()`, `refresh()`, and `reset_vector_store_cache()`.
- **Assignment Paper Publishing, External Uploads & Notifications**:
  - [assignment_export.py](file:///e:/Vs%20code%20work/Academic_Assessment_Assistant/backend/app/services/assignment_export.py) exports structured assignments in the exact 7-section order (Title & Course, Total Marks & Due Date, Instructions, Objective, Questions & Tasks with Part headings/Task titles/marks/CLOs, Marks Distribution, Student-Facing Rubric) via ReportLab (PDF) and `python-docx` (DOCX).
  - `POST /api/courses/{id}/assignments/upload` stores externally prepared PDF/DOCX files unchanged under `storage/assignments/` (extension + binary signature validation, 15 MB cap, UUID filenames).
  - `PATCH /api/assignments/{id}/status` and `PUT /api/assignments/{id}` validate structured task marks sum before publishing and trigger `notify_course_students_assignment_published()` strictly on non-published → published transition (duplicate-safe via DB constraint).
  - `GET /api/notifications`, `PATCH /api/notifications/{id}/read`, `POST /api/notifications/read-all` power the persistent Student Portal header `NotificationBell`.
  - `GET /api/assignments/{id}/export?format=pdf|docx` serves exact original bytes for `uploaded` files or renders the 7-section paper for `structured` assignments. Drafts and unenrolled courses return `403`; `instructor_notes` are never returned to students or exported.
  - Student Course Details provides a 7-section preview modal + PDF/DOCX (or original file) downloads + `Check Draft →` link to RubricTrace. Instructor `AssignmentRubricModule` includes Create Assignment (AI or blank manual), Upload Existing Assignment, Draft Assignments, Published Assignments, and Edit / Preview (auto-saves before PDF/DOCX preview).
- **Gemini Dynamic Failover**:
  - `GEMINI_ENABLED=true`, `GEMINI_MODEL_ID=gemini-helium`, `GEMINI_FALLBACK_MODEL_IDS=gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen`
  - Model-aware thinking profiles (`backend/app/ai/llm.py`): `gemini-helium` (`LOW`), `gemini-3.8-flash` (`LOW`), `gemini-3.5-flash-lite` (`MINIMAL`), `gemini-4-hydrogen` (`LOW`).
  - Per-model timeout `30s`, overall deadline `85s`, `max_retries=1`, frontend `timeoutMs=95_000`.
  - Controlled live results (1 request/model): `gemini-helium` timed out (`30.30s`), `gemini-3.8-flash` `504` (`28.88s`), `gemini-3.5-flash-lite` **SUCCESS (`0.73s`)**, `gemini-4-hydrogen` **SUCCESS (`15.75s`)**.
- **Frontend Cleanup & Sign-Out Flow**:
  - Removed `v1.0 · Complete`, `v1.0 · {portalLabel}`, `Module N`, `Active · Phase N`, and `Development Seed Accounts` card from visible UI.
  - Removed `Project Home` sidebar item; added minimal top-right `Sign out` button in `PortalShell.tsx` opening a confirmation dialog (`"Are you sure you want to sign out?"` with `Cancel` and `Sign out`).
- **Verified Checks (2026-12-27)**:
  - Backend pytest: **30/30 passed in 42.15s** (includes new `test_assignment_workflow.py` covering 3-task 7-section PDF/DOCX order, external PDF/DOCX upload byte-preservation, multi-student notifications with zero duplicates, and RBAC security).
  - Live `CIC201` RAG: indexed `15` chunks, verified retrieval across fresh Python process restart, verified student `permission_filtered` diagnostic.
  - Frontend: `npm run typecheck` **0 errors**, `npm run build` **passed (7/7 static routes)**.

## Demo Credentials (kept in DB & README, removed from `/login` UI)

- Instructor: `instructor@university.edu` / `Instructor123!`
- Student: `student@university.edu` / `Student123!`

## Known Limitations

- The 2 initial Phase 1 placeholder document rows (`cs301_course_outline_placeholder.pdf`, `cs314_course_outline_placeholder.pdf`) have `extraction_status='pending'` and no physical file on disk; upload real PDF/DOCX files on those courses to enable RAG search for students.
- `CIC201` `UIT_CIC201_AI_Course_Information_Fall_2026.docx` (`doc_id=3`) is currently marked `visibility='instructor_only'`; share it (`course_members`) or upload student-visible material for students to search `CIC201` via RAG.
- Free Tier Gemini models (`gemini-helium`, `gemini-3.8-flash`) experience occasional upstream `503`/`504` latency spikes; dynamic failover automatically switches to `gemini-3.5-flash-lite` / `gemini-4-hydrogen`.
- Mistake Tracker performs deterministic persistent SQLite aggregation and pattern tracking across stored attempts — it does **not** continuously retrain or fine-tune Gemini model weights.
