"""Unit tests for the deterministic parts of the pipeline (no network, no LLM)."""
import os

os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("EMBEDDING_PROVIDER", "fake")
os.environ.setdefault("SEED_DEMO_ON_STARTUP", "false")

from backend.diagnostic import allocate_minutes, classify_topic_gap, schedule_sessions  # noqa: E402
from backend.ingestion import build_segments, chunk_text, classify_heading_text, extract_txt_pages  # noqa: E402
from backend.topic_map import clean_name, exam_weightage  # noqa: E402
from backend.analytics import class_analytics, next_review  # noqa: E402


def test_gap_thresholds():
    assert classify_topic_gap(1, 4, 0)["status"] == "Weak"
    assert classify_topic_gap(2, 4, 0)["status"] == "Medium"
    assert classify_topic_gap(3, 4, 0)["status"] == "Medium"  # 75%
    assert classify_topic_gap(4, 5, 0)["status"] == "Strong"  # 80%
    assert classify_topic_gap(0, 0, 0)["status"] == "Weak"  # unattempted


def test_priority_combines_deficit_and_weightage():
    low = classify_topic_gap(1, 4, 0)["priority_score"]
    high = classify_topic_gap(1, 4, 5)["priority_score"]
    assert high > low
    assert classify_topic_gap(4, 4, 9)["priority_score"] == 0.0
    assert exam_weightage(3) == 1.6


def test_chunking_overlaps_and_covers_text():
    text = " ".join(f"word{i}" for i in range(400))
    chunks = chunk_text(text, size=200, overlap=40)
    assert len(chunks) > 3
    assert all(len(c) <= 200 for c in chunks)
    # consecutive chunks share text (overlap)
    assert chunks[0].split()[-1] in chunks[1]
    # last word is preserved
    assert "word399" in chunks[-1]


def test_heading_detection():
    assert classify_heading_text("Chapter 3: Transportation") == ("chapter", "Chapter 3: Transportation")
    assert classify_heading_text("3.2 Transport in Plants") == ("section", "Section 3.2: Transport in Plants")
    assert classify_heading_text("Unit 2 Respiration")[0] == "chapter"
    assert classify_heading_text("The glucose that is not used is stored as starch.") is None


def test_segments_carry_chapter_and_section(tmp_path):
    p = tmp_path / "n.txt"
    p.write_text(
        "Chapter 1: Nutrition\n\n1.1 Photosynthesis\nPlants make food using light energy absorbed by chlorophyll in chloroplasts.\n\n"
        "1.2 Digestion\nDigestion begins in the mouth where salivary amylase acts on starch.\n",
        encoding="utf-8",
    )
    segs = build_segments(extract_txt_pages(p))
    labels = [s.label for s in segs if s.text]
    assert "Chapter 1: Nutrition > Section 1.1: Photosynthesis" in labels
    assert "Chapter 1: Nutrition > Section 1.2: Digestion" in labels


def _topics():
    return [
        {"topic_id": 1, "name": "A", "status": "Weak", "priority_score": 1.4},
        {"topic_id": 2, "name": "B", "status": "Medium", "priority_score": 0.5},
        {"topic_id": 3, "name": "C", "status": "Strong", "priority_score": 0.0},
    ]


def test_allocation_respects_budget_and_priority():
    alloc = allocate_minutes(_topics(), total_minutes=300)
    assert sum(alloc.values()) <= 300
    assert alloc[1] > alloc[2]
    assert alloc.get(3, 0) <= alloc[2]


def test_schedule_fits_daily_budget():
    topics = _topics()
    alloc = allocate_minutes(topics, total_minutes=240)
    days = schedule_sessions(topics, alloc, days=2, minutes_per_day=120)
    assert len(days) == 2
    for d in days:
        assert d["minutes"] <= 120
    assert days[0]["sessions"][0]["topic_id"] == 1  # weakest first


def test_clean_topic_names():
    assert clean_name("Unit 1: Nutrition in Living Organisms") == "Nutrition in Living Organisms"
    assert clean_name("1.1 Autotrophic nutrition") == "Autotrophic nutrition"
    assert clean_name("Chapter IV - Excretion") == "Excretion"
    assert clean_name("Respiration") == "Respiration"
    assert clean_name("3D shapes") == "3D shapes"


def test_spaced_repetition_intervals():
    assert next_review("Weak", 3) == (1, 0)
    assert next_review("Medium", 2) == (3, 0)
    assert next_review("Strong", 0) == (7, 1)
    assert next_review("Strong", 1) == (14, 2)
    assert next_review("Strong", 5) == (60, 6)  # capped


def test_class_analytics_aggregates_students():
    import uuid
    from backend.database import ClassMember, SchoolClass, SessionLocal, Topic, TopicGap, QuizAttempt, User, init_db

    init_db()
    db = SessionLocal()
    tag = uuid.uuid4().hex[:8]
    teacher = User(email=f"t{tag}@x.com", password_hash="x", name="T", role="teacher")
    s1 = User(email=f"s1{tag}@x.com", password_hash="x", name="S1")
    s2 = User(email=f"s2{tag}@x.com", password_hash="x", name="S2")
    db.add_all([teacher, s1, s2])
    db.flush()
    cls = SchoolClass(teacher_id=teacher.id, name="C", subject="Bio", code=f"C{tag[:5].upper()}")
    db.add(cls)
    db.flush()
    db.add_all([ClassMember(class_id=cls.id, student_id=s1.id), ClassMember(class_id=cls.id, student_id=s2.id)])
    for s, acc, status in ((s1, 25.0, "Weak"), (s2, 100.0, "Strong")):
        t = Topic(user_id=s.id, name="Respiration", subject="Bio")
        db.add(t)
        db.flush()
        a = QuizAttempt(user_id=s.id, status="graded", total_questions=4, correct_count=int(acc / 25), score_pct=acc)
        db.add(a)
        db.flush()
        db.add(TopicGap(user_id=s.id, attempt_id=a.id, topic_id=t.id, correct=int(acc / 25), total=4, accuracy_pct=acc, status=status, priority_score=0))
    db.commit()
    out = class_analytics(db, cls)
    assert out["overview"]["students"] == 2
    top = out["topics"][0]
    assert top["topic"] == "Respiration" and top["students_tested"] == 2
    assert top["weak"] == 1 and top["strong"] == 1 and top["average_accuracy"] == 62.5
    db.close()
