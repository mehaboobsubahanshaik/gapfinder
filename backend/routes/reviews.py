"""Spaced-repetition reminders: what to revise today, upcoming reviews, and an iCalendar feed that
calendar apps can subscribe to (reminders without any email service)."""
from datetime import datetime

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..analytics import ics_calendar, mark_reviewed, review_list
from ..auth import decode_token, require_role
from ..database import Topic, User, get_db
from ..models import ReviewOut

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("")
def reviews(student: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    items = review_list(db, student.id)
    return {
        "due": [ReviewOut(**r) for r in items if r["due"]],
        "upcoming": [ReviewOut(**r) for r in items if not r["due"]][:12],
        "total": len(items),
        "generated_at": datetime.utcnow(),
    }


@router.post("/{topic_id}/done", response_model=ReviewOut)
def done(topic_id: int, student: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    topic = db.query(Topic).filter(Topic.id == topic_id, Topic.user_id == student.id).first()
    if topic is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found")
    item = mark_reviewed(db, student.id, topic_id)
    db.commit()
    return ReviewOut(
        topic_id=topic.id,
        topic=topic.name,
        subject=topic.subject or "General",
        status=item.last_status,
        interval_days=item.interval_days,
        streak=item.streak,
        next_review_at=item.next_review_at,
        due=False,
    )


@router.get("/calendar.ics")
def calendar(token: str = Query(..., description="Login token (calendar apps cannot send headers)"), db: Session = Depends(get_db)):
    try:
        payload = decode_token(token)
        user = db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        user = None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
    body = ics_calendar(review_list(db, user.id), owner=str(user.id))
    return PlainTextResponse(body, media_type="text/calendar", headers={"Content-Disposition": 'attachment; filename="gapfinder-reviews.ics"'})
