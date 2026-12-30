"""End-to-end tests for the complete Assignment Lifecycle:
- Test A: AI generation -> separate answer key -> dual Student/Instructor Master PDF & DOCX
- Test B: Student PDF/DOCX submission, replacement before due, deadline blocking, late allowed
- Test C: AI evaluation (partial credit + deterministic clamping), review, adjust, release, Mistake Tracker sync (no duplicates)
- Test D: Full RBAC & confidentiality security verification
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.service import AgentResult
from app.core.config import get_settings
from app.core.database import get_db, run_migrations
from app.core.security import hash_password
from app.main import app
from app.models import (
    Base,
    Course,
    CourseEnrollment,
    Notification,
    Role,
    StudentAttempt,
    User,
)
from app.seed import seed_database


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((60, 72), text)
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
def lifecycle_env(tmp_path: Path, monkeypatch):
    storage_dir = tmp_path / "storage"
    for sub in ("uploads", "assignments", "assignments/answer_keys", "submissions", "exports", "chroma"):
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
        ali = db.query(User).filter(User.email == "student@university.edu").first()

        bilal = User(
            full_name="Bilal Khan",
            email="bilal@university.edu",
            password_hash=hash_password("BilalPass123!"),
            role_id=stud_role.id,
            is_active=True,
        )
        outsider = User(
            full_name="Outsider Student",
            email="outsider@university.edu",
            password_hash=hash_password("OutPass123!"),
            role_id=stud_role.id,
            is_active=True,
        )
        other_instr = User(
            full_name="Dr. Other",
            email="other.prof@university.edu",
            password_hash=hash_password("OtherProf123!"),
            role_id=instr_role.id,
            is_active=True,
        )
        db.add_all([bilal, outsider, other_instr])
        db.flush()

        course = Course(
            code="CS-401",
            title="Applied Machine Learning",
            department="Computer Science",
            semester="Fall 2026",
            academic_year="2026-2027",
            status="active",
            instructor_id=instr.id,
        )
        db.add(course)
        db.flush()
        db.add(CourseEnrollment(course_id=course.id, student_id=ali.id, status="active"))
        db.add(CourseEnrollment(course_id=course.id, student_id=bilal.id, status="active"))
        db.commit()
        course_id = course.id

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


def test_full_assignment_lifecycle_dual_pdfs_submission_ai_eval_review_and_security(lifecycle_env):
    client, SessionLocal, course_id, _ = lifecycle_env
    instr_h = _login(client, "instructor@university.edu", "Instructor123!")
    other_h = _login(client, "other.prof@university.edu", "OtherProf123!")
    ali_h = _login(client, "student@university.edu", "Student123!")
    bilal_h = _login(client, "bilal@university.edu", "BilalPass123!")
    out_h = _login(client, "outsider@university.edu", "OutPass123!")

    # ---- TEST A: AI generation with separate model answers & dual PDFs ----
    fake_gen_payload = {
        "objective": "Evaluate supervised learning models and explain bias-variance tradeoff.",
        "instructions": "Submit a concise PDF or DOCX addressing both tasks.",
        "questions": [
            {
                "id": "T1",
                "label": "Task 1",
                "title": "Bias-Variance Tradeoff",
                "section": "Part A — Theory",
                "prompt": "Explain bias, variance, and overfitting in supervised learning.",
                "marks": 10,
                "clo_code": "CLO-1",
            },
            {
                "id": "T2",
                "label": "Task 2",
                "title": "Evaluation Metrics",
                "section": "Part B — Practice",
                "prompt": "Compare precision and recall for an imbalanced medical dataset.",
                "marks": 10,
                "clo_code": "CLO-2",
            },
        ],
        "rubric_criteria": [
            {
                "id": "C1",
                "criterion": "Conceptual Clarity",
                "description": "Clear explanation of bias and variance.",
                "clo_code": "CLO-1",
                "max_marks": 10,
                "levels": {"excellent": "Complete", "good": "Clear", "satisfactory": "Basic", "needs_improvement": "Weak"},
            },
            {
                "id": "C2",
                "criterion": "Metric Selection",
                "description": "Correctly justifies precision/recall tradeoff.",
                "clo_code": "CLO-2",
                "max_marks": 10,
                "levels": {"excellent": "Complete", "good": "Clear", "satisfactory": "Basic", "needs_improvement": "Weak"},
            },
        ],
        "answer_key": [
            {
                "question_id": "T1",
                "model_answer": "SECRET-MODEL-ANSWER-T1: Bias measures error from wrong assumptions; variance measures sensitivity to training noise.",
                "solution_steps": "Step 1: define bias. Step 2: define variance. Step 3: link high variance to overfitting.",
                "expected_outcomes": "Student accurately contrasts underfitting vs overfitting.",
                "marking_scheme": "3 marks bias, 3 marks variance, 4 marks overfitting example.",
                "max_marks": 10,
            },
            {
                "question_id": "T2",
                "model_answer": "SECRET-MODEL-ANSWER-T2: Recall prioritizes minimizing false negatives in disease screening.",
                "solution_steps": "Define TP, FP, FN and explain clinical risk.",
                "expected_outcomes": "Justifies recall or F1 over raw accuracy.",
                "marking_scheme": "4 marks formulas, 6 marks imbalanced clinical justification.",
                "max_marks": 10,
            },
        ],
    }

    mock_gen_result = AgentResult(
        agent_name="Academic Assessment Agent",
        orchestrator="LangGraph",
        model_id="mock-gemini",
        workflow="rubric_analysis",
        course_id=course_id,
        answer=json.dumps(fake_gen_payload),
        sources=[],
        tool_executions=[],
        validation_warnings=[],
    )
    with patch("app.services.instructor_workflows.run_assessment_agent", return_value=mock_gen_result):
        gen_res = client.post(
            f"/api/courses/{course_id}/assignments/generate",
            json={
                "title": "ML Fundamentals Assignment",
                "topic": "Bias-variance and classification metrics",
                "selected_clo_codes": ["CLO-1", "CLO-2"],
                "total_marks": 20,
                "due_date": "2027-02-01",
                "difficulty": "Medium",
            },
            headers=instr_h,
        )
    assert gen_res.status_code == 201, gen_res.text
    asg = gen_res.json()
    asg_id = asg["id"]
    assert asg["answers_approved"] is False
    assert len(asg["answer_key"]) == 2

    # Instructor approves answer key & publishes assignment
    upd_payload = {
        "title": asg["title"],
        "objective": asg["objective"],
        "instructions": asg["instructions"],
        "total_marks": asg["total_marks"],
        "due_date": asg["due_date"],
        "status": "published",
        "selected_clos": ["CLO-1", "CLO-2"],
        "questions": asg["questions"],
        "rubric_criteria": asg["rubric_criteria"],
        "answer_key": asg["answer_key"],
        "answers_approved": True,
        "allow_late_submissions": False,
        "allow_resubmission_before_due": True,
        "instructor_notes": "PRIVATE-NOTE-ALPHA",
    }
    pub_res = client.put(f"/api/assignments/{asg_id}", json=upd_payload, headers=instr_h)
    assert pub_res.status_code == 200
    assert pub_res.json()["answers_approved"] is True

    # Download Student PDF -> QUESTIONS ONLY, ZERO answers/solutions/marking guidance
    stu_pdf = client.get(f"/api/assignments/{asg_id}/export?format=pdf&variant=student", headers=ali_h)
    assert stu_pdf.status_code == 200
    doc = fitz.open(stream=stu_pdf.content, filetype="pdf")
    stu_pdf_text = " ".join(" ".join(p.get_text("text") for p in doc).split())
    doc.close()
    assert "Bias-Variance Tradeoff" in stu_pdf_text
    assert "Evaluation Metrics" in stu_pdf_text
    assert "SECRET-MODEL-ANSWER-T1" not in stu_pdf_text
    assert "SECRET-MODEL-ANSWER-T2" not in stu_pdf_text
    assert "PRIVATE-NOTE-ALPHA" not in stu_pdf_text
    assert "3 marks bias" not in stu_pdf_text

    # Download Instructor Master PDF -> QUESTIONS + MODEL ANSWERS + SOLUTIONS + MARKING SCHEME
    master_pdf = client.get(f"/api/assignments/{asg_id}/export?format=pdf&variant=instructor_master", headers=instr_h)
    assert master_pdf.status_code == 200
    mdoc = fitz.open(stream=master_pdf.content, filetype="pdf")
    master_pdf_text = " ".join(" ".join(p.get_text("text") for p in mdoc).split())
    mdoc.close()
    assert "INSTRUCTOR MASTER COPY" in master_pdf_text
    assert "Bias-Variance Tradeoff" in master_pdf_text
    assert "SECRET-MODEL-ANSWER-T1" in master_pdf_text
    assert "SECRET-MODEL-ANSWER-T2" in master_pdf_text
    assert "3 marks bias, 3 marks variance" in master_pdf_text

    # Security: Student CANNOT download Instructor Master Copy or read answer_key JSON
    assert client.get(f"/api/assignments/{asg_id}/export?format=pdf&variant=instructor_master", headers=ali_h).status_code == 403
    ali_detail = client.get(f"/api/assignments/{asg_id}", headers=ali_h).json()
    assert ali_detail["answer_key"] == []
    assert ali_detail["instructor_notes"] is None
    assert ali_detail["answers_approved"] is False

    # ---- TEST B: Student PDF & DOCX Submission + Replacement + Roster ----
    ali_pdf = _make_pdf_bytes(
        "Task 1: Bias comes from overly simple assumptions; variance comes from sensitivity to noise causing overfitting. "
        "Task 2: Recall is important because missing a disease is costly."
    )
    sub_res = client.post(
        f"/api/assignments/{asg_id}/submissions",
        data={"student_comments": "First submission"},
        files={"file": ("ali_ml.pdf", ali_pdf, "application/pdf")},
        headers=ali_h,
    )
    assert sub_res.status_code == 201, sub_res.text
    sub_id = sub_res.json()["id"]
    assert sub_res.json()["revision_count"] == 1
    assert sub_res.json()["is_late"] is False

    # Replace before due date (with DOCX)
    ali_docx = _make_docx_bytes(
        "Task 1: Bias is error from wrong model assumptions and high variance leads to overfitting on training noise. "
        "Task 2: Recall catches false negatives."
    )
    rep_res = client.post(
        f"/api/assignments/{asg_id}/submissions",
        data={"student_comments": "Updated DOCX before deadline"},
        files={
            "file": (
                "ali_ml_v2.docx",
                ali_docx,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=ali_h,
    )
    assert rep_res.status_code == 201
    assert rep_res.json()["revision_count"] == 2
    assert rep_res.json()["original_file_name"] == "ali_ml_v2.docx"

    # Instructor downloads EXACT original submitted DOCX bytes
    dl = client.get(f"/api/submissions/{sub_id}/download", headers=instr_h)
    assert dl.status_code == 200
    assert dl.content == ali_docx

    # Roster shows 1 submitted (Ali), 1 pending (Bilal)
    roster = client.get(f"/api/assignments/{asg_id}/submissions", headers=instr_h).json()
    assert roster["submitted_count"] == 1
    assert roster["pending_count"] == 1
    assert roster["pending_students"][0]["student_email"] == "bilal@university.edu"

    # Security: Bilal & Outsider cannot view/download Ali's submission; Outsider cannot submit
    assert client.get(f"/api/submissions/{sub_id}/download", headers=bilal_h).status_code == 403
    assert client.get(f"/api/submissions/{sub_id}", headers=bilal_h).status_code == 403
    assert (
        client.post(
            f"/api/assignments/{asg_id}/submissions",
            files={"file": ("hack.pdf", ali_pdf, "application/pdf")},
            headers=out_h,
        ).status_code
        == 403
    )
    assert client.get(f"/api/assignments/{asg_id}/submissions", headers=other_h).status_code == 403

    # ---- TEST C: AI Evaluation (partial credit + clamping) + Review + Release + Mistake Tracker ----
    fake_eval_payload = {
        "summary": "Good grasp of bias-variance; recall explanation lacks precision comparison.",
        "questions": [
            {
                "question_id": "T1",
                "awarded_marks": 12.0,  # Intentionally > max_marks (10) -> must be clamped to 10!
                "assessment": "Correct",
                "student_answer_excerpt": "Bias is error from wrong model assumptions...",
                "strengths": ["Clear bias-variance distinction"],
                "weaknesses": [],
                "feedback": "Strong explanation.",
                "mistake_category": "None",
            },
            {
                "question_id": "T2",
                "awarded_marks": 5.0,
                "assessment": "Partially Correct",
                "student_answer_excerpt": "Recall catches false negatives.",
                "strengths": ["Correctly links recall to false negatives"],
                "weaknesses": ["Missing precision formula and F1 tradeoff"],
                "feedback": "Compare precision vs recall explicitly.",
                "mistake_category": "Incomplete Explanation",
            },
        ],
        "recommended_improvements": ["Review precision-recall curves for imbalanced datasets."],
    }
    mock_eval_res = AgentResult(
        agent_name="Academic Assessment Agent",
        orchestrator="LangGraph",
        model_id="mock-gemini",
        workflow="answer_evaluation",
        course_id=course_id,
        answer=json.dumps(fake_eval_payload),
        sources=[],
        tool_executions=[],
        validation_warnings=[],
    )
    with patch("app.services.assignment_grading.run_assessment_agent", return_value=mock_eval_res):
        eval_res = client.post(f"/api/submissions/{sub_id}/evaluate", headers=instr_h)
    assert eval_res.status_code == 200, eval_res.text
    ev = eval_res.json()
    assert ev["evaluation_status"] == "ai_evaluated_pending_review"
    # Verify deterministic clamping: 12 -> 10, total = 10 + 5 = 15 / 20 = 75%
    assert ev["ai_total_score"] == 15.0
    assert ev["ai_max_score"] == 20.0
    assert ev["ai_percentage"] == 75.0
    assert any("exceeded max marks" in w for w in ev["ai_evaluation"]["validation_warnings"])

    # Security: Student CANNOT see unreleased pending AI grade
    ali_pending = client.get(f"/api/assignments/{asg_id}/my-submission", headers=ali_h).json()
    assert ali_pending["evaluation_status"] == "ai_evaluated_pending_review"
    assert ali_pending["final_total_score"] is None
    assert ali_pending["released_report"] is None

    # Non-owner instructor CANNOT evaluate or release
    assert client.post(f"/api/submissions/{sub_id}/evaluate", headers=other_h).status_code == 403

    # Instructor adjusts T1 from 10 to 9 and T2 from 5 to 6 (still 15? Let's make T2=4 -> 13/20 = 65%) and releases!
    rev_res = client.put(
        f"/api/submissions/{sub_id}/review",
        json={
            "question_adjustments": [
                {"question_id": "T1", "awarded_marks": 9.0, "feedback": "Add concrete overfitting example."},
                {"question_id": "T2", "awarded_marks": 4.0, "feedback": "Include precision equation."},
            ],
            "instructor_comments": "Good progress overall.",
            "release": True,
        },
        headers=instr_h,
    )
    assert rev_res.status_code == 200, rev_res.text
    released = rev_res.json()
    assert released["evaluation_status"] == "released"
    # AI snapshot preserved separately from instructor-adjusted final grade!
    assert released["ai_total_score"] == 15.0
    assert released["final_total_score"] == 13.0
    assert released["final_percentage"] == 65.0
    assert released["mistake_tracker_synced"] is True

    # Student sees official released grade, NO private answer key
    ali_released = client.get(f"/api/assignments/{asg_id}/my-submission", headers=ali_h).json()
    assert ali_released["evaluation_status"] == "released"
    assert ali_released["final_total_score"] == 13.0
    assert ali_released["final_percentage"] == 65.0
    assert ali_released["instructor_comments"] == "Good progress overall."
    assert "SECRET-MODEL-ANSWER" not in json.dumps(ali_released)
    assert "CLO-2" in ali_released["released_report"]["clo_performance"]

    # Student received grade_released notification
    notifs = client.get("/api/notifications", headers=ali_h).json()["notifications"]
    assert any(n["type"] == "grade_released" and "13/20" in n["message"] for n in notifs)

    # Re-releasing update does NOT duplicate StudentAttempt records in Mistake Tracker!
    client.put(
        f"/api/submissions/{sub_id}/review",
        json={"question_adjustments": [{"question_id": "T2", "awarded_marks": 5.0}], "release": True},
        headers=instr_h,
    )
    with SessionLocal() as db:
        synced_rows = db.query(StudentAttempt).filter(
            StudentAttempt.source_type == "assignment",
            StudentAttempt.source_id == sub_id,
        ).all()
        assert len(synced_rows) == 2  # Exactly 2 questions, never duplicated!

    # Deadline blocking check: set due_date in the past with allow_late_submissions=False -> Bilal gets 403
    past_payload = {**upd_payload, "due_date": "2020-01-01", "allow_late_submissions": False}
    assert client.put(f"/api/assignments/{asg_id}", json=past_payload, headers=instr_h).status_code == 200
    assert (
        client.post(
            f"/api/assignments/{asg_id}/submissions",
            files={"file": ("late.pdf", ali_pdf, "application/pdf")},
            headers=bilal_h,
        ).status_code
        == 403
    )

    # Enable allow_late_submissions=True -> Bilal can submit and is flagged is_late=True
    late_ok_payload = {**past_payload, "allow_late_submissions": True}
    assert client.put(f"/api/assignments/{asg_id}", json=late_ok_payload, headers=instr_h).status_code == 200
    bilal_late = client.post(
        f"/api/assignments/{asg_id}/submissions",
        files={"file": ("late_ok.pdf", ali_pdf, "application/pdf")},
        headers=bilal_h,
    )
    assert bilal_late.status_code == 201
    assert bilal_late.json()["is_late"] is True


def test_uploaded_assignment_separate_answer_key_and_master_download(lifecycle_env):
    client, _, course_id, _ = lifecycle_env
    instr_h = _login(client, "instructor@university.edu", "Instructor123!")
    ali_h = _login(client, "student@university.edu", "Student123!")

    orig_paper = _make_pdf_bytes("External Assignment Questions Only")
    key_pdf = _make_pdf_bytes("EXTERNAL-PRIVATE-ANSWER-KEY-SOLUTION")

    up = client.post(
        f"/api/courses/{course_id}/assignments/upload",
        data={"title": "External Exam Prep Sheet", "total_marks": "10", "status": "published"},
        files={"file": ("sheet.pdf", orig_paper, "application/pdf")},
        headers=instr_h,
    )
    assert up.status_code == 201
    aid = up.json()["id"]

    # Instructor uploads separate answer key PDF
    ak_up = client.post(
        f"/api/assignments/{aid}/answer-key/upload",
        files={"file": ("sheet_key.pdf", key_pdf, "application/pdf")},
        headers=instr_h,
    )
    assert ak_up.status_code == 200
    assert ak_up.json()["answers_approved"] is True

    # Student downloads exact original paper, NEVER the answer key
    assert client.get(f"/api/assignments/{aid}/export?variant=student", headers=ali_h).content == orig_paper
    assert client.get(f"/api/assignments/{aid}/answer-key/download", headers=ali_h).status_code == 403
    assert client.get(f"/api/assignments/{aid}/export?variant=instructor_master", headers=ali_h).status_code == 403

    # Instructor downloads exact original answer key file
    assert client.get(f"/api/assignments/{aid}/answer-key/download", headers=instr_h).content == key_pdf
