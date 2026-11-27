"""Step 3: syllabus -> topic tree, and past-paper questions -> topic frequency (exam weightage)."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .config import resolve_stored_path
from .database import Document, PastQuestion, Topic, User
from .embeddings import cosine, get_embedder
from .ingestion import pages_as_text
from .models import SubtopicOut, TopicMapResponse, TopicNode
from . import rag_engine

log = logging.getLogger("gapfinder.topics")

MAX_SYLLABUS_CHARS = 40_000
MAX_PAPER_CHARS = 60_000


def exam_weightage(frequency: int) -> float:
    """1.0 for a topic never seen in past papers, +0.2 per past-paper question."""
    return round(1.0 + 0.2 * max(0, frequency), 2)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


_PREFIX_RE = re.compile(r"^\s*(?:(?:unit|chapter|module|part|topic|section)\s+[\divx]+|\d+(?:\.\d+)*)\s*[:.)\-\u2013]?\s+", re.I)


def clean_name(name: str) -> str:
    """'Unit 1: Nutrition' -> 'Nutrition', '1.1 Photosynthesis' -> 'Photosynthesis'. Keeps plain names."""
    cleaned = _PREFIX_RE.sub("", name or "").strip(" :-\u2013")
    return cleaned or (name or "").strip()


def active_topics(db: Session, user_id: int, subject: Optional[str] = None) -> list[Topic]:
    q = db.query(Topic).filter(Topic.user_id == user_id, Topic.parent_id.is_(None), Topic.is_active.is_(True))
    if subject:
        q = q.filter(Topic.subject == subject)
    return q.order_by(Topic.subject, Topic.order_index, Topic.id).all()


def default_subject(docs: list[Document]) -> str:
    subjects = sorted({(d.subject or "General").strip() or "General" for d in docs})
    if len(subjects) == 1:
        return subjects[0]
    return "General" if not subjects or "General" in subjects else subjects[0]


def user_subjects(db: Session, user_id: int) -> list[str]:
    docs = db.query(Document.subject).filter(Document.user_id == user_id).distinct().all()
    tops = db.query(Topic.subject).filter(Topic.user_id == user_id, Topic.is_active.is_(True)).distinct().all()
    return sorted({(s[0] or "General") for s in docs} | {(s[0] or "General") for s in tops})


def topic_tree(db: Session, user_id: int, subject: Optional[str] = None) -> list[TopicNode]:
    nodes = []
    for t in active_topics(db, user_id, subject):
        nodes.append(
            TopicNode(
                id=t.id,
                name=t.name,
                subject=t.subject or "General",
                description=t.description or "",
                past_paper_frequency=t.past_paper_frequency,
                exam_weightage=exam_weightage(t.past_paper_frequency),
                subtopics=[SubtopicOut(id=s.id, name=s.name) for s in t.subtopics],
            )
        )
    return nodes


def topic_map_response(db: Session, user: User, subject: Optional[str] = None) -> TopicMapResponse:
    docs = db.query(Document).filter(Document.user_id == user.id).all()
    return TopicMapResponse(
        topics=topic_tree(db, user.id, subject),
        subjects=user_subjects(db, user.id),
        past_questions_mapped=db.query(PastQuestion).filter(PastQuestion.user_id == user.id).count(),
        syllabus_docs=sum(1 for d in docs if d.doc_type == "syllabus"),
        notes_docs=sum(1 for d in docs if d.doc_type == "notes"),
        past_paper_docs=sum(1 for d in docs if d.doc_type == "past_paper"),
    )


def _syllabus_text(docs: list[Document]) -> str:
    syllabus = [d for d in docs if d.doc_type == "syllabus"]
    if syllabus:
        parts = []
        for d in syllabus:
            parts.extend(p["text"] for p in pages_as_text(resolve_stored_path(d.stored_path)))
        return "\n\n".join(parts)[:MAX_SYLLABUS_CHARS]
    # Fallback: no syllabus uploaded -> use the headings detected in the study material
    notes = [d for d in docs if d.doc_type == "notes"]
    if not notes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Upload a syllabus (or study material) before building the topic map.")
    import json

    lines = []
    for d in notes:
        lines.append(f"Document: {d.filename}")
        for s in json.loads(d.sections_json or "[]"):
            lines.append(s)
    return "\n".join(lines)[:MAX_SYLLABUS_CHARS]


async def build_topic_map(db: Session, user: User, subject: Optional[str] = None) -> TopicMapResponse:
    """Build (or rebuild) the topic map for one subject. Each subject keeps its own topics."""
    all_docs = db.query(Document).filter(Document.user_id == user.id).all()
    subject = (subject or default_subject(all_docs)).strip()[:120] or "General"
    docs = [d for d in all_docs if (d.subject or "General") == subject]
    if not docs:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"No documents uploaded for subject '{subject}'.")
    syllabus_text = _syllabus_text(docs)

    # ---- 1. LLM structured extraction of the topic tree --------------------------------------
    extracted = await rag_engine.generate_topic_map(syllabus_text)
    if not extracted.topics:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No topics could be extracted from the syllabus.")

    # Match previously built topics of this subject by name (legacy rows without a subject count too)
    candidates = db.query(Topic).filter(Topic.user_id == user.id, Topic.parent_id.is_(None)).all()
    existing: dict[str, Topic] = {}
    for t in candidates:
        if (t.subject or "General") == "General" and subject != "General":
            existing.setdefault(_norm(t.name), t)  # legacy: adopt into this subject
    for t in candidates:
        if (t.subject or "General") == subject:
            existing[_norm(t.name)] = t
    seen: set[int] = set()
    for order, item in enumerate(extracted.topics[:15]):
        name = clean_name(item.name)
        key = _norm(name)
        if not key:
            continue
        topic = existing.get(key)
        if topic is None:
            topic = Topic(user_id=user.id, name=name[:255], subject=subject)
            db.add(topic)
            db.flush()
            existing[key] = topic
        topic.subject = subject
        topic.description = (item.description or "")[:1000]
        topic.order_index = order
        topic.is_active = True
        seen.add(topic.id)
        # refresh subtopics
        for child in list(topic.subtopics):
            db.delete(child)
        db.flush()
        for j, sub in enumerate(item.subtopics[:12]):
            sub = clean_name(sub)
            if sub:
                topic.subtopics.append(Topic(user_id=user.id, name=sub[:255], order_index=j, subject=subject))
    for topic in existing.values():
        if topic.id not in seen:
            topic.is_active = False  # keep history rows valid, hide from the UI
    db.flush()

    # ---- 2. Past-paper questions -> nearest topic by embedding similarity ----------------------
    papers = [d for d in docs if d.doc_type == "past_paper"]
    if papers:
        db.query(PastQuestion).filter(PastQuestion.user_id == user.id, PastQuestion.document_id.in_([p.id for p in papers])).delete(synchronize_session=False)
    topics = active_topics(db, user.id, subject)
    for t in topics:
        t.past_paper_frequency = 0
    mapped = 0
    if papers and topics:
        embedder = get_embedder()
        topic_texts = [f"{t.name}. {t.description} {' '.join(s.name for s in t.subtopics)}" for t in topics]
        topic_vecs = await embedder.embed_documents(topic_texts)
        for paper in papers:
            pages = pages_as_text(resolve_stored_path(paper.stored_path))
            total = 0
            trimmed = []
            for p in pages:
                if total > MAX_PAPER_CHARS:
                    break
                trimmed.append(p)
                total += len(p["text"])
            extracted_qs = await rag_engine.extract_past_questions(trimmed)
            questions = []
            seen_q: set[str] = set()
            for q in extracted_qs.questions:
                key = _norm(q.text)[:120]
                if len(key) < 8 or key in seen_q:
                    continue
                seen_q.add(key)
                questions.append(q)
            if not questions:
                continue
            q_vecs = await embedder.embed_documents([q.text for q in questions])
            for q, vec in zip(questions, q_vecs):
                sims = [cosine(vec, tv) for tv in topic_vecs]
                best = max(range(len(sims)), key=lambda i: sims[i])
                topic = topics[best]
                topic.past_paper_frequency += 1
                db.add(
                    PastQuestion(
                        user_id=user.id,
                        document_id=paper.id,
                        topic_id=topic.id,
                        text=q.text[:2000],
                        marks=q.marks,
                        page=q.page,
                        citation=f"{paper.filename}, Page {q.page}",
                        similarity=round(float(sims[best]), 4),
                    )
                )
                mapped += 1
    db.commit()
    db.expire_all()  # reload relationships so the response reflects the new subtopics
    log.info("Topic map built for user %s: %d topics, %d past questions mapped", user.id, len(topics), mapped)
    return topic_map_response(db, user)


def past_questions_for_topic(db: Session, user_id: int, topic_id: int) -> list[dict[str, Any]]:
    rows = (
        db.query(PastQuestion)
        .filter(PastQuestion.user_id == user_id, PastQuestion.topic_id == topic_id)
        .order_by(PastQuestion.page)
        .all()
    )
    return [{"text": r.text, "marks": r.marks, "citation": r.citation} for r in rows]
