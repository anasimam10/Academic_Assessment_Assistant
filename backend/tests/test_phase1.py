import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.core.security import verify_password
from app.main import app
from app.models import Base, User
from app.seed import seed_database


@pytest.fixture()
def client():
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

    def override_get_db():
        with TestingSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal
    app.dependency_overrides.clear()
    engine.dispose()


def test_health_endpoint(client):
    test_client, _ = client
    response = test_client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["phase"] == 7
    assert isinstance(data["gemini_configured"], bool)


def test_passwords_are_hashed(client):
    _, SessionLocal = client
    with SessionLocal() as db:
        instructor = db.query(User).filter(User.email == "instructor@university.edu").first()
        assert instructor is not None
        assert instructor.password_hash != "Instructor123!"
        assert instructor.password_hash.startswith("$2")
        assert verify_password("Instructor123!", instructor.password_hash) is True


def test_instructor_login_and_rbac(client):
    test_client, _ = client

    # Unauthenticated request rejected
    assert test_client.get("/api/instructor/dashboard").status_code == 401
    assert test_client.get("/api/auth/me").status_code == 401

    login_res = test_client.post(
        "/api/auth/login",
        json={"email": "instructor@university.edu", "password": "Instructor123!"},
    )
    assert login_res.status_code == 200
    body = login_res.json()
    assert body["user"]["role"] == "INSTRUCTOR"
    assert "access_token" in body

    # Authorized for instructor dashboard
    dash_res = test_client.get("/api/instructor/dashboard")
    assert dash_res.status_code == 200
    dash = dash_res.json()
    assert dash["courses_count"] == 2
    assert dash["clos_count"] == 5
    assert len(dash["modules"]) == 5

    # Forbidden on student dashboard
    assert test_client.get("/api/student/dashboard").status_code == 403

    # Courses list scoped to instructor
    courses_res = test_client.get("/api/courses")
    assert courses_res.status_code == 200
    assert len(courses_res.json()) == 2

    # Logout clears cookie
    assert test_client.post("/api/auth/logout").status_code == 200
    assert test_client.get("/api/auth/me").status_code == 401


def test_student_login_and_rbac(client):
    test_client, _ = client

    # Invalid password rejected
    bad_res = test_client.post(
        "/api/auth/login",
        json={"email": "student@university.edu", "password": "WrongPassword"},
    )
    assert bad_res.status_code == 401

    login_res = test_client.post(
        "/api/auth/login",
        json={"email": "student@university.edu", "password": "Student123!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    assert login_res.json()["user"]["role"] == "STUDENT"

    # Bearer token works on student dashboard
    headers = {"Authorization": f"Bearer {token}"}
    dash_res = test_client.get("/api/student/dashboard", headers=headers)
    assert dash_res.status_code == 200
    dash = dash_res.json()
    assert dash["enrolled_courses_count"] == 2
    assert len(dash["modules"]) == 5

    # Forbidden on instructor dashboard
    assert test_client.get("/api/instructor/dashboard", headers=headers).status_code == 403
