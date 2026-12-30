"""Offline end-to-end tests for all 5 Phase 5 Instructor Specialized Modules.

Zero live Gemini API calls are made; structured AI responses are supplied via a
scripted BaseChatModel while exercising real LangGraph orchestration, SQLite persistence,
deterministic Python validation, ReportLab PDF export, python-docx export, and RBAC.
"""

from __future__ import annotations

import io
import json
from typing import Any

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_password
from app.main import app
from app.models import AcademicDocument, Base, Course, Role, User
from app.seed import seed_database
from app.services import instructor_workflows
from app.services.exam_export import export_exam_paper_docx, export_exam_paper_pdf
from app.services.instructor_workflows import detect_duplicate_questions


class FakeJsonChatModel(BaseChatModel):
    """Returns a fixed JSON string through the real LangGraph agent."""

    json_payload: dict[str, Any]
    model: str = "gemini-3.8-flash-test"

    @property
    def _llm_type(self) -> str:
        return "fake-json-chat"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeJsonChatModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=AIMessage(content=f"```json\n{json.dumps(self.json_payload)}\n```")
                )
            ]
        )


@pytest.fixture()
def p5_env(tmp_path, monkeypatch):
    storage_dir = tmp_path / "storage"
    (storage_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (storage_dir / "exports").mkdir(parents=True, exist_ok=True)
    (storage_dir / "chroma").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("CHROMA_COLLECTION_NAME", f"test_p5_{tmp_path.name}")
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        seed_database(db)
        instructor_role = db.query(Role).filter(Role.name == "INSTRUCTOR").first()
        db.add(
            User(
                full_name="Dr. Intruder",
                email="other@university.edu",
                password_hash=hash_password("Other123!"),
                role_id=instructor_role.id,
                is_active=True,
            )
        )
        db.commit()

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()
    get_settings.cache_clear()


def _login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def test_duplicate_question_detector():
    dups = detect_duplicate_questions(
        [
            {"label": "Q1", "question": "Explain database normalization and Boyce-Codd Normal Form anomalies."},
            {"label": "Q2", "question": "Describe database normalization and Boyce-Codd Normal Form anomalies."},
            {"label": "Q3", "question": "Contrast TCP congestion control with UDP datagram delivery."},
        ]
    )
    assert len(dups) == 1
    assert dups[0]["question_a"] == "Q1"
    assert dups[0]["question_b"] == "Q2"


def test_pdf_and_docx_export_roundtrip():
    sections = {
        "instructions": "Answer all questions clearly.",
        "mcqs": [
            {
                "question": "Which normal form eliminates transitive dependency?",
                "options": ["1NF", "2NF", "3NF", "UNF"],
                "correct_answer": "C",
                "explanation": "3NF removes transitive dependencies.",
                "marks": 2,
                "clo_code": "CLO-2",
                "difficulty": "Medium",
            }
        ],
        "short_questions": [
            {
                "question": "Define atomicity in ACID transactions.",
                "answer_key": "All operations succeed or all roll back.",
                "marking_scheme": "1m definition, 2m example",
                "marks": 3,
                "clo_code": "CLO-1",
                "difficulty": "Medium",
            }
        ],
        "long_questions": [
            {
                "question": "Decompose the given relation into BCNF and justify each step.",
                "answer_key": "Identify candidate keys, split violating FDs.",
                "marking_scheme": "4m keys, 6m decomposition",
                "marks": 10,
                "clo_code": "CLO-2",
                "difficulty": "Hard",
            }
        ],
    }

    # Question paper PDF MUST omit answers
    paper_pdf, p_name = export_exam_paper_pdf("DBMS Midterm", "CS-314", "DBMS", 15, 60, "Mixed", "Attempt all.", sections, variant="paper")
    assert p_name.endswith("_question_paper.pdf")
    assert paper_pdf.startswith(b"%PDF-")
    pdf_doc = fitz.open(stream=paper_pdf, filetype="pdf")
    paper_text = "\n".join(page.get_text("text") for page in pdf_doc)
    pdf_doc.close()
    assert "Which normal form eliminates transitive dependency?" in paper_text
    assert "3NF removes transitive dependencies" not in paper_text

    # Answer key PDF MUST include answers & marking schemes
    key_pdf, k_name = export_exam_paper_pdf("DBMS Midterm", "CS-314", "DBMS", 15, 60, "Mixed", "Attempt all.", sections, variant="answer_key")
    assert k_name.endswith("_answer_key.pdf")
    key_doc = fitz.open(stream=key_pdf, filetype="pdf")
    key_text = "\n".join(page.get_text("text") for page in key_doc)
    key_doc.close()
    assert "3NF removes transitive dependencies" in key_text
    assert "4m keys, 6m decomposition" in key_text

    # DOCX paper & key roundtrip
    paper_docx, pd_name = export_exam_paper_docx("DBMS Midterm", "CS-314", "DBMS", 15, 60, "Mixed", "Attempt all.", sections, variant="paper")
    assert pd_name.endswith("_question_paper.docx")
    dx = DocxDocument(io.BytesIO(paper_docx))
    dx_text = "\n".join(p.text for p in dx.paragraphs)
    assert "Define atomicity in ACID transactions." in dx_text
    assert "All operations succeed or all roll back" not in dx_text

    key_docx, _ = export_exam_paper_docx("DBMS Midterm", "CS-314", "DBMS", 15, 60, "Mixed", "Attempt all.", sections, variant="answer_key")
    dx_key = DocxDocument(io.BytesIO(key_docx))
    dx_key_text = "\n".join(p.text for p in dx_key.paragraphs)
    assert "All operations succeed or all roll back" in dx_key_text


def test_all_five_instructor_modules_end_to_end(p5_env, monkeypatch):
    client, SessionLocal = p5_env
    instr_h = _login_headers(client, "instructor@university.edu", "Instructor123!")
    other_h = _login_headers(client, "other@university.edu", "Other123!")
    stud_h = _login_headers(client, "student@university.edu", "Student123!")

    with SessionLocal() as db:
        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        instr = db.query(User).filter(User.email == "instructor@university.edu").first()
        cs314_id = cs314.id
        outline_doc = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instr.id,
            title="CS-314 Extracted Syllabus",
            document_type="course_outline",
            file_name="cs314_outline.pdf",
            file_path="uploads/cs314_outline.pdf",
            visibility="course_members",
            extraction_status="completed",
            extracted_text="Unit 1: Relational Modeling & ERDs. Unit 2: Normalization (1NF-BCNF). Unit 3: SQL & Transactions.",
            is_indexed=False,
        )
        db.add(outline_doc)
        db.commit()
        db.refresh(outline_doc)
        outline_doc_id = outline_doc.id

    # Patch run_assessment_agent to inject scripted LLM via llm_override without live API calls
    orig_run = instructor_workflows.run_assessment_agent
    active_llm: dict[str, BaseChatModel] = {}

    def patched_run(*args, **kwargs):
        kwargs["llm_override"] = active_llm["model"]
        return orig_run(*args, **kwargs)

    monkeypatch.setattr(instructor_workflows, "run_assessment_agent", patched_run)

    # ---- MODULE 1: Course & CLO Analyzer ----
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "summary": "Covers relational modeling, normalization, and transactions.",
            "units": [
                {"unit_number": "Unit 1", "title": "ER Modeling", "topics": ["Entities", "Keys"], "mapped_clo_codes": ["CLO-1"]},
                {"unit_number": "Unit 2", "title": "Normalization", "topics": ["3NF", "BCNF"], "mapped_clo_codes": ["CLO-2"]},
            ],
            "clos": [
                {"code": "CLO-1", "description": "Design relational schemas using ER diagrams.", "bloom_level": "Apply", "topic_references": "Unit 1: ER Modeling"},
                {"code": "CLO-3", "description": "Analyze ACID transactions and concurrency.", "bloom_level": "Analyze", "topic_references": "Unit 3: Transactions"},
            ],
            "recommendations": ["Add explicit SQL indexing outcome."],
        }
    )
    an_res = client.post(
        f"/api/courses/{cs314_id}/clo-analyzer/analyze",
        json={"document_id": outline_doc_id},
        headers=instr_h,
    )
    assert an_res.status_code == 200, an_res.text
    assert len(an_res.json()["units"]) == 2
    assert len(an_res.json()["clos"]) == 2

    # RBAC: students and other instructors blocked
    assert client.post(f"/api/courses/{cs314_id}/clo-analyzer/analyze", json={"document_id": outline_doc_id}, headers=stud_h).status_code == 403
    assert client.post(f"/api/courses/{cs314_id}/clo-analyzer/analyze", json={"document_id": outline_doc_id}, headers=other_h).status_code == 403

    apply_res = client.post(
        f"/api/courses/{cs314_id}/clo-analyzer/apply",
        json={"document_id": outline_doc_id, "clos": an_res.json()["clos"]},
        headers=instr_h,
    )
    assert apply_res.status_code == 200
    assert apply_res.json()["updated_count"] == 1  # CLO-1 updated
    assert apply_res.json()["created_count"] == 1  # CLO-3 created

    # ---- MODULE 2: AI Exam Blueprint Generator ----
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "summary": "Balanced 20-mark midterm blueprint.",
            "sections": [
                {
                    "section_name": "Section A - MCQs",
                    "question_type": "mcq",
                    "question_count": 2,
                    "marks_per_question": 2.5,
                    "total_marks": 5,
                    "items": [
                        {"label": "Q1", "clo_code": "CLO-1", "topic": "ERD", "difficulty": "Medium", "marks": 2.5},
                        {"label": "Q2", "clo_code": "CLO-2", "topic": "3NF", "difficulty": "Medium", "marks": 2.5},
                    ],
                },
                {
                    "section_name": "Section B - Long",
                    "question_type": "long",
                    "question_count": 1,
                    "marks_per_question": 15,
                    "total_marks": 15,
                    "items": [
                        {"label": "Q3", "clo_code": "CLO-3", "topic": "Transactions", "difficulty": "Hard", "marks": 15},
                    ],
                },
            ],
            "difficulty_notes": "25% Medium, 75% Hard.",
            "recommendations": [],
        }
    )
    bp_res = client.post(
        f"/api/courses/{cs314_id}/blueprints/generate",
        json={
            "title": "DBMS Midterm Blueprint",
            "selected_clo_codes": ["CLO-1", "CLO-2", "CLO-3"],
            "total_marks": 20,
            "duration_minutes": 60,
            "difficulty": "Mixed",
            "question_config": {"mcq_count": 2, "mcq_marks_each": 2.5, "short_count": 0, "short_marks_each": 5, "long_count": 1, "long_marks_each": 15},
        },
        headers=instr_h,
    )
    assert bp_res.status_code == 201, bp_res.text
    bp_id = bp_res.json()["id"]
    assert bp_res.json()["validation"]["is_total_valid"] is True
    assert bp_res.json()["validation"]["clo_coverage"]["is_fully_covered"] is True

    ap_res = client.patch(f"/api/blueprints/{bp_id}/status", json={"status": "approved"}, headers=instr_h)
    assert ap_res.status_code == 200 and ap_res.json()["status"] == "approved"

    # ---- MODULE 3: Exam Paper Generator + PDF/DOCX Export ----
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "instructions": "Attempt all questions.",
            "mcqs": [
                {"question": "What does ER stand for?", "options": ["Entity-Relationship", "Error-Retry", "Exact-Row", "None"], "correct_answer": "A", "explanation": "Entity-Relationship model.", "marks": 2.5, "clo_code": "CLO-1", "difficulty": "Medium"},
                {"question": "Which normal form removes transitive dependencies?", "options": ["1NF", "2NF", "3NF", "None"], "correct_answer": "C", "explanation": "3NF.", "marks": 2.5, "clo_code": "CLO-2", "difficulty": "Medium"},
            ],
            "short_questions": [],
            "long_questions": [
                {"question": "Explain all four ACID properties with database failure examples.", "answer_key": "Atomicity, Consistency, Isolation, Durability.", "marking_scheme": "3.75 marks each.", "marks": 15, "clo_code": "CLO-3", "difficulty": "Hard"},
            ],
        }
    )
    ep_res = client.post(
        f"/api/courses/{cs314_id}/exam-papers/generate",
        json={"title": "DBMS Midterm Paper", "blueprint_id": bp_id},
        headers=instr_h,
    )
    assert ep_res.status_code == 201, ep_res.text
    ep_id = ep_res.json()["id"]
    assert ep_res.json()["validation"]["is_total_valid"] is True
    assert ep_res.json()["validation"]["total_questions"] == 3

    exp_pdf = client.get(f"/api/exam-papers/{ep_id}/export?format=pdf&variant=paper", headers=instr_h)
    assert exp_pdf.status_code == 200 and exp_pdf.content.startswith(b"%PDF-")
    exp_docx = client.get(f"/api/exam-papers/{ep_id}/export?format=docx&variant=answer_key", headers=instr_h)
    assert exp_docx.status_code == 200 and "wordprocessingml" in exp_docx.headers["content-type"]
    # Student cannot export answer keys
    assert client.get(f"/api/exam-papers/{ep_id}/export?format=pdf&variant=answer_key", headers=stud_h).status_code == 403

    # ---- MODULE 4: Examination Paper Checker (PDF Upload) ----
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "summary": "Found one duplicate question pair and one out-of-syllabus item.",
            "questions": [
                {"label": "Q1", "question": "Explain database normalization and Boyce-Codd Normal Form.", "marks": 10, "clo_code": "CLO-2", "difficulty": "Medium", "in_syllabus": True},
                {"label": "Q2", "question": "Describe database normalization and Boyce-Codd Normal Form.", "marks": 10, "clo_code": "CLO-2", "difficulty": "Medium", "in_syllabus": True},
                {"label": "Q3", "question": "Write a compiler lexical analyzer in C.", "marks": 10, "clo_code": "", "difficulty": "Hard", "in_syllabus": False},
            ],
            "ambiguous_questions": [{"label": "Q1", "issue": "Scope not specified", "suggestion": "Provide a sample schema."}],
            "out_of_syllabus_questions": [{"label": "Q3", "reason": "Compilers are not part of DBMS syllabus."}],
            "difficulty_assessment": "Skewed toward Medium.",
            "recommendations": ["Replace Q2 duplicate and remove out-of-syllabus Q3."],
        }
    )
    sample_pdf = fitz.open()
    pg = sample_pdf.new_page()
    pg.insert_text((50, 72), "Q1 (10m): Explain normalization. Q2 (10m): Explain normalization. Q3 (10m): Compiler lexer.")
    pdf_bytes = sample_pdf.tobytes()
    sample_pdf.close()

    chk_res = client.post(
        f"/api/courses/{cs314_id}/paper-checks/upload",
        data={"source_label": "Draft Midterm Check", "expected_total_marks": "30"},
        files={"file": ("draft_midterm.pdf", pdf_bytes, "application/pdf")},
        headers=instr_h,
    )
    assert chk_res.status_code == 201, chk_res.text
    rep = chk_res.json()["report"]
    assert len(rep["duplicate_questions"]) == 1
    assert len(rep["out_of_syllabus_questions"]) == 1
    assert rep["marks_distribution"]["is_total_valid"] is True

    # ---- MODULE 5: Assignment & Rubric Creator (Draft -> Published -> Student visible) ----
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "instructions": "Design a normalized university database schema and justify up to BCNF.",
            "rubric_criteria": [
                {
                    "id": "C1",
                    "criterion": "ER Diagram Accuracy",
                    "description": "Entities, keys, and cardinalities modeled cleanly.",
                    "clo_code": "CLO-1",
                    "max_marks": 10,
                    "levels": {"excellent": "Complete", "good": "Minor omissions", "satisfactory": "Basic", "needs_improvement": "Incomplete"},
                },
                {
                    "id": "C2",
                    "criterion": "Normalization Analysis",
                    "description": "Step-by-step decomposition to BCNF.",
                    "clo_code": "CLO-2",
                    "max_marks": 10,
                    "levels": {"excellent": "Rigorous", "good": "Mostly correct", "satisfactory": "Partial", "needs_improvement": "Missing"},
                },
            ],
        }
    )
    asg_res = client.post(
        f"/api/courses/{cs314_id}/assignments/generate",
        json={
            "title": "Assignment 1 - Schema Design",
            "topic": "ER Modeling & BCNF",
            "selected_clo_codes": ["CLO-1", "CLO-2"],
            "total_marks": 20,
            "due_date": "2027-01-15",
        },
        headers=instr_h,
    )
    assert asg_res.status_code == 201, asg_res.text
    asg = asg_res.json()
    asg_id = asg["id"]
    assert asg["status"] == "draft"
    assert asg["is_marks_balanced"] is True

    # Draft assignment is hidden from students
    assert client.get(f"/api/courses/{cs314_id}/assignments", headers=stud_h).json() == []

    # Instructor edits and publishes
    pub_res = client.put(
        f"/api/assignments/{asg_id}",
        json={
            "title": "Assignment 1 - Schema Design (Final)",
            "instructions": asg["instructions"],
            "total_marks": 20,
            "due_date": "2027-01-20",
            "status": "published",
            "rubric_criteria": asg["rubric_criteria"],
        },
        headers=instr_h,
    )
    assert pub_res.status_code == 200 and pub_res.json()["status"] == "published"

    # Enrolled student now sees ONLY the published assignment
    stud_asgs = client.get(f"/api/courses/{cs314_id}/assignments", headers=stud_h).json()
    assert len(stud_asgs) == 1 and stud_asgs[0]["title"] == "Assignment 1 - Schema Design (Final)"

    # Dashboard reports all 5 instructor modules as active
    dash = client.get("/api/instructor/dashboard", headers=instr_h).json()
    assert all(m["status"] == "active" for m in dash["modules"])
