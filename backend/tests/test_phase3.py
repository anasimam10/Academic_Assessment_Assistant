import io
from pathlib import Path

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_password
from app.main import app
from app.models import AcademicDocument, Base, Course, CourseEnrollment, Role, User
from app.rag.chunking import chunk_academic_document
from app.rag.vector_store import _STORE_CACHE
from app.seed import seed_database


def _make_pdf_bytes(pages: list[str]) -> bytes:
    doc = fitz.open()
    for content in pages:
        page = doc.new_page()
        page.insert_text((60, 72), content)
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes(paragraphs: list[str], table_rows: list[list[str]] | None = None) -> bytes:
    doc = DocxDocument()
    for idx, text in enumerate(paragraphs):
        doc.add_paragraph(text)
        if idx == 0 and table_rows:
            table = doc.add_table(rows=len(table_rows), cols=len(table_rows[0]))
            for r_idx, row in enumerate(table_rows):
                for c_idx, cell_text in enumerate(row):
                    table.cell(r_idx, c_idx).text = cell_text
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture()
def rag_env(tmp_path: Path, monkeypatch):
    storage_dir = tmp_path / "storage"
    (storage_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (storage_dir / "chroma").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("CHROMA_COLLECTION_NAME", f"test_rag_{tmp_path.name}")
    get_settings.cache_clear()
    _STORE_CACHE.clear()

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
        student_role = db.query(Role).filter(Role.name == "STUDENT").first()
        second_instructor = User(
            full_name="Dr. Network Prof",
            email="net.prof@university.edu",
            password_hash=hash_password("NetProf123!"),
            role_id=instructor_role.id,
            is_active=True,
        )
        second_student = User(
            full_name="Sara Ahmed",
            email="sara@university.edu",
            password_hash=hash_password("SaraPass123!"),
            role_id=student_role.id,
            is_active=True,
        )
        db.add_all([second_instructor, second_student])
        db.flush()

        # Course taught by a different instructor (not enrolled by Ali)
        net_course = Course(
            code="CS-405",
            title="Computer Networks",
            department="Computer Science",
            semester="Fall 2026",
            academic_year="2026-2027",
            status="active",
            instructor_id=second_instructor.id,
        )
        db.add(net_course)
        db.flush()
        db.add(CourseEnrollment(course_id=net_course.id, student_id=second_student.id, status="active"))
        db.commit()

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal, storage_dir
    app.dependency_overrides.clear()
    _STORE_CACHE.clear()
    engine.dispose()
    get_settings.cache_clear()


def _login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def test_chunking_preserves_pdf_pages_and_docx_blocks():
    # PDF doc preserves exact page_number per chunk and never merges across pages
    pdf_doc = AcademicDocument(
        id=10,
        course_id=1,
        uploaded_by_id=1,
        title="DBMS Guide",
        document_type="lecture_notes",
        file_name="dbms.pdf",
        file_path="uploads/dbms.pdf",
        visibility="course_members",
        clo_reference="CLO-1, CLO-2",
        extraction_status="completed",
        extracted_text="placeholder",
        extracted_content_json=(
            '{"format":"pdf","page_count":2,"pages":['
            '{"page_number":1,"text":"' + ("SQL SELECT queries filter rows. " * 20) + '"},'
            '{"page_number":2,"text":"BCNF removes transitive and partial dependencies."}'
            ']}'
        ),
    )
    pdf_chunks = chunk_academic_document(pdf_doc, "CS-314", chunk_size=300, chunk_overlap=50)
    assert len(pdf_chunks) >= 3
    assert pdf_chunks[0].metadata["page_number"] == 1
    assert pdf_chunks[-1].metadata["page_number"] == 2
    assert "BCNF" in pdf_chunks[-1].text
    assert pdf_chunks[-1].metadata["clo_reference"] == "CLO-1, CLO-2"

    # DOCX doc preserves block order/type and NEVER fabricates page_number
    docx_doc = AcademicDocument(
        id=11,
        course_id=1,
        uploaded_by_id=1,
        title="Grading Rubric",
        document_type="assignment_rubric",
        file_name="rubric.docx",
        file_path="uploads/rubric.docx",
        visibility="instructor_only",
        extraction_status="completed",
        extracted_text="placeholder",
        extracted_content_json=(
            '{"format":"docx","page_count":null,"blocks":['
            '{"order":1,"type":"paragraph","text":"Assignment 1 rubric overview."},'
            '{"order":2,"type":"table","text":"Criterion | Weight\\nNormalization | 40%"}'
            ']}'
        ),
    )
    docx_chunks = chunk_academic_document(docx_doc, "CS-314", chunk_size=500, chunk_overlap=80)
    assert len(docx_chunks) == 1
    assert "page_number" not in docx_chunks[0].metadata
    assert docx_chunks[0].metadata["block_order_start"] == 1
    assert docx_chunks[0].metadata["block_order_end"] == 2
    assert docx_chunks[0].metadata["block_types"] == "paragraph,table"


def test_real_sentence_transformers_chromadb_rag_end_to_end(rag_env):
    client, _, _ = rag_env

    dr_ayesha = _login_headers(client, "instructor@university.edu", "Instructor123!")
    dr_net = _login_headers(client, "net.prof@university.edu", "NetProf123!")
    ali = _login_headers(client, "student@university.edu", "Student123!")
    sara = _login_headers(client, "sara@university.edu", "SaraPass123!")

    # Locate course IDs
    ayesha_courses = client.get("/api/courses", headers=dr_ayesha).json()
    cs314_id = next(c["id"] for c in ayesha_courses if c["code"] == "CS-314")
    net_courses = client.get("/api/courses", headers=dr_net).json()
    cs405_id = next(c["id"] for c in net_courses if c["code"] == "CS-405")

    # 1. Upload student-visible multi-page PDF to CS-314 (DBMS)
    dbms_pdf = _make_pdf_bytes(
        [
            "Entity-Relationship Diagrams model entities, attributes, and cardinality constraints between tables.",
            "Database Normalization progresses from First Normal Form to Third Normal Form and Boyce-Codd Normal Form (BCNF) to eliminate update anomalies.",
            "ACID Transactions guarantee Atomicity, Consistency, Isolation, and Durability during concurrent execution.",
        ]
    )
    r1 = client.post(
        f"/api/courses/{cs314_id}/documents",
        data={
            "title": "DBMS Core Concepts",
            "document_type": "lecture_notes",
            "visibility": "course_members",
            "clo_reference": "CLO-1, CLO-2",
        },
        files={"file": ("dbms_core.pdf", dbms_pdf, "application/pdf")},
        headers=dr_ayesha,
    )
    assert r1.status_code == 201, r1.text
    dbms_pdf_id = r1.json()["document"]["id"]
    assert r1.json()["document"]["is_indexed"] is False

    # 2. Upload instructor-only DOCX to CS-314 (must NOT leak to students!)
    secret_docx = _make_docx_bytes(
        paragraphs=[
            "Confidential Midterm Marking Key for CS-314.",
            "Deduct marks if the candidate fails to identify transitive dependencies.",
        ],
        table_rows=[
            ["Question", "Answer Hint", "Marks"],
            ["Q1", "Explain BCNF decomposition", "15"],
            ["Q2", "Two-phase locking protocol", "10"],
        ],
    )
    r2 = client.post(
        f"/api/courses/{cs314_id}/documents",
        data={
            "title": "Midterm Secret Marking Key",
            "document_type": "marking_scheme",
            "visibility": "instructor_only",
            "clo_reference": "CLO-2",
        },
        files={
            "file": (
                "midterm_key.docx",
                secret_docx,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=dr_ayesha,
    )
    assert r2.status_code == 201, r2.text
    secret_docx_id = r2.json()["document"]["id"]

    # 3. Upload student-visible PDF to CS-405 (Computer Networks — Ali is NOT enrolled)
    net_pdf = _make_pdf_bytes(
        [
            "TCP uses a three-way handshake consisting of SYN, SYN-ACK, and ACK packets to establish reliable connections.",
        ]
    )
    r3 = client.post(
        f"/api/courses/{cs405_id}/documents",
        data={
            "title": "Transport Layer Notes",
            "document_type": "lecture_notes",
            "visibility": "course_members",
            "clo_reference": "CLO-1",
        },
        files={"file": ("tcp_notes.pdf", net_pdf, "application/pdf")},
        headers=dr_net,
    )
    assert r3.status_code == 201, r3.text
    net_pdf_id = r3.json()["document"]["id"]

    # 4. Students cannot trigger indexing
    assert client.post(f"/api/documents/{dbms_pdf_id}/rag/index", headers=ali).status_code == 403
    assert client.post(f"/api/courses/{cs314_id}/rag/index", headers=ali).status_code == 403
    # Instructor cannot index another instructor's course
    assert client.post(f"/api/courses/{cs405_id}/rag/index", headers=dr_ayesha).status_code == 403

    # 5. Index courses with real Sentence Transformers + ChromaDB
    idx_314 = client.post(f"/api/courses/{cs314_id}/rag/index", headers=dr_ayesha)
    assert idx_314.status_code == 200, idx_314.text
    assert idx_314.json()["indexed_count"] == 2
    assert idx_314.json()["total_chunks_added"] >= 4  # 3 PDF pages + >=1 DOCX block chunk

    idx_405 = client.post(f"/api/courses/{cs405_id}/rag/index", headers=dr_net)
    assert idx_405.status_code == 200, idx_405.text
    assert idx_405.json()["indexed_count"] == 1

    # Re-indexing same document replaces vectors without duplicating chunk count
    status_before = client.get("/api/rag/status", headers=dr_ayesha).json()
    reidx = client.post(f"/api/documents/{dbms_pdf_id}/rag/index", headers=dr_ayesha)
    assert reidx.status_code == 200
    assert reidx.json()["is_indexed"] is True
    status_after = client.get("/api/rag/status", headers=dr_ayesha).json()
    assert status_after["total_chunks_in_store"] == status_before["total_chunks_in_store"]

    # 6. Retrieval accuracy & PDF page citation verification (Student Ali in CS-314)
    ali_search = client.post(
        "/api/rag/search",
        json={"query": "How do ACID transactions keep concurrent database execution reliable?", "top_k": 3},
        headers=ali,
    )
    assert ali_search.status_code == 200, ali_search.text
    ali_hits = ali_search.json()["results"]
    assert len(ali_hits) >= 1
    top = ali_hits[0]
    assert top["document_id"] == dbms_pdf_id
    assert top["source_format"] == "pdf"
    assert top["page_number"] == 3
    assert "(Page 3)" in top["citation"]
    assert "ACID" in top["text"]
    assert top["similarity_score"] > 0.35

    # 7. Access control: student NEVER receives instructor-only DOCX or unenrolled CS-405 PDF
    ali_secret = client.post(
        "/api/rag/search",
        json={"query": "confidential midterm marking key deduct marks two-phase locking", "top_k": 5},
        headers=ali,
    )
    assert ali_secret.status_code == 200
    assert all(item["document_id"] != secret_docx_id for item in ali_secret.json()["results"])
    assert all(item["document_id"] != net_pdf_id for item in ali_secret.json()["results"])

    # Explicit cross-course search denied with 403
    assert (
        client.post(
            "/api/rag/search",
            json={"query": "TCP handshake", "course_id": cs405_id},
            headers=ali,
        ).status_code
        == 403
    )

    # 8. Instructor CAN retrieve confidential DOCX with exact DOCX block citation (page_number=None)
    instr_secret = client.post(
        "/api/rag/search",
        json={"query": "two-phase locking protocol marking key", "course_id": cs314_id, "top_k": 3},
        headers=dr_ayesha,
    )
    assert instr_secret.status_code == 200
    hits = instr_secret.json()["results"]
    assert len(hits) >= 1
    docx_hit = hits[0]
    assert docx_hit["document_id"] == secret_docx_id
    assert docx_hit["source_format"] == "docx"
    assert docx_hit["page_number"] is None  # Never fabricated for DOCX!
    assert docx_hit["block_order_start"] is not None
    assert "Block" in docx_hit["citation"]
    assert "Two-phase locking" in docx_hit["text"]

    # 9. Sara (enrolled in CS-405 only) retrieves TCP handshake from CS-405, never CS-314
    sara_search = client.post(
        "/api/rag/search",
        json={"query": "TCP three-way handshake SYN ACK", "top_k": 3},
        headers=sara,
    )
    assert sara_search.status_code == 200
    sara_hits = sara_search.json()["results"]
    assert len(sara_hits) == 1
    assert sara_hits[0]["document_id"] == net_pdf_id
    assert sara_hits[0]["page_number"] == 1

    # 10. Deleting a document cleans up ChromaDB vectors so it can never be retrieved again
    assert client.delete(f"/api/documents/{secret_docx_id}", headers=dr_ayesha).status_code == 204
    after_del = client.post(
        "/api/rag/search",
        json={"query": "confidential midterm marking key", "course_id": cs314_id, "top_k": 5},
        headers=dr_ayesha,
    )
    assert after_del.status_code == 200
    assert all(item["document_id"] != secret_docx_id for item in after_del.json()["results"])
