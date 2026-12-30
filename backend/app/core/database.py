from collections.abc import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()
database_url = settings.resolved_database_url

connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}

engine = create_engine(database_url, connect_args=connect_args, future=True)


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:
    if database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def run_migrations(bind_engine: Engine) -> None:
    """Apply safe, forward-compatible SQLite column additions without recreating data."""
    if not str(bind_engine.url).startswith("sqlite"):
        return

    column_additions: dict[str, list[tuple[str, str]]] = {
        "courses": [
            ("department", "VARCHAR(120)"),
            ("academic_year", "VARCHAR(32)"),
            ("status", "VARCHAR(24) NOT NULL DEFAULT 'active'"),
        ],
        "clos": [
            ("topic_references", "TEXT"),
        ],
        "course_enrollments": [
            ("status", "VARCHAR(24) NOT NULL DEFAULT 'active'"),
        ],
        "academic_documents": [
            ("extraction_status", "VARCHAR(32) NOT NULL DEFAULT 'pending'"),
            ("extraction_error", "TEXT"),
            ("extracted_text", "TEXT"),
            ("extracted_content_json", "TEXT"),
            ("chunk_count", "INTEGER NOT NULL DEFAULT 0"),
            ("indexed_at", "DATETIME"),
            ("updated_at", "DATETIME"),
        ],
        "assignments": [
            ("objective", "TEXT"),
            ("source_type", "VARCHAR(24) NOT NULL DEFAULT 'structured'"),
            ("original_file_name", "VARCHAR(255)"),
            ("file_path", "VARCHAR(500)"),
            ("mime_type", "VARCHAR(120)"),
            ("file_size_bytes", "INTEGER"),
            ("selected_clos_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("questions_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("answer_key_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("answers_approved", "BOOLEAN NOT NULL DEFAULT 0"),
            ("answer_key_file_name", "VARCHAR(255)"),
            ("answer_key_file_path", "VARCHAR(500)"),
            ("answer_key_mime_type", "VARCHAR(120)"),
            ("answer_key_extracted_text", "TEXT"),
            ("instructor_notes", "TEXT"),
            ("allow_late_submissions", "BOOLEAN NOT NULL DEFAULT 0"),
            ("allow_resubmission_before_due", "BOOLEAN NOT NULL DEFAULT 1"),
            ("published_at", "DATETIME"),
        ],
    }

    with bind_engine.begin() as conn:
        for table_name, columns in column_additions.items():
            exists = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table_name},
            ).first()
            if not exists:
                continue

            existing_cols = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            for col_name, col_def in columns:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def init_db() -> None:
    """Create missing database tables and run forward-compatible migrations."""
    # Import models package so SQLAlchemy metadata includes every table.
    import app.models  # noqa: F401
    from app.models.base import Base

    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
