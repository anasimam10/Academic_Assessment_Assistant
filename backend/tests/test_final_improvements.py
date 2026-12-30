"""Targeted offline regression & security tests for final v1.0 improvements:
1. RAG diagnostics, SQLite-ChromaDB drift detection, auto-heal reindexing, permissions & agent context.
2. Assignment questions/tasks, private instructor notes isolation, PDF & DOCX paper exports, draft 403.
3. Rubric -> RubricTrace -> Answer Evaluation integration.
4. Mistake Tracker persistent pattern aggregation across repeated attempts.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.service import run_assessment_agent
from app.core.config import get_settings
from app.core.database import get_db, run_migrations
from app.core.security import hash_password
from app.main import app
from app.models import (
    CLO,
    AcademicDocument,
    Assignment,
    Base,
    Course,
    CourseEnrollment,
    Role,
    StudentAttempt,
    User,
)
from app.rag.service import index_document, search_documents_with_diagnostics
from app.rag.vector_store import ChromaVectorStore, _STORE_CACHE, reset_vector_store_cache
from app.seed import seed_database
from app.services.assignment_export import export_assignment_docx, export_assignment_pdf
from app.services.student_workflows import build_mistake_summary


class _FakeEmbeddingProvider:
    """Deterministic lightweight embedding provider for offline unit/integration tests."""

    model_name = "fake-test-embedder"

    def _vec(self, text: str) -> list[float]:
        low = text.lower()
        return [
            1.0 if ("search" in low or "heuristic" in low or "astar" in low) else 0.05,
            1.0 if ("normal" in low or "bcnf" in low or "sql" in low) else 0.05,
            1.0 if ("secret" in low or "key" in low or "rubric" in low) else 0.05,
            1.0 if ("mark" in low or "exam" in low or "acid" in low) else 0.05,
        ]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


class _EchoLLM:
    """Minimal mock chat model capturing the exact system/human messages sent by LangGraph."""

    def __init__(self) -> None:
        self.captured_prompts: list[str] = []

    def bind_tools(self, _tools):
        return self

    def invoke(self, messages):
        combined = "\n".join(str(getattr(m, "content", "")) for m in messages)
        self.captured_prompts.append(combined)
        return AIMessage(content="Answer grounded in provided context.")


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    storage_dir = tmp_path / "storage"
    (storage_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (storage_dir / "chroma").mkdir(parents=True, exist_ok=True)
    (storage_dir / "exports").mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("CHROMA_COLLECTION_NAME", f"final_test_{tmp_path.name}")
    get_settings.cache_clear()
    reset_vector_store_cache()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

    with SessionLocal() as db:
        seed_database(db)
        student_role = db.query(Role).filter(Role.name == "STUDENT").first()
        other_student = User(
            full_name="Outsider Student",
            email="outsider@university.edu",
            password_hash=hash_password("OutPass123!"),
            role_id=student_role.id,
            is_active=True,
        )
        db.add(other_student)
        db.flush()

        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        if not cs314:
            instr = db.query(User).filter(User.email == "instructor@university.edu").first()
            cs314 = Course(code="CS-314", title="DBMS", instructor_id=instr.id, status="active")
            db.add(cs314)
            db.flush()
        if not db.query(CLO).filter(CLO.course_id == cs314.id).first():
            db.add(CLO(course_id=cs314.id, code="CLO-1", description="Explain normalization."))
            db.add(CLO(course_id=cs314.id, code="CLO-2", description="Write SQL queries."))
        db.commit()

    def override_get_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, SessionLocal, storage_dir
    app.dependency_overrides.clear()
    reset_vector_store_cache()
    engine.dispose()
    get_settings.cache_clear()


def _auth(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def test_rag_diagnostics_drift_and_agent_context(env):
    client, SessionLocal, storage_dir = env
    instr_h = _auth(client, "instructor@university.edu", "Instructor123!")
    stud_h = _auth(client, "student@university.edu", "Student123!")

    with SessionLocal() as db:
        instr = db.query(User).filter(User.email == "instructor@university.edu").first()
        stud = db.query(User).filter(User.email == "student@university.edu").first()
        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        store = ChromaVectorStore(
            persist_dir=storage_dir / "chroma",
            collection_name=get_settings().chroma_collection_name,
        )
        embedder = _FakeEmbeddingProvider()

        # 1. Fresh seeded doc is pending -> not_extracted
        # Clear any non-completed placeholder and test explicitly
        db.query(AcademicDocument).filter(AcademicDocument.course_id == cs314.id).delete()
        db.commit()
        _, diag = search_documents_with_diagnostics(
            db, instr, "normalization", course_id=cs314.id, embedding_provider=embedder, vector_store=store
        )
        assert diag.code == "no_documents"

        # 2. Add unextracted doc -> not_extracted
        pending = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instr.id,
            title="Pending Outline",
            document_type="course_outline",
            file_name="pending.pdf",
            file_path="uploads/pending.pdf",
            visibility="course_members",
            extraction_status="pending",
            is_indexed=False,
        )
        db.add(pending)
        db.commit()
        _, diag = search_documents_with_diagnostics(
            db, instr, "normalization", course_id=cs314.id, embedding_provider=embedder, vector_store=store
        )
        assert diag.code == "not_extracted"

        # 3. Replace with extracted-but-not-indexed doc -> extracted_not_indexed
        db.delete(pending)
        shared_pdf = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instr.id,
            title="Normalization Notes",
            document_type="lecture_notes",
            file_name="norm.pdf",
            file_path="uploads/norm.pdf",
            visibility="course_members",
            extraction_status="completed",
            extracted_text="BCNF removes transitive and partial dependencies in SQL tables.",
            extracted_content_json=json.dumps(
                {
                    "format": "pdf",
                    "page_count": 2,
                    "pages": [
                        {"page_number": 1, "text": "Intro to SQL relational schema."},
                        {"page_number": 2, "text": "BCNF removes transitive dependencies and anomalies."},
                    ],
                }
            ),
            is_indexed=False,
        )
        secret_docx = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instr.id,
            title="Secret Key",
            document_type="marking_scheme",
            file_name="secret.docx",
            file_path="uploads/secret.docx",
            visibility="instructor_only",
            extraction_status="completed",
            extracted_text="Secret marking rubric key for midterm exam.",
            extracted_content_json=json.dumps(
                {
                    "format": "docx",
                    "page_count": None,
                    "blocks": [{"order": 1, "type": "paragraph", "text": "Secret marking rubric key for midterm."}],
                }
            ),
            is_indexed=False,
        )
        db.add_all([shared_pdf, secret_docx])
        db.commit()
        db.refresh(shared_pdf)
        db.refresh(secret_docx)

        _, diag = search_documents_with_diagnostics(
            db, instr, "BCNF normalization", course_id=cs314.id, embedding_provider=embedder, vector_store=store
        )
        assert diag.code == "extracted_not_indexed"

        # 4. Index both -> real retrieval & no duplicates on reindex
        r1 = index_document(db, shared_pdf, embedding_provider=embedder, vector_store=store)
        r2 = index_document(db, secret_docx, embedding_provider=embedder, vector_store=store)
        assert r1.chunk_count == 2
        assert r2.chunk_count == 1
        index_document(db, shared_pdf, embedding_provider=embedder, vector_store=store)
        assert store.count_document_chunks(shared_pdf.id) == 2

        # 5. Simulate drift: delete vectors directly from Chroma while SQLite says is_indexed=True
        store.delete_document_chunks(shared_pdf.id)
        store.delete_document_chunks(secret_docx.id)
        _, diag = search_documents_with_diagnostics(
            db, instr, "BCNF", course_id=cs314.id, embedding_provider=embedder, vector_store=store
        )
        assert diag.code == "index_out_of_sync"

        # Restore vectors
        index_document(db, shared_pdf, embedding_provider=embedder, vector_store=store)
        index_document(db, secret_docx, embedding_provider=embedder, vector_store=store)

        # 6. Filter mismatch -> no_matching_results
        hits, diag = search_documents_with_diagnostics(
            db,
            instr,
            "BCNF",
            course_id=cs314.id,
            document_type="exam_guidelines",
            embedding_provider=embedder,
            vector_store=store,
        )
        assert hits == []
        assert diag.code == "no_matching_results"

        # 7. Student never sees instructor_only secret_docx
        stud_hits, stud_diag = search_documents_with_diagnostics(
            db, stud, "secret marking rubric key", course_id=cs314.id, top_k=5, embedding_provider=embedder, vector_store=store
        )
        assert stud_diag.code == "ok"
        assert all(h.document_id != secret_docx.id for h in stud_hits)

        # 8. Central Academic Assessment Agent actually receives retrieved RAG context & citations
        fake_llm = _EchoLLM()
        agent_res = run_assessment_agent(
            db=db,
            user=stud,
            message="Explain BCNF normalization dependencies from the notes",
            course_id=cs314.id,
            include_rag=True,
            allow_tools=False,
            llm_override=fake_llm,
            embedding_provider=embedder,
            vector_store=store,
        )
        assert len(agent_res.sources) >= 1
        assert any("Normalization Notes" in s.citation for s in agent_res.sources)
        assert all(s.document_id != secret_docx.id for s in agent_res.sources)
        assert "Retrieved Course Passages" in fake_llm.captured_prompts[0]
        assert "BCNF" in fake_llm.captured_prompts[0]

    # 9. Verify API status returns reconciliation metadata cleanly
    st = client.get("/api/rag/status", headers=instr_h)
    assert st.status_code == 200
    assert st.json()["storage_available"] is True
    assert st.json()["total_chunks_in_store"] >= 3


def test_rag_permission_filtered_diagnostic_when_only_private_docs(env):
    _, SessionLocal, storage_dir = env
    with SessionLocal() as db:
        instr = db.query(User).filter(User.email == "instructor@university.edu").first()
        stud = db.query(User).filter(User.email == "student@university.edu").first()
        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        db.query(AcademicDocument).filter(AcademicDocument.course_id == cs314.id).delete()
        priv = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instr.id,
            title="Private Course Guide",
            document_type="course_outline",
            file_name="private.docx",
            file_path="uploads/private.docx",
            visibility="instructor_only",
            extraction_status="completed",
            extracted_text="Private syllabus content.",
            is_indexed=False,
        )
        db.add(priv)
        db.commit()
        store = ChromaVectorStore(persist_dir=storage_dir / "chroma", collection_name=get_settings().chroma_collection_name)
        hits, diag = search_documents_with_diagnostics(
            db, stud, "syllabus", course_id=cs314.id, embedding_provider=_FakeEmbeddingProvider(), vector_store=store
        )
        assert hits == []
        assert diag.code == "permission_filtered"
        assert "Private Course Guide" not in diag.message


def test_assignment_questions_pdf_docx_export_and_security(env):
    client, SessionLocal, _ = env
    instr_h = _auth(client, "instructor@university.edu", "Instructor123!")
    stud_h = _auth(client, "student@university.edu", "Student123!")
    out_h = _auth(client, "outsider@university.edu", "OutPass123!")

    with SessionLocal() as db:
        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        cs314_id = cs314.id

    payload = {
        "title": "DBMS Normalization Paper",
        "instructions": "Submit a clean PDF report showing step-by-step decomposition.",
        "total_marks": 20,
        "due_date": "2027-01-15",
        "status": "draft",
        "questions": [
            {
                "id": "T1",
                "label": "Task 1",
                "section": "Part A — Schema Analysis",
                "prompt": "Identify all functional dependencies and convert the invoice table to 3NF.",
                "marks": 10,
                "clo_code": "CLO-1",
            },
            {
                "id": "T2",
                "label": "Task 2",
                "section": "Part B — SQL Verification",
                "prompt": "Write SQL CREATE TABLE statements with primary and foreign key constraints.",
                "marks": 10,
                "clo_code": "CLO-2",
            },
        ],
        "rubric_criteria": [
            {
                "id": "C1",
                "criterion": "Normalization Accuracy",
                "description": "Correctly reaches 3NF with justified dependencies.",
                "clo_code": "CLO-1",
                "max_marks": 10,
                "levels": {"excellent": "Zero anomalies", "good": "Minor note", "satisfactory": "2NF only", "needs_improvement": "Incomplete"},
            },
            {
                "id": "C2",
                "criterion": "SQL DDL Quality",
                "description": "Executable SQL with valid PK/FK constraints.",
                "clo_code": "CLO-2",
                "max_marks": 10,
                "levels": {"excellent": "Clean DDL", "good": "Minor typo", "satisfactory": "Partial", "needs_improvement": "Broken"},
            },
        ],
        "instructor_notes": "CONFIDENTIAL-GRADING-SECRET: Award full credit only if lossless join is proven.",
    }

    # Create as draft
    created = client.post(f"/api/courses/{cs314_id}/assignments", json=payload, headers=instr_h)
    assert created.status_code == 201, created.text
    asg_id = created.json()["id"]
    assert created.json()["instructor_notes"].startswith("CONFIDENTIAL-GRADING-SECRET")
    assert created.json()["questions_marks_sum"] == 20

    # Student CANNOT access or download draft
    assert client.get(f"/api/assignments/{asg_id}", headers=stud_h).status_code == 403
    assert client.get(f"/api/assignments/{asg_id}/export?format=pdf", headers=stud_h).status_code == 403
    assert client.get(f"/api/assignments/{asg_id}/export?format=docx", headers=stud_h).status_code == 403

    # Publish it
    payload["status"] = "published"
    pub = client.put(f"/api/assignments/{asg_id}", json=payload, headers=instr_h)
    assert pub.status_code == 200

    # Enrolled student CAN view & download, and NEVER receives instructor_notes
    stud_detail = client.get(f"/api/assignments/{asg_id}", headers=stud_h)
    assert stud_detail.status_code == 200
    assert stud_detail.json()["instructor_notes"] is None
    assert len(stud_detail.json()["questions"]) == 2

    # Unenrolled student CANNOT access or download
    assert client.get(f"/api/assignments/{asg_id}", headers=out_h).status_code == 403
    assert client.get(f"/api/assignments/{asg_id}/export?format=pdf", headers=out_h).status_code == 403

    # Download PDF and inspect extracted text
    pdf_res = client.get(f"/api/assignments/{asg_id}/export?format=pdf", headers=stud_h)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"].startswith("application/pdf")
    pdf_doc = fitz.open(stream=pdf_res.content, filetype="pdf")
    pdf_text = "\n".join(page.get_text("text") for page in pdf_doc)
    pdf_doc.close()
    pdf_flat = " ".join(pdf_text.split())
    assert "DBMS Normalization Paper" in pdf_flat
    assert "functional dependencies" in pdf_flat
    assert "CREATE TABLE" in pdf_flat
    assert "Normalization Accuracy" in pdf_flat
    assert "CONFIDENTIAL-GRADING-SECRET" not in pdf_flat

    # Download DOCX and inspect extracted text (paragraphs + tables)
    docx_res = client.get(f"/api/assignments/{asg_id}/export?format=docx", headers=stud_h)
    assert docx_res.status_code == 200
    assert "wordprocessingml" in docx_res.headers["content-type"]
    dx = DocxDocument(io.BytesIO(docx_res.content))
    all_text_parts = [p.text for p in dx.paragraphs]
    for tbl in dx.tables:
        for row in tbl.rows:
            all_text_parts.extend(cell.text for cell in row.cells)
    docx_text = "\n".join(all_text_parts)
    assert "DBMS Normalization Paper" in docx_text
    assert "functional dependencies" in docx_text
    assert "CREATE TABLE" in docx_text
    assert "Normalization Accuracy" in docx_text
    assert "CONFIDENTIAL-GRADING-SECRET" not in docx_text


def test_mistake_tracker_updates_patterns_with_new_attempts(env):
    _, SessionLocal, _ = env
    with SessionLocal() as db:
        stud = db.query(User).filter(User.email == "student@university.edu").first()
        cs314 = db.query(Course).filter(Course.code == "CS-314").first()

        # First attempt in CLO-1 (Concept Confusion)
        db.add(
            StudentAttempt(
                course_id=cs314.id,
                student_id=stud.id,
                clo_code="CLO-1",
                source_type="practice",
                question_text="What defines 3NF?",
                student_answer="Removes repeating groups only",
                score=0.0,
                max_score=2.0,
                percentage=0.0,
                is_correct=False,
                mistake_category="Concept Confusion",
                mistake_summary="Confused 1NF with 3NF.",
            )
        )
        db.commit()
        s1 = build_mistake_summary(db, stud.id, cs314)
        assert s1["total_attempts"] == 1
        assert "CLO-1" in s1["weak_clos"]
        assert s1["recurring_mistakes"][0]["count"] == 1

        # Second repeated mistake in CLO-1 (Concept Confusion) + strong attempt in CLO-2
        db.add_all(
            [
                StudentAttempt(
                    course_id=cs314.id,
                    student_id=stud.id,
                    clo_code="CLO-1",
                    source_type="answer_evaluation",
                    question_text="Explain transitive dependency.",
                    student_answer="Same as partial dependency",
                    score=1.0,
                    max_score=5.0,
                    percentage=20.0,
                    is_correct=False,
                    mistake_category="Concept Confusion",
                    mistake_summary="Confused partial and transitive dependencies.",
                ),
                StudentAttempt(
                    course_id=cs314.id,
                    student_id=stud.id,
                    clo_code="CLO-2",
                    source_type="practice",
                    question_text="Write SELECT with WHERE.",
                    student_answer="SELECT * FROM t WHERE id=1;",
                    score=2.0,
                    max_score=2.0,
                    percentage=100.0,
                    is_correct=True,
                ),
            ]
        )
        db.commit()
        s2 = build_mistake_summary(db, stud.id, cs314)
        assert s2["total_attempts"] == 3
        assert s2["weak_clos"] == ["CLO-1"]
        assert s2["recurring_mistakes"][0]["clo_code"] == "CLO-1"
        assert s2["recurring_mistakes"][0]["category"] == "Concept Confusion"
        assert s2["recurring_mistakes"][0]["count"] == 2
