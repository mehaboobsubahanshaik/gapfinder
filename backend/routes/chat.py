import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import ChatMessage, Topic, User, get_db
from ..limits import consume
from ..llm import LLMError, llm_http_error, require_llm
from ..models import ChatIn, ChatMessageOut, ChatOut, SourceChunk
from ..rag_engine import answer_grounded

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatOut)
async def chat(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_llm()
    topic = db.query(Topic).filter(Topic.id == body.topic_id, Topic.user_id == user.id).first()
    if topic is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found")
    consume(db, user.id, "chat")
    history_rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == user.id, ChatMessage.topic_id == topic.id)
        .order_by(ChatMessage.id.desc())
        .limit(6)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(history_rows)]
    try:
        answer, blocks = await answer_grounded(user.id, topic.name, body.message, history, subject=topic.subject or None)
    except LLMError as exc:
        raise llm_http_error(exc)
    citations = []
    for b in blocks:
        if b["citation"] not in citations:
            citations.append(b["citation"])
    db.add(ChatMessage(user_id=user.id, topic_id=topic.id, role="user", content=body.message))
    db.add(ChatMessage(user_id=user.id, topic_id=topic.id, role="assistant", content=answer, citations_json=json.dumps(citations)))
    db.commit()
    return ChatOut(
        answer=answer,
        citations=citations,
        retrieved=[SourceChunk(content=b["content"], citation=b["citation"], metadata=b["metadata"]) for b in blocks],
    )


@router.get("/{topic_id}", response_model=list[ChatMessageOut])
def history(topic_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.user_id == user.id, ChatMessage.topic_id == topic_id)
        .order_by(ChatMessage.id.asc())
        .limit(50)
        .all()
    )
    return [ChatMessageOut(role=m.role, content=m.content, citations=json.loads(m.citations_json or "[]"), created_at=m.created_at) for m in rows]
