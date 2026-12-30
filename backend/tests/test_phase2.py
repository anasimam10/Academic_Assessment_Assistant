import io
import sqlite3
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.database import get_db, run_migrations
from app.core.security import hash_password
from app.main import app
from app.models import Base, Role, User
from app.seed import seed_database


def _make_pdf_bytes(pages: list[str]) -> bytes:
    doc = fitz.open()
    for content in pages:
        page = doc.new_page()
        if content:
            page.insert_text((72, 72), content)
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
def env(tmp_path: Path, monkeypatch):
    storage_dir = tmp_path / "storage"
    (storage_dir / "uploads").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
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
        # Add a second instructor and second student for cross-user authorization tests
        instructor_role = db.query(Role).filter(Role.name == "INSTRUCTOR").first()
        student_role = db.query(Role).filter(Role.name == "STUDENT").first()
        db.add(
            User(
                full_name="Dr. Second Instructor",
                email="other.instructor@university.edu",
                password_hash=hash_password("OtherInstr123!"),
                role_id=instructor_role.id,
                is_active=True,
            )
        )
        db.add(
            User(
                full_name="Sara Ahmed",
                email="sara@university.edu",
                password_hash=hash_password("SaraPass123!"),
                role_id=student_role.id,
                is_active=True,
            )
        )
        db.commit()

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal, storage_dir
    app.dependency_overrides.clear()
    engine.dispose()
    get_settings.cache_clear()


def _login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def test_forward_compatible_sqlite_migration(tmp_path: Path):
    db_file = tmp_path / "phase1_legacy.db"
    con = sqlite3.connect(db_file)
    con.executescript(
        """
        CREATE TABLE courses (
            id INTEGER PRIMARY KEY,
            code VARCHAR(32) UNIQUE NOT NULL,
            title VARCHAR(180) NOT NULL,
            instructor_id INTEGER NOT NULL
        );
        INSERT INTO courses (id, code, title, instructor_id)
        VALUES (1, 'CS-101', 'Intro to CS', 1);
        CREATE TABLE clos (
            id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            code VARCHAR(32) NOT NULL,
            description TEXT NOT NULL
        );
        CREATE TABLE course_enrollments (
            id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL
        );
        CREATE TABLE academic_documents (
            id INTEGER PRIMARY KEY,
            course_id INTEGER NOT NULL,
            uploaded_by_id INTEGER NOT NULL,
            title VARCHAR(200) NOT NULL,
            document_type VARCHAR(64) NOT NULL,
            file_name VARCHAR(255) NOT NULL,
            file_path VARCHAR(500) NOT NULL
        );
        """
    )
    con.commit()
    con.close()

    engine = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    run_migrations(engine)
    # Run twice to confirm idempotency
    run_migrations(engine)

    con = sqlite3.connect(db_file)
    course_cols = {r[1] for r in con.execute("PRAGMA table_info(courses)").fetchall()}
    assert {"department", "academic_year", "status"}.issubset(course_cols)
    row = con.execute("SELECT code, status FROM courses WHERE id=1").fetchone()
    assert row == ("CS-101", "active")

    clo_cols = {r[1] for r in con.execute("PRAGMA table_info(clos)").fetchall()}
    assert "topic_references" in clo_cols

    enr_cols = {r[1] for r in con.execute("PRAGMA table_info(course_enrollments)").fetchall()}
    assert "status" in enr_cols

    doc_cols = {r[1] for r in con.execute("PRAGMA table_info(academic_documents)").fetchall()}
    assert {
        "extraction_status",
        "extraction_error",
        "extracted_text",
        "extracted_content_json",
        "updated_at",
    }.issubset(doc_cols)
    con.close()
    engine.dispose()


def test_course_crud_and_permissions(env):
    client, _, _ = env
    instr_headers = _login_headers(client, "instructor@university.edu", "Instructor123!")
    other_instr_headers = _login_headers(client, "other.instructor@university.edu", "OtherInstr123!")
    stud_headers = _login_headers(client, "student@university.edu", "Student123!")

    # Student cannot create a course
    assert (
        client.post(
            "/api/courses",
            json={"code": "CSC999", "title": "Unauthorized"},
            headers=stud_headers,
        ).status_code
        == 403
    )

    # Create course
    create_res = client.post(
        "/api/courses",
        json={
            "code": "csc401",
            "title": "Compiler Construction",
            "description": "Lexical analysis, parsing, and code generation.",
            "department": "Computer Science",
            "semester": "Spring 2027",
            "academic_year": "2026-2027",
        },
        headers=instr_headers,
    )
    assert create_res.status_code == 201
    course = create_res.json()
    course_id = course["id"]
    assert course["code"] == "CSC401"
    assert course["status"] == "active"

    # Duplicate code rejected
    dup_res = client.post(
        "/api/courses",
        json={"code": "CSC401", "title": "Duplicate"},
        headers=instr_headers,
    )
    assert dup_res.status_code == 409

    # Other instructor cannot read/edit/archive
    assert client.get(f"/api/courses/{course_id}", headers=other_instr_headers).status_code == 403
    assert (
        client.put(
            f"/api/courses/{course_id}",
            json={"title": "Hijacked"},
            headers=other_instr_headers,
        ).status_code
        == 403
    )

    # Update course
    upd_res = client.put(
        f"/api/courses/{course_id}",
        json={"title": "Compiler Design & Construction", "department": "Software Engineering"},
        headers=instr_headers,
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["title"] == "Compiler Design & Construction"
    assert upd_res.json()["department"] == "Software Engineering"

    # Archive course
    arch_res = client.post(f"/api/courses/{course_id}/archive", headers=instr_headers)
    assert arch_res.status_code == 200
    assert arch_res.json()["status"] == "archived"

    # include_archived=false hides archived courses
    active_list = client.get("/api/courses?include_archived=false", headers=instr_headers).json()
    assert all(c["id"] != course_id for c in active_list)


def test_clo_crud_and_duplicate_protection(env):
    client, _, _ = env
    instr_headers = _login_headers(client, "instructor@university.edu", "Instructor123!")
    stud_headers = _login_headers(client, "student@university.edu", "Student123!")

    course_id = client.post(
        "/api/courses",
        json={"code": "CSC301", "title": "Database Systems"},
        headers=instr_headers,
    ).json()["id"]

    # Create CLO
    c1 = client.post(
        f"/api/courses/{course_id}/clos",
        json={
            "code": "clo-1",
            "description": "Understand fundamental database concepts.",
            "topic_references": "Unit 1: DBMS Architecture",
            "bloom_level": "Understand",
        },
        headers=instr_headers,
    )
    assert c1.status_code == 201
    clo_id = c1.json()["id"]
    assert c1.json()["code"] == "CLO-1"

    # Duplicate CLO in same course rejected
    dup = client.post(
        f"/api/courses/{course_id}/clos",
        json={"code": "CLO-1", "description": "Duplicate outcome"},
        headers=instr_headers,
    )
    assert dup.status_code == 409

    # Student cannot create/edit/delete CLOs
    assert (
        client.post(
            f"/api/courses/{course_id}/clos",
            json={"code": "CLO-2", "description": "Student attempt"},
            headers=stud_headers,
        ).status_code
        == 403
    )

    # Update CLO
    upd = client.put(
        f"/api/courses/{course_id}/clos/{clo_id}",
        json={
            "description": "Explain relational database architecture and schema design.",
            "topic_references": "Unit 1 & Unit 2",
            "bloom_level": "Apply",
        },
        headers=instr_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["bloom_level"] == "Apply"
    assert upd.json()["topic_references"] == "Unit 1 & Unit 2"

    # Invalid source_document_id rejected
    bad_src = client.put(
        f"/api/courses/{course_id}/clos/{clo_id}",
        json={"source_document_id": 99999},
        headers=instr_headers,
    )
    assert bad_src.status_code == 400

    # Delete CLO
    assert client.delete(f"/api/courses/{course_id}/clos/{clo_id}", headers=instr_headers).status_code == 204
    assert client.get(f"/api/courses/{course_id}/clos", headers=instr_headers).json() == []


def test_enrollment_lifecycle_and_isolation(env):
    client, _, _ = env
    instr_headers = _login_headers(client, "instructor@university.edu", "Instructor123!")
    sara_headers = _login_headers(client, "sara@university.edu", "SaraPass123!")

    course_id = client.post(
        "/api/courses",
        json={"code": "CSC350", "title": "Operating Systems"},
        headers=instr_headers,
    ).json()["id"]

    # Non-existent or instructor email cannot be enrolled
    assert (
        client.post(
            f"/api/courses/{course_id}/enrollments",
            json={"email": "nobody@university.edu"},
            headers=instr_headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/courses/{course_id}/enrollments",
            json={"email": "instructor@university.edu"},
            headers=instr_headers,
        ).status_code
        == 404
    )

    # Unenrolled student cannot access course or enroll themselves
    assert client.get(f"/api/courses/{course_id}", headers=sara_headers).status_code == 403
    assert (
        client.post(
            f"/api/courses/{course_id}/enrollments",
            json={"email": "sara@university.edu"},
            headers=sara_headers,
        ).status_code
        == 403
    )

    # Enroll Sara
    enr = client.post(
        f"/api/courses/{course_id}/enrollments",
        json={"email": "sara@university.edu"},
        headers=instr_headers,
    )
    assert enr.status_code == 201
    enrollment_id = enr.json()["id"]

    # Duplicate enrollment rejected
    assert (
        client.post(
            f"/api/courses/{course_id}/enrollments",
            json={"email": "sara@university.edu"},
            headers=instr_headers,
        ).status_code
        == 409
    )

    # Student can see ONLY their own enrolled courses, not enrollment management list
    sara_courses = client.get("/api/courses", headers=sara_headers).json()
    assert [c["code"] for c in sara_courses] == ["CSC350"]
    assert client.get(f"/api/courses/{course_id}/enrollments", headers=sara_headers).status_code == 403

    # Remove enrollment
    assert (
        client.delete(
            f"/api/courses/{course_id}/enrollments/{enrollment_id}",
            headers=instr_headers,
        ).status_code
        == 204
    )
    assert client.get(f"/api/courses/{course_id}", headers=sara_headers).status_code == 403


def test_pdf_and_docx_upload_extraction_security_and_cleanup(env):
    client, _, storage_dir = env
    instr_headers = _login_headers(client, "instructor@university.edu", "Instructor123!")
    other_instr_headers = _login_headers(client, "other.instructor@university.edu", "OtherInstr123!")
    ali_headers = _login_headers(client, "student@university.edu", "Student123!")
    sara_headers = _login_headers(client, "sara@university.edu", "SaraPass123!")

    # CS-301 already has Ali enrolled; Sara is NOT enrolled
    courses = client.get("/api/courses", headers=instr_headers).json()
    cs301_id = next(c["id"] for c in courses if c["code"] == "CS-301")

    # 1. PDF upload (student-visible, 2 pages)
    pdf_bytes = _make_pdf_bytes(
        [
            "Week 1: Software Requirements Engineering and Elicitation.",
            "Week 2: Software Architecture and Design Patterns.",
        ]
    )
    up_pdf = client.post(
        f"/api/courses/{cs301_id}/documents",
        data={
            "title": "SE Lecture Notes Week 1-2",
            "document_type": "lecture_notes",
            "visibility": "course_members",
            "clo_reference": "CLO-1, CLO-2",
        },
        files={"file": ("../evil/week1_2_notes.pdf", pdf_bytes, "application/pdf")},
        headers=instr_headers,
    )
    assert up_pdf.status_code == 201, up_pdf.text
    pdf_body = up_pdf.json()
    assert pdf_body["message"] == "Document uploaded successfully."
    assert pdf_body["extraction_message"] == "Text extraction completed."
    pdf_doc = pdf_body["document"]
    pdf_id = pdf_doc["id"]
    assert pdf_doc["page_count"] == 2
    assert pdf_doc["file_name"] == "week1_2_notes.pdf"
    assert pdf_doc["extraction_status"] == "completed"
    assert pdf_doc["is_indexed"] is False
    assert "file_path" not in pdf_doc

    # Detail contains page-preserving structured content
    pdf_detail = client.get(f"/api/documents/{pdf_id}", headers=instr_headers).json()
    assert pdf_detail["extracted_content"]["format"] == "pdf"
    assert len(pdf_detail["extracted_content"]["pages"]) == 2
    assert pdf_detail["extracted_content"]["pages"][0]["page_number"] == 1
    assert "Requirements Engineering" in pdf_detail["extracted_content"]["pages"][0]["text"]
    assert "Architecture" in pdf_detail["extracted_content"]["pages"][1]["text"]

    # 2. DOCX upload (instructor-only, paragraph + table in order)
    docx_bytes = _make_docx_bytes(
        paragraphs=[
            "Final Exam Marking Guide",
            "Use this rubric carefully when grading essays.",
        ],
        table_rows=[
            ["Criterion", "Marks"],
            ["Correctness", "10"],
            ["Clarity", "5"],
        ],
    )
    up_docx = client.post(
        f"/api/courses/{cs301_id}/documents",
        data={
            "title": "Internal Marking Guide",
            "document_type": "marking_scheme",
            "visibility": "instructor_only",
        },
        files={
            "file": (
                "marking_guide.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=instr_headers,
    )
    assert up_docx.status_code == 201, up_docx.text
    docx_doc = up_docx.json()["document"]
    docx_id = docx_doc["id"]
    assert docx_doc["page_count"] is None  # No fabricated page count for DOCX
    docx_detail = client.get(f"/api/documents/{docx_id}", headers=instr_headers).json()
    blocks = docx_detail["extracted_content"]["blocks"]
    assert blocks[0]["type"] == "paragraph"
    assert blocks[1]["type"] == "table"
    assert "Correctness | 10" in blocks[1]["text"]
    assert blocks[2]["type"] == "paragraph"

    # 3. Access control checks
    ali_docs = client.get(f"/api/courses/{cs301_id}/documents", headers=ali_headers).json()
    ali_doc_ids = [d["id"] for d in ali_docs]
    assert pdf_id in ali_doc_ids
    assert docx_id not in ali_doc_ids  # instructor-only hidden

    assert client.get(f"/api/documents/{docx_id}", headers=ali_headers).status_code == 403
    assert client.get(f"/api/documents/{docx_id}/download", headers=ali_headers).status_code == 403
    assert client.get(f"/api/documents/{pdf_id}", headers=sara_headers).status_code == 403
    assert client.get(f"/api/documents/{pdf_id}", headers=other_instr_headers).status_code == 403
    assert client.delete(f"/api/documents/{pdf_id}", headers=ali_headers).status_code == 403

    # Authorized student download works
    dl = client.get(f"/api/documents/{pdf_id}/download", headers=ali_headers)
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF-")

    # 4. File validation & cleanup (no leftover files!)
    uploads_dir = storage_dir / "uploads"
    before_files = set(uploads_dir.iterdir())

    # Unsupported extension
    assert (
        client.post(
            f"/api/courses/{cs301_id}/documents",
            data={"title": "Bad Txt", "document_type": "lecture_notes", "visibility": "course_members"},
            files={"file": ("notes.txt", b"hello world", "text/plain")},
            headers=instr_headers,
        ).status_code
        == 400
    )

    # Spoofed PDF content
    assert (
        client.post(
            f"/api/courses/{cs301_id}/documents",
            data={"title": "Spoof PDF", "document_type": "lecture_notes", "visibility": "course_members"},
            files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
            headers=instr_headers,
        ).status_code
        == 400
    )

    # Empty file
    assert (
        client.post(
            f"/api/courses/{cs301_id}/documents",
            data={"title": "Empty PDF", "document_type": "lecture_notes", "visibility": "course_members"},
            files={"file": ("empty.pdf", b"", "application/pdf")},
            headers=instr_headers,
        ).status_code
        == 400
    )

    # Blank (no extractable text) PDF -> 422
    blank_pdf = _make_pdf_bytes([""])
    assert (
        client.post(
            f"/api/courses/{cs301_id}/documents",
            data={"title": "Blank PDF", "document_type": "lecture_notes", "visibility": "course_members"},
            files={"file": ("blank.pdf", blank_pdf, "application/pdf")},
            headers=instr_headers,
        ).status_code
        == 422
    )

    # Oversized file (> 15 MB) -> 413
    oversized = b"%PDF-" + (b"0" * (15 * 1024 * 1024 + 10))
    assert (
        client.post(
            f"/api/courses/{cs301_id}/documents",
            data={"title": "Too Big", "document_type": "lecture_notes", "visibility": "course_members"},
            files={"file": ("huge.pdf", oversized, "application/pdf")},
            headers=instr_headers,
        ).status_code
        == 413
    )

    assert set(uploads_dir.iterdir()) == before_files  # Zero orphaned files!

    # 5. Owner deletes document -> DB record and physical file removed
    assert len(before_files) == 2
    assert client.delete(f"/api/documents/{pdf_id}", headers=instr_headers).status_code == 204
    assert len(list(uploads_dir.iterdir())) == 1
    assert client.get(f"/api/documents/{pdf_id}", headers=instr_headers).status_code == 404
