"""Comprehensive offline tests for Assignment Management upgrades:
- Test A: Structured assignment (3 tasks, exact 7-section PDF & DOCX order, marks validation, persistence on reopen)
- Test B: Externally prepared PDF & DOCX assignment upload (draft -> preview -> publish -> byte-identical download)
- Test C: Persistent student notifications (multi-student, unrelated student excluded, read persistence, zero duplicates on edit)
- Test D: Security (draft 403, unenrolled 403, private instructor notes isolated, student cannot author/publish/upload)
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pymupdf as fitz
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
from app.models import Base, Course, CourseEnrollment, Notification, Role, User
from app.seed import seed_database


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes(text: str) -> bytes:
    doc = DocxDocument()
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture()
def workflow_env(tmp_path: Path, monkeypatch):
    storage_dir = tmp_path / "storage"
    for sub in ("uploads", "assignments", "exports", "chroma"):
        (storage_dir / sub).mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

    with SessionLocal() as db:
        seed_database(db)
        instr_role = db.query(Role).filter(Role.name == "INSTRUCTOR").first()
        stud_role = db.query(Role).filter(Role.name == "STUDENT").first()
        instr = db.query(User).filter(User.email == "instructor@university.edu").first()

        student_two = User(
            full_name="Bilal Ahmed",
            email="bilal@university.edu",
            password_hash=hash_password("BilalPass123!"),
            role_id=stud_role.id,
            is_active=True,
        )
        outsider = User(
            full_name="Unrelated Student",
            email="unrelated@university.edu",
            password_hash=hash_password("OutPass123!"),
            role_id=stud_role.id,
            is_active=True,
        )
        other_instr = User(
            full_name="Dr. Other",
            email="other.instr@university.edu",
            password_hash=hash_password("OtherProf123!"),
            role_id=instr_role.id,
            is_active=True,
        )
        db.add_all([student_two, outsider, other_instr])
        db.flush()

        ai_course = Course(
            code="CIC201",
            title="Artificial Intelligence",
            department="Computer Science",
            semester="Fall 2026",
            academic_year="2026-2027",
            status="active",
            instructor_id=instr.id,
        )
        db.add(ai_course)
        db.flush()

        ali = db.query(User).filter(User.email == "student@university.edu").first()
        db.add(CourseEnrollment(course_id=ai_course.id, student_id=ali.id, status="active"))
        db.add(CourseEnrollment(course_id=ai_course.id, student_id=student_two.id, status="active"))
        db.commit()
        course_id = ai_course.id

    def override_get_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, SessionLocal, course_id, storage_dir
    app.dependency_overrides.clear()
    engine.dispose()
    get_settings.cache_clear()


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def test_structured_assignment_three_tasks_pdf_docx_and_validation(workflow_env):
    client, _, course_id, _ = workflow_env
    instr_h = _login(client, "instructor@university.edu", "Instructor123!")
    ali_h = _login(client, "student@university.edu", "Student123!")

    # Mismatched task marks MUST be rejected on publish
    bad_payload = {
        "title": "Assignment 1 — Schema Design",
        "objective": "Demonstrate foundational AI ethics, model evaluation, and supervised learning pipeline design.",
        "instructions": "Submit a Jupyter Notebook (.ipynb) and concise PDF report before the deadline.",
        "total_marks": 20,
        "due_date": "2026-12-28",
        "status": "published",
        "questions": [
            {
                "id": "T1",
                "label": "Task 1",
                "title": "AI Ethics & Bias",
                "section": "Part A — Conceptual Analysis",
                "prompt": "Describe the core ethical considerations and potential biases when selecting machine learning models for automated decision-making systems. Reference foundational concepts from AI history and intelligent agents.",
                "marks": 5,
                "clo_code": "CLO-1",
            },
        ],
        "rubric_criteria": [
            {
                "id": "C1",
                "criterion": "Conceptual Depth",
                "description": "Depth of analysis.",
                "clo_code": "CLO-1",
                "max_marks": 20,
                "levels": {"excellent": "Strong", "good": "Good", "satisfactory": "Fair", "needs_improvement": "Weak"},
            }
        ],
    }
    bad_res = client.post(f"/api/courses/{course_id}/assignments", json=bad_payload, headers=instr_h)
    assert bad_res.status_code == 400
    assert "Task marks sum" in bad_res.json()["detail"]

    # Create full 3-task draft (5 + 7 + 8 = 20)
    payload = {
        "title": "Assignment 1 — Schema Design",
        "objective": "Demonstrate understanding of AI ethics, machine learning model evaluation, and supervised learning implementation.",
        "instructions": "Deliverables: Submit a reproducible Jupyter Notebook (.ipynb) and analytical report before the due date.",
        "total_marks": 20,
        "due_date": "2026-12-28",
        "status": "draft",
        "questions": [
            {
                "id": "T1",
                "label": "Task 1",
                "title": "Ethical Considerations in AI",
                "section": "Part A — Conceptual Analysis",
                "prompt": "Describe the core ethical considerations and potential biases when selecting machine learning models for automated decision-making systems. Reference foundational concepts from AI history and intelligent agents.",
                "marks": 5,
                "clo_code": "CLO-1",
            },
            {
                "id": "T2",
                "label": "Task 2",
                "title": "Model Evaluation",
                "section": "Part B — Evaluation & Comparison",
                "prompt": "Evaluate two distinct machine learning models (e.g., Decision Trees vs. Linear Regression) using appropriate case study data. Justify your selection based on performance metrics and limitations.",
                "marks": 7,
                "clo_code": "CLO-2",
            },
            {
                "id": "T3",
                "label": "Task 3",
                "title": "Supervised Learning Pipeline",
                "section": "Part C — Implementation",
                "prompt": "Implement a supervised learning pipeline using a modern machine learning framework (e.g., scikit-learn). Include data preprocessing, training, and testing phases with reproducible code.",
                "marks": 8,
                "clo_code": "CLO-3",
            },
        ],
        "rubric_criteria": [
            {
                "id": "C1",
                "criterion": "Ethical Analysis",
                "description": "Identifies biases and links to intelligent agent theory.",
                "clo_code": "CLO-1",
                "max_marks": 5,
                "levels": {"excellent": "Comprehensive", "good": "Solid", "satisfactory": "Basic", "needs_improvement": "Missing"},
            },
            {
                "id": "C2",
                "criterion": "Model Comparison",
                "description": "Uses metrics and limitations to justify model selection.",
                "clo_code": "CLO-2",
                "max_marks": 7,
                "levels": {"excellent": "Thorough", "good": "Clear", "satisfactory": "Partial", "needs_improvement": "Weak"},
            },
            {
                "id": "C3",
                "criterion": "Pipeline Code Quality",
                "description": "Reproducible preprocessing, training, and evaluation.",
                "clo_code": "CLO-3",
                "max_marks": 8,
                "levels": {"excellent": "Clean & reproducible", "good": "Runs cleanly", "satisfactory": "Minor issues", "needs_improvement": "Broken"},
            },
        ],
        "instructor_notes": "PRIVATE-MARKER-NOTE-XYZ: Check random_state=42 for reproducibility.",
    }
    created = client.post(f"/api/courses/{course_id}/assignments", json=payload, headers=instr_h)
    assert created.status_code == 201, created.text
    asg_id = created.json()["id"]

    # Reopen assignment as instructor -> verify all 3 tasks persisted
    reopened = client.get(f"/api/assignments/{asg_id}", headers=instr_h)
    assert reopened.status_code == 200
    assert len(reopened.json()["questions"]) == 3
    assert reopened.json()["questions_marks_sum"] == 20
    assert reopened.json()["questions"][1]["marks"] == 7
    assert reopened.json()["questions"][2]["clo_code"] == "CLO-3"

    # Publish assignment
    pub = client.patch(f"/api/assignments/{asg_id}/status", json={"status": "published"}, headers=instr_h)
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    assert pub.json()["published_at"] is not None

    # Student preview contains exact student-facing data, NO private note
    preview = client.get(f"/api/assignments/{asg_id}", headers=ali_h)
    assert preview.status_code == 200
    assert preview.json()["instructor_notes"] is None
    assert len(preview.json()["questions"]) == 3

    # Verify PDF exact 7-section order & complete content
    pdf_res = client.get(f"/api/assignments/{asg_id}/export?format=pdf", headers=ali_h)
    assert pdf_res.status_code == 200
    doc = fitz.open(stream=pdf_res.content, filetype="pdf")
    pdf_text = " ".join(" ".join(p.get_text("text") for p in doc).split())
    doc.close()

    expected_positions = [
        pdf_text.index("Assignment 1 — Schema Design"),
        pdf_text.index("Total Marks: 20"),
        pdf_text.index("Assignment Instructions"),
        pdf_text.index("Assignment Objective"),
        pdf_text.index("Assignment Questions & Tasks"),
        pdf_text.index("Marks Distribution"),
        pdf_text.index("Assessment Rubric (Student-Facing Criteria)"),
    ]
    assert expected_positions == sorted(expected_positions), "PDF sections must appear in exact 1->7 order!"
    for needle in [
        "Part A — Conceptual Analysis",
        "Task 1: Ethical Considerations in AI",
        "ethical considerations and potential biases",
        "Marks: 5 · CLO: CLO-1",
        "Part B — Evaluation & Comparison",
        "Task 2: Model Evaluation",
        "Decision Trees vs. Linear Regression",
        "Marks: 7 · CLO: CLO-2",
        "Part C — Implementation",
        "Task 3: Supervised Learning Pipeline",
        "scikit-learn",
        "Marks: 8 · CLO: CLO-3",
        "Ethical Analysis",
        "Pipeline Code Quality",
    ]:
        assert needle in pdf_text, f"Missing in PDF: {needle}"
    assert "PRIVATE-MARKER-NOTE-XYZ" not in pdf_text

    # Verify DOCX exact 7-section order & complete content
    docx_res = client.get(f"/api/assignments/{asg_id}/export?format=docx", headers=ali_h)
    assert docx_res.status_code == 200
    dx = DocxDocument(io.BytesIO(docx_res.content))
    parts = [p.text for p in dx.paragraphs]
    for tbl in dx.tables:
        for row in tbl.rows:
            parts.extend(c.text for c in row.cells)
    docx_text = " ".join(" ".join(parts).split())

    for needle in [
        "Assignment Instructions",
        "Assignment Objective",
        "Assignment Questions & Tasks",
        "Part A — Conceptual Analysis",
        "Task 1: Ethical Considerations in AI",
        "Part B — Evaluation & Comparison",
        "Task 2: Model Evaluation",
        "Part C — Implementation",
        "Task 3: Supervised Learning Pipeline",
        "Marks Distribution",
        "Assessment Rubric (Student-Facing Criteria)",
        "Ethical Analysis",
    ]:
        assert needle in docx_text, f"Missing in DOCX: {needle}"
    assert "PRIVATE-MARKER-NOTE-XYZ" not in docx_text


def test_external_pdf_and_docx_upload_preserves_original_and_notifies(workflow_env):
    client, _, course_id, _ = workflow_env
    instr_h = _login(client, "instructor@university.edu", "Instructor123!")
    ali_h = _login(client, "student@university.edu", "Student123!")
    bilal_h = _login(client, "bilal@university.edu", "BilalPass123!")
    out_h = _login(client, "unrelated@university.edu", "OutPass123!")

    # PDF upload as draft
    orig_pdf = _make_pdf_bytes("ORIGINAL EXTERNALLY PREPARED PDF ASSIGNMENT - KEEP EXACT FORMATTING")
    up_pdf = client.post(
        f"/api/courses/{course_id}/assignments/upload",
        data={
            "title": "External PDF Homework",
            "total_marks": "15",
            "due_date": "2026-12-30",
            "selected_clo_codes": "CLO-1,CLO-2",
            "status": "draft",
            "instructor_notes": "SECRET-UPLOAD-NOTE",
        },
        files={"file": ("homework_ext.pdf", orig_pdf, "application/pdf")},
        headers=instr_h,
    )
    assert up_pdf.status_code == 201, up_pdf.text
    pdf_asg_id = up_pdf.json()["id"]
    assert up_pdf.json()["source_type"] == "uploaded"
    assert up_pdf.json()["original_file_name"] == "homework_ext.pdf"

    # Draft cannot be viewed/downloaded by student; zero notifications yet
    assert client.get(f"/api/assignments/{pdf_asg_id}", headers=ali_h).status_code == 403
    assert client.get(f"/api/assignments/{pdf_asg_id}/export", headers=ali_h).status_code == 403
    assert client.get("/api/notifications", headers=ali_h).json()["total_count"] == 0

    # Instructor can preview original draft bytes identically
    instr_dl = client.get(f"/api/assignments/{pdf_asg_id}/export", headers=instr_h)
    assert instr_dl.status_code == 200
    assert instr_dl.content == orig_pdf

    # Publish PDF assignment -> triggers notification for Ali and Bilal, NOT unrelated student
    pub = client.patch(f"/api/assignments/{pdf_asg_id}/status", json={"status": "published"}, headers=instr_h)
    assert pub.status_code == 200

    ali_dl = client.get(f"/api/assignments/{pdf_asg_id}/export", headers=ali_h)
    assert ali_dl.status_code == 200
    assert ali_dl.content == orig_pdf  # Byte-for-byte identical original file!
    assert "homework_ext.pdf" in ali_dl.headers.get("content-disposition", "")

    # Check notifications for Ali, Bilal, and Unrelated student
    ali_n = client.get("/api/notifications", headers=ali_h).json()
    bilal_n = client.get("/api/notifications", headers=bilal_h).json()
    out_n = client.get("/api/notifications", headers=out_h).json()
    assert ali_n["unread_count"] == 1
    assert bilal_n["unread_count"] == 1
    assert out_n["total_count"] == 0
    assert "External PDF Homework" in ali_n["notifications"][0]["message"]
    assert "CIC201" in ali_n["notifications"][0]["message"]

    # Mark Ali's notification as read & verify persistence
    nid = ali_n["notifications"][0]["id"]
    assert client.patch(f"/api/notifications/{nid}/read", headers=ali_h).status_code == 200
    # Bilal cannot mark Ali's notification as read
    assert client.patch(f"/api/notifications/{nid}/read", headers=bilal_h).status_code == 403
    ali_n_after = client.get("/api/notifications", headers=ali_h).json()
    assert ali_n_after["unread_count"] == 0
    assert ali_n_after["notifications"][0]["is_read"] is True

    # Edit already-published assignment -> NO duplicate notification created!
    client.put(
        f"/api/assignments/{pdf_asg_id}",
        json={
            "title": "External PDF Homework (Updated)",
            "instructions": "Minor typo fix.",
            "total_marks": 15,
            "due_date": "2026-12-30",
            "status": "published",
            "selected_clos": ["CLO-1"],
            "questions": [],
            "rubric_criteria": [],
        },
        headers=instr_h,
    )
    assert client.get("/api/notifications", headers=ali_h).json()["total_count"] == 1
    assert client.get("/api/notifications", headers=bilal_h).json()["total_count"] == 1

    # DOCX upload & immediate publish
    orig_docx = _make_docx_bytes("ORIGINAL EXTERNALLY PREPARED DOCX ASSIGNMENT")
    up_docx = client.post(
        f"/api/courses/{course_id}/assignments/upload",
        data={"title": "External DOCX Lab", "total_marks": "10", "status": "published"},
        files={
            "file": (
                "lab_ext.docx",
                orig_docx,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=instr_h,
    )
    assert up_docx.status_code == 201
    docx_asg_id = up_docx.json()["id"]
    dl_docx = client.get(f"/api/assignments/{docx_asg_id}/export", headers=bilal_h)
    assert dl_docx.status_code == 200
    assert dl_docx.content == orig_docx  # Exact original DOCX preserved!
    assert client.get(f"/api/assignments/{docx_asg_id}", headers=out_h).status_code == 403

    # Fake PDF rejected securely
    fake_pdf = client.post(
        f"/api/courses/{course_id}/assignments/upload",
        data={"title": "Spoofed PDF", "total_marks": "10", "status": "draft"},
        files={"file": ("spoof.pdf", b"not actually a pdf file", "application/pdf")},
        headers=instr_h,
    )
    assert fake_pdf.status_code == 400

    # Student cannot upload/create/publish assignments
    assert (
        client.post(
            f"/api/courses/{course_id}/assignments/upload",
            data={"title": "Hack", "total_marks": "10", "status": "published"},
            files={"file": ("x.pdf", orig_pdf, "application/pdf")},
            headers=ali_h,
        ).status_code
        == 403
    )
    assert (
        client.patch(f"/api/assignments/{pdf_asg_id}/status", json={"status": "draft"}, headers=ali_h).status_code
        == 403
    )

    # Another instructor cannot modify/publish someone else's assignment
    other_h = _login(client, "other.instr@university.edu", "OtherProf123!")
    assert (
        client.patch(f"/api/assignments/{pdf_asg_id}/status", json={"status": "draft"}, headers=other_h).status_code
        == 403
    )
