import json

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..config import settings
from ..database import QuizAttempt, QuizQuestion, Topic, User, get_db
from ..diagnostic import attempt_to_dict, generate_quiz, grade_attempt
from ..limits import consume
from ..llm import LLMError, get_llm, llm_http_error, require_llm
from ..models import AttemptOut, AttemptSummary, QuestionTrace, QuizStartIn, SubmitIn

router = APIRouter(prefix="/quiz", tags=["quiz"])


def _own_attempt(db: Session, user: User, attempt_id: int) -> QuizAttempt:
    attempt = db.query(QuizAttempt).filter(QuizAttempt.id == attempt_id, QuizAttempt.user_id == user.id).first()
    if attempt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    return attempt


@router.post("/start", response_model=AttemptOut)
async def start_quiz(body: QuizStartIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_llm()
    consume(db, user.id, "quiz")
    try:
        attempt = await generate_quiz(db, user, body.topic_ids, body.questions_per_topic, body.subject or None)
    except LLMError as exc:
        db.rollback()
        raise llm_http_error(exc)
    return attempt_to_dict(db, attempt)


@router.get("/attempts", response_model=list[AttemptSummary])
def list_attempts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(QuizAttempt).filter(QuizAttempt.user_id == user.id).order_by(QuizAttempt.id.desc()).all()
    return [
        AttemptSummary(id=a.id, status=a.status, created_at=a.created_at, total_questions=a.total_questions, correct_count=a.correct_count, score_pct=a.score_pct)
        for a in rows
    ]


@router.get("/attempts/{attempt_id}", response_model=AttemptOut)
def get_attempt(attempt_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return attempt_to_dict(db, _own_attempt(db, user, attempt_id))


@router.post("/attempts/{attempt_id}/submit", response_model=AttemptOut)
async def submit_attempt(attempt_id: int, body: SubmitIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_llm()
    attempt = _own_attempt(db, user, attempt_id)
    answers = {a.question_id: a.answer for a in body.answers}
    try:
        attempt = await grade_attempt(db, user, attempt, answers)
    except LLMError as exc:
        db.rollback()
        raise llm_http_error(exc)
    return attempt_to_dict(db, attempt)


@router.get("/questions/{question_id}/trace", response_model=QuestionTrace)
def question_trace(question_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Shows exactly what was retrieved (Stage A) and what the model was asked (Stage B)."""
    q = (
        db.query(QuizQuestion)
        .join(QuizAttempt, QuizAttempt.id == QuizQuestion.attempt_id)
        .filter(QuizQuestion.id == question_id, QuizAttempt.user_id == user.id)
        .first()
    )
    if q is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    topic = db.get(Topic, q.topic_id)
    chunks = json.loads(q.source_chunks_json or "[]")
    try:
        model_name = getattr(get_llm(), "last_used", None) or get_llm().model
    except Exception:  # noqa: BLE001
        model_name = settings.GEMINI_MODEL
    return QuestionTrace(
        question_id=q.id,
        topic_name=topic.name if topic else "Topic",
        retrieval={
            "query": f"{topic.name}. {topic.description}" if topic else "",
            "vector_store": "ChromaDB (persistent, per-user collection)",
            "embedding_provider": settings.EMBEDDING_PROVIDER,
            "filter": {"doc_type": {"$in": ["notes"]}},
            "top_k": settings.RETRIEVAL_TOP_K,
            "chunks": chunks,
        },
        generation={
            "model": model_name,
            "prompt": q.generation_prompt,
            "output": {
                "question_type": q.question_type,
                "question": q.question,
                "options": json.loads(q.options_json or "[]"),
                "correct_answer": q.correct_answer if q.attempt.status == "graded" else "(hidden until graded)",
                "explanation": q.explanation if q.attempt.status == "graded" else "(hidden until graded)",
                "citation": q.citation,
            },
        },
    )
