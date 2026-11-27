"""Future-scale features built on the existing tables (no LLM calls here):

* spaced-repetition review scheduling per (student, topic)
* class-level analytics for teachers (which topics a whole class struggles with)
* read-only parent overview of a linked student
* LMS gradebook export (JSON / CSV) and an iCalendar feed for reminders
"""
from __future__ import annotations

import csv
import io
import re
import secrets
from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy.orm import Session

from .database import ClassMember, ParentLink, QuizAttempt, ReviewItem, SchoolClass, Topic, TopicGap, User

# ---------------------------------------------------------------------------
# Spaced repetition
# ---------------------------------------------------------------------------

REVIEW_BASE_DAYS = {"Weak": 1, "Medium": 3, "Strong": 7}
MAX_INTERVAL_DAYS = 60


def next_review(status: str, prev_streak: int) -> tuple[int, int]:
    """Return (interval_days, streak) after a graded attempt on a topic.

    Weak -> review tomorrow, Medium -> in 3 days, Strong -> 7 days doubling with every further
    Strong result (7, 14, 28, 56, capped at 60). Any non-Strong result resets the streak.
    """
    if status == "Strong":
        streak = prev_streak + 1
        return min(MAX_INTERVAL_DAYS, 7 * 2 ** (streak - 1)), streak
    return REVIEW_BASE_DAYS.get(status, 1), 0


def schedule_reviews(db: Session, user_id: int, attempt_id: int, now: Optional[datetime] = None) -> None:
    now = now or datetime.utcnow()
    rows = db.query(TopicGap).filter(TopicGap.attempt_id == attempt_id, TopicGap.user_id == user_id).all()
    for g in rows:
        item = db.query(ReviewItem).filter(ReviewItem.user_id == user_id, ReviewItem.topic_id == g.topic_id).first()
        if item is None:
            item = ReviewItem(user_id=user_id, topic_id=g.topic_id)
            db.add(item)
        interval, streak = next_review(g.status, item.streak or 0)
        item.interval_days = interval
        item.streak = streak
        item.last_status = g.status
        item.next_review_at = now + timedelta(days=interval)
        item.updated_at = now
    db.flush()


def mark_reviewed(db: Session, user_id: int, topic_id: int, now: Optional[datetime] = None) -> ReviewItem:
    """Student says 'I revised this today' without a quiz: push the next review out by the current interval."""
    now = now or datetime.utcnow()
    item = db.query(ReviewItem).filter(ReviewItem.user_id == user_id, ReviewItem.topic_id == topic_id).first()
    if item is None:
        item = ReviewItem(user_id=user_id, topic_id=topic_id, interval_days=1, streak=0, last_status="Weak")
        db.add(item)
    item.interval_days = min(MAX_INTERVAL_DAYS, max(1, item.interval_days) * 2)
    item.next_review_at = now + timedelta(days=item.interval_days)
    item.updated_at = now
    db.flush()
    return item


def review_list(db: Session, user_id: int, now: Optional[datetime] = None) -> list[dict[str, Any]]:
    now = now or datetime.utcnow()
    rows = (
        db.query(ReviewItem, Topic)
        .join(Topic, Topic.id == ReviewItem.topic_id)
        .filter(ReviewItem.user_id == user_id, Topic.is_active.is_(True))
        .order_by(ReviewItem.next_review_at.asc())
        .all()
    )
    return [
        {
            "topic_id": t.id,
            "topic": t.name,
            "subject": t.subject or "General",
            "status": r.last_status,
            "interval_days": r.interval_days,
            "streak": r.streak,
            "next_review_at": r.next_review_at,
            "due": r.next_review_at <= now,
        }
        for r, t in rows
    ]


def ics_calendar(reviews: list[dict[str, Any]], owner: str) -> str:
    """All-day iCalendar events, one per scheduled review. Works in Google/Apple/Outlook calendars."""
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//GapFinder//Revision reminders//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:GapFinder revision reminders",
    ]
    for r in reviews:
        day = r["next_review_at"].strftime("%Y%m%d")
        nxt = (r["next_review_at"] + timedelta(days=1)).strftime("%Y%m%d")
        summary = f"Revise {r['topic']} ({r['status']})".replace(",", "\\,")
        lines += [
            "BEGIN:VEVENT",
            f"UID:gapfinder-{owner}-{r['topic_id']}-{day}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{day}",
            f"DTEND;VALUE=DATE:{nxt}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:GapFinder spaced-repetition reminder. Subject: {r['subject']}. Interval {r['interval_days']} day(s).",
            "BEGIN:VALARM",
            "TRIGGER:PT9H",
            "ACTION:DISPLAY",
            f"DESCRIPTION:Revise {r['topic']}",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def generate_code(length: int = 6) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


def latest_gaps(db: Session, user_id: int) -> dict[int, TopicGap]:
    rows = (
        db.query(TopicGap)
        .filter(TopicGap.user_id == user_id)
        .order_by(TopicGap.created_at.desc(), TopicGap.id.desc())
        .all()
    )
    out: dict[int, TopicGap] = {}
    for r in rows:
        out.setdefault(r.topic_id, r)
    return out


def _active_topic_map(db: Session, user_id: int) -> dict[int, Topic]:
    rows = db.query(Topic).filter(Topic.user_id == user_id, Topic.parent_id.is_(None), Topic.is_active.is_(True)).all()
    return {t.id: t for t in rows}


def student_summary(db: Session, student: User, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.utcnow()
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.user_id == student.id, QuizAttempt.status == "graded")
        .order_by(QuizAttempt.id.asc())
        .all()
    )
    topics = _active_topic_map(db, student.id)
    gaps = {tid: g for tid, g in latest_gaps(db, student.id).items() if tid in topics}
    counts = {"Weak": 0, "Medium": 0, "Strong": 0}
    for g in gaps.values():
        counts[g.status] = counts.get(g.status, 0) + 1
    scores = [a.score_pct for a in attempts]
    due = sum(1 for r in review_list(db, student.id, now) if r["due"])
    return {
        "student_id": student.id,
        "name": student.name,
        "email": student.email,
        "attempts": len(attempts),
        "latest_score": scores[-1] if scores else None,
        "first_score": scores[0] if scores else None,
        "average_score": round(sum(scores) / len(scores), 1) if scores else None,
        "topics_total": len(topics),
        "topics_tested": len(gaps),
        "weak": counts["Weak"],
        "medium": counts["Medium"],
        "strong": counts["Strong"],
        "due_reviews": due,
        "last_active": attempts[-1].submitted_at if attempts else None,
    }


# ---------------------------------------------------------------------------
# Teacher: class analytics
# ---------------------------------------------------------------------------


def class_students(db: Session, cls: SchoolClass) -> list[User]:
    return (
        db.query(User)
        .join(ClassMember, ClassMember.student_id == User.id)
        .filter(ClassMember.class_id == cls.id)
        .order_by(User.name.asc())
        .all()
    )


def class_analytics(db: Session, cls: SchoolClass, now: Optional[datetime] = None) -> dict[str, Any]:
    """Aggregate every member's latest per-topic result. Topics are matched across students by
    normalised name, so a class that shares a syllabus lines up automatically."""
    now = now or datetime.utcnow()
    students = class_students(db, cls)
    summaries = [student_summary(db, s, now) for s in students]
    agg: dict[str, dict[str, Any]] = {}
    for s in students:
        topics = _active_topic_map(db, s.id)
        for tid, g in latest_gaps(db, s.id).items():
            t = topics.get(tid)
            if t is None:
                continue
            key = _norm(t.name)
            a = agg.setdefault(
                key,
                {"topic": t.name, "subject": t.subject or "General", "students_tested": 0, "accuracy_sum": 0.0, "Weak": 0, "Medium": 0, "Strong": 0, "past_paper_frequency": 0},
            )
            a["students_tested"] += 1
            a["accuracy_sum"] += g.accuracy_pct
            a[g.status] = a.get(g.status, 0) + 1
            a["past_paper_frequency"] = max(a["past_paper_frequency"], t.past_paper_frequency)
    topics_out = []
    for a in agg.values():
        n = a["students_tested"] or 1
        topics_out.append(
            {
                "topic": a["topic"],
                "subject": a["subject"],
                "students_tested": a["students_tested"],
                "average_accuracy": round(a["accuracy_sum"] / n, 1),
                "weak": a["Weak"],
                "medium": a["Medium"],
                "strong": a["Strong"],
                "weak_share": round(100.0 * a["Weak"] / n, 1),
                "past_paper_frequency": a["past_paper_frequency"],
            }
        )
    topics_out.sort(key=lambda x: (-x["weak_share"], x["average_accuracy"], x["topic"]))
    latest_scores = [s["latest_score"] for s in summaries if s["latest_score"] is not None]
    week_ago = now - timedelta(days=7)
    return {
        "class": {"id": cls.id, "name": cls.name, "subject": cls.subject, "code": cls.code, "created_at": cls.created_at},
        "overview": {
            "students": len(students),
            "students_with_attempts": sum(1 for s in summaries if s["attempts"]),
            "active_last_7_days": sum(1 for s in summaries if s["last_active"] and s["last_active"] >= week_ago),
            "total_attempts": sum(s["attempts"] for s in summaries),
            "average_latest_score": round(sum(latest_scores) / len(latest_scores), 1) if latest_scores else None,
        },
        "struggling_topics": topics_out[:5],
        "topics": topics_out,
        "students": summaries,
    }


def gradebook_rows(db: Session, cls: SchoolClass) -> list[dict[str, Any]]:
    """One row per student per topic (latest result) - the shape LMS gradebooks import."""
    rows: list[dict[str, Any]] = []
    for s in class_students(db, cls):
        topics = _active_topic_map(db, s.id)
        gaps = latest_gaps(db, s.id)
        attempts = db.query(QuizAttempt).filter(QuizAttempt.user_id == s.id, QuizAttempt.status == "graded").count()
        if not gaps:
            rows.append(
                {"student_email": s.email, "student_name": s.name, "class_code": cls.code, "class_name": cls.name, "topic": "", "subject": "", "accuracy_pct": None, "status": "no attempts", "correct": 0, "total": 0, "attempts": attempts, "graded_at": None}
            )
            continue
        for tid, g in gaps.items():
            t = topics.get(tid)
            if t is None:
                continue
            rows.append(
                {
                    "student_email": s.email,
                    "student_name": s.name,
                    "class_code": cls.code,
                    "class_name": cls.name,
                    "topic": t.name,
                    "subject": t.subject or "General",
                    "accuracy_pct": g.accuracy_pct,
                    "status": g.status,
                    "correct": g.correct,
                    "total": g.total,
                    "attempts": attempts,
                    "graded_at": g.created_at.isoformat() if g.created_at else None,
                }
            )
    return rows


def rows_to_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "student_email,student_name,class_code,class_name,topic,subject,accuracy_pct,status,correct,total,attempts,graded_at\r\n"
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()), lineterminator="\r\n")
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Parent: child overview
# ---------------------------------------------------------------------------


def parent_children(db: Session, parent: User) -> list[User]:
    return (
        db.query(User)
        .join(ParentLink, ParentLink.student_id == User.id)
        .filter(ParentLink.parent_id == parent.id)
        .order_by(User.name.asc())
        .all()
    )


def child_overview(db: Session, student: User, now: Optional[datetime] = None) -> dict[str, Any]:
    now = now or datetime.utcnow()
    topics = _active_topic_map(db, student.id)
    gaps = latest_gaps(db, student.id)
    rank = {"Weak": 0, "Medium": 1, "Strong": 2}
    topic_rows = [
        {
            "topic_id": tid,
            "topic": topics[tid].name,
            "subject": topics[tid].subject or "General",
            "status": g.status,
            "accuracy_pct": g.accuracy_pct,
            "reason": g.reason,
            "past_paper_frequency": topics[tid].past_paper_frequency,
        }
        for tid, g in gaps.items()
        if tid in topics
    ]
    topic_rows.sort(key=lambda x: (rank.get(x["status"], 9), -x["past_paper_frequency"], x["topic"]))
    attempts = (
        db.query(QuizAttempt)
        .filter(QuizAttempt.user_id == student.id, QuizAttempt.status == "graded")
        .order_by(QuizAttempt.id.asc())
        .all()
    )
    attempt_no = {a.id: i + 1 for i, a in enumerate(attempts)}
    series = [
        {"attempt_no": attempt_no[g.attempt_id], "topic": topics[g.topic_id].name, "accuracy_pct": g.accuracy_pct}
        for g in db.query(TopicGap).filter(TopicGap.user_id == student.id).all()
        if g.attempt_id in attempt_no and g.topic_id in topics
    ]
    untested = [{"topic": t.name, "subject": t.subject or "General"} for tid, t in topics.items() if tid not in gaps]
    return {
        "summary": student_summary(db, student, now),
        "topics": topic_rows,
        "untested": untested,
        "attempts": [{"id": a.id, "attempt_no": attempt_no[a.id], "created_at": a.created_at, "score_pct": a.score_pct, "correct": a.correct_count, "total": a.total_questions} for a in attempts],
        "series": series,
        "reviews": [r for r in review_list(db, student.id, now)][:10],
    }
