"""Embedding providers used by ingestion (documents) and retrieval (queries).

- gemini : Google `gemini-embedding-001` via the google-genai SDK (recommended for deployment)
- local  : ChromaDB's built-in all-MiniLM-L6-v2 ONNX model (free, offline after first download)
- fake   : deterministic hashed bag-of-words (offline tests only)

The provider name is part of the ChromaDB collection name, so switching providers starts a fresh
index rather than mixing incompatible vectors.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import random
import re
from typing import Protocol

from .config import settings

log = logging.getLogger("gapfinder.embeddings")


class EmbeddingProvider(Protocol):
    name: str
    dim: int

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


def _normalize(vec: list[float]) -> list[float]:
    n = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / n for v in vec]


class GeminiEmbeddings:
    name = "gemini"
    BATCH = 100

    def __init__(self) -> None:
        from google import genai
        from google.genai import types

        opts = types.HttpOptions(timeout=int(settings.GEMINI_TIMEOUT_SECONDS * 1000))
        self._clients = [genai.Client(api_key=k, http_options=opts) for k in settings.GEMINI_API_KEYS]
        if not self._clients:
            raise RuntimeError("No Gemini API key configured")
        self._active = 0  # index of the key currently in use
        self.model = settings.GEMINI_EMBEDDING_MODEL
        self.dim = settings.GEMINI_EMBEDDING_DIM

    def _rotate(self) -> bool:
        """Switch to the next API key. Returns False when there is no other key."""
        if len(self._clients) < 2:
            return False
        self._active = (self._active + 1) % len(self._clients)
        log.warning("Embedding requests switched to API key #%d", self._active + 1)
        return True

    async def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        from google.genai import types

        out: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH):
            batch = texts[i : i + self.BATCH]
            delay = 2.0
            for attempt in range(5):
                try:
                    resp = await self._clients[self._active].aio.models.embed_content(
                        model=self.model,
                        contents=batch,
                        config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=self.dim),
                    )
                    out.extend(_normalize(list(e.values)) for e in resp.embeddings)
                    break
                except Exception as exc:  # noqa: BLE001
                    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
                    key_problem = code in (401, 403, 429) or "api key" in str(exc).lower()
                    if key_problem and attempt < 4 and self._rotate():
                        log.warning("Embedding call failed on the current key (%s); retrying with the next key", str(exc)[:120])
                        continue
                    if attempt < 4 and (code in (429, 500, 503, 504) or any(k in str(exc).lower() for k in ("exhausted", "deadline", "timeout", "unavailable"))):
                        wait = delay + random.random()
                        log.warning("Embedding call failed (%s); retrying in %.1fs", exc, wait)
                        await asyncio.sleep(wait)
                        delay = min(delay * 2, 30)
                        continue
                    raise
        return out

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, "RETRIEVAL_DOCUMENT")

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text], "RETRIEVAL_QUERY"))[0]


class LocalEmbeddings:
    name = "local"
    dim = 384

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self._ef = DefaultEmbeddingFunction()

    def _run(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, v)) for v in self._ef(texts)]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            out.extend(await asyncio.to_thread(self._run, texts[i : i + 64]))
        return out

    async def embed_query(self, text: str) -> list[float]:
        return (await asyncio.to_thread(self._run, [text]))[0]


class FakeEmbeddings:
    """Hashed bag-of-words with bigrams. Good enough to make lexical matches rank first in tests."""

    name = "fake"
    dim = 256

    def _vec(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = re.findall(r"[a-z0-9]+", text.lower())
        grams = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        for g in grams:
            h = int(hashlib.md5(g.encode()).hexdigest(), 16)
            vec[h % self.dim] += 1.0 if (h >> 8) % 2 else -1.0
        return _normalize(vec)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


_provider: EmbeddingProvider | None = None


def get_embedder() -> EmbeddingProvider:
    global _provider
    if _provider is None:
        p = settings.EMBEDDING_PROVIDER
        if p == "local":
            _provider = LocalEmbeddings()
        elif p == "fake":
            _provider = FakeEmbeddings()
        else:
            if not settings.GEMINI_API_KEYS:
                raise RuntimeError("EMBEDDING_PROVIDER=gemini but GEMINI_API_KEY is not set")
            _provider = GeminiEmbeddings()
        log.info("Embedding provider: %s (dim=%s)", _provider.name, _provider.dim)
    return _provider


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
