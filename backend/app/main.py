from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    agent,
    assignment_submissions,
    auth,
    courses,
    documents,
    health,
    instructor,
    instructor_modules,
    notifications,
    rag,
    student,
    student_modules,
)
from app.core.config import get_settings
from app.core.database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.resolved_storage_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("uploads", "assignments", "assignments/answer_keys", "submissions", "exports", "chroma"):
        (settings.resolved_storage_dir / sub).mkdir(parents=True, exist_ok=True)
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="AI Academic Assessment Assistant API — Complete v1.0 (Phases 1–7).",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health.router, prefix="/api")
    application.include_router(auth.router, prefix="/api")
    application.include_router(courses.router, prefix="/api")
    application.include_router(documents.router, prefix="/api")
    application.include_router(rag.router, prefix="/api")
    application.include_router(agent.router, prefix="/api")
    application.include_router(instructor_modules.router, prefix="/api")
    application.include_router(assignment_submissions.router, prefix="/api")
    application.include_router(instructor.router, prefix="/api")
    application.include_router(notifications.router, prefix="/api")
    application.include_router(student_modules.router, prefix="/api")
    application.include_router(student.router, prefix="/api")

    return application


app = create_app()
