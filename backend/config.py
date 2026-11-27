"""Central configuration for the GapFinder backend.

All values come from environment variables (loaded from the project-root .env file).
Relative STORAGE_DIR values are resolved against the project root, not the CWD, so the
server behaves the same no matter where uvicorn is launched from.
"""
from __future__ import annotations

import os
import secrets
import logging
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

log = logging.getLogger("gapfinder.config")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    try:
        return int(raw) if raw not in (None, "") else default
    except ValueError:
        return default


def _path(name: str, default: Path) -> Path:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else (PROJECT_ROOT / p).resolve()


class Settings:
    # --- LLM / embeddings ---
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    # Extra keys used automatically when the primary key is rate-limited, out of quota or rejected
    GEMINI_API_KEYS: list[str] = [
        k.strip()
        for k in [os.getenv("GEMINI_API_KEY", "")] + os.getenv("GEMINI_API_KEYS_FALLBACK", "").split(",")
        if k.strip()
    ]
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip()
    GEMINI_FALLBACK_MODELS: list[str] = [
        m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-3.7-flash,gemini-3.8-flash").split(",") if m.strip()
    ]
    GEMINI_THINKING_LEVEL: str = os.getenv("GEMINI_THINKING_LEVEL", "low").strip().lower()  # 3.x models
    LLM_RETRIES: int = max(1, _int("LLM_RETRIES", 3))
    GEMINI_TIMEOUT_SECONDS: int = max(10, _int("GEMINI_TIMEOUT_SECONDS", 60))
    GEMINI_COOLDOWN_SECONDS: int = max(30, _int("GEMINI_COOLDOWN_SECONDS", 600))
    GEMINI_EMBEDDING_MODEL: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001").strip()
    GEMINI_THINKING_BUDGET: int = _int("GEMINI_THINKING_BUDGET", 0)
    GEMINI_EMBEDDING_DIM: int = _int("GEMINI_EMBEDDING_DIM", 768)
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "gemini").strip().lower()  # gemini | mock
    EMBEDDING_PROVIDER: str = os.getenv("EMBEDDING_PROVIDER", "gemini").strip().lower()  # gemini | local | fake
    LLM_CONCURRENCY: int = max(1, _int("LLM_CONCURRENCY", 3))

    # --- auth ---
    JWT_SECRET: str = os.getenv("JWT_SECRET", "").strip()
    JWT_EXPIRE_HOURS: int = _int("JWT_EXPIRE_HOURS", 168)
    INVITE_CODE: str = os.getenv("INVITE_CODE", "").strip()

    # --- storage ---
    STORAGE_DIR: Path = _path("STORAGE_DIR", PROJECT_ROOT / "storage")
    # Empty -> SQLite file in STORAGE_DIR. A postgresql:// URL (Neon, Railway Postgres, ...) switches the
    # relational store; uploads and the vector index stay in STORAGE_DIR.
    DATABASE_URL: str = os.getenv("DATABASE_URL", "").strip()

    # --- web ---
    FRONTEND_ORIGINS: list[str] = [
        o.strip() for o in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",") if o.strip()
    ]

    # --- limits ---
    MAX_UPLOADS_PER_DAY: int = _int("MAX_UPLOADS_PER_DAY", 10)
    MAX_QUIZZES_PER_DAY: int = _int("MAX_QUIZZES_PER_DAY", 10)
    MAX_CHAT_PER_DAY: int = _int("MAX_CHAT_PER_DAY", 60)
    MAX_UPLOAD_MB: int = _int("MAX_UPLOAD_MB", 15)
    MAX_PDF_PAGES: int = _int("MAX_PDF_PAGES", 80)

    # --- pipeline tuning ---
    CHUNK_SIZE: int = _int("CHUNK_SIZE", 600)
    CHUNK_OVERLAP: int = _int("CHUNK_OVERLAP", 100)
    RETRIEVAL_TOP_K: int = _int("RETRIEVAL_TOP_K", 4)
    QUESTIONS_PER_TOPIC: int = _int("QUESTIONS_PER_TOPIC", 2)
    MAX_TOPICS_PER_QUIZ: int = _int("MAX_TOPICS_PER_QUIZ", 8)

    SEED_DEMO_ON_STARTUP: bool = _bool("SEED_DEMO_ON_STARTUP", True)
    DEMO_EMAIL: str = "student@demo.com"
    DEMO_PASSWORD: str = "demo123"
    DEMO_TEACHER_EMAIL: str = "teacher@demo.com"
    DEMO_PARENT_EMAIL: str = "parent@demo.com"
    DEMO_CLASS_CODE: str = "BIO101"

    def __init__(self) -> None:
        if not self.JWT_SECRET:
            # Tokens will stop working after a restart; fine for local dev, not for deployment.
            self.JWT_SECRET = secrets.token_urlsafe(48)
            log.warning("JWT_SECRET is not set; generated a temporary one. Set it in .env for deployment.")
        self.UPLOAD_DIR = self.STORAGE_DIR / "uploads"
        self.CHROMA_DIR = self.STORAGE_DIR / "chroma_db"
        self.DB_PATH = self.STORAGE_DIR / "study_app.db"
        for d in (self.STORAGE_DIR, self.UPLOAD_DIR, self.CHROMA_DIR):
            d.mkdir(parents=True, exist_ok=True)

    @property
    def llm_ready(self) -> bool:
        return self.LLM_PROVIDER == "mock" or bool(self.GEMINI_API_KEYS)

    @property
    def embeddings_ready(self) -> bool:
        return self.EMBEDDING_PROVIDER in {"local", "fake"} or bool(self.GEMINI_API_KEYS)

    @property
    def sqlalchemy_url(self) -> str:
        url = self.DATABASE_URL
        if not url:
            return f"sqlite:///{self.DB_PATH}"
        # SQLAlchemy needs an explicit driver; use psycopg 3 for any plain postgres URL
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def uses_sqlite(self) -> bool:
        return self.sqlalchemy_url.startswith("sqlite")

    @property
    def database_label(self) -> str:
        """Safe description for logs and /health (never includes credentials)."""
        if self.uses_sqlite:
            return f"sqlite ({self.DB_PATH.name})"
        host = self.sqlalchemy_url.split("@")[-1].split("/")[0]
        return f"postgresql ({host})"


settings = Settings()


def to_stored_path(path: Path) -> str:
    """Path under STORAGE_DIR -> portable relative string ('uploads/1/5_notes.pdf')."""
    try:
        return path.resolve().relative_to(settings.STORAGE_DIR.resolve()).as_posix()
    except ValueError:
        return str(path)


def resolve_stored_path(stored: str) -> Path:
    """Relative stored path -> absolute under STORAGE_DIR. Also rebases old absolute paths whose
    storage folder has since moved (e.g. the project was relocated or deployed with another STORAGE_DIR)."""
    p = Path(stored)
    if not p.is_absolute():
        return settings.STORAGE_DIR / p
    if p.exists():
        return p
    parts = p.parts
    if "uploads" in parts:
        idx = len(parts) - 1 - parts[::-1].index("uploads")
        return settings.UPLOAD_DIR.joinpath(*parts[idx + 1 :])
    return p
