"""ChromaDB persistence: one collection per user (and per embedding provider).

Embeddings are computed by `embeddings.py` and passed in explicitly, so ChromaDB never calls a
model itself. This file is pure storage/search and contains no generation logic.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

import chromadb

from .config import settings
from .embeddings import get_embedder

log = logging.getLogger("gapfinder.vectors")

_client: Optional[chromadb.ClientAPI] = None


def get_client() -> chromadb.ClientAPI:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(
            path=str(settings.CHROMA_DIR),
            settings=chromadb.Settings(anonymized_telemetry=False, allow_reset=False),
        )
    return _client


def collection_name(user_id: int) -> str:
    return f"user_{user_id}_{get_embedder().name}"


def get_collection(user_id: int):
    return get_client().get_or_create_collection(
        name=collection_name(user_id),
        metadata={"hnsw:space": "cosine"},
        embedding_function=None,
    )


def add_chunks(
    user_id: int,
    ids: list[str],
    texts: list[str],
    metadatas: list[dict[str, Any]],
    embeddings: list[list[float]],
) -> None:
    if not ids:
        return
    col = get_collection(user_id)
    # Chroma caps batch sizes; 500 keeps well under every version's limit.
    for i in range(0, len(ids), 500):
        col.upsert(
            ids=ids[i : i + 500],
            documents=texts[i : i + 500],
            metadatas=metadatas[i : i + 500],
            embeddings=embeddings[i : i + 500],
        )


def query(
    user_id: int,
    query_embedding: list[float],
    top_k: int = 4,
    where: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Return the top_k nearest chunks as dicts with content, metadata and similarity (0..1)."""
    col = get_collection(user_id)
    if col.count() == 0:
        return []
    kwargs: dict[str, Any] = {
        "query_embeddings": [query_embedding],
        "n_results": min(top_k, col.count()),
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where
    res = col.query(**kwargs)
    out: list[dict[str, Any]] = []
    for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        out.append({"content": doc, "metadata": dict(meta), "similarity": round(1.0 - float(dist), 4)})
    return out


def get_where(user_id: int, where: dict[str, Any], limit: int = 2000) -> list[dict[str, Any]]:
    """Fetch chunks by metadata filter (used to assemble syllabus / past-paper text)."""
    col = get_collection(user_id)
    if col.count() == 0:
        return []
    res = col.get(where=where, limit=limit, include=["documents", "metadatas"])
    rows = [{"content": d, "metadata": dict(m)} for d, m in zip(res["documents"], res["metadatas"])]
    rows.sort(key=lambda r: (r["metadata"].get("document_id", 0), r["metadata"].get("page", 0), r["metadata"].get("chunk_index", 0)))
    return rows


def delete_document(user_id: int, document_id: int) -> None:
    col = get_collection(user_id)
    try:
        col.delete(where={"document_id": document_id})
    except Exception as exc:  # noqa: BLE001
        log.warning("Chroma delete failed for document %s: %s", document_id, exc)


def count(user_id: int, where: Optional[dict[str, Any]] = None) -> int:
    col = get_collection(user_id)
    if not where:
        return col.count()
    res = col.get(where=where, include=[])
    return len(res["ids"])


def citation_for(meta: dict[str, Any]) -> str:
    """Human-readable citation: 'Notes.pdf, Chapter 3 > Section 2, Page 14'."""
    parts = [str(meta.get("filename", "document"))]
    section = meta.get("section") or ""
    if section:
        parts.append(section)
    if meta.get("page"):
        parts.append(f"Page {meta['page']}")
    return ", ".join(parts)
