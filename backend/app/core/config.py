import logging
import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Application settings loaded from environment variables and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI Academic Assessment Assistant"
    environment: str = "development"
    debug: bool = True
    phase: int = 7

    database_url: str = "sqlite:///../storage/academic_assistant.db"
    storage_dir: str = "../storage"
    max_upload_size_bytes: int = 15 * 1024 * 1024  # 15 MB
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Phase 3 RAG settings (local Sentence Transformers + ChromaDB)
    embedding_model_name: str = "all-MiniLM-L6-v2"
    chroma_collection_name: str = "academic_documents"
    rag_chunk_size: int = 750
    rag_chunk_overlap: int = 120

    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 120
    auth_cookie_name: str = "aaa_session"
    auth_cookie_secure: bool = False

    # Phase 4+ Central Academic Assessment Agent (Gemini Developer API Free Tier).
    # Must NEVER be exposed to the frontend.
    # Model selection & failover order are controlled strictly via backend/.env.
    gemini_enabled: bool = True
    gemini_api_key: str = ""
    gemini_model_id: str = "gemini-helium"
    gemini_fallback_model_ids: str = "gemini-3.8-flash,gemini-3.5-flash-lite,gemini-4-hydrogen"
    gemini_thinking_level: str = ""  # Empty = use model-aware default
    gemini_model_thinking_levels: str = ""  # Optional override JSON/CSV e.g. "gemini-helium:LOW,gemini-3.5-flash-lite:MINIMAL"
    agent_temperature: float = 0.2
    gemini_timeout_seconds: float = 30.0
    gemini_overall_deadline_seconds: float = 85.0
    gemini_max_retries: int = 1
    agent_max_tool_steps: int = 2

    @property
    def gemini_fallback_model_list(self) -> List[str]:
        return [m.strip() for m in self.gemini_fallback_model_ids.split(",") if m.strip()]

    @property
    def gemini_model_chain(self) -> List[str]:
        """Ordered, deduplicated model chain: primary first, then backups."""
        chain: List[str] = []
        primary = self.gemini_model_id.strip()
        if primary:
            chain.append(primary)
        for fb in self.gemini_fallback_model_list:
            if fb not in chain:
                chain.append(fb)
        return chain

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_storage_dir(self) -> Path:
        path = Path(self.storage_dir)
        if not path.is_absolute():
            path = (BACKEND_DIR / path).resolve()
        return path

    @property
    def resolved_chroma_dir(self) -> Path:
        chroma_dir = (self.resolved_storage_dir / "chroma").resolve()
        chroma_dir.mkdir(parents=True, exist_ok=True)
        return chroma_dir

    @property
    def resolved_exports_dir(self) -> Path:
        exports_dir = (self.resolved_storage_dir / "exports").resolve()
        exports_dir.mkdir(parents=True, exist_ok=True)
        return exports_dir

    @property
    def resolved_database_url(self) -> str:
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix) and not self.database_url.endswith(":memory:"):
            raw_path = self.database_url[len(prefix) :]
            db_path = Path(raw_path)
            if not db_path.is_absolute():
                db_path = (BACKEND_DIR / db_path).resolve()
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"{prefix}{db_path.as_posix()}"
        return self.database_url

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_enabled and self.gemini_api_key.strip() and self.gemini_model_id.strip())


_EPHEMERAL_DEV_SECRET: str | None = None


def get_jwt_secret_key(settings: Settings) -> str:
    """Return configured JWT secret, or an ephemeral per-process dev secret."""
    global _EPHEMERAL_DEV_SECRET
    if settings.jwt_secret_key.strip():
        return settings.jwt_secret_key.strip()
    if _EPHEMERAL_DEV_SECRET is None:
        logger.warning(
            "JWT_SECRET_KEY is not set; using an ephemeral secret for this process. "
            "Configure JWT_SECRET_KEY in backend/.env for persistent sessions."
        )
        _EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(32)
    return _EPHEMERAL_DEV_SECRET


@lru_cache
def get_settings() -> Settings:
    return Settings()
