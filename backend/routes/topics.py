from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..config import settings
from ..database import Topic, User, get_db
from ..limits import consume
from ..llm import LLMError, llm_http_error, require_llm
from ..models import TopicMapResponse
from ..topic_map import build_topic_map, past_questions_for_topic, topic_map_response

router = APIRouter(prefix="/topics", tags=["topics"])


@router.get("", response_model=TopicMapResponse)
def get_topics(subject: Optional[str] = Query(None), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return topic_map_response(db, user, subject or None)


@router.post("/build", response_model=TopicMapResponse)
async def build(subject: Optional[str] = Query(None), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_llm()
    if not settings.embeddings_ready:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Embeddings are not configured on the server.")
    consume(db, user.id, "topic_build")
    try:
        return await build_topic_map(db, user, subject or None)
    except LLMError as exc:
        db.rollback()
        raise llm_http_error(exc)


@router.get("/{topic_id}/past-questions")
def past_questions(topic_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    topic = db.query(Topic).filter(Topic.id == topic_id, Topic.user_id == user.id).first()
    if topic is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found")
    return {"topic_id": topic.id, "name": topic.name, "questions": past_questions_for_topic(db, user.id, topic.id)}
