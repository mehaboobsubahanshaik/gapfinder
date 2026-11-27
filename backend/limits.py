"""Per-user daily usage caps. Every LLM-spending action goes through `consume`."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .config import settings
from .database import UsageEvent

_LIMITS = {
    "upload": settings.MAX_UPLOADS_PER_DAY,
    "topic_build": settings.MAX_QUIZZES_PER_DAY,
    "quiz": settings.MAX_QUIZZES_PER_DAY,
    "plan": settings.MAX_QUIZZES_PER_DAY * 2,
    "chat": settings.MAX_CHAT_PER_DAY,
}


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def usage_today(db: Session, user_id: int) -> dict[str, dict[str, int]]:
    rows = db.query(UsageEvent).filter(UsageEvent.user_id == user_id, UsageEvent.day == _today()).all()
    used = {r.action: r.count for r in rows}
    return {k: {"used": used.get(k, 0), "limit": v} for k, v in _LIMITS.items()}


def consume(db: Session, user_id: int, action: str) -> None:
    """Increment the counter for `action` or raise 429 when the daily cap is reached."""
    limit = _LIMITS.get(action)
    day = _today()
    row = (
        db.query(UsageEvent)
        .filter(UsageEvent.user_id == user_id, UsageEvent.action == action, UsageEvent.day == day)
        .first()
    )
    if row is None:
        row = UsageEvent(user_id=user_id, action=action, day=day, count=0)
        db.add(row)
    if limit is not None and row.count >= limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Daily limit reached for {action.replace('_', ' ')} ({limit} per day). Try again tomorrow.",
        )
    row.count += 1
    db.commit()
