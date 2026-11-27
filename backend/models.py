"""Pydantic schemas.

Two groups live here:
1. Structured-output schemas handed to Gemini as `response_schema` (the model must return
   JSON matching them) - TopicMapOut, ExtractedQuestionsOut, QuizOut, EvaluationOut,
   GapReasonsOut, PlanNotesOut.
2. Request / response schemas for the REST API.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# 1. LLM structured outputs
# ---------------------------------------------------------------------------


class TopicOut(BaseModel):
    name: str = Field(description="Short topic title exactly as the syllabus names it")
    description: str = Field(default="", description="One sentence on what the topic covers")
    subtopics: list[str] = Field(default_factory=list, description="Subtopic titles under this topic")


class TopicMapOut(BaseModel):
    topics: list[TopicOut]


class ExtractedQuestion(BaseModel):
    text: str = Field(description="The full question text")
    marks: int = Field(default=0, description="Marks allotted if printed, else 0")
    page: int = Field(default=1, description="Page number the question appears on")


class ExtractedQuestionsOut(BaseModel):
    questions: list[ExtractedQuestion]


class GeneratedQuestion(BaseModel):
    question_type: str = Field(description="'mcq' or 'short'")
    question: str
    options: list[str] = Field(default_factory=list, description="Exactly 4 options for mcq, empty for short")
    correct_answer: str = Field(description="For mcq the full text of the correct option; for short a model answer")
    explanation: str = Field(description="Why the answer is correct, grounded in the context")
    citation: str = Field(description="One of the citation strings given in the context, copied exactly")


class QuizOut(BaseModel):
    questions: list[GeneratedQuestion]


class EvalResult(BaseModel):
    question_id: int
    is_correct: bool
    feedback: str = Field(description="2-3 sentences explaining why the student's answer is right or wrong")


class EvaluationOut(BaseModel):
    results: list[EvalResult]


class GapReason(BaseModel):
    topic_id: int
    reason: str = Field(description="One concise diagnostic sentence naming the specific sub-concepts missed")


class GapReasonsOut(BaseModel):
    reasons: list[GapReason]


class PlanNote(BaseModel):
    topic_id: int
    focus: str = Field(description="What exactly to revise for this topic, referencing the cited sections")
    tips: list[str] = Field(default_factory=list, description="Up to 3 short study actions")


class PlanNotesOut(BaseModel):
    notes: list[PlanNote]


# ---------------------------------------------------------------------------
# 2. API schemas
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


ROLES = ("student", "teacher", "parent")


class RegisterIn(BaseModel):
    email: str
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(default="", max_length=120)
    invite_code: str = ""
    role: str = "student"

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        v = (v or "student").strip().lower()
        if v not in ROLES:
            raise ValueError("role must be student, teacher or parent")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address")
        return v


class LoginIn(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return v.strip().lower()


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: str
    share_code: Optional[str] = None
    classes: list[dict[str, Any]] = []


class AuthOut(BaseModel):
    token: str
    user: UserOut


class DocumentOut(BaseModel):
    id: int
    filename: str
    doc_type: str
    subject: str
    page_count: int
    chunk_count: int
    sections: list[str] = []
    uploaded_at: datetime


class SubtopicOut(BaseModel):
    id: int
    name: str


class TopicNode(BaseModel):
    id: int
    name: str
    subject: str = "General"
    description: str
    past_paper_frequency: int
    exam_weightage: float
    subtopics: list[SubtopicOut] = []


class TopicMapResponse(BaseModel):
    topics: list[TopicNode]
    subjects: list[str] = []
    past_questions_mapped: int = 0
    syllabus_docs: int = 0
    notes_docs: int = 0
    past_paper_docs: int = 0


class QuizStartIn(BaseModel):
    topic_ids: list[int] = Field(default_factory=list)
    subject: Optional[str] = None
    questions_per_topic: Optional[int] = Field(default=None, ge=1, le=4)


class QuestionPublic(BaseModel):
    id: int
    topic_id: int
    topic_name: str
    order_index: int
    question_type: str
    question: str
    options: list[str]
    citation: str
    # Only present after grading
    student_answer: Optional[str] = None
    is_correct: Optional[bool] = None
    correct_answer: Optional[str] = None
    explanation: Optional[str] = None
    feedback: Optional[str] = None


class AttemptOut(BaseModel):
    id: int
    status: str
    created_at: datetime
    submitted_at: Optional[datetime] = None
    total_questions: int
    correct_count: int
    score_pct: float
    questions: list[QuestionPublic] = []


class AttemptSummary(BaseModel):
    id: int
    status: str
    created_at: datetime
    total_questions: int
    correct_count: int
    score_pct: float


class AnswerIn(BaseModel):
    question_id: int
    answer: str = ""


class SubmitIn(BaseModel):
    answers: list[AnswerIn]


class SourceChunk(BaseModel):
    content: str
    citation: str
    metadata: dict[str, Any] = {}


class QuestionTrace(BaseModel):
    question_id: int
    topic_name: str
    retrieval: dict[str, Any]
    generation: dict[str, Any]


class GapTopicOut(BaseModel):
    topic_id: int
    name: str
    subject: str = "General"
    status: str
    badge_color: str
    accuracy_pct: float
    correct: int
    total: int
    reason: str
    priority_score: float
    past_paper_frequency: int
    exam_weightage: float
    attempted: bool
    attempt_id: Optional[int] = None


class GapReportOut(BaseModel):
    latest_attempt_id: Optional[int]
    attempts_count: int
    topics: list[GapTopicOut]
    summary: dict[str, int]
    subjects: list[str] = []


# ---- future-scale features: classes, family, reviews, LMS ----


class ClassCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    subject: str = Field(default="General", max_length=120)


class ClassOut(BaseModel):
    id: int
    name: str
    subject: str
    code: str
    student_count: int
    created_at: datetime


class JoinClassIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class LinkChildIn(BaseModel):
    share_code: str = Field(min_length=4, max_length=16)


class ReviewOut(BaseModel):
    topic_id: int
    topic: str
    subject: str
    status: str
    interval_days: int
    streak: int
    next_review_at: datetime
    due: bool


class PlanIn(BaseModel):
    days: int = Field(ge=1, le=60)
    hours_per_day: float = Field(ge=0.5, le=12)


class PlanOut(BaseModel):
    id: int
    days: int
    hours_per_day: float
    created_at: datetime
    attempt_id: Optional[int]
    plan: dict[str, Any]


class ChatIn(BaseModel):
    topic_id: int
    message: str = Field(min_length=1, max_length=2000)


class ChatMessageOut(BaseModel):
    role: str
    content: str
    citations: list[str] = []
    created_at: datetime


class ChatOut(BaseModel):
    answer: str
    citations: list[str]
    retrieved: list[SourceChunk]


class DashboardOut(BaseModel):
    attempts: list[AttemptSummary]
    topics: list[SubtopicOut]
    series: list[dict[str, Any]]  # {attempt_id, attempt_no, topic_id, accuracy_pct}
    best_improvement: Optional[dict[str, Any]] = None
