"""Diagnostic engine: quiz generation, answer grading, gap classification and the revision planner.

Pure scoring logic (classify_topic_gap, allocate_minutes, schedule_sessions) is deterministic and
unit-tested. LLM calls go through rag_engine so retrieval and generation stay separated.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .config import settings
from .database import QuizAttempt, QuizQuestion, RevisionPlan, Topic, TopicGap, User
from .models import GapTopicOut, QuestionPublic
from .topic_map import active_topics, exam_weightage
from . import rag_engine

log = logging.getLogger("gapfinder.diagnostic")

STATUS_COLORS = {"Weak": "red", "Medium": "yellow", "Strong": "green", "Untested": "gray"}


# ===========================================================================
# Pure functions (no I/O)
# ===========================================================================


def classify_topic_gap(correct: int, total: int, exam_frequency: int) -> dict[str, Any]:
    """Thresholds from the assignment: Weak <50%, Medium 50-79%, Strong >=80%.

    priority_score combines the knowledge deficit (1 - accuracy) with exam importance so the
    revision plan can sort by it. Higher = more urgent.
    """
    accuracy = (correct / total) if total > 0 else 0.0
    if accuracy < 0.50:
        status_ = "Weak"
    elif accuracy < 0.80:
        status_ = "Medium"
    else:
        status_ = "Strong"
    priority = round((1.0 - accuracy) * exam_weightage(exam_frequency), 3)
    return {
        "accuracy_pct": round(accuracy * 100, 1),
        "status": status_,
        "badge_color": STATUS_COLORS[status_],
        "priority_score": priority,
    }


def allocate_minutes(topics: list[dict[str, Any]], total_minutes: int, min_block: int = 20) -> dict[int, int]:
    """Split the time budget across topics proportionally to priority_score.

    Strong topics get at most one short review block, and only if time is left after the others.
    Returns {topic_id: minutes}.
    """
    needy = [t for t in topics if t["status"] != "Strong" and t["priority_score"] > 0]
    strong = [t for t in topics if t not in needy]
    alloc: dict[int, int] = {}
    if not topics or total_minutes <= 0:
        return alloc
    review_budget = min(len(strong) * min_block, int(total_minutes * 0.15)) if needy else total_minutes
    main_budget = total_minutes - review_budget
    weight_sum = sum(t["priority_score"] for t in needy) or 1.0
    for t in needy:
        alloc[t["topic_id"]] = max(min_block, int(round(main_budget * t["priority_score"] / weight_sum)))
    # trim if rounding/min_block pushed us over budget
    over = sum(alloc.values()) - main_budget
    if over > 0:
        for t in sorted(needy, key=lambda x: x["priority_score"]):
            cut = min(over, max(0, alloc[t["topic_id"]] - min_block))
            alloc[t["topic_id"]] -= cut
            over -= cut
            if over <= 0:
                break
    per_strong = review_budget // len(strong) if strong else 0
    for t in strong:
        if per_strong >= 15:
            alloc[t["topic_id"]] = per_strong
    return alloc


def schedule_sessions(
    topics: list[dict[str, Any]], alloc: dict[int, int], days: int, minutes_per_day: int, max_block: int = 60
) -> list[dict[str, Any]]:
    """Lay sessions out day by day. Highest-priority topics start first and are revisited later."""
    order = sorted(topics, key=lambda t: -t["priority_score"])
    remaining = {t["topic_id"]: alloc.get(t["topic_id"], 0) for t in order}
    by_id = {t["topic_id"]: t for t in order}
    day_plans = [{"day": d + 1, "sessions": [], "minutes": 0} for d in range(days)]
    day_idx = 0
    guard = 0
    while any(m > 0 for m in remaining.values()) and guard < 10_000:
        guard += 1
        day = day_plans[day_idx % days]
        progressed = False
        for tid in [t["topic_id"] for t in order]:
            if remaining[tid] <= 0:
                continue
            free = minutes_per_day - day["minutes"]
            if free < 15:
                break
            block = min(max_block, remaining[tid], free)
            if block < 15 and remaining[tid] > block:
                continue
            day["sessions"].append({"topic_id": tid, "topic": by_id[tid]["name"], "subject": by_id[tid].get("subject", "General"), "minutes": block})
            day["minutes"] += block
            remaining[tid] -= block
            progressed = True
            if day["minutes"] >= minutes_per_day - 14:
                break
        day_idx += 1
        if not progressed and day_idx % days == 0:
            # Budget exhausted: everything left is dropped (plan already fills the whole budget).
            break
    return day_plans


# ===========================================================================
# Quiz generation
# ===========================================================================


def _question_public(q: QuizQuestion, topic_name: str, graded: bool) -> QuestionPublic:
    data = QuestionPublic(
        id=q.id,
        topic_id=q.topic_id,
        topic_name=topic_name,
        order_index=q.order_index,
        question_type=q.question_type,
        question=q.question,
        options=json.loads(q.options_json or "[]"),
        citation=q.citation,
    )
    if graded:
        data.student_answer = q.student_answer
        data.is_correct = q.is_correct
        data.correct_answer = q.correct_answer
        data.explanation = q.explanation
        data.feedback = q.feedback
    return data


def attempt_to_dict(db: Session, attempt: QuizAttempt) -> dict[str, Any]:
    names = {t.id: t.name for t in db.query(Topic).filter(Topic.user_id == attempt.user_id).all()}
    graded = attempt.status == "graded"
    return {
        "id": attempt.id,
        "status": attempt.status,
        "created_at": attempt.created_at,
        "submitted_at": attempt.submitted_at,
        "total_questions": attempt.total_questions,
        "correct_count": attempt.correct_count,
        "score_pct": attempt.score_pct,
        "questions": [_question_public(q, names.get(q.topic_id, "Topic"), graded) for q in attempt.questions],
    }


def latest_gaps_by_topic(db: Session, user_id: int) -> dict[int, TopicGap]:
    rows = db.query(TopicGap).filter(TopicGap.user_id == user_id).order_by(TopicGap.created_at.desc(), TopicGap.id.desc()).all()
    latest: dict[int, TopicGap] = {}
    for r in rows:
        latest.setdefault(r.topic_id, r)
    return latest


def choose_quiz_topics(db: Session, user: User, topic_ids: list[int], subject: Optional[str] = None) -> list[Topic]:
    topics = active_topics(db, user.id, subject)
    if not topics:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No topic map yet. Upload a syllabus and build the topic map first.")
    if topic_ids:
        chosen = [t for t in topics if t.id in set(topic_ids)]
        if not chosen:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "None of the requested topics exist.")
        return chosen[: settings.MAX_TOPICS_PER_QUIZ]
    if len(topics) <= settings.MAX_TOPICS_PER_QUIZ:
        return topics
    # Too many topics for one sitting: prioritise weakest / untested / most examined.
    latest = latest_gaps_by_topic(db, user.id)

    def key(t: Topic):
        g = latest.get(t.id)
        acc = (g.accuracy_pct / 100.0) if g else 0.0
        return -((1 - acc) * exam_weightage(t.past_paper_frequency) + (0.5 if g is None else 0))

    return sorted(topics, key=key)[: settings.MAX_TOPICS_PER_QUIZ]


async def generate_quiz(
    db: Session, user: User, topic_ids: list[int], questions_per_topic: Optional[int], subject: Optional[str] = None
) -> QuizAttempt:
    topics = choose_quiz_topics(db, user, topic_ids, subject)
    n = questions_per_topic or settings.QUESTIONS_PER_TOPIC

    async def one_topic(t: Topic):
        # STAGE A - retrieval
        blocks = await rag_engine.retrieve_context(user.id, f"{t.name}. {t.description}", subject=t.subject or None)
        if not blocks:
            return t, None, [], ""
        # STAGE B - generation (receives only the retrieved blocks)
        out, prompt = await rag_engine.generate_quiz_questions(t.name, [s.name for s in t.subtopics], blocks, n)
        return t, out, blocks, prompt

    results = await asyncio.gather(*(one_topic(t) for t in topics))

    attempt = QuizAttempt(user_id=user.id, status="in_progress")
    db.add(attempt)
    db.flush()
    order = 0
    skipped = []
    for t, out, blocks, prompt in results:
        if out is None or not out.questions:
            skipped.append(t.name)
            continue
        for gq in out.questions:
            db.add(
                QuizQuestion(
                    attempt_id=attempt.id,
                    topic_id=t.id,
                    order_index=order,
                    question_type=gq.question_type,
                    question=gq.question.strip(),
                    options_json=json.dumps(gq.options),
                    correct_answer=gq.correct_answer.strip(),
                    explanation=gq.explanation.strip(),
                    citation=gq.citation,
                    source_chunks_json=json.dumps(
                        [{"content": b["content"], "citation": b["citation"], "metadata": b["metadata"], "similarity": b.get("similarity", 0)} for b in blocks]
                    ),
                    generation_prompt=prompt,
                )
            )
            order += 1
    if order == 0:
        db.rollback()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "No questions could be generated. Upload study material (notes or textbook chapters) so questions can be grounded in it.",
        )
    attempt.total_questions = order
    db.commit()
    db.refresh(attempt)
    if skipped:
        log.info("Quiz %s skipped topics without material: %s", attempt.id, skipped)
    return attempt


# ===========================================================================
# Grading + gap report
# ===========================================================================


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _mcq_correct(q: QuizQuestion, answer: str) -> bool:
    options = json.loads(q.options_json or "[]")
    ans = (answer or "").strip()
    if _norm(ans) == _norm(q.correct_answer):
        return True
    # accept option letters / indexes
    letter = ans.rstrip(").:").upper()
    if len(letter) == 1 and "A" <= letter <= "Z":
        i = ord(letter) - 65
        return i < len(options) and _norm(options[i]) == _norm(q.correct_answer)
    return False


async def grade_attempt(db: Session, user: User, attempt: QuizAttempt, answers: dict[int, str]) -> QuizAttempt:
    if attempt.status == "graded":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This attempt is already graded.")
    items = []
    for q in attempt.questions:
        q.student_answer = (answers.get(q.id) or "").strip()
        chunks = json.loads(q.source_chunks_json or "[]")
        source = next((c["content"] for c in chunks if c.get("citation") == q.citation), chunks[0]["content"] if chunks else "")
        items.append(
            {
                "id": q.id,
                "question_type": q.question_type,
                "question": q.question,
                "options": json.loads(q.options_json or "[]"),
                "correct_answer": q.correct_answer,
                "student_answer": q.student_answer,
                "source": source[:1500],
                "citation": q.citation,
            }
        )
    evaluation = await rag_engine.evaluate_answers(items)
    verdicts = {r.question_id: r for r in evaluation.results}
    correct = 0
    for q in attempt.questions:
        v = verdicts.get(q.id)
        if q.question_type == "mcq":
            q.is_correct = _mcq_correct(q, q.student_answer or "")
        else:
            q.is_correct = bool(v.is_correct) if v else False
            if not (q.student_answer or "").strip():
                q.is_correct = False
        q.feedback = (v.feedback if v else "") or (
            "Correct." if q.is_correct else f"Incorrect. The source says: {q.correct_answer} ({q.citation})."
        )
        correct += 1 if q.is_correct else 0
    attempt.correct_count = correct
    attempt.score_pct = round(100.0 * correct / attempt.total_questions, 1) if attempt.total_questions else 0.0
    attempt.status = "graded"
    attempt.submitted_at = datetime.utcnow()
    db.flush()

    await _write_topic_gaps(db, user, attempt)
    from .analytics import schedule_reviews  # spaced-repetition: when to revisit each topic

    schedule_reviews(db, user.id, attempt.id)
    db.commit()

    # Adaptive plan: if the student already has a plan, rebuild it with the same time budget.
    last_plan = db.query(RevisionPlan).filter(RevisionPlan.user_id == user.id).order_by(RevisionPlan.id.desc()).first()
    if last_plan:
        try:
            await build_revision_plan(db, user, last_plan.days, last_plan.hours_per_day, trigger_attempt_id=attempt.id)
        except Exception as exc:  # noqa: BLE001 - grading already succeeded
            log.warning("Plan auto-update failed after attempt %s: %s", attempt.id, exc)
    db.refresh(attempt)
    return attempt


async def _write_topic_gaps(db: Session, user: User, attempt: QuizAttempt) -> None:
    topics = {t.id: t for t in db.query(Topic).filter(Topic.user_id == user.id).all()}
    per_topic: dict[int, dict[str, Any]] = {}
    for q in attempt.questions:
        d = per_topic.setdefault(q.topic_id, {"correct": 0, "total": 0, "wrong": []})
        d["total"] += 1
        if q.is_correct:
            d["correct"] += 1
        else:
            d["wrong"].append(
                {
                    "question": q.question,
                    "student_answer": q.student_answer,
                    "correct_answer": q.correct_answer,
                    "citation": q.citation,
                }
            )
    reason_inputs = []
    rows: dict[int, TopicGap] = {}
    for tid, d in per_topic.items():
        t = topics[tid]
        cls = classify_topic_gap(d["correct"], d["total"], t.past_paper_frequency)
        row = TopicGap(
            user_id=user.id,
            attempt_id=attempt.id,
            topic_id=tid,
            correct=d["correct"],
            total=d["total"],
            accuracy_pct=cls["accuracy_pct"],
            status=cls["status"],
            priority_score=cls["priority_score"],
            reason=f"Answered {d['correct']}/{d['total']} correctly on {t.name}.",
        )
        db.add(row)
        rows[tid] = row
        if d["wrong"]:
            reason_inputs.append({"topic_id": tid, "name": t.name, "correct": d["correct"], "total": d["total"], "wrong": d["wrong"]})
    if reason_inputs:
        try:
            reasons = await rag_engine.generate_gap_reasons(reason_inputs)
            for r in reasons.reasons:
                if r.topic_id in rows and r.reason.strip():
                    rows[r.topic_id].reason = r.reason.strip()
        except Exception as exc:  # noqa: BLE001 - keep the deterministic reason
            log.warning("Gap reason generation failed: %s", exc)
    db.flush()


def gap_report(db: Session, user: User, subject: Optional[str] = None) -> dict[str, Any]:
    topics = active_topics(db, user.id, subject)
    latest = latest_gaps_by_topic(db, user.id)
    attempts_count = db.query(QuizAttempt).filter(QuizAttempt.user_id == user.id, QuizAttempt.status == "graded").count()
    latest_attempt = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.user_id == user.id, QuizAttempt.status == "graded")
        .order_by(QuizAttempt.id.desc())
        .first()
    )
    out: list[GapTopicOut] = []
    for t in topics:
        g = latest.get(t.id)
        weight = exam_weightage(t.past_paper_frequency)
        if g is None:
            # Unattempted: high-weightage topics count as Weak, others as Untested
            high = t.past_paper_frequency >= 1
            status_ = "Weak" if high else "Untested"
            out.append(
                GapTopicOut(
                    topic_id=t.id,
                    name=t.name,
                    subject=t.subject or "General",
                    status=status_,
                    badge_color=STATUS_COLORS[status_],
                    accuracy_pct=0.0,
                    correct=0,
                    total=0,
                    reason=(
                        f"Not tested yet, but it appears {t.past_paper_frequency} time(s) in your past papers."
                        if high
                        else "Not tested yet."
                    ),
                    priority_score=round(1.0 * weight, 3),
                    past_paper_frequency=t.past_paper_frequency,
                    exam_weightage=weight,
                    attempted=False,
                )
            )
        else:
            out.append(
                GapTopicOut(
                    topic_id=t.id,
                    name=t.name,
                    subject=t.subject or "General",
                    status=g.status,
                    badge_color=STATUS_COLORS[g.status],
                    accuracy_pct=g.accuracy_pct,
                    correct=g.correct,
                    total=g.total,
                    reason=g.reason,
                    priority_score=g.priority_score,
                    past_paper_frequency=t.past_paper_frequency,
                    exam_weightage=weight,
                    attempted=True,
                    attempt_id=g.attempt_id,
                )
            )
    rank = {"Weak": 0, "Medium": 1, "Untested": 2, "Strong": 3}
    out.sort(key=lambda x: (rank[x.status], -x.priority_score, x.name))
    summary = {k: sum(1 for x in out if x.status == k) for k in ("Weak", "Medium", "Strong", "Untested")}
    from .topic_map import user_subjects

    return {
        "latest_attempt_id": latest_attempt.id if latest_attempt else None,
        "attempts_count": attempts_count,
        "topics": out,
        "summary": summary,
        "subjects": user_subjects(db, user.id),
    }


# ===========================================================================
# Revision plan
# ===========================================================================


async def build_revision_plan(
    db: Session, user: User, days: int, hours_per_day: float, trigger_attempt_id: Optional[int] = None
) -> RevisionPlan:
    report = gap_report(db, user)
    topics_in = [t for t in report["topics"]]
    if not topics_in:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Build the topic map before creating a plan.")
    minutes_per_day = int(hours_per_day * 60)
    total = minutes_per_day * days
    tdicts = [
        {
            "topic_id": t.topic_id,
            "name": t.name,
            "subject": t.subject,
            "status": t.status,
            "accuracy_pct": t.accuracy_pct,
            "priority_score": t.priority_score if t.status != "Strong" else 0.0,
            "reason": t.reason,
        }
        for t in topics_in
    ]
    alloc = allocate_minutes(tdicts, total)
    day_plans = schedule_sessions(tdicts, alloc, days, minutes_per_day)

    # Sections to cite per topic come from retrieval metadata (Stage A), never invented.
    scheduled_ids = [tid for tid, m in alloc.items() if m > 0]
    sections: dict[int, list[str]] = {}
    for t in tdicts:
        if t["topic_id"] not in scheduled_ids:
            continue
        try:
            blocks = await rag_engine.retrieve_context(user.id, t["name"], top_k=3)
        except Exception:  # noqa: BLE001
            blocks = []
        seen: list[str] = []
        for b in blocks:
            if b["citation"] not in seen:
                seen.append(b["citation"])
        sections[t["topic_id"]] = seen

    notes_in = [
        {**t, "minutes": alloc.get(t["topic_id"], 0), "sections": sections.get(t["topic_id"], [])}
        for t in tdicts
        if alloc.get(t["topic_id"], 0) > 0
    ]
    notes = {}
    try:
        res = await rag_engine.generate_plan_notes(notes_in, days, hours_per_day)
        notes = {n.topic_id: n for n in res.notes}
    except Exception as exc:  # noqa: BLE001 - plan still useful without prose
        log.warning("Plan note generation failed: %s", exc)

    for day in day_plans:
        for s in day["sessions"]:
            n = notes.get(s["topic_id"])
            s["focus"] = n.focus if n else f"Revise {s['topic']} using your notes."
            s["tips"] = list(n.tips) if n else []
            s["citations"] = sections.get(s["topic_id"], [])
            s["status"] = next((t["status"] for t in tdicts if t["topic_id"] == s["topic_id"]), "")

    priority_order = [
        {"topic_id": t["topic_id"], "name": t["name"], "status": t["status"], "priority_score": t["priority_score"], "minutes": alloc.get(t["topic_id"], 0)}
        for t in sorted(tdicts, key=lambda x: -x["priority_score"])
    ]
    plan = {
        "days": day_plans,
        "priority_order": priority_order,
        "total_minutes": total,
        "allocated_minutes": sum(alloc.values()),
        "mastered": [t["name"] for t in tdicts if t["status"] == "Strong"],
        "based_on_attempt": report["latest_attempt_id"],
        "updated_after_attempt": trigger_attempt_id,
        "generated_at": datetime.utcnow().isoformat(),
    }
    row = RevisionPlan(
        user_id=user.id,
        attempt_id=report["latest_attempt_id"],
        days=days,
        hours_per_day=hours_per_day,
        plan_json=json.dumps(plan),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


# ===========================================================================
# Dashboard
# ===========================================================================


def dashboard(db: Session, user: User) -> dict[str, Any]:
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.user_id == user.id, QuizAttempt.status == "graded")
        .order_by(QuizAttempt.id.asc())
        .all()
    )
    topics = active_topics(db, user.id)
    gaps = db.query(TopicGap).filter(TopicGap.user_id == user.id).all()
    attempt_no = {a.id: i + 1 for i, a in enumerate(attempts)}
    series = [
        {"attempt_id": g.attempt_id, "attempt_no": attempt_no.get(g.attempt_id), "topic_id": g.topic_id, "accuracy_pct": g.accuracy_pct}
        for g in gaps
        if g.attempt_id in attempt_no
    ]
    best = None
    by_topic: dict[int, list[tuple[int, float]]] = {}
    for s in series:
        by_topic.setdefault(s["topic_id"], []).append((s["attempt_no"], s["accuracy_pct"]))
    names = {t.id: t.name for t in topics}
    for tid, pts in by_topic.items():
        pts.sort()
        if len(pts) >= 2:
            delta = pts[-1][1] - pts[0][1]
            if best is None or delta > best["delta"]:
                best = {"topic_id": tid, "name": names.get(tid, "Topic"), "from_pct": pts[0][1], "to_pct": pts[-1][1], "delta": round(delta, 1), "from_attempt": pts[0][0], "to_attempt": pts[-1][0]}
    return {
        "attempts": [
            {"id": a.id, "status": a.status, "created_at": a.created_at, "total_questions": a.total_questions, "correct_count": a.correct_count, "score_pct": a.score_pct}
            for a in attempts
        ],
        "topics": [{"id": t.id, "name": t.name, "subject": t.subject or "General"} for t in topics],
        "series": series,
        "best_improvement": best,
    }
