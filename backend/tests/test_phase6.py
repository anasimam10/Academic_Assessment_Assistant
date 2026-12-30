"""Offline end-to-end tests for all 5 Phase 6 Student Specialized Modules.

Zero live Gemini API calls are made; structured AI responses come from a scripted
BaseChatModel while exercising real LangGraph orchestration, SQLite persistence,
deterministic grading & mistake aggregation, private marking-scheme handling,
RubricTrace PDF extraction, and strict student/instructor RBAC isolation.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pymupdf as fitz
import pytest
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
from app.models import (
    AcademicDocument,
    Assignment,
    Base,
    Course,
    CourseEnrollment,
    Role,
    User,
)
from app.seed import seed_database
from app.services import student_workflows


class FakeJsonChatModel(BaseChatModel):
    json_payload: dict[str, Any]
    model: str = "gemini-3.8-flash-test"
    call_count: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-json-student-chat"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeJsonChatModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.call_count += 1
        return ChatResult(
            generations=[
                ChatGeneration(
                    message=AIMessage(content=f"```json\n{json.dumps(self.json_payload)}\n```")
                )
            ]
        )


@pytest.fixture()
def p6_env(tmp_path, monkeypatch):
    storage_dir = tmp_path / "storage"
    (storage_dir / "uploads").mkdir(parents=True, exist_ok=True)
    (storage_dir / "exports").mkdir(parents=True, exist_ok=True)
    (storage_dir / "chroma").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("CHROMA_COLLECTION_NAME", f"test_p6_{tmp_path.name}")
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
        student_role = db.query(Role).filter(Role.name == "STUDENT").first()
        sara = User(
            full_name="Sara Ahmed",
            email="sara@university.edu",
            password_hash=hash_password("SaraPass123!"),
            role_id=student_role.id,
            is_active=True,
        )
        db.add(sara)
        db.flush()

        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        instr = db.query(User).filter(User.email == "instructor@university.edu").first()
        # Enroll Sara in CS-314 too, to test cross-student isolation of private attempts/reports
        db.add(CourseEnrollment(course_id=cs314.id, student_id=sara.id, status="active"))

        # Confidential instructor-only marking scheme
        secret_scheme = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instr.id,
            title="SUPER_SECRET_SCHEME_XYZ",
            document_type="marking_scheme",
            file_name="secret_scheme.pdf",
            file_path="uploads/secret_scheme.pdf",
            visibility="instructor_only",
            extraction_status="completed",
            extracted_text="SECRET_TOKEN_999: Award 5 marks for BCNF definition and 5 marks for decomposition.",
            is_indexed=False,
        )
        db.add(secret_scheme)

        # Draft assignment (must NOT be accessible to students)
        draft_asg = Assignment(
            course_id=cs314.id,
            created_by_id=instr.id,
            title="Unpublished Draft Assignment",
            instructions="Secret draft prompt.",
            total_marks=20,
            status="draft",
            rubric_criteria_json=json.dumps([
                {"id": "C1", "criterion": "Draft", "description": "desc", "clo_code": "CLO-1", "max_marks": 20}
            ]),
        )
        # Published assignment (accessible to enrolled students)
        pub_asg = Assignment(
            course_id=cs314.id,
            created_by_id=instr.id,
            title="DBMS Schema Design Project",
            instructions="Submit an ER diagram and normalized schema up to BCNF.",
            total_marks=20,
            due_date=(date.today() + timedelta(days=14)).isoformat(),
            status="published",
            rubric_criteria_json=json.dumps([
                {"id": "C1", "criterion": "ER Diagram", "description": "Correct entities and keys", "clo_code": "CLO-1", "max_marks": 10},
                {"id": "C2", "criterion": "BCNF Normalization", "description": "Complete functional dependencies and decomposition", "clo_code": "CLO-2", "max_marks": 10},
            ]),
        )
        db.add_all([draft_asg, pub_asg])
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


def test_all_five_student_modules_and_permissions(p6_env, monkeypatch):
    client, SessionLocal = p6_env
    ali_h = _login_headers(client, "student@university.edu", "Student123!")
    sara_h = _login_headers(client, "sara@university.edu", "SaraPass123!")
    instr_h = _login_headers(client, "instructor@university.edu", "Instructor123!")

    with SessionLocal() as db:
        cs314_id = db.query(Course).filter(Course.code == "CS-314").first().id
        draft_asg_id = db.query(Assignment).filter(Assignment.status == "draft").first().id
        pub_asg_id = db.query(Assignment).filter(Assignment.status == "published").first().id

    orig_run = student_workflows.run_assessment_agent
    active_llm: dict[str, BaseChatModel] = {}
    captured_prompts: list[str] = []

    def patched_run(*args, **kwargs):
        captured_prompts.append(kwargs.get("message", ""))
        kwargs["llm_override"] = active_llm["model"]
        return orig_run(*args, **kwargs)

    monkeypatch.setattr(student_workflows, "run_assessment_agent", patched_run)

    # RBAC: instructors cannot hit student-only module endpoints
    assert client.get(f"/api/student/courses/{cs314_id}/mistakes", headers=instr_h).status_code == 403

    # ---- MODULE 1: CLO-Based Exam Preparation ----
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "questions": [
                {
                    "id": "Q1",
                    "type": "mcq",
                    "clo_code": "CLO-1",
                    "difficulty": "Medium",
                    "marks": 2,
                    "question": "What does ER stand for?",
                    "options": ["Entity-Relationship", "Edge-Row", "Exact-Read", "None"],
                    "correct_answer": "A",
                    "explanation": "ER stands for Entity-Relationship.",
                },
                {
                    "id": "Q2",
                    "type": "mcq",
                    "clo_code": "CLO-2",
                    "difficulty": "Hard",
                    "marks": 2,
                    "question": "Which normal form eliminates transitive dependency?",
                    "options": ["1NF", "2NF", "3NF", "UNF"],
                    "correct_answer": "C",
                    "explanation": "3NF removes transitive dependencies.",
                },
                {
                    "id": "Q3",
                    "type": "short",
                    "clo_code": "CLO-2",
                    "difficulty": "Medium",
                    "marks": 6,
                    "question": "Define Boyce-Codd Normal Form (BCNF).",
                    "expected_answer": "For every non-trivial FD X->Y, X is a superkey.",
                    "key_concepts": ["non-trivial FD", "superkey"],
                    "explanation": "BCNF requires every determinant to be a superkey.",
                },
            ]
        }
    )
    gen_res = client.post(
        f"/api/student/courses/{cs314_id}/practice/generate",
        json={
            "title": "DBMS CLO Drill",
            "selected_clo_codes": ["CLO-1", "CLO-2"],
            "difficulty": "Mixed",
            "mcq_count": 2,
            "short_count": 1,
        },
        headers=ali_h,
    )
    assert gen_res.status_code == 201, gen_res.text
    sess_id = gen_res.json()["id"]
    assert gen_res.json()["question_count"] == 3

    # Sara CANNOT delete Ali's practice session
    assert client.delete(f"/api/student/practice/{sess_id}", headers=sara_h).status_code == 403

    # Submit practice answers (Q1 right, Q2 wrong, Q3 weak short answer)
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "evaluations": [
                {
                    "question_id": "Q3",
                    "score": 2.0,
                    "feedback": "Missing the superkey condition.",
                    "mistake_category": "Missing Concept",
                    "mistake_summary": "Did not state that determinants must be superkeys.",
                }
            ]
        }
    )
    sub_res = client.post(
        f"/api/student/practice/{sess_id}/submit",
        json={"answers": {"Q1": "A", "Q2": "B", "Q3": "It removes anomalies."}},
        headers=ali_h,
    )
    assert sub_res.status_code == 200, sub_res.text
    sub = sub_res.json()
    assert sub["score"] == 4.0  # Q1=2 + Q2=0 + Q3=2
    assert sub["max_score"] == 10.0
    assert sub["percentage"] == 40.0
    assert "CLO-2" in sub["feedback"]["weak_clos"]

    # Double submit rejected
    assert client.post(f"/api/student/practice/{sess_id}/submit", json={"answers": {}}, headers=ali_h).status_code == 409

    # ---- MODULE 2: RubricTrace (Draft blocked, Published PDF succeeds + checklist toggle) ----
    assert (
        client.post(
            f"/api/student/courses/{cs314_id}/rubric-trace/text",
            json={"assignment_id": draft_asg_id, "submission_title": "Attempt", "draft_text": "My draft content here."},
            headers=ali_h,
        ).status_code
        == 403
    )

    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "summary": "ER Diagram is met, BCNF section is incomplete.",
            "criteria_checks": [
                {"criterion_id": "C1", "criterion": "ER Diagram", "clo_code": "CLO-1", "max_marks": 10, "status": "met", "evidence": "Includes entities and PKs.", "missing_details": ""},
                {"criterion_id": "C2", "criterion": "BCNF Normalization", "clo_code": "CLO-2", "max_marks": 10, "status": "partial", "evidence": "Lists 2NF only.", "missing_details": "Missing 3NF to BCNF proof."},
            ],
            "correction_checklist": [
                {"priority": "high", "criterion": "BCNF Normalization", "item": "Add candidate keys and BCNF decomposition steps."}
            ],
            "recommendations": ["Double-check cardinality labels."],
        }
    )
    pdf = fitz.open()
    pg = pdf.new_page()
    pg.insert_text((50, 72), "ER Diagram: Student(id, name). Normalization up to 2NF.")
    pdf_bytes = pdf.tobytes()
    pdf.close()

    rt_res = client.post(
        f"/api/student/courses/{cs314_id}/rubric-trace/upload",
        data={"assignment_id": str(pub_asg_id), "submission_title": "Draft v1"},
        files={"file": ("draft_v1.pdf", pdf_bytes, "application/pdf")},
        headers=ali_h,
    )
    assert rt_res.status_code == 201, rt_res.text
    rt_id = rt_res.json()["id"]
    assert rt_res.json()["report"]["overall_readiness_percent"] == 75.0  # (10 + 5) / 20

    # Checklist toggle works for owner, forbidden for Sara
    assert client.patch(f"/api/student/rubric-trace/{rt_id}/checklist", json={"index": 0, "completed": True}, headers=sara_h).status_code == 403
    tog = client.patch(f"/api/student/rubric-trace/{rt_id}/checklist", json={"index": 0, "completed": True}, headers=ali_h)
    assert tog.status_code == 200 and tog.json()["report"]["correction_checklist"][0]["completed"] is True

    # ---- MODULE 3: Written Answer Evaluation (server-side marking scheme, zero secret leak) ----
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "score": 4.0,
            "inferred_clo_code": "CLO-2",
            "summary": "Partial answer covering definition but lacking decomposition steps.",
            "strengths": ["Clear goal statement"],
            "weaknesses": ["Missing example"],
            "missing_concepts": ["Superkey check", "BCNF decomposition"],
            "improvement_suggestions": ["Walk through splitting a violating functional dependency."],
            "criteria_breakdown": [{"criterion": "Definition", "awarded": 4.0, "max_marks": 5.0, "note": "Good start"}],
            "mistake_category": "Missing Concept",
            "mistake_summary": "Omitted BCNF decomposition steps.",
        }
    )
    ev_res = client.post(
        f"/api/student/courses/{cs314_id}/evaluations",
        json={
            "question_text": "Explain BCNF and demonstrate decomposition.",
            "student_answer": "BCNF fixes anomalies in relational tables.",
            "max_score": 10,
            "clo_code": "CLO-2",
        },
        headers=ali_h,
    )
    assert ev_res.status_code == 201, ev_res.text
    ev_body = ev_res.json()
    # Confirm server-side private marking scheme WAS injected into prompt...
    assert any("SECRET_TOKEN_999" in p for p in captured_prompts)
    # ...and NEVER leaked back in the student response!
    assert "SECRET_TOKEN_999" not in json.dumps(ev_body)
    assert "SUPER_SECRET_SCHEME_XYZ" not in json.dumps(ev_body)
    assert "private document not disclosed" in ev_body["marking_scheme_source"].lower()
    assert ev_body["score"] == 4.0

    # ---- MODULE 4: Personalized Study Planner ----
    future_exam = (date.today() + timedelta(days=21)).isoformat()
    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "summary": "Prioritize CLO-2 heavily due to recurring BCNF mistakes.",
            "priority_clos": [{"clo_code": "CLO-2", "priority": "high", "recommended_hours": 12.0, "reason": "Lowest mastery score."}],
            "schedule": [{"period": "Week 1", "focus_clos": ["CLO-2"], "hours": 8.0, "tasks": ["Practice BCNF proofs"], "milestone": "Score >= 75%"}],
            "revision_tips": ["Review superkey checks daily."],
        }
    )
    sp_res = client.post(
        f"/api/student/courses/{cs314_id}/study-plans/generate",
        json={"title": "Final Prep Plan", "exam_date": future_exam, "hours_per_week": 8},
        headers=ali_h,
    )
    assert sp_res.status_code == 201, sp_res.text
    assert sp_res.json()["days_remaining"] == 21
    assert "CLO-2" in sp_res.json()["weak_clos"]

    # Past date rejected
    assert (
        client.post(
            f"/api/student/courses/{cs314_id}/study-plans/generate",
            json={"title": "Bad Date", "exam_date": "2020-01-01", "hours_per_week": 5},
            headers=ali_h,
        ).status_code
        == 400
    )

    # ---- MODULE 5: AI Mistake Tracker & Targeted Revision Assistant ----
    mt_res = client.get(f"/api/student/courses/{cs314_id}/mistakes", headers=ali_h)
    assert mt_res.status_code == 200
    mt = mt_res.json()
    assert mt["total_attempts"] == 4  # 3 practice Qs + 1 written answer eval
    assert "CLO-2" in mt["weak_clos"]
    assert any(m["clo_code"] == "CLO-2" and m["category"] == "Missing Concept" and m["count"] == 2 for m in mt["recurring_mistakes"])

    # Sara has isolated empty mistake history
    assert client.get(f"/api/student/courses/{cs314_id}/mistakes", headers=sara_h).json()["total_attempts"] == 0

    active_llm["model"] = FakeJsonChatModel(
        json_payload={
            "questions": [
                {
                    "id": "R1",
                    "clo_code": "CLO-2",
                    "targets_mistake": "Missing Concept",
                    "difficulty": "Medium",
                    "question": "Identify the candidate keys and check BCNF for R(A,B,C) with A->B, B->C.",
                    "model_answer": "Key is A; B->C violates BCNF.",
                    "explanation": "B is not a superkey, so decompose into R1(B,C) and R2(A,B).",
                    "revision_tip": "Always compute attribute closures first.",
                }
            ]
        }
    )
    rev_res = client.post(
        f"/api/student/courses/{cs314_id}/revisions/generate",
        json={"question_count": 1},
        headers=ali_h,
    )
    assert rev_res.status_code == 201, rev_res.text
    assert rev_res.json()["target_clos"] == ["CLO-2"]
    assert len(rev_res.json()["questions"]) == 1

    # Dashboard reports all 5 student modules as active
    dash = client.get("/api/student/dashboard", headers=ali_h).json()
    assert all(m["status"] == "active" for m in dash["modules"])
