# AI Academic Assessment Assistant

An AI-powered academic assessment platform with two user roles (**Instructor** and **Student**), built around **one central Gemini-powered LangGraph Academic Assessment Agent**, a local **ChromaDB + Sentence Transformers RAG pipeline**, FastAPI, SQLite, and Next.js.

> **Status: Production-Ready Academic Release**
> All 5 Instructor modules and all 5 Student modules are implemented, verified, and ready for university demonstration.

## Technology Stack

### Frontend
- Next.js 15 (`15.5.31`, App Router), React 19 (`19.3.1`), TypeScript (`5.9.3`), Tailwind CSS (`3.4.19`)
- Google Fonts (`Inter`, `Source Serif 4`)

### Backend
- Python `3.13.14`, FastAPI (`0.168.4`), SQLAlchemy (`2.1.10`, SQLite), Pydantic (`2.14.4`)
- Auth: `bcrypt` (`4.3.0`), `PyJWT` (`2.15.1`)
- Documents & Export: `PyMuPDF` (`1.28.2`), `python-docx` (`1.2.0`), `reportlab` (`4.5.1`)
- RAG (Local): `chromadb` (`1.5.9`), `sentence-transformers` (`6.3.0`, default `all-MiniLM-L6-v2`)
- Central AI Agent: `langgraph` (`1.3.6`), `langchain-core` (`1.9.6`), `langchain-google-genai` (`4.6.1`), `google-genai` (`3.12.0`)

## Complete Feature Set

### Instructor Portal (`/instructor`)
1. **Course & CLO Analyzer** — Upload PDF/DOCX outlines, extract structured units/topics/CLOs, review/edit, and save to SQLite.
2. **AI Exam Blueprint Generator** — Select CLOs, marks, duration, question types, and difficulty with deterministic marks & CLO coverage checks.
3. **Exam Paper Generator** — Generate MCQs, short/long questions, answer keys, and marking schemes grounded in RAG with downloadable **PDF & DOCX** exports (separate `paper` and `answer_key` variants).
4. **Examination Paper Checker** — Upload PDF/DOCX or paste exam text to detect duplicates, ambiguity, out-of-syllabus items, difficulty balance, and marks errors.
5. **Assignment & Rubric Creator** — Organized into **Create Assignment** (AI or blank manual), **Upload Existing Assignment** (externally prepared PDF/DOCX preserved untouched), **Draft Assignments**, **Published Assignments**, and **Edit / Preview** (auto-saves before PDF/DOCX preview). Structured exports follow the exact 7-section layout (Title & Course, Total Marks & Due Date, Instructions, Objective, Questions & Tasks, Marks Distribution, Student-Facing Rubric). Publishing notifies all actively enrolled students once without duplicates.

### Student Portal (`/student`)
1. **CLO-Based Exam Preparation** — Generate difficulty-adjusted practice MCQs & short questions; deterministic MCQ grading + batched short-answer feedback.
2. **Assignment Requirement Checker (RubricTrace)** — Header notification bell announces newly published assignments (persistent read/unread history + `View Assignment`). Preview and download structured assignment papers (**PDF / DOCX**) or original uploaded files, then check drafts against published rubrics.
3. **Written Answer Evaluation Assistant** — Evaluate written answers against a selected published assignment rubric or instructor marking scheme (applied server-side without leaking private `instructor_only` docs), strengths, weaknesses, and missing concepts.
4. **Personalized Study Planner** — Build revision schedules using real cumulative weak CLOs, exam date countdown, and weekly study hours.
5. **AI Mistake Tracker & Revision Assistant** — Aggregate attempts and recurring mistakes deterministically and generate targeted revision questions & explanations.

## Setup & Running Locally

### 1. Backend
```powershell
cd "e:\Vs code work\Academic_Assessment_Assistant\backend"
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
- Health check: `http://localhost:8000/api/health`
- Interactive OpenAPI docs: `http://localhost:8000/docs`

### 2. Frontend (second terminal)
```powershell
cd "e:\Vs code work\Academic_Assessment_Assistant\frontend"
npm run dev
```
- Open `http://localhost:3000`.

### Environment Notes (`backend/.env`)
- `GEMINI_ENABLED=true` — master toggle for live Gemini API calls.
- `GEMINI_API_KEY` — Google AI Studio free-tier key (**strictly backend-only**; never expose to Next.js).
- `GEMINI_MODEL_ID=gemini-helium` — configurable primary model.
- `GEMINI_FALLBACK_MODEL_IDS=gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen` — ordered backup models tried automatically on transient `503`, `504`, timeout, or model-specific `429` errors (never retried repeatedly on the same model; never fails over on `401`/`403`/`400`/`404`).
- `GEMINI_THINKING_LEVEL=` — leave blank for automatic model-aware defaults (`gemini-helium`: `LOW`, `gemini-3.8-flash`: `LOW`, `gemini-3.5-flash-lite`: `MINIMAL`, `gemini-4-hydrogen`: `LOW`). Supports per-model overrides via `GEMINI_MODEL_THINKING_LEVELS`.
- `GEMINI_TIMEOUT_SECONDS=30` — per-model timeout.
- `GEMINI_OVERALL_DEADLINE_SECONDS=85` — strict overall request deadline across failover attempts (frontend AI calls use `95s` timeout).
- `GEMINI_MAX_RETRIES=1` and `AGENT_MAX_TOOL_STEPS=2`.

> **Tip:** To switch primary/backup order without changing code, simply edit `GEMINI_MODEL_ID` and `GEMINI_FALLBACK_MODEL_IDS` in `backend/.env` and restart `uvicorn`. For fastest latency on Free Tier, `gemini-3.5-flash-lite` responded in `< 1s` (`0.73s` direct, `2.85s` full CLO Analyzer E2E) and `gemini-4-hydrogen` in `15.75s`.

## Demo Login Accounts (Development Seed)

| Role | Email | Password |
| --- | --- | --- |
| Instructor | `instructor@university.edu` | `Instructor123!` |
| Student | `student@university.edu` | `Student123!` |

Seeded demo data includes 2 courses (`CS-301`, `CS-314`), 2 enrollments, 5 CLOs with topic references, 2 document metadata records, and 1 published showcase assignment (`DBMS Schema Design & Normalization Assignment`) on `CS-314`.

## Recommended Instructor-to-Student Demo Flow

1. **Instructor Login (`/instructor`)**:
   - Open **Academic Documents**, upload a PDF or DOCX (auto-indexed into ChromaDB after extraction by default), and verify the live `Indexed (N)` status badge.
   - Run **Knowledge Search** to verify semantic retrieval with exact PDF page or DOCX block citations.
   - Review **CLO Management** / **CLO Analyzer** and generate an **Exam Blueprint** or **Exam Paper** (download PDF/DOCX paper & answer key).
   - Open **Assignments & Rubrics**, add/edit actual assignment questions/tasks, marks, student-facing rubric criteria, and optional private instructor notes, then click **Publish Assignment**.
2. **Student Login (`/student`)**:
   - Open **Course Details** for an enrolled course to view CLOs, shared documents, RAG search (confirming `instructor_only` files stay hidden), and **Published Assignments**.
   - Click **Preview**, **PDF**, and **DOCX** on a published assignment to download the actual instructor-created paper (with private notes excluded).
   - Click **Check Draft →** to open **RubricTrace**, upload/paste a draft, and verify missing rubric requirements and checklist toggles.
   - Complete a **CLO Exam Prep** session or **Answer Evaluator** submission (optionally selecting a published rubric).
   - Open **Mistake Tracker** to inspect aggregated weak CLOs and recurring mistake counts (updated persistently from stored attempts, not model retraining), then generate a **Study Planner** schedule.
3. **Sign Out**: Click **Sign out** in the top-right header, verify **Cancel** keeps your session, then confirm **Sign out**.

## Running Tests & Verification

```powershell
# Backend test suite (Phases 1–7, offline; zero Gemini quota consumed)
cd "e:\Vs code work\Academic_Assessment_Assistant\backend"
.\.venv\Scripts\python.exe -m pytest -v

# Standalone live Gemini connectivity test (1 API call)
cd "e:\Vs code work\Academic_Assessment_Assistant\backend"
.\.venv\Scripts\python.exe test_gemini.py

# Frontend typecheck & production build
cd "e:\Vs code work\Academic_Assessment_Assistant\frontend"
npm run typecheck
npm run build
```


