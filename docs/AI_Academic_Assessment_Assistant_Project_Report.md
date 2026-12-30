# AI Academic Assessment Assistant — Project Report

**Document Type:** Technical Project Report (AI Agent Backend Focus)  
**Date:** December 28, 2026  
**Core Stack:** FastAPI · LangGraph · Google Gemini Developer API (Free Tier) · ChromaDB · Sentence Transformers · SQLite · Next.js 15  
**GitHub Repository URL:** `[Insert GitHub Repository URL here — e.g., https://github.com/<owner>/Academic_Assessment_Assistant]`  
*(Note: No `.git` remote was configured in the local project directory when this report was prepared.)*

> **Note on Team Contributions:** The five-member division in Section 8 describes **allocated technical responsibilities** across the AI agent backend codebase for academic documentation purposes—not verified individual Git commit authorship, as no Git repository history is configured in this workspace.

---

## Contents

1. [Problem Statement](#1-problem-statement)
2. [Objectives](#2-objectives)
3. [Tools and Technologies](#3-tools-and-technologies)
4. [Modules and Database Models](#4-modules-and-database-models)
5. [Agent Tools](#5-agent-tools)
6. [Working of the System](#6-working-of-the-system)
7. [Prompts Used by the Central AI Agent](#7-prompts-used-by-the-central-ai-agent)
8. [Team Contributions (Allocated AI Agent Backend Responsibilities)](#8-team-contributions-allocated-ai-agent-backend-responsibilities)
9. [Test Plan and Verification Status](#9-test-plan-and-verification-status)
10. [Limitations](#10-limitations)
11. [Conclusion](#11-conclusion)
12. [Application Screenshots](#12-application-screenshots)
13. [Appendix: Repository Reference and Local Run Commands](#appendix-repository-reference-and-local-run-commands)

---

## 1. Problem Statement

University instructors and students routinely manage course outlines, Course Learning Outcomes (CLOs), examination blueprints, question papers, marking rubrics, assignment submissions, and revision plans across disconnected files and manual spreadsheets. This fragmentation leads to four recurring challenges:

- **High Manual Assessment Workload:** Aligning syllabus topics with CLOs, balancing marks across question types and difficulty levels, auditing existing examination papers for duplicates or out-of-syllabus questions, and evaluating written submissions consistently demand significant instructor effort.
- **Unreliable Un-grounded AI Responses:** General-purpose chatbots lack grounded access to course-specific documents, often invent page references, cannot enforce instructor-only confidentiality, and frequently make arithmetic mistakes in marks totals, CLO coverage percentages, or rubric weighting.
- **Delayed and Generic Student Feedback:** Students receive limited actionable feedback before final submission, lack CLO-targeted exam practice, and have no persistent record linking recurring conceptual mistakes to structured revision schedules.
- **Free-Tier API Fragility:** Academic prototypes built on free-tier LLM APIs commonly break under tight RPM/RPD limits, HTTP 503 service overload, or HTTP 504 timeouts when they spawn multiple independent agents or rely on a single hardcoded model.

The **AI Academic Assessment Assistant** addresses these issues through a single central Gemini-powered LangGraph agent supported by permission-scoped local Retrieval-Augmented Generation (RAG), deterministic Python validation tools, and strict backend role-based access control.

---

## 2. Objectives

- **Unified Central Agent:** Orchestrate one central Academic Assessment Agent with LangGraph to support nine role-scoped workflows across Instructor and Student portals without unnecessary multi-agent complexity.
- **Grounded, Permission-Scoped RAG:** Implement local Sentence Transformers embeddings and persistent ChromaDB storage so answers, exam papers, and audits cite real uploaded course passages with exact PDF page numbers or DOCX body-block ranges.
- **Deterministic Accuracy:** Delegate exact arithmetic and structural validation (marks totals, CLO coverage, question counting, duplicate detection, RubricTrace readiness, student performance, and score clamping) to deterministic Python.
- **Resilient Free-Tier Operation:** Support environment-configured primary and fallback Gemini Developer API Free Tier models with model-aware thinking levels, bounded deadlines, and backend-only API key protection.
- **Complete Academic Lifecycle:** Connect course outline analysis, blueprint/paper generation, dual Student Paper and Instructor Master Copy exports, external assignment uploads, persistent notifications, formal submissions, AI-assisted grading with instructor approval, RubricTrace, Mistake Tracker, and Personalized Study Planning.
- **Security and Integrity:** Enforce authentication, course ownership, enrollment isolation, private answer-key confidentiality, and file upload validation exclusively on the FastAPI backend.

---

## 3. Tools and Technologies

Verified installed environment: Windows, Python `3.13.14`, Node.js `v20.17.0`, npm `10.8.2`.

| Layer | Technology / Package | Version | Primary Responsibility |
| --- | --- | --- | --- |
| AI Orchestration | `langgraph` | `1.3.6` | Central `StateGraph` routing, tool loop, state management |
| AI Core | `langchain-core` | `1.9.6` | Message types and closure-bound `@tool` definitions |
| Gemini Adapter | `langchain-google-genai` | `4.6.1` | `ChatGoogleGenerativeAI` with timeouts and thinking config |
| Google SDK | `google-genai` | `3.12.0` | `ThinkingLevel` and `ThinkingConfig` API enums |
| LLM Chain | Gemini Free Tier (`.env`) | Configurable | `gemini-helium`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-4-hydrogen` |
| Vector Store | `chromadb` | `1.5.9` | Persistent cosine similarity index under `storage/chroma/` |
| Embeddings | `sentence-transformers` | `6.3.0` | Local normalized encoder (`all-MiniLM-L6-v2`) |
| Backend API | `fastapi` / `uvicorn` | `0.168.4` / `0.58.0` | REST API, OpenAPI docs, CORS, dependency injection |
| ORM & Schemas | `sqlalchemy` / `pydantic` | `2.1.10` / `2.14.4` | Relational SQLite models and typed request/response validation |
| Database | SQLite | 18 tables | Local relational database at `storage/academic_assistant.db` |
| Security / Auth | `bcrypt` / `PyJWT` | `4.3.0` / `2.15.1` | Password hashing, HttpOnly JWT cookie and Bearer auth |
| Doc Extraction | `PyMuPDF` / `python-docx` | `1.28.2` / `1.2.0` | Page-by-page PDF and ordered block DOCX text extraction |
| Doc Export | `reportlab` / `python-docx` | `4.5.1` / `1.2.0` | Exam papers, answer keys, student papers, and master copies |
| Frontend | Next.js / React / TypeScript | `15.5.31` / `19.3.1` / `5.9.3` | Instructor and Student portals with typed API client |
| Styling & Math | Tailwind CSS / `katex` | `3.4.19` / `0.19.4` | Academic UI, `react-markdown`, `remark-gfm/math`, `rehype-katex` |
| Testing | `pytest` / `httpx` | `8.4.2` / installed | Offline regression, RAG, failover, export, and RBAC tests |

---

## 4. Modules and Database Models

### 4.1 Instructor Portal Modules

| Module | Functional Capabilities | AI Agent Backend Link |
| --- | --- | --- |
| Courses, CLOs & Documents | Course/CLO/enrollment CRUD; PDF/DOCX upload, text extraction, and automatic ChromaDB indexing. | Supplies verified CLOs and indexed RAG chunks. |
| Course & CLO Analyzer | Extracts units, topics, Bloom levels, and candidate CLOs from uploaded outlines for review. | `clo_analysis` workflow (`instructor_workflows.py`). |
| Exam Blueprint Generator | Builds section-wise plans from selected CLOs, marks, duration, question types, and difficulty. | `exam_blueprint` workflow with deterministic marks validation. |
| ExamPaper Generator | Generates MCQs, short/long items, answer keys, and marking schemes; exports PDF/DOCX. | RAG-grounded `exam_generation` + duplicate detector. |
| Examination Paper Checker | Audits uploaded PDF/DOCX or pasted papers for duplicates, ambiguity, and out-of-syllabus items. | RAG-grounded `paper_checking` + Jaccard similarity. |
| Assignments, Rubrics & Grading | Structured or uploaded assignments, dual PDFs, publish alerts, submission roster, AI grading review. | `rubric_analysis` creation + `answer_evaluation` grading. |

### 4.2 Student Portal Modules

| Module | Functional Capabilities | AI Agent Backend Link |
| --- | --- | --- |
| CLO-Based Exam Prep | Difficulty-adjusted practice MCQs and short answers with instant grading and CLO feedback. | RAG generation + deterministic MCQ & batched grading. |
| RubricTrace | Checks PDF/DOCX or pasted draft against published rubrics; weighted readiness and checklist. | `rubric_analysis` draft-to-criterion evaluation. |
| Answer Evaluation Assistant | Evaluates written answers against published rubrics or private server-side marking schemes. | RAG-grounded `answer_evaluation` workflow. |
| Personalized Study Planner | Generates revision schedules from weak CLOs, exam date countdown, and weekly study hours. | `study_planning` using live Mistake Tracker snapshot. |
| Mistake Tracker & Revision | Aggregates recurring errors and weak CLOs across attempts; generates targeted revision items. | SQLite aggregation + `mistake_analysis` generation. |
| Assignments & Notifications | Header notification bell, preview, Student PDF/DOCX download, submission, released grades. | Reads approved grades; syncs attempts without duplicates. |

### 4.3 Database Models (18 SQLite Tables)

SQLite enforces referential integrity via `PRAGMA foreign_keys=ON`. Safe, forward-compatible column additions in `backend/app/core/database.py` (`run_migrations()`) preserve existing records across schema updates.

| Domain | Model(s) | Table Name(s) | Purpose and Key Fields |
| --- | --- | --- | --- |
| Core | `Role`, `User` | `roles`, `users` | RBAC roles (`INSTRUCTOR`, `STUDENT`), bcrypt `password_hash` |
| Core | `Course`, `CourseEnrollment` | `courses`, `course_enrollments` | Course metadata, owner instructor, active student enrollments |
| Core | `CLO` | `clos` | Unique CLO code per course, description, Bloom level, topics |
| RAG | `AcademicDocument` | `academic_documents` | Relative path, visibility, extraction JSON, `chunk_count`, `is_indexed` |
| Instructor | `ExamBlueprint` | `exam_blueprints` | Target marks/duration, difficulty, blueprint & validation JSON |
| Instructor | `ExamPaper` | `exam_papers` | Questions, answer key, marking scheme, RAG sources, status |
| Instructor | `PaperCheckReport` | `paper_check_reports` | Audit findings: duplicates, ambiguity, out-of-syllabus flags |
| Instructor | `Assignment` | `assignments` | Objective, instructions, `questions_json`, rubric, private `answer_key_json`, upload fields |
| Lifecycle | `AssignmentSubmission` | `assignment_submissions` | Submitted file, late/revision flags, AI snapshot, final reviewed grade, sync flag |
| Lifecycle | `Notification` | `notifications` | Publication and grade-release alerts; `UNIQUE(user_id, assignment_id, type)` |
| Student | `PracticeSession` | `practice_sessions` | Generated questions, submitted answers, scores, feedback |
| Student | `StudentAttempt` | `student_attempts` | Per-question attempt log (`practice`, `answer_evaluation`, `assignment`) |
| Student | `RubricTraceReport` | `rubric_trace_reports` | Draft vs. rubric status, weighted readiness %, checklist |
| Student | `AnswerEvaluation` | `answer_evaluations` | Written answer scores, strengths, weaknesses, missing concepts |
| Student | `StudyPlan` | `study_plans` | Exam date, hours/week, weak CLOs snapshot, schedule JSON |
| Student | `MistakeRevisionSession` | `mistake_revision_sessions` | Targeted revision questions addressing weak CLOs |

---

## 5. Agent Tools

The central Academic Assessment Agent registers six LangChain tools in `backend/app/ai/tools.py`. Authenticated user context and the database session are bound via Python closures inside `build_agent_tools()`, ensuring tool calls cannot bypass course ownership or enrollment boundaries.

| Tool Name | Category | Underlying Implementation | Function and Permission Boundary |
| --- | --- | --- | --- |
| `retrieve_course_knowledge` | RAG Search | `search_documents_with_diagnostics()` | Queries ChromaDB with `$and` filters + live SQLite re-check. Hides `instructor_only` docs from students. Returns PDF page / DOCX block citations. |
| `get_course_clos` | DB Lookup | SQLAlchemy query on `CLO` | Fetches verified CLOs (code, description, Bloom level, topics) after `assert_course_access()`. |
| `calculate_marks_distribution` | Deterministic | `compute_marks_distribution()` | Validates total marks and computes exact percentages by CLO, question type, and difficulty. |
| `validate_clo_coverage` | Deterministic | `compute_clo_coverage()` | Compares required vs. covered CLOs and outputs missing, extra, and coverage percentage. |
| `count_questions_and_marks` | Deterministic | `compute_question_counts()` | Counts items and sums marks grouped by type, difficulty, and CLO code. |
| `calculate_student_performance` | Deterministic | `compute_student_performance()` | Computes overall and CLO-wise percentages and identifies weak CLOs below threshold. |

Two standalone REST endpoints expose deterministic calculators directly without consuming Gemini quota: `POST /api/agent/tools/validate-marks` and `POST /api/agent/tools/student-performance`. Single-call structured JSON workflows pass `allow_tools=False` to avoid redundant `bind_tools` overhead while retaining pre-fetched RAG context and deterministic post-validation.

---

## 6. Working of the System

### 6.1 Central LangGraph StateGraph Execution

```mermaid
flowchart TD
    A["START — Authenticated Request"] --> B["route_workflow (0 LLM calls; 9 workflows)"]
    B --> C["gather_context (CLOs + RAG pre-fetch; short-circuit empty ChromaDB)"]
    C --> D["agent_node (Gemini model + ThinkingConfig + failover)"]
    D -->|"tool_calls & steps < max & allow_tools=True"| E["execute_tools (closure-bound, RBAC checked)"]
    E --> D
    D -->|"Final answer ready"| F["validate_response (step limit & citation checks)"]
    F --> G["END — AgentRunResponse"]
```

### 6.2 Dynamic Gemini Multi-Model Failover

- **Dynamic Model Chain:** `GEMINI_MODEL_ID` sets the primary model (currently configured as `gemini-3.5-flash-lite` in `backend/.env`) and `GEMINI_FALLBACK_MODEL_IDS` defines the ordered backup sequence (`gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-helium`). Model order can be changed in `.env` without modifying Python source code.
- **Model-Aware Thinking Levels:** `MODEL_THINKING_PROFILES` assigns safe defaults per model: `gemini-helium` (`LOW`), `gemini-3.8-flash` (`LOW`; `MINIMAL` unsupported and clamped to `LOW`), `gemini-3.5-flash-lite` (`MINIMAL`), and `gemini-4-hydrogen` (`LOW`; `MINIMAL` clamped to `LOW`). Optional overrides are read from `GEMINI_MODEL_THINKING_LEVELS`.
- **Selective Failover and Redaction:** Failover occurs strictly on HTTP `503`, `504`/timeout, or model-specific `429` errors within an overall request deadline (`GEMINI_OVERALL_DEADLINE_SECONDS=85`, per-model `30s`, `max_retries=1`). Authentication (`401`/`403`), malformed request (`400`), and missing model (`404`) errors fail fast. API keys are redacted from all logs via `_redact_secret()`.

### 6.3 Permission-Scoped Local RAG Pipeline

Uploaded PDF and DOCX documents are extracted via `PyMuPDF` (preserving exact page numbers) and `python-docx` (preserving ordered paragraph/table blocks without fabricating page numbers). Text is chunked (`750` chars, `120` overlap), embedded locally using normalized `all-MiniLM-L6-v2` vectors, and persisted in ChromaDB (`storage/chroma/`, cosine space). Every query applies dual-layer filtering: ChromaDB `$and` metadata filters (`course_id`, `visibility`) followed by live SQLite re-verification of `is_indexed`, `extraction_status`, `course_id`, and `visibility`. Diagnostic codes distinguish `no_documents`, `not_extracted`, `extracted_not_indexed`, `index_out_of_sync`, `permission_filtered`, `storage_unavailable`, `no_matching_results`, and `retrieval_error`.

### 6.4 End-to-End Assignment, Submission, and AI Grading Flow

```mermaid
flowchart TD
    S1["1. Create or Upload Assignment (private answer key stored separately)"] --> S2["2. Dual Export: Student Paper (Questions Only) vs. Instructor Master Copy"]
    S2 --> S3["3. Review, Approve Answer Key & Publish (persistent notification once)"]
    S3 --> S4["4. Student Downloads Paper & Optional RubricTrace Draft Check"]
    S4 --> S5["5. Formal PDF/DOCX Submission (deadline & replacement policies)"]
    S5 --> S6["6. AI Evaluation (1 call) + Deterministic Score Clamping & Totals"]
    S6 --> S7["7. Instructor Review, Adjustment & Release (syncs Mistake Tracker once)"]
```

---

## 7. Prompts Used by the Central AI Agent

All calls to the central agent construct their system message through `build_system_prompt()` in `backend/app/ai/prompts.py`, combining `BASE_SYSTEM_PROMPT`, user role/name, active workflow, course filter, workflow guidance, and deterministically pre-loaded CLO/RAG context.

### 7.1 Base System Prompt (Verbatim Excerpt)

```text
You are the **Academic Assessment Agent**, the single central AI assistant for the
AI Academic Assessment Assistant platform.

Core Rules:
1. You serve both Instructors and Students according to the caller's role and permissions.
   Never claim access to restricted instructor-only documents or unenrolled courses.
2. Ground factual academic answers in the pre-loaded permitted course context (CLOs and
   RAG passages) provided below whenever available. Only call `retrieve_course_knowledge`
   or `get_course_clos` if you genuinely need a narrower follow-up lookup that is not
   already in the pre-loaded context — this avoids unnecessary API calls.
3. Never perform marks arithmetic, CLO coverage percentages, question counting, or
   student performance calculations in your head when a deterministic tool
   (`calculate_marks_distribution`, `validate_clo_coverage`, `count_questions_and_marks`,
   `calculate_student_performance`) is available — ALWAYS call the Python tool.
4. Cite ONLY sources actually returned by `retrieve_course_knowledge` using their exact
   citation string (e.g., `(Page 3)` for PDF or `(Blocks 1–2)` for DOCX). Never invent
   page numbers for DOCX files.
5. Keep responses concise, structured, academically rigorous, and directly useful.
```

### 7.2 Workflow-Specific Guidance (All Nine Workflows)

| Workflow | Allowed Roles | Prompt Guidance |
| --- | --- | --- |
| `general_academic` | `INSTRUCTOR`, `STUDENT` | Answer accurately using permitted course documents and CLOs when applicable. |
| `clo_analysis` | `INSTRUCTOR` | Analyze CLOs, Bloom's taxonomy alignment, clarity, and topic mapping. |
| `exam_blueprint` | `INSTRUCTOR` | Plan balanced blueprints; verify marks totals and CLO coverage via tools. |
| `exam_generation` | `INSTRUCTOR` | Draft questions aligned strictly to approved materials, CLOs, and difficulty. |
| `paper_checking` | `INSTRUCTOR` | Review CLO coverage, marks balance, ambiguity, duplication, and syllabus fit. |
| `rubric_analysis` | `INSTRUCTOR`, `STUDENT` | Analyze assignment requirements and rubrics, linking criteria to CLOs. |
| `answer_evaluation` | `INSTRUCTOR`, `STUDENT` | Evaluate constructively against marking schemes; note strengths and gaps. |
| `mistake_analysis` | `STUDENT`, `INSTRUCTOR` | Identify weak CLOs and recurring errors; suggest targeted revision. |
| `study_planning` | `STUDENT`, `INSTRUCTOR` | Create realistic revision schedules prioritizing weak CLOs and exam dates. |

### 7.3 Structured Single-Call JSON Task Prompts

**Fair Assignment Grading Prompt (`backend/app/services/assignment_grading.py`):**
```text
You are evaluating a formally submitted student assignment for {course.code} — {course.title}.
FAIR GRADING RULES:
1. Award partial credit generously and fairly for partially correct understanding.
2. Do NOT require word-for-word matches — accept equivalent correct explanations.
3. Never award negative marks or marks exceeding a question's max_marks.
4. Do NOT quote confidential model answers or instructor marking guidance verbatim.
5. Identify which submitted section answers each question.
Return ONLY one valid JSON object containing: summary, questions[] (question_id,
awarded_marks, assessment, student_answer_excerpt, strengths, weaknesses, feedback,
mistake_category), and recommended_improvements[].
```

**Assignment & Separate Answer Key Prompt (`backend/app/services/instructor_workflows.py`):**
```text
Create a university-level assignment and CLO-mapped marking rubric for {course.code} — {course.title}.
Return ONLY one valid JSON object with: objective, instructions, questions[],
rubric_criteria[], and answer_key[] (model_answer, solution_steps, expected_outcomes,
marking_scheme, max_marks).
CRITICAL: Place ALL model answers, solutions, and marking guidance strictly inside
'answer_key' — NEVER inside student-facing 'questions', 'objective', or 'instructions'.
```

---

## 8. Team Contributions (Allocated AI Agent Backend Responsibilities)

> **Attribution Basis:** The responsibilities below represent **allocated technical ownership** across the AI agent backend and AI-connected backend modules for project documentation and presentation purposes. Because no Git repository history or remote is configured in this local workspace, this breakdown does **not** represent verified individual Git commit authorship.

> **Coverage Note:** Pure non-AI boilerplate (authentication, password hashing, health checks, seeding, notifications, and PDF/DOCX layout styling) is intentionally excluded. Every core AI agent file and AI-related backend module (configuration, schemas, extraction, embeddings, ChromaDB, chunking, RAG routes, workflow services, and route triggers) is covered below across Sections 8.1–8.5.

### 8.1 Haroon Afzal — Central LangGraph Orchestration, Workflow State, Schemas & Agent API
**Allocated Files:** `backend/app/ai/graph.py`; `backend/app/ai/state.py`; `backend/app/api/routes/agent.py`; `backend/app/schemas/agent.py`
- Single central LangGraph `StateGraph` (`build_assessment_agent_graph()`) connecting routing, context pre-loading, inference, tool loop, and response validation.
- `AgentState`, `WORKFLOW_DEFINITIONS` for all nine workflows, and role filtering via `allowed_workflows_for_role()`.
- Deterministic workflow routing (`classify_workflow()`) and one-call `gather_context()` optimization pre-loading CLOs and RAG passages before inference.
- Bounded tool-step enforcement (`should_continue`, `execute_tools`) and post-generation checks (`validate_response`).
- Central agent REST endpoints (`GET /api/agent/status`, `POST /api/agent/run`, zero-quota calculator routes) and Pydantic contracts (`AgentRunRequest`, `AgentRunResponse`).

**Code Highlight — Shared Workflow State & Role Filtering (`backend/app/ai/state.py:61–85`):**
```python
def allowed_workflows_for_role(role: str) -> list[str]:
    upper = role.upper()
    return [wf for wf, meta in WORKFLOW_DEFINITIONS.items() if upper in meta["roles"]]


class AgentState(TypedDict):
    """State passed across all nodes of the single central LangGraph workflow."""

    messages: Annotated[list[BaseMessage], add_messages]
    user_id: int
    user_role: str
    user_name: str
    course_id: int | None
    requested_workflow: str | None
    workflow: str
    include_rag: bool
    tool_steps: int
    max_tool_steps: int
    gemini_calls: int
    preloaded_context: str
    tool_executions: list[dict[str, Any]]
    rag_sources: list[dict[str, Any]]
    validation_warnings: list[str]
    final_answer: str
```

**Code Highlight — Deterministic Routing & `StateGraph` Compilation (`backend/app/ai/graph.py:29–44, 261–268, 358–378`):**
```python
def classify_workflow(message: str, role: str, requested_workflow: str | None = None) -> str:
    """Select workflow deterministically without burning extra LLM quota."""
    allowed = set(allowed_workflows_for_role(role))
    if requested_workflow:
        candidate = requested_workflow.strip().lower()
        if candidate in WORKFLOW_DEFINITIONS and candidate in allowed:
            return candidate

    lowered = message.lower()
    for wf_key, meta in WORKFLOW_DEFINITIONS.items():
        if wf_key not in allowed:
            continue
        if any(kw in lowered for kw in meta["keywords"]):
            return wf_key

    return "general_academic"
```
```python
    def should_continue(state: AgentState) -> str:
        if not state["messages"]:
            return "validate_response"
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        if allow_tools and tool_calls and state.get("tool_steps", 0) < state.get("max_tool_steps", 2):
            return "execute_tools"
        return "validate_response"
```
```python
    graph = StateGraph(AgentState)
    graph.add_node("route_workflow", route_workflow)
    graph.add_node("gather_context", gather_context)
    graph.add_node("agent_node", agent_node)
    graph.add_node("execute_tools", execute_tools)
    graph.add_node("validate_response", validate_response)

    graph.add_edge(START, "route_workflow")
    graph.add_edge("route_workflow", "gather_context")
    graph.add_edge("gather_context", "agent_node")
    graph.add_conditional_edges(
        "agent_node",
        should_continue,
        {
            "execute_tools": "execute_tools",
            "validate_response": "validate_response",
        },
    )
    graph.add_edge("execute_tools", "agent_node")
    graph.add_edge("validate_response", END)

    return graph.compile()
```

**Code Highlight — Agent API Route & Pydantic Contracts (`backend/app/api/routes/agent.py:28–41`; `backend/app/schemas/agent.py:20–43`):**
```python
@router.post("/run", response_model=AgentRunResponse)
def run_agent(
    payload: AgentRunRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    """Execute the single central LangGraph Academic Assessment Agent."""
    return run_assessment_agent(
        db=db,
        user=current_user,
        message=payload.message,
        workflow=payload.workflow,
        course_id=payload.course_id,
        include_rag=payload.include_rag,
    )
```
```python
class AgentRunRequest(BaseModel):
    message: str = Field(min_length=2, max_length=4000)
    workflow: str | None = None
    course_id: int | None = None
    include_rag: bool = True


class AgentRunResponse(BaseModel):
    agent_name: str
    orchestrator: str
    model_id: str
    fallback_used: bool = False
    attempted_models: list[str] = Field(default_factory=list)
    workflow: str
    course_id: int | None = None
    answer: str
    sources: list[RagSourceReference]
    tool_executions: list[ToolExecutionSummary]
    validation_warnings: list[str]
```

### 8.2 Syed Anas Imam — Gemini LLM Integration, Config, Multi-Model Failover & Prompt Engineering
**Allocated Files:** `backend/app/ai/llm.py`; `backend/app/ai/service.py`; `backend/app/ai/prompts.py`; `backend/app/core/config.py` (Gemini & agent settings)
- `get_gemini_chat_model()` integrating `langchain-google-genai` and `google-genai` while isolating `GEMINI_API_KEY` strictly on the backend.
- Environment-driven model chain (`gemini_model_chain`) and deadlines in `core/config.py`.
- `MODEL_THINKING_PROFILES` and `resolve_thinking_level_for_model()` enforcing safe thinking configurations across `gemini-helium`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, and `gemini-4-hydrogen`.
- Automatic failover in `run_assessment_agent()` and `_classify_error_category()` (failover strictly on `503`, `504`/timeout, and model-specific `429`; fail-fast on `401`/`403`/`400`/`404`).
- Deadline enforcement (`GEMINI_OVERALL_DEADLINE_SECONDS`), single-attempt-per-model discipline, secret redaction (`_redact_secret()`), and `build_system_prompt()` grounding instructions.

**Code Highlight — Model-Aware Thinking Profiles & Client Factory (`backend/app/ai/llm.py:25–42, 131–146`):**
```python
MODEL_THINKING_PROFILES: dict[str, dict[str, Any]] = {
    "gemini-helium": {
        "supported": ("MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"),
        "default": "LOW",
    },
    "gemini-3.8-flash": {
        "supported": ("LOW", "MEDIUM", "HIGH"),
        "default": "LOW",
    },
    "gemini-3.5-flash-lite": {
        "supported": ("MINIMAL", "LOW", "MEDIUM", "HIGH"),
        "default": "MINIMAL",
    },
    "gemini-4-hydrogen": {
        "supported": ("LOW", "MEDIUM", "HIGH", "XHIGH"),
        "default": "LOW",
    },
}
```
```python
    level = resolve_thinking_level_for_model(chosen_model, settings)
    kwargs: dict[str, Any] = {
        "model": chosen_model,
        "google_api_key": api_key,
        "temperature": settings.agent_temperature if temperature is None else temperature,
        "timeout": max(3.0, float(timeout_seconds if timeout_seconds is not None else settings.gemini_timeout_seconds)),
        # Never retry the same model repeatedly; failover handles transient errors across backups.
        "max_retries": 1,
    }
    if level is not None:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=level)

    return ChatGoogleGenerativeAI(**kwargs)
```

**Code Highlight — Failover vs. Fail-Fast Classifier (`backend/app/ai/service.py:51–108`):**
```python
def _classify_error_category(exc: Exception) -> tuple[str, int, bool]:
    """Return (category_label, http_status_code, should_failover)."""
    err_text = str(exc)
    err_lower = err_text.lower()
    err_upper = err_text.upper()
    code = getattr(exc, "code", None)

    # Non-retryable auth / permission errors
    if (
        code in (401, 403)
        or "API_KEY_INVALID" in err_upper
        or "INVALID_ARGUMENT" in err_upper and "key" in err_lower
        or ("api key" in err_lower and ("invalid" in err_lower or "expired" in err_lower or "not valid" in err_lower))
        or "PERMISSION_DENIED" in err_upper
        or "UNAUTHENTICATED" in err_upper
    ):
        return "auth_error", status.HTTP_401_UNAUTHORIZED, False

    # Non-retryable malformed request / unsupported config errors
    if code == 400 or "INVALID_ARGUMENT" in err_upper or "unsupported" in err_lower and "thinking" in err_lower:
        return "bad_request", status.HTTP_400_BAD_REQUEST, False

    # Timeout / 504 DEADLINE_EXCEEDED -> failover allowed
    if (
        isinstance(exc, TimeoutError)
        or code == 504
        or "DEADLINE_EXCEEDED" in err_upper
        or "504" in err_text
        or "timed out" in err_lower
        or "timeout" in err_lower
    ):
        return "timeout_504", status.HTTP_504_GATEWAY_TIMEOUT, True

    # Rate limit / 429 -> failover allowed (separate Free Tier RPM/RPD buckets)
    if (
        code == 429
        or "429" in err_text
        or "RESOURCE_EXHAUSTED" in err_upper
        or "quota" in err_lower
        or "rate limit" in err_lower
        or "too many requests" in err_lower
    ):
        return "rate_limit_429", status.HTTP_429_TOO_MANY_REQUESTS, True

    # Temporary service overload / 503 -> failover allowed
    if (
        code == 503
        or "503" in err_text
        or "UNAVAILABLE" in err_upper
        or "overloaded" in err_lower
        or "high demand" in err_lower
    ):
        return "unavailable_503", status.HTTP_503_SERVICE_UNAVAILABLE, True

    if code == 404 or "NOT_FOUND" in err_upper:
        return "model_not_found", status.HTTP_404_NOT_FOUND, False

    return "api_error", status.HTTP_502_BAD_GATEWAY, False
```

**Code Highlight — Dynamic Gemini Chain Config & Prompt Builder (`backend/app/core/config.py:49–77`; `backend/app/ai/prompts.py:29–53`):**
```python
    gemini_enabled: bool = True
    gemini_api_key: str = ""
    gemini_model_id: str = "gemini-helium"
    gemini_fallback_model_ids: str = "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen"
    gemini_thinking_level: str = ""
    gemini_model_thinking_levels: str = ""
    agent_temperature: float = 0.2
    gemini_timeout_seconds: float = 30.0
    gemini_overall_deadline_seconds: float = 85.0
    gemini_max_retries: int = 1
    agent_max_tool_steps: int = 2

    @property
    def gemini_model_chain(self) -> List[str]:
        """Ordered, deduplicated model chain: primary first, then backups."""
        chain: List[str] = []
        primary = self.gemini_model_id.strip()
        if primary:
            chain.append(primary)
        for fb in self.gemini_fallback_model_list:
            if fb not in chain:
                chain.append(fb)
        return chain
```
```python
def build_system_prompt(
    user_role: str,
    user_name: str,
    workflow: str,
    course_id: int | None,
    preloaded_context: str = "",
) -> str:
    workflow_note = WORKFLOW_GUIDANCE.get(workflow, WORKFLOW_GUIDANCE["general_academic"])
    course_context = (
        f"Active course filter: course_id={course_id}."
        if course_id is not None
        else "Active course filter: none (all courses permitted for this user)."
    )
    parts = [
        BASE_SYSTEM_PROMPT,
        f"Current User: {user_name} (Role: {user_role})",
        f"Active Workflow: {workflow}",
        course_context,
        f"Workflow Objective: {workflow_note}",
    ]
    if preloaded_context.strip():
        parts.append(
            "Pre-loaded Permitted Course Context (fetched deterministically before this call):\n"
            f"{preloaded_context.strip()}"
        )
    return "\n".join(parts)
```

### 8.3 Hafsa Faizee — Deterministic Python Agent Tools, Document Extraction & Full RAG Backend
**Allocated Files:** `backend/app/ai/tools.py`; `backend/app/rag/{chunking,embeddings,vector_store,service}.py`; `backend/app/api/routes/rag.py`; `backend/app/services/document_extraction.py`
- Pure deterministic Python academic calculators: `compute_marks_distribution()`, `compute_clo_coverage()`, `compute_question_counts()`, and `compute_student_performance()`.
- Closure-bound LangChain tool builders (`build_agent_tools()`) binding DB session and authenticated user to enforce RBAC inside tool calls.
- PDF/DOCX binary signature validation and page/block-preserving extraction (`document_extraction.py`).
- Metadata-rich chunking (`chunking.py`), normalized local `all-MiniLM-L6-v2` embeddings (`embeddings.py`), and persistent ChromaDB storage with health checks and atomic upsert (`vector_store.py`).
- Dual-layer RAG security (ChromaDB `$and` filter + live SQLite re-check), SQLite–ChromaDB count reconciliation (`index_document()`), diagnostics, and RAG REST endpoints (`GET /rag/status`, `POST /documents/{id}/rag/index`, `POST /courses/{id}/rag/index`).

**Code Highlight — Deterministic Marks Calculator & RAG Tool Closure (`backend/app/ai/tools.py:25–75, 265–295`):**
```python
def compute_marks_distribution(
    total_marks: float,
    items: list[dict[str, Any]],
    required_clos: list[str] | None = None,
) -> dict[str, Any]:
    """Calculate exact marks totals, percentages by CLO/type/difficulty, and check validity."""
    actual_total = round(sum(float(item["marks"]) for item in items), 2)
    expected_total = round(float(total_marks), 2)
    diff = round(actual_total - expected_total, 2)

    clo_totals: dict[str, float] = defaultdict(float)
    type_totals: dict[str, float] = defaultdict(float)
    diff_totals: dict[str, float] = defaultdict(float)
    covered_clos: list[str] = []

    for item in items:
        m = float(item["marks"])
        clo = (item.get("clo_code") or "").strip().upper()
        if clo:
            clo_totals[clo] += m
            if clo not in covered_clos:
                covered_clos.append(clo)
        type_totals[(item.get("question_type") or "unspecified").strip().lower()] += m
        diff_totals[(item.get("difficulty") or "unspecified").strip().lower()] += m

    def _with_pct(buckets: dict[str, float]) -> dict[str, dict[str, float]]:
        denom = actual_total if actual_total > 0 else 1.0
        return {
            key: {"marks": round(val, 2), "percentage": round((val / denom) * 100.0, 2)}
            for key, val in sorted(buckets.items())
        }

    coverage_report = (
        compute_clo_coverage(required_clos, covered_clos) if required_clos is not None else None
    )
    return {
        "expected_total_marks": expected_total,
        "actual_total_marks": actual_total,
        "is_total_valid": abs(diff) < 1e-6,
        "difference": diff,
        "by_clo": _with_pct(clo_totals),
        "by_question_type": _with_pct(type_totals),
        "by_difficulty": _with_pct(diff_totals),
        "clo_coverage": coverage_report,
    }
```
```python
        @tool("retrieve_course_knowledge")
        def retrieve_course_knowledge_tool(
            query: str,
            course_id: int | None = None,
            top_k: int = 5,
            document_type: str | None = None,
            clo_reference: str | None = None,
        ) -> str:
            """Search permitted course documents in ChromaDB and return passages with exact source citations."""
            scoped_course_id = course_id if course_id is not None else default_course_id
            refs = search_documents(
                db=db,
                user=user,
                query=query,
                course_id=scoped_course_id,
                top_k=min(max(1, top_k), 10),
                document_type=document_type,
                clo_reference=clo_reference,
                embedding_provider=embedding_provider,
                vector_store=vector_store,
            )
            return json.dumps(
                {"query": query, "result_count": len(refs), "sources": [r.model_dump() for r in refs]},
                ensure_ascii=False,
            )
```

**Code Highlight — Extraction, Chunking & Local Embeddings (`document_extraction.py:92–116`; `rag/chunking.py:64–77`; `rag/embeddings.py:22–49`):**
```python
        for idx in range(page_count):
            page = doc.load_page(idx)
            page_text = page.get_text("text").strip()
            pages.append({"page_number": idx + 1, "text": page_text})
            if page_text:
                full_parts.append(f"[Page {idx + 1}]\n{page_text}")
```
```python
def _base_metadata(doc: AcademicDocument, course_code: str, source_format: str) -> dict[str, Any]:
    return {
        "course_id": int(doc.course_id),
        "course_code": course_code,
        "document_id": int(doc.id),
        "document_title": doc.title,
        "file_name": doc.file_name,
        "document_type": doc.document_type,
        "visibility": doc.visibility,
        "uploaded_by_id": int(doc.uploaded_by_id),
        "clo_reference": (doc.clo_reference or "").strip(),
        "source_format": source_format,
    }
```
```python
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load_model()
        vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [vec.tolist() for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]
```

**Code Highlight — Atomic ChromaDB Upsert, Count Reconciliation & Dual-Layer Security (`vector_store.py:72–91`; `rag/service.py:341–354, 420–429, 486–496`):**
```python
    def upsert_document_chunks(
        self,
        document_id: int,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
    ) -> None:
        """Replace all chunks for a document atomically (delete old then upsert new)."""
        self.delete_document_chunks(document_id)
        if not chunks:
            return
        self._collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata for c in chunks],
            embeddings=embeddings,
        )
```
```python
    embeddings = provider.embed_texts([c.text for c in chunks])
    store.upsert_document_chunks(doc.id, chunks, embeddings)

    actual_stored = store.count_document_chunks(doc.id)
    now = datetime.now(timezone.utc)
    doc.is_indexed = actual_stored > 0
    doc.chunk_count = actual_stored
    doc.indexed_at = now if actual_stored > 0 else None
    db.commit()
    db.refresh(doc)
```
```python
    if user.role.name == "STUDENT":
        clauses.append({"visibility": "course_members"})
    where_filter = clauses[0] if len(clauses) == 1 else {"$and": clauses}
    # Defense-in-depth SQLite re-check after Chroma query:
    if not live_doc or not live_doc.is_indexed or live_doc.extraction_status != "completed":
        continue
    if live_doc.course_id not in target_courses:
        continue
    if user.role.name == "STUDENT" and live_doc.visibility != "course_members":
        continue
```

**RAG API Endpoints (`backend/app/api/routes/rag.py`):** `GET /rag/status` (`get_rag_status`, line 29), `POST /documents/{document_id}/rag/index` (`index_single_document`, line 74), and `POST /courses/{course_id}/rag/index` (`index_course_documents`, line 99).

### 8.4 Abiha Kashif — Instructor AI Agent Workflows, Validation & Module API Routes
**Allocated Files:** `backend/app/services/instructor_workflows.py`; `backend/app/api/routes/instructor_modules.py` (AI workflow endpoints)
- Robust JSON response parsing and validation (`parse_json_payload()`) handling markdown fences and malformed LLM outputs.
- Course & CLO Analyzer (`analyze_course_outline()`), Exam Blueprint Generator (`generate_exam_blueprint()` + `validate_blueprint_structure()`), ExamPaper Generator (`generate_exam_paper()`), and Examination Paper Checker (`check_examination_paper()`) with Jaccard duplicate detection (`detect_duplicate_questions()`).
- Assignment & Rubric Creator (`generate_assignment_and_rubric()`) separating private answer keys from student content, plus `generate_suggested_answer_key()`.
- Instructor AI REST endpoints in `api/routes/instructor_modules.py`: `POST /courses/{id}/clo-analyzer/analyze` (line 342), `/clo-analyzer/apply` (line 369), `/blueprints/generate` (line 455), `/exam-papers/generate` (line 561), `/paper-checks/analyze` (lines 758/795), and `/assignments/generate` (line 1052+).

**Code Highlight — Robust JSON Extraction & Jaccard Duplicate Detection (`backend/app/services/instructor_workflows.py:38–70, 86–118`):**
```python
def parse_json_payload(raw_text: str) -> dict[str, Any]:
    """Robustly extract a JSON object from an LLM text response."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent returned an empty response instead of structured JSON.",
        )

    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"The AI agent returned invalid JSON: {exc.msg}. Please retry.",
        ) from exc

    if not isinstance(parsed, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Expected a JSON object from the AI agent.",
        )
    return parsed
```
```python
def detect_duplicate_questions(questions: list[dict[str, Any]], threshold: float = 0.55) -> list[dict[str, Any]]:
    """Deterministically detect duplicate or highly similar question pairs via Jaccard similarity."""
    pairs: list[dict[str, Any]] = []
    tokenized = [
        (q.get("label") or f"Q{i + 1}", str(q.get("question") or "").strip(), _tokenize_for_similarity(str(q.get("question") or "")))
        for i, q in enumerate(questions)
    ]
    for i in range(len(tokenized)):
        label_a, text_a, toks_a = tokenized[i]
        if not toks_a:
            continue
        for j in range(i + 1, len(tokenized)):
            label_b, text_b, toks_b = tokenized[j]
            if not toks_b:
                continue
            union = toks_a | toks_b
            sim = len(toks_a & toks_b) / len(union) if union else 0.0
            if sim >= threshold:
                pairs.append(
                    {
                        "question_a": label_a,
                        "question_b": label_b,
                        "similarity": round(sim, 2),
                        "reason": f"High lexical overlap ({round(sim * 100)}% similar keywords).",
                        "excerpt_a": text_a[:120],
                        "excerpt_b": text_b[:120],
                    }
                )
    return pairs
```

**Code Highlight — Single-Call Assignment & Separated Answer Key (`backend/app/services/instructor_workflows.py:596–611`):**
```python
        f"Ensure both the sum of questions marks AND the sum of rubric_criteria max_marks equal EXACTLY {payload.total_marks:g}. "
        "CRITICAL: Place ALL model answers, solutions, and marking guidance strictly inside 'answer_key' — NEVER inside student-facing 'questions', 'objective', or 'instructions'."
    )

    agent_res = run_assessment_agent(
        db=db,
        user=user,
        message=prompt,
        workflow="rubric_analysis",
        course_id=course.id,
        include_rag=False,
        allow_tools=False,
        llm_override=llm_override,
    )
    return parse_json_payload(agent_res.answer)
```

### 8.5 Sandal — Student AI Workflows, Formal Assignment Grading Engine & Submission Sync Routes
**Allocated Files:** `backend/app/services/student_workflows.py`; `backend/app/services/assignment_grading.py`; `backend/app/api/routes/student_modules.py` (AI endpoints); `backend/app/api/routes/assignment_submissions.py` (AI grading trigger & Mistake Tracker sync)
- CLO-Based Exam Preparation (`generate_practice_questions()`, `evaluate_practice_submission()`) with deterministic MCQ grading and batched short-answer AI evaluation.
- RubricTrace draft verification (`run_rubric_trace_check()`), Written Answer Evaluation Assistant (`evaluate_written_answer()`), Mistake Tracker (`build_mistake_summary()`), Personalized Study Planner (`generate_personalized_study_plan()`), and revision generator (`generate_mistake_revision_questions()`).
- Formal assignment AI grading pipeline (`evaluate_assignment_submission()`, `validate_and_finalize_evaluation()`) with score clamping, exact totals/percentages, CLO breakdowns, and `Pending Instructor Review` gating.
- Student AI REST endpoints (`api/routes/student_modules.py`: practice lines 179/217, RubricTrace lines 344/383, evaluation line 536, study plan line 628, mistakes line 687, revision line 720) and submission evaluation/sync routes (`api/routes/assignment_submissions.py`: `run_ai_evaluation_for_submission()` line 710, `_sync_submission_to_mistake_tracker()` line 169).

**Code Highlight — Deterministic MCQ Grading (`backend/app/services/student_workflows.py:196–219`):**
```python
        if qtype == "mcq":
            expected_letter = str(q.get("correct_answer") or "").strip().upper()[:1]
            chosen_letter = student_ans.strip().upper()[:1]
            correct = bool(expected_letter and chosen_letter == expected_letter)
            score = max_m if correct else 0.0
            results_by_id[qid] = {
                "question_id": qid,
                "type": "mcq",
                "clo_code": clo_code,
                "question": q["question"],
                "student_answer": student_ans or "(No answer)",
                "expected_answer": expected_letter,
                "score": round(score, 2),
                "max_score": round(max_m, 2),
                "percentage": 100.0 if correct else 0.0,
                "is_correct": correct,
                "feedback": (
                    f"Correct! {q.get('explanation', '')}".strip()
                    if correct
                    else f"Incorrect (expected {expected_letter}). {q.get('explanation', '')}".strip()
                ),
                "mistake_category": None if correct else "Concept Confusion",
```

**Code Highlight — Score Clamping & Verified Totals (`backend/app/services/assignment_grading.py:131–150, 180–207`):**
```python
            if parsed_awarded < 0:
                warnings.append(f"Negative score ({parsed_awarded:g}) for '{q_display}' clamped to 0.")
                parsed_awarded = 0.0
            elif parsed_awarded > max_m:
                warnings.append(
                    f"Score ({parsed_awarded:g}) for '{q_display}' exceeded max marks ({max_m:g}); clamped to {max_m:g}."
                )
                parsed_awarded = max_m
            awarded = round(parsed_awarded, 2)
            assessment = _assessment_label(awarded, max_m, ai_item.get("assessment"))
```
```python
    expected_total = round(expected_total, 2)
    awarded_total = round(awarded_total, 2)

    if abs(expected_total - round(float(assignment_total_marks), 2)) > 1e-6:
        warnings.append(
            f"Sum of evaluated question max marks ({expected_total:g}) differs from assignment total marks ({float(assignment_total_marks):g})."
        )

    perf = compute_student_performance(perf_inputs, weak_threshold_percent=65.0) if perf_inputs else {
        "overall_percentage": 0.0, "clo_performance": {}, "weak_clos": [],
    }
    pct = round((awarded_total / expected_total) * 100.0, 2) if expected_total > 0 else 0.0
    return {
        "summary": (summary or "").strip() or f"Evaluated {len(graded_questions)} task(s) with total {awarded_total:g}/{expected_total:g} ({pct:g}%).",
        "questions": graded_questions,
        "total_score": awarded_total,
        "max_score": expected_total,
        "percentage": pct,
        "overall_assessment": _overall_label(pct),
        "clo_performance": perf["clo_performance"],
        "weak_clos": perf["weak_clos"],
        "recommended_improvements": _clean_str_list(recommended_improvements),
        "validation_warnings": warnings,
        "model_id": model_id,
    }
```

**Code Highlight — AI Evaluation Route & One-Time Mistake Tracker Sync (`backend/app/api/routes/assignment_submissions.py:710–754, 169–212`):**
```python
    report = evaluate_assignment_submission(
        db=db, instructor=current_user, course=sub.course,
        assignment=sub.assignment, submission=sub,
    )
    now = datetime.now(timezone.utc)
    sub.ai_evaluation_json = json.dumps(report, ensure_ascii=False)
    sub.ai_total_score = report["total_score"]
    sub.ai_max_score = report["max_score"]
    sub.ai_percentage = report["percentage"]
    sub.ai_evaluated_at = now
    sub.ai_model_id = report.get("model_id")
    # Initialize editable final evaluation; status stays Pending Instructor Review
    sub.final_evaluation_json = json.dumps(report, ensure_ascii=False)
    sub.final_total_score = report["total_score"]
    sub.final_max_score = report["max_score"]
    sub.final_percentage = report["percentage"]
    sub.evaluation_status = "ai_evaluated_pending_review"
    db.commit()
    db.refresh(sub)
    return _serialize_instructor_detail(sub)
```
```python
def _sync_submission_to_mistake_tracker(
    db: Session, submission: AssignmentSubmission, final_report: dict,
) -> None:
    """Record released assignment question results into StudentAttempt ONCE (no duplicates)."""
    if submission.mistake_tracker_synced:
        return
    for q in final_report.get("questions") or []:
        max_m = float(q.get("max_marks") or 0)
        if max_m <= 0:
            continue
        score = float(q.get("awarded_marks") or 0)
        pct = round((score / max_m) * 100.0, 2)
        is_correct = str(q.get("assessment") or "") == "Correct" or pct >= 70.0
        db.add(
            StudentAttempt(
                course_id=submission.course_id, student_id=submission.student_id,
                clo_code=(str(q.get("clo_code") or "GENERAL").strip().upper())[:32],
                source_type="assignment", source_id=submission.id,
                question_text=f"[{q.get('label') or q.get('question_id')}] {q.get('question') or ''}".strip(),
                student_answer=str(q.get("student_answer_excerpt") or submission.original_file_name)[:2000],
                score=round(score, 2), max_score=round(max_m, 2), percentage=pct,
                is_correct=is_correct,
                mistake_category=None if is_correct else str(q.get("mistake_category") or "Assignment Concept Gap").strip()[:80],
                feedback_summary=str(q.get("feedback") or "").strip() or None,
            )
        )
    submission.mistake_tracker_synced = True
```

### 8.6 Allocated Responsibility Summary Table

| Student Name | Allocated AI Agent & Backend Area | Core + Supporting Backend Files | Allocated Share |
| --- | --- | --- | --- |
| Haroon Afzal | LangGraph Orchestration, Schemas & Agent API | `ai/graph.py`, `ai/state.py`, `routes/agent.py`, `schemas/agent.py` | 20% |
| Syed Anas Imam | Gemini LLM, Config, Failover & Prompts | `ai/llm.py`, `ai/service.py`, `ai/prompts.py`, `core/config.py` | 20% |
| Hafsa Faizee | Agent Tools, Extraction & Full RAG Backend | `ai/tools.py`, `rag/*.py`, `routes/rag.py`, `document_extraction.py` | 20% |
| Abiha Kashif | Instructor Workflows, Validation & API Routes | `services/instructor_workflows.py`, `routes/instructor_modules.py` | 20% |
| Sandal | Student Workflows, Grading Engine & Sync Routes | `services/student_workflows.py`, `assignment_grading.py`, `routes/student_modules.py`, `routes/assignment_submissions.py` | 20% |

---

## 9. Test Plan and Verification Status

Automated regression uses temporary SQLite databases, isolated storage directories, and mocked LLM responses to preserve Free Tier Gemini quota. Previously recorded verification results are retained below without rerunning the full backend suite.

| Suite / Check | File / Reference | Coverage | Recorded Result |
| --- | --- | --- | --- |
| Foundation & RBAC | `tests/test_phase1.py` | Health endpoint, password hashing, login, role checks. | 4 passed (prior run) |
| Core Data & Upload | `tests/test_phase2.py` | Migrations, course/CLO/enrollment CRUD, PDF/DOCX extraction. | 5 passed (prior run) |
| Local RAG Engine | `tests/test_phase3.py` | Chunking, ChromaDB + embeddings E2E, privacy, delete cleanup. | 2 passed (prior run) |
| Central AI Agent | `tests/test_phase4.py` | Tools, router, tool loop, failover (`503`/`504`/`429`), `401`/`400` fail-fast. | 9 passed (prior run) |
| Instructor Modules | `tests/test_phase5.py` | Duplicate check, exam PDF/DOCX exports, 5 instructor modules. | 3 passed (prior run) |
| Student Modules | `tests/test_phase6.py` | All 5 student modules, isolation, ownership checks. | 1 passed (prior run) |
| RAG Diagnostics & Export | `tests/test_final_improvements.py` | Drift/permission codes, agent RAG injection, export privacy. | 4 passed (prior run) |
| Assignment Workflow | `tests/test_assignment_workflow.py` | 7-section PDF/DOCX order, upload preservation, notifications. | 2 passed (prior run) |
| Full Lifecycle (New) | `tests/test_assignment_lifecycle.py` | Dual PDFs, submissions, AI grading clamp, release & sync. | Not passing yet (import typo) |
| Live RAG Persistence | `CIC201` outline (`doc_id=3`) | 15 chunks verified across fresh Python process restart. | Verified live (prior run) |
| Live Gemini Probe | Direct 1-call & CLO Analyzer | `gemini-3.5-flash-lite` (`0.73s` / `2.85s`); `4-hydrogen` (`15.75s`). | Verified live (prior run) |
| Frontend Checks | `tsc --noEmit` / `next build` / SSR | Typecheck, 7/7 static routes, 25 Markdown/KaTeX/XSS checks. | Typecheck OK; build locked by dev server |

> **Outstanding Verification Limitations:**
> 1. The previously verified full backend run recorded **30/30 passed** tests in `42.15s` prior to adding `tests/test_assignment_lifecycle.py`.
> 2. `tests/test_assignment_lifecycle.py` currently fails collection due to one import mismatch (importing `AgentResult` instead of `AgentRunResponse` from `app.ai.service`) and has not yet been executed to completion.
> 3. Automated AI evaluation and grading tests use mocked responses rather than live Gemini calls.
> 4. The latest frontend `npm run build` encountered an `EPERM` file lock on `frontend/.next/trace` because `npm run dev` was running concurrently; `npm run typecheck` passed with `0` errors.

---

## 10. Limitations

- **Free-Tier API Quotas and Upstream Latency:** Google Gemini Developer API Free Tier imposes strict RPM/RPD quotas and exhibits intermittent HTTP `503` overload and `504` latency spikes on `gemini-helium` and `gemini-3.8-flash`. Automatic failover to `gemini-3.5-flash-lite` and `gemini-4-hydrogen` improves availability but cannot guarantee zero latency or errors.
- **Persistent Pattern Tracking (Not Model Training):** The Mistake Tracker performs deterministic persistent SQLite aggregation across stored student attempts to surface weak CLOs and recurring error categories. It does **not** perform continuous Gemini model training or fine-tuning.
- **Single-Node Storage Architecture:** SQLite and local disk storage (`storage/uploads/`, `storage/assignments/`, `storage/submissions/`, `storage/chroma/`) suit single-node academic demonstrations; production cloud deployment would require PostgreSQL and object storage.
- **Human-in-the-Loop Evaluation Requirement:** AI-generated formal assignment grades remain gated behind `Pending Instructor Review`. Instructors must inspect draft answer keys and AI marks before releasing official results to students.
- **Legacy Seeded Records and Document Visibility:** Two legacy seeded document records are metadata-only placeholders without files on disk, and pre-migration assignments without structured tasks show empty task lists until tasks are added. The `CIC201` outline is currently marked `instructor_only` until shared with students.
- **DOCX Citation and Notification Constraints:** `python-docx` cannot reliably compute pagination, so DOCX RAG citations reference ordered body blocks rather than page numbers. Notifications are in-app only (no email or WebSocket push delivery).
- **Repository and Authorship Verification:** No Git remote is configured in the local workspace, so the repository link remains an editable placeholder and team contributions represent allocated technical ownership rather than verified Git history.

---

## 11. Conclusion

The AI Academic Assessment Assistant demonstrates a disciplined, maintainable architecture for applying generative AI to university assessment workflows using free-tier infrastructure. Centering the platform around one LangGraph agent—backed by deterministic Python calculation tools, permission-scoped local RAG retrieval, environment-driven Gemini multi-model failover, and explicit instructor approval gates—reduces common failure modes such as hallucinated citations, arithmetic errors, private data leakage, and API fragility.

All core Instructor and Student modules, dual PDF/DOCX exports, persistent notifications, formal submissions, and AI-assisted grading structures are integrated inside one cohesive application, ready for academic review and demonstration once the remaining lifecycle test import fix is resolved and the repository URL is inserted.

---

## 12. Application Screenshots

Figures 3 through 10 are live captures from the running AI Academic Assessment Assistant (`localhost:3000` connected to FastAPI on `localhost:8000`, SQLite, persistent ChromaDB, and configured Gemini Developer API) at `1440 × 900` resolution.

### Figure 3: Landing Page
![Landing page showing live API/SQLite/Gemini health status and portal overview](./screenshots/01_landing_page.png)

### Figure 4: Login Page
![Role-based sign-in page using HttpOnly JWT cookie authentication](./screenshots/02_login_page.png)

### Figure 5: Instructor Portal Overview
![Instructor Portal overview displaying managed courses, counts, and five modules](./screenshots/03_instructor_overview.png)

### Figure 6: Instructor Academic Documents & ChromaDB RAG Indexing (CIC201)
![Instructor Academic Documents view for CIC201 showing Indexed (15) status in ChromaDB](./screenshots/04_instructor_documents_rag.png)

### Figure 7: Central Academic Assessment Agent Console
![Central Academic Assessment Agent console showing Gemini model failover chain and 6 registered tools](./screenshots/05_instructor_ai_agent.png)

### Figure 8: Instructor Assignments & Rubrics Management
![Instructor Assignments & Rubrics workspace with Student PDF, Master PDF, DOCX, and View Submissions](./screenshots/06_instructor_assignments.png)

### Figure 9: Student Portal Overview & Notification Bell
![Student Portal overview showing enrolled courses and header notification bell with unread badge](./screenshots/07_student_dashboard.png)

### Figure 10: Student Course Details, Privacy Filtering & Published Assignments
![Student Course Details for CIC201 showing CLOs, private document isolation, and Published Assignments](./screenshots/08_student_course_details.png)

---

## Appendix: Repository Reference and Local Run Commands

- **GitHub Repository URL:** `[Insert GitHub Repository URL here]`
- **Local Workspace Path:** `E:\Vs code work\Academic_Assessment_Assistant`

### AI Agent Backend File Structure

```text
backend/app/
|-- ai/
|   |-- graph.py                  # Single central LangGraph StateGraph (Haroon Afzal)
|   |-- state.py                  # AgentState & 9 workflow definitions (Haroon Afzal)
|   |-- llm.py                    # Gemini factory & thinking profiles (Syed Anas Imam)
|   |-- service.py                # Multi-model failover wrapper (Syed Anas Imam)
|   |-- prompts.py                # System & workflow prompts (Syed Anas Imam)
|   +-- tools.py                  # 6 LangChain tools + calculators (Hafsa Faizee)
|-- rag/
|   |-- chunking.py               # PDF page & DOCX block chunking (Hafsa Faizee)
|   |-- embeddings.py             # Local Sentence Transformers encoder (Hafsa Faizee)
|   |-- vector_store.py           # Persistent ChromaDB wrapper (Hafsa Faizee)
|   +-- service.py                # Dual-layer secure search & diagnostics (Hafsa Faizee)
|-- services/
|   |-- instructor_workflows.py   # CLO, blueprint, exam, checker, rubric (Abiha Kashif)
|   |-- student_workflows.py      # Practice, RubricTrace, eval, planner (Sandal)
|   |-- assignment_grading.py     # Formal submission AI grading & clamping (Sandal)
|   |-- assignment_export.py      # Student Paper & Master Copy PDF/DOCX exports
|   +-- notifications.py          # Publication & grade-release alerts
+-- api/routes/
    |-- agent.py                  # /api/agent/* endpoints (Haroon Afzal)
    |-- instructor_modules.py     # Instructor assessment & assignment APIs
    |-- assignment_submissions.py # Submissions, grading & release APIs
    +-- student_modules.py        # Student learning module APIs
```

### Local Startup and Verification Commands (Windows PowerShell)

```powershell
# 1. Backend API (port 8000)
cd "e:\Vs code work\Academic_Assessment_Assistant\backend"
.\.venv\Scripts\python.exe -m app.seed
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# 2. Frontend (port 3000)
cd "e:\Vs code work\Academic_Assessment_Assistant\frontend"
npm run dev

# 3. Offline Backend Tests (zero Gemini quota)
cd "e:\Vs code work\Academic_Assessment_Assistant\backend"
.\.venv\Scripts\python.exe -m pytest -v

# 4. Frontend Typecheck and Production Build (stop dev server before build)
cd "e:\Vs code work\Academic_Assessment_Assistant\frontend"
npm run typecheck; npm run build
```
