"""Local Sentence Transformers embedding provider (no external LLM/Gemini calls)."""

from __future__ import annotations

import logging
from threading import Lock
from typing import Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingProvider(Protocol):
    model_name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerProvider:
    """Lazy-loaded local Sentence Transformers encoder with normalized vectors."""

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or get_settings().embedding_model_name
        self._model = None
        self._lock = Lock()

    def _load_model(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    logger.info("Loading local SentenceTransformer model: %s", self.model_name)
                    self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load_model()
        vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [vec.tolist() for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]


_DEFAULT_PROVIDER: SentenceTransformerProvider | None = None


def get_embedding_provider() -> SentenceTransformerProvider:
    global _DEFAULT_PROVIDER
    settings = get_settings()
    if _DEFAULT_PROVIDER is None or _DEFAULT_PROVIDER.model_name != settings.embedding_model_name:
        _DEFAULT_PROVIDER = SentenceTransformerProvider(settings.embedding_model_name)
    return _DEFAULT_PROVIDER
