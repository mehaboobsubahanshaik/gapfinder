"""GapFinder - FastAPI entry point.

Run locally:   uvicorn backend.main:app --reload --port 8000
API docs:      http://localhost:8000/docs
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import PROJECT_ROOT, settings
from .database import SessionLocal, init_db
from .rag_engine import PIPELINE_DESCRIPTION
from .routes import auth, chat, classes, documents, family, lms, quiz, report, reviews, topics

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("gapfinder")


async def _seed_in_background() -> None:
    from .seed_demo import ensure_demo

    db = SessionLocal()
    try:
        await ensure_demo(db)
    except Exception as exc:  # noqa: BLE001 - never block startup on seeding
        log.warning("Demo seeding skipped: %s", exc)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    if settings.llm_ready and settings.LLM_PROVIDER != "mock":
        try:
            from .llm import get_llm

            # Probes the primary model at startup and re-probes cooled-down models periodically.
            asyncio.create_task(get_llm().health_loop())
        except Exception as exc:  # noqa: BLE001
            log.warning("LLM health loop not started: %s", exc)
    if settings.SEED_DEMO_ON_STARTUP:
        # Runs after the server starts accepting requests so health checks pass immediately.
        asyncio.create_task(_seed_in_background())
    log.info(
        "GapFinder ready | llm=%s (%s) ready=%s keys=%d | embeddings=%s | db=%s | storage=%s",
        settings.LLM_PROVIDER,
        settings.GEMINI_MODEL,
        settings.llm_ready,
        len(settings.GEMINI_API_KEYS),
        settings.EMBEDDING_PROVIDER,
        settings.database_label,
        settings.STORAGE_DIR,
    )
    yield


app = FastAPI(
    title="GapFinder",
    version="1.0.0",
    description="Diagnostic study assistant: upload -> test -> find weak spots -> plan -> re-test.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.FRONTEND_ORIGINS,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API = "/api"
app.include_router(auth.router, prefix=API)
app.include_router(documents.router, prefix=API)
app.include_router(topics.router, prefix=API)
app.include_router(quiz.router, prefix=API)
app.include_router(report.router, prefix=API)
app.include_router(chat.router, prefix=API)
app.include_router(classes.router, prefix=API)
app.include_router(family.router, prefix=API)
app.include_router(reviews.router, prefix=API)
app.include_router(lms.router, prefix=API)


@app.get("/health", tags=["meta"])
def health():
    llm_status = None
    if settings.llm_ready:
        try:
            from .llm import get_llm

            llm_status = get_llm().status()
        except Exception as exc:  # noqa: BLE001
            llm_status = {"error": str(exc)[:200]}
    return {
        "status": "ok",
        "llm_provider": settings.LLM_PROVIDER,
        "llm_model": settings.GEMINI_MODEL,
        "llm_ready": settings.llm_ready,
        "llm": llm_status,
        "embedding_provider": settings.EMBEDDING_PROVIDER,
        "embeddings_ready": settings.embeddings_ready,
        "database": settings.database_label,
    }


@app.get(f"{API}/meta/pipeline", tags=["meta"])
def pipeline():
    """Machine-readable explanation of where retrieval and generation happen (also in the README)."""
    return {
        **PIPELINE_DESCRIPTION,
        "config": {
            "llm_model": settings.GEMINI_MODEL,
            "embedding_provider": settings.EMBEDDING_PROVIDER,
            "chunk_size": settings.CHUNK_SIZE,
            "chunk_overlap": settings.CHUNK_OVERLAP,
            "retrieval_top_k": settings.RETRIEVAL_TOP_K,
            "questions_per_topic": settings.QUESTIONS_PER_TOPIC,
            "thresholds": {"weak_below_pct": 50, "medium_below_pct": 80},
            "priority_formula": "(1 - accuracy) * (1 + 0.2 * past_paper_frequency)",
        },
    }


@app.exception_handler(Exception)
async def unhandled(_request: Request, exc: Exception):
    log.exception("Unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": f"Server error: {type(exc).__name__}: {exc}"})


# Optional: serve a built frontend from the same process (used when not deploying the UI to Vercel).
_dist = PROJECT_ROOT / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = _dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")
