"""RAG pipeline package (Phase 3: chunking, local Sentence Transformers, ChromaDB retrieval)."""

from app.rag.chunking import DocumentChunk, chunk_academic_document
from app.rag.embeddings import EmbeddingProvider, SentenceTransformerProvider, get_embedding_provider
from app.rag.service import delete_document_vectors, index_document, search_documents
from app.rag.vector_store import ChromaVectorStore, VectorMatch, get_vector_store

__all__ = [
    "DocumentChunk",
    "chunk_academic_document",
    "EmbeddingProvider",
    "SentenceTransformerProvider",
    "get_embedding_provider",
    "ChromaVectorStore",
    "VectorMatch",
    "get_vector_store",
    "index_document",
    "delete_document_vectors",
    "search_documents",
]
