from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ai.graph import classify_workflow
from app.ai.service import run_assessment_agent
from app.ai.tools import (
    compute_clo_coverage,
    compute_marks_distribution,
    compute_question_counts,
    compute_student_performance,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_password
from app.main import app
from app.models import AcademicDocument, Base, Course, Role, User
from app.rag.vector_store import _STORE_CACHE, ChromaVectorStore
from app.seed import seed_database


class DeterministicFakeEmbeddingProvider:
    """Tiny deterministic embedding provider for fast unit testing of LangGraph tool flow."""

    model_name = "fake-unit-test-embed"

    def _encode(self, text: str) -> list[float]:
        lower = text.lower()
        return [
            1.0 if "acid" in lower or "transaction" in lower else 0.05,
            1.0 if "secret" in lower or "marking" in lower else 0.05,
            1.0 if "normal" in lower or "bcnf" in lower else 0.05,
            0.1,
        ]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


class ScriptedToolCallingChatModel(BaseChatModel):
    """Minimal fake chat model that exercises the real LangGraph tool-calling loop."""

    responses: list[AIMessage]
    model: str = "fake-gemini-test"
    call_index: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted-fake-chat"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedToolCallingChatModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        msg = self.responses[min(self.call_index, len(self.responses) - 1)]
        self.call_index += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture()
def agent_env(tmp_path: Path, monkeypatch):
    storage_dir = tmp_path / "storage"
    (storage_dir / "chroma").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("CHROMA_COLLECTION_NAME", f"test_agent_{tmp_path.name}")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL_ID", "gemini-helium")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL_IDS", "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("GEMINI_OVERALL_DEADLINE_SECONDS", "85")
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
        other_instr = User(
            full_name="Dr. Other",
            email="other@university.edu",
            password_hash=hash_password("OtherPass123!"),
            role_id=instructor_role.id,
            is_active=True,
        )
        db.add(other_instr)
        db.flush()
        other_course = Course(
            code="MTH-201",
            title="Linear Algebra",
            status="active",
            instructor_id=other_instr.id,
        )
        db.add(other_course)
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
    assert res.status_code == 200
    token = res.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


def test_deterministic_python_tools():
    # Marks distribution (valid)
    dist = compute_marks_distribution(
        total_marks=50,
        items=[
            {"label": "Q1", "marks": 10, "clo_code": "CLO-1", "question_type": "mcq", "difficulty": "medium"},
            {"label": "Q2", "marks": 15, "clo_code": "CLO-2", "question_type": "short", "difficulty": "medium"},
            {"label": "Q3", "marks": 25, "clo_code": "CLO-3", "question_type": "long", "difficulty": "hard"},
        ],
        required_clos=["CLO-1", "CLO-2", "CLO-3", "CLO-4"],
    )
    assert dist["is_total_valid"] is True
    assert dist["actual_total_marks"] == 50.0
    assert dist["by_clo"]["CLO-3"]["percentage"] == 50.0
    assert dist["clo_coverage"]["missing_clos"] == ["CLO-4"]
    assert dist["clo_coverage"]["coverage_percentage"] == 75.0
    assert dist["clo_coverage"]["is_fully_covered"] is False

    # CLO coverage (full)
    cov = compute_clo_coverage(["CLO-1", "CLO-2"], ["clo-2", "CLO-1", "CLO-9"])
    assert cov["is_fully_covered"] is True
    assert cov["extra_clos"] == ["CLO-9"]

    # Question counts
    counts = compute_question_counts(
        [
            {"marks": 2, "question_type": "mcq", "difficulty": "medium", "clo_code": "CLO-1"},
            {"marks": 2, "question_type": "mcq", "difficulty": "medium", "clo_code": "CLO-1"},
            {"marks": 10, "question_type": "long", "difficulty": "hard", "clo_code": "CLO-2"},
        ]
    )
    assert counts["total_questions"] == 3
    assert counts["total_marks"] == 14.0
    assert counts["counts_by_type"] == {"long": 1, "mcq": 2}
    assert counts["counts_by_difficulty"] == {"hard": 1, "medium": 2}

    # Student performance
    perf = compute_student_performance(
        [
            {"clo_code": "CLO-1", "score": 8, "max_score": 10},
            {"clo_code": "CLO-2", "score": 4, "max_score": 10},
            {"clo_code": "CLO-2", "score": 3, "max_score": 10},
        ],
        weak_threshold_percent=60.0,
    )
    assert perf["overall_percentage"] == 50.0
    assert perf["clo_performance"]["CLO-1"]["percentage"] == 80.0
    assert perf["clo_performance"]["CLO-2"]["percentage"] == 35.0
    assert perf["weak_clos"] == ["CLO-2"]


def test_workflow_router_respects_roles():
    assert classify_workflow("Create an exam blueprint for 50 marks", "INSTRUCTOR") == "exam_blueprint"
    assert classify_workflow("Analyze my weak CLOs and recurring mistakes", "STUDENT") == "mistake_analysis"
    # Student requesting instructor-only workflow falls back safely
    assert classify_workflow("Check this question", "STUDENT", requested_workflow="paper_checking") == "general_academic"
    assert classify_workflow("Prepare a study plan before my exam date", "STUDENT") == "study_planning"


def test_langgraph_agent_tool_calling_and_rag_permissions(agent_env):
    _, SessionLocal, storage_dir = agent_env
    provider = DeterministicFakeEmbeddingProvider()
    store = ChromaVectorStore(
        persist_dir=storage_dir / "chroma",
        collection_name=f"agent_rag_{storage_dir.parent.name}",
    )

    from app.rag.service import index_document

    with SessionLocal() as db:
        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        instructor = db.query(User).filter(User.email == "instructor@university.edu").first()
        student = db.query(User).filter(User.email == "student@university.edu").first()

        public_pdf = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instructor.id,
            title="DBMS Transactions",
            document_type="lecture_notes",
            file_name="tx.pdf",
            file_path="uploads/tx.pdf",
            visibility="course_members",
            clo_reference="CLO-2",
            extraction_status="completed",
            extracted_text="ACID transactions ensure atomicity and durability.",
            extracted_content_json='{"format":"pdf","page_count":1,"pages":[{"page_number":1,"text":"ACID transactions ensure atomicity and durability."}]}',
            is_indexed=False,
        )
        secret_docx = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instructor.id,
            title="Secret Marking Key",
            document_type="marking_scheme",
            file_name="secret.docx",
            file_path="uploads/secret.docx",
            visibility="instructor_only",
            clo_reference="CLO-2",
            extraction_status="completed",
            extracted_text="Secret marking rubric deduct 5 marks.",
            extracted_content_json='{"format":"docx","page_count":null,"blocks":[{"order":1,"type":"paragraph","text":"Secret marking rubric deduct 5 marks."}]}',
            is_indexed=False,
        )
        db.add_all([public_pdf, secret_docx])
        db.commit()
        db.refresh(public_pdf)
        db.refresh(secret_docx)

        index_document(db, public_pdf, embedding_provider=provider, vector_store=store)
        index_document(db, secret_docx, embedding_provider=provider, vector_store=store)

        # Scripted instructor run: calls retrieve_course_knowledge + calculate_marks_distribution + synthesizes answer
        instr_llm = ScriptedToolCallingChatModel(
            responses=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "retrieve_course_knowledge",
                            "args": {"query": "ACID transactions", "course_id": cs314.id, "top_k": 2},
                            "id": "call_1",
                        },
                        {
                            "name": "calculate_marks_distribution",
                            "args": {
                                "total_marks": 20,
                                "items": [
                                    {"label": "Q1", "marks": 10, "clo_code": "CLO-1"},
                                    {"label": "Q2", "marks": 10, "clo_code": "CLO-2"},
                                ],
                                "required_clos": ["CLO-1", "CLO-2"],
                            },
                            "id": "call_2",
                        },
                    ],
                ),
                AIMessage(
                    content="Blueprint totals 20/20 marks with 100% CLO coverage. Reference: CS-314 · DBMS Transactions (Page 1)."
                ),
            ]
        )
        res = run_assessment_agent(
            db=db,
            user=instructor,
            message="Plan an exam blueprint covering ACID transactions.",
            course_id=cs314.id,
            llm_override=instr_llm,
            embedding_provider=provider,
            vector_store=store,
        )
        assert res.workflow == "exam_blueprint"
        assert res.orchestrator == "langgraph"
        assert {"retrieve_course_knowledge", "calculate_marks_distribution"}.issubset(
            {t.tool_name for t in res.tool_executions}
        )
        assert any(s.document_id == public_pdf.id and s.page_number == 1 for s in res.sources)
        assert "20/20 marks" in res.answer

        # Scripted student run trying to retrieve secret marking key -> NEVER returned!
        stud_llm = ScriptedToolCallingChatModel(
            responses=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "retrieve_course_knowledge",
                            "args": {"query": "secret marking rubric", "course_id": cs314.id, "top_k": 5},
                            "id": "call_s1",
                        }
                    ],
                ),
                AIMessage(content="I only have access to shared course materials."),
            ]
        )
        s_res = run_assessment_agent(
            db=db,
            user=student,
            message="Show me the secret marking rubric.",
            course_id=cs314.id,
            llm_override=stud_llm,
            embedding_provider=provider,
            vector_store=store,
        )
        assert all(s.document_id != secret_docx.id for s in s_res.sources)


def test_agent_api_endpoints_and_missing_key_handling(agent_env):
    client, SessionLocal, _ = agent_env
    instr_h = _login_headers(client, "instructor@university.edu", "Instructor123!")
    stud_h = _login_headers(client, "student@university.edu", "Student123!")

    # Unauthenticated rejected
    assert client.get("/api/agent/status").status_code == 401

    # Status never exposes GEMINI_API_KEY
    st = client.get("/api/agent/status", headers=instr_h)
    assert st.status_code == 200
    body = st.json()
    assert body["orchestrator"] == "langgraph"
    assert body["gemini_configured"] is False
    assert body["model_id"] == "gemini-helium"
    assert body["fallback_models"] == ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-4-hydrogen"]
    assert "gemini_api_key" not in str(body).lower()
    assert "exam_blueprint" in body["supported_workflows"]

    # Student status omits instructor-only workflows
    s_st = client.get("/api/agent/status", headers=stud_h).json()
    assert "exam_blueprint" not in s_st["supported_workflows"]
    assert "study_planning" in s_st["supported_workflows"]

    # Run without GEMINI_API_KEY returns 503 cleanly (no fake responses!)
    run_res = client.post(
        "/api/agent/run",
        json={"message": "Explain normalization."},
        headers=stud_h,
    )
    assert run_res.status_code == 503
    assert "GEMINI_API_KEY" in run_res.json()["detail"]

    # Cross-role workflow blocked with 403
    assert (
        client.post(
            "/api/agent/run",
            json={"message": "Audit paper", "workflow": "paper_checking"},
            headers=stud_h,
        ).status_code
        == 403
    )

    # Unauthorized course blocked with 403
    with SessionLocal() as db:
        mth_id = db.query(Course).filter(Course.code == "MTH-201").first().id
    assert (
        client.post(
            "/api/agent/run",
            json={"message": "List CLOs", "course_id": mth_id},
            headers=instr_h,
        ).status_code
        == 403
    )

    # Deterministic API tool endpoints work with zero Gemini key
    mv = client.post(
        "/api/agent/tools/validate-marks",
        json={
            "total_marks": 30,
            "items": [
                {"label": "Q1", "marks": 10, "clo_code": "CLO-1"},
                {"label": "Q2", "marks": 15, "clo_code": "CLO-2"},
            ],
            "required_clos": ["CLO-1", "CLO-2"],
        },
        headers=instr_h,
    )
    assert mv.status_code == 200
    assert mv.json()["is_total_valid"] is False
    assert mv.json()["difference"] == -5.0

    sp = client.post(
        "/api/agent/tools/student-performance",
        json={
            "attempts": [
                {"clo_code": "CLO-1", "score": 9, "max_score": 10},
                {"clo_code": "CLO-2", "score": 4, "max_score": 10},
            ]
        },
        headers=stud_h,
    )
    assert sp.status_code == 200
    assert sp.json()["overall_percentage"] == 65.0
    assert sp.json()["weak_clos"] == ["CLO-2"]


def test_gemini_model_factory_sets_timeout_and_fails_fast(monkeypatch):
    from google.genai import types

    from app.ai.llm import get_gemini_chat_model, resolve_thinking_level_for_model
    from app.core.config import Settings

    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-not-called")
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_MODEL_ID", "gemini-helium")
    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "1")
    get_settings.cache_clear()

    try:
        defaults = Settings(_env_file=None)
        assert defaults.gemini_model_id == "gemini-helium"
        assert defaults.gemini_fallback_model_list == [
            "gemini-3.8-flash",
            "gemini-3.5-flash-lite",
            "gemini-4-hydrogen",
        ]
        assert defaults.gemini_max_retries == 1
        assert defaults.agent_max_tool_steps == 2

        # Model-aware thinking defaults
        assert resolve_thinking_level_for_model("gemini-helium", defaults) == types.ThinkingLevel.LOW
        assert resolve_thinking_level_for_model("gemini-3.8-flash", defaults) == types.ThinkingLevel.LOW
        assert resolve_thinking_level_for_model("gemini-3.5-flash-lite", defaults) == types.ThinkingLevel.MINIMAL
        assert resolve_thinking_level_for_model("gemini-4-hydrogen", defaults) == types.ThinkingLevel.LOW

        # Unsupported MINIMAL is safely clamped to LOW for 3.8-flash and 4-hydrogen
        forced_min = Settings(_env_file=None, gemini_thinking_level="MINIMAL")
        assert resolve_thinking_level_for_model("gemini-3.8-flash", forced_min) == types.ThinkingLevel.LOW
        assert resolve_thinking_level_for_model("gemini-4-hydrogen", forced_min) == types.ThinkingLevel.LOW
        assert resolve_thinking_level_for_model("gemini-helium", forced_min) == types.ThinkingLevel.MINIMAL
        assert resolve_thinking_level_for_model("gemini-3.5-flash-lite", forced_min) == types.ThinkingLevel.MINIMAL

        model = get_gemini_chat_model(model_id="gemini-3.5-flash-lite")
        assert model.timeout == 30.0
        assert model.max_retries == 1
        assert model.thinking_config == {"thinking_level": types.ThinkingLevel.MINIMAL}
    finally:
        get_settings.cache_clear()


class RaisingFakeChatModel(BaseChatModel):
    """Fake model that raises a specified exception without any network call."""

    error_message: str
    model: str = "fake-gemini-error"

    @property
    def _llm_type(self) -> str:
        return "raising-fake-chat"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "RaisingFakeChatModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise RuntimeError(self.error_message)


def test_agent_maps_429_503_and_timeout_errors_cleanly(agent_env):
    from fastapi import HTTPException

    _, SessionLocal, _ = agent_env
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "instructor@university.edu").first()

        # 429 rate limit
        with pytest.raises(HTTPException) as exc_429:
            run_assessment_agent(
                db=db,
                user=user,
                message="Hello",
                include_rag=False,
                llm_override=RaisingFakeChatModel(error_message="429 RESOURCE_EXHAUSTED quota exceeded"),
            )
        assert exc_429.value.status_code == 429
        assert "rate limit" in exc_429.value.detail.lower()

        # 503 unavailable / overloaded
        with pytest.raises(HTTPException) as exc_503:
            run_assessment_agent(
                db=db,
                user=user,
                message="Hello",
                include_rag=False,
                llm_override=RaisingFakeChatModel(error_message="503 UNAVAILABLE model overloaded"),
            )
        assert exc_503.value.status_code == 503
        assert "unavailable" in exc_503.value.detail.lower()

        # Timeout / DEADLINE_EXCEEDED
        with pytest.raises(HTTPException) as exc_504:
            run_assessment_agent(
                db=db,
                user=user,
                message="Hello",
                include_rag=False,
                llm_override=RaisingFakeChatModel(error_message="504 DEADLINE_EXCEEDED request timed out"),
            )
        assert exc_504.value.status_code == 504
        assert "timed out" in exc_504.value.detail.lower()


def test_automatic_model_failover_and_non_retryable_errors(agent_env, monkeypatch):
    from fastapi import HTTPException

    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-offline-failover")
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_MODEL_ID", "gemini-helium")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL_IDS", "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "25")
    monkeypatch.setenv("GEMINI_OVERALL_DEADLINE_SECONDS", "80")
    get_settings.cache_clear()

    _, SessionLocal, _ = agent_env
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "instructor@university.edu").first()

        # 1. Failover across 503 -> 504 -> 429 -> success on 4th model (each tried once!)
        called_models: list[str] = []

        def factory_4th_ok(model_id: str, timeout_s: float) -> BaseChatModel:
            called_models.append(model_id)
            if model_id == "gemini-helium":
                return RaisingFakeChatModel(error_message="503 UNAVAILABLE overloaded", model=model_id)
            if model_id == "gemini-3.8-flash":
                return RaisingFakeChatModel(error_message="504 DEADLINE_EXCEEDED timed out", model=model_id)
            if model_id == "gemini-3.5-flash-lite":
                return RaisingFakeChatModel(error_message="429 RESOURCE_EXHAUSTED quota", model=model_id)
            return ScriptedToolCallingChatModel(
                responses=[AIMessage(content="Recovered via fourth backup model.")],
                model=model_id,
            )

        ok_res = run_assessment_agent(
            db=db,
            user=user,
            message="Hello",
            include_rag=False,
            allow_tools=False,
            model_factory=factory_4th_ok,
        )
        assert called_models == ["gemini-helium", "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-4-hydrogen"]
        assert ok_res.model_id == "gemini-4-hydrogen"
        assert ok_res.fallback_used is True
        assert ok_res.attempted_models == called_models
        assert "Recovered via fourth backup model." in ok_res.answer

        # 2. Invalid API key MUST NOT fail over to backup models
        auth_called: list[str] = []

        def factory_auth_fail(model_id: str, timeout_s: float) -> BaseChatModel:
            auth_called.append(model_id)
            return RaisingFakeChatModel(error_message="401 API_KEY_INVALID invalid api key", model=model_id)

        with pytest.raises(HTTPException) as exc_auth:
            run_assessment_agent(
                db=db,
                user=user,
                message="Hello",
                include_rag=False,
                model_factory=factory_auth_fail,
            )
        assert exc_auth.value.status_code == 401
        assert auth_called == ["gemini-helium"]  # Stopped immediately!

        # 3. Malformed request (400) MUST NOT fail over
        bad_called: list[str] = []

        def factory_bad_req(model_id: str, timeout_s: float) -> BaseChatModel:
            bad_called.append(model_id)
            return RaisingFakeChatModel(error_message="400 INVALID_ARGUMENT malformed schema", model=model_id)

        with pytest.raises(HTTPException) as exc_bad:
            run_assessment_agent(
                db=db,
                user=user,
                message="Hello",
                include_rag=False,
                model_factory=factory_bad_req,
            )
        assert exc_bad.value.status_code == 400
        assert bad_called == ["gemini-helium"]

        # 4. All models failing reports every attempted model & error category
        def factory_all_fail(model_id: str, timeout_s: float) -> BaseChatModel:
            if model_id == "gemini-helium":
                return RaisingFakeChatModel(error_message="503 UNAVAILABLE", model=model_id)
            return RaisingFakeChatModel(error_message="504 DEADLINE_EXCEEDED", model=model_id)

        with pytest.raises(HTTPException) as exc_all:
            run_assessment_agent(
                db=db,
                user=user,
                message="Hello",
                include_rag=False,
                model_factory=factory_all_fail,
            )
        detail = exc_all.value.detail
        assert "gemini-helium [unavailable_503]" in detail
        assert "gemini-3.8-flash [timeout_504]" in detail
        assert "gemini-3.5-flash-lite [timeout_504]" in detail
        assert "gemini-4-hydrogen [timeout_504]" in detail


def test_allow_tools_false_skips_bind_tools(agent_env):
    class TrackingChatModel(ScriptedToolCallingChatModel):
        bind_tools_called: bool = False

        def bind_tools(self, tools: Any, **kwargs: Any) -> "TrackingChatModel":
            self.bind_tools_called = True
            return self

    _, SessionLocal, _ = agent_env
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "instructor@university.edu").first()
        tracker = TrackingChatModel(responses=[AIMessage(content='{"ok": true}')])
        res = run_assessment_agent(
            db=db,
            user=user,
            message="Return JSON",
            include_rag=False,
            allow_tools=False,
            llm_override=tracker,
        )
        assert tracker.bind_tools_called is False
        assert res.answer == '{"ok": true}'


def test_empty_chroma_skips_embedding_model_and_prefetch_saves_gemini_call(agent_env):
    from app.rag.service import index_document

    _, SessionLocal, storage_dir = agent_env

    class CountingEmbeddingProvider(DeterministicFakeEmbeddingProvider):
        def __init__(self):
            self.embed_query_calls = 0

        def embed_query(self, text: str) -> list[float]:
            self.embed_query_calls += 1
            return super().embed_query(text)

    counter = CountingEmbeddingProvider()
    empty_store = ChromaVectorStore(
        persist_dir=storage_dir / "chroma",
        collection_name=f"empty_rag_{storage_dir.parent.name}",
    )

    with SessionLocal() as db:
        cs314 = db.query(Course).filter(Course.code == "CS-314").first()
        instructor = db.query(User).filter(User.email == "instructor@university.edu").first()

        # 1. Empty store: agent makes 1 Gemini call and 0 embedding calls
        single_call_llm = ScriptedToolCallingChatModel(
            responses=[AIMessage(content="Here are the CLOs for CS-314.")]
        )
        res_empty = run_assessment_agent(
            db=db,
            user=instructor,
            message="Summarize the CLOs for this course.",
            course_id=cs314.id,
            llm_override=single_call_llm,
            embedding_provider=counter,
            vector_store=empty_store,
        )
        assert single_call_llm.call_index == 1
        assert counter.embed_query_calls == 0
        assert any(t.tool_name == "get_course_clos" for t in res_empty.tool_executions)

        # 2. Populated store: gather_context pre-loads RAG sources so agent still uses 1 Gemini call
        doc = AcademicDocument(
            course_id=cs314.id,
            uploaded_by_id=instructor.id,
            title="Normalization Notes",
            document_type="lecture_notes",
            file_name="norm.pdf",
            file_path="uploads/norm.pdf",
            visibility="course_members",
            clo_reference="CLO-2",
            extraction_status="completed",
            extracted_text="BCNF removes transitive dependencies.",
            extracted_content_json='{"format":"pdf","page_count":2,"pages":[{"page_number":2,"text":"BCNF removes transitive dependencies."}]}',
            is_indexed=False,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        index_document(db, doc, embedding_provider=counter, vector_store=empty_store)

        one_shot_llm = ScriptedToolCallingChatModel(
            responses=[AIMessage(content="BCNF removes transitive dependencies (Page 2).")]
        )
        res_rag = run_assessment_agent(
            db=db,
            user=instructor,
            message="Explain BCNF normalization.",
            course_id=cs314.id,
            llm_override=one_shot_llm,
            embedding_provider=counter,
            vector_store=empty_store,
        )
        assert one_shot_llm.call_index == 1
        assert counter.embed_query_calls == 1
        assert any(s.document_id == doc.id and s.page_number == 2 for s in res_rag.sources)


