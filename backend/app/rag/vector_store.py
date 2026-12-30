"""Persistent ChromaDB vector store wrapper for academic document chunks."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb

from app.core.config import get_settings
from app.rag.chunking import DocumentChunk

logger = logging.getLogger(__name__)


@dataclass
class VectorMatch:
    chunk_id: str
    text: str
    metadata: dict[str, Any]
    distance: float
    similarity_score: float


class ChromaVectorStore:
    """Manages persistent ChromaDB storage inside storage/chroma/."""

    def __init__(
        self,
        persist_dir: Path | None = None,
        collection_name: str | None = None,
    ) -> None:
        settings = get_settings()
        self.persist_dir = (persist_dir or settings.resolved_chroma_dir).resolve()
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name or settings.chroma_collection_name
        self._client = chromadb.PersistentClient(path=str(self.persist_dir))
        self._collection = self._get_or_create_collection()

    def _get_or_create_collection(self):
        return self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def refresh(self) -> None:
        """Re-acquire the Chroma collection handle (guards against external collection resets)."""
        self._client = chromadb.PersistentClient(path=str(self.persist_dir))
        self._collection = self._get_or_create_collection()

    def health_check(self) -> tuple[bool, int, str | None]:
        """Verify persistent ChromaDB storage is reachable and return total collection chunks."""
        try:
            total = int(self._collection.count())
            return True, total, None
        except Exception as exc:
            logger.warning("ChromaDB health check failed, retrying after refresh: %s", exc)
            try:
                self.refresh()
                total = int(self._collection.count())
                return True, total, None
            except Exception as retry_exc:
                return False, 0, f"{type(retry_exc).__name__}: {retry_exc}"

    def delete_document_chunks(self, document_id: int) -> None:
        """Delete all indexed chunks belonging to a specific document ID."""
        try:
            self._collection.delete(where={"document_id": int(document_id)})
        except Exception:
            self.refresh()
            self._collection.delete(where={"document_id": int(document_id)})

    def upsert_document_chunks(
        self,
        document_id: int,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
    ) -> None:
        """Replace all chunks for a document atomically (delete old then upsert new)."""
        self.delete_document_chunks(document_id)
        if not chunks:
            return
        self._collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata for c in chunks],
            embeddings=embeddings,
        )

    def count_chunks(self, where: dict[str, Any] | None = None) -> int:
        try:
            if where is None:
                return int(self._collection.count())
            existing = self._collection.get(where=where, include=[])
            return len(existing.get("ids", []))
        except Exception:
            self.refresh()
            if where is None:
                return int(self._collection.count())
            existing = self._collection.get(where=where, include=[])
            return len(existing.get("ids", []))

    def count_document_chunks(self, document_id: int) -> int:
        """Return actual chunk count stored in ChromaDB for a single document."""
        return self.count_chunks(where={"document_id": int(document_id)})

    def get_document_chunk_counts(self, document_ids: list[int] | None = None) -> dict[int, int]:
        """Return a mapping of document_id -> actual chunk count in ChromaDB."""
        where: dict[str, Any] | None = None
        if document_ids is not None:
            ids_clean = [int(d) for d in document_ids]
            if not ids_clean:
                return {}
            where = (
                {"document_id": ids_clean[0]}
                if len(ids_clean) == 1
                else {"document_id": {"$in": ids_clean}}
            )

        try:
            raw = self._collection.get(where=where, include=["metadatas"])
        except Exception:
            self.refresh()
            raw = self._collection.get(where=where, include=["metadatas"])

        counts: dict[int, int] = {}
        for meta in raw.get("metadatas") or []:
            if meta and "document_id" in meta:
                doc_id = int(meta["document_id"])
                counts[doc_id] = counts.get(doc_id, 0) + 1
        return counts

    def query(
        self,
        query_embedding: list[float],
        top_k: int = 5,
        where: dict[str, Any] | None = None,
    ) -> list[VectorMatch]:
        total = self.count_chunks(where=where)
        if total == 0:
            return []

        n_results = min(max(1, top_k), total)
        try:
            raw = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception:
            self.refresh()
            raw = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                where=where,
                include=["documents", "metadatas", "distances"],
            )

        ids = raw.get("ids", [[]])[0]
        docs = raw.get("documents", [[]])[0]
        metas = raw.get("metadatas", [[]])[0]
        dists = raw.get("distances", [[]])[0]

        matches: list[VectorMatch] = []
        for cid, text, meta, dist in zip(ids, docs, metas, dists):
            distance_val = float(dist)
            similarity = round(max(0.0, min(1.0, 1.0 - distance_val)), 4)
            matches.append(
                VectorMatch(
                    chunk_id=str(cid),
                    text=str(text),
                    metadata=dict(meta or {}),
                    distance=distance_val,
                    similarity_score=similarity,
                )
            )
        return matches


_STORE_CACHE: dict[tuple[str, str], ChromaVectorStore] = {}


def reset_vector_store_cache() -> None:
    """Clear cached Chroma handles (useful for tests and restart simulations)."""
    _STORE_CACHE.clear()


def get_vector_store() -> ChromaVectorStore:
    settings = get_settings()
    key = (str(settings.resolved_chroma_dir), settings.chroma_collection_name)
    if key not in _STORE_CACHE:
        _STORE_CACHE[key] = ChromaVectorStore(
            persist_dir=settings.resolved_chroma_dir,
            collection_name=settings.chroma_collection_name,
        )
    return _STORE_CACHE[key]
