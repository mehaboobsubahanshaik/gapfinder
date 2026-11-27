"""Create the demo login and sample study materials.

Runs automatically on server startup (SEED_DEMO_ON_STARTUP=true) and can be run by hand:

    python -m backend.seed_demo            # create demo user + sample data if missing
    python -m backend.seed_demo --reset    # wipe the demo user's data and seed again

Sample materials: a syllabus (.txt), a notes PDF generated from notes.txt with real headings so
section-level citations can be demonstrated, and a past paper (.txt).
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from .auth import hash_password
from .config import resolve_stored_path, settings, to_stored_path
from .database import ClassMember, Document, ParentLink, SchoolClass, SessionLocal, User, init_db
from .ingestion import index_document, sections_to_json
from .pdf_render import render_text_to_pdf
from . import vector_store

log = logging.getLogger("gapfinder.seed")

SAMPLE_DIR = Path(__file__).resolve().parent / "sample_data"
SAMPLES = [
    ("Life_Processes_Syllabus.txt", "syllabus", "syllabus.txt"),
    ("Life_Processes_Notes.pdf", "notes", "notes.txt"),
    ("Life_Processes_Past_Paper_2024.txt", "past_paper", "past_paper.txt"),
]


async def ensure_demo(db: Session) -> User:
    user = db.query(User).filter(User.email == settings.DEMO_EMAIL).first()
    if user is None:
        user = User(email=settings.DEMO_EMAIL, password_hash=hash_password(settings.DEMO_PASSWORD), name="Demo Student")
        db.add(user)
        db.commit()
        db.refresh(user)
        log.info("Created demo user %s", settings.DEMO_EMAIL)

    _ensure_demo_roles(db, user)

    if not settings.embeddings_ready:
        log.warning("Embeddings not configured; demo materials will be seeded once GEMINI_API_KEY is set.")
        return user

    docs = db.query(Document).filter(Document.user_id == user.id).all()
    if not docs:
        folder = settings.UPLOAD_DIR / str(user.id)
        folder.mkdir(parents=True, exist_ok=True)
        for filename, doc_type, source in SAMPLES:
            doc = Document(user_id=user.id, filename=filename, stored_path="", doc_type=doc_type, subject="Biology")
            db.add(doc)
            db.flush()
            dest = folder / f"{doc.id}_{filename}"
            if filename.endswith(".pdf"):
                render_text_to_pdf(SAMPLE_DIR / source, dest)
            else:
                shutil.copyfile(SAMPLE_DIR / source, dest)
            doc.stored_path = to_stored_path(dest)
            chunk_count, page_count, sections = await index_document(dest, filename, doc_type, doc.id, user.id, "Biology")
            doc.chunk_count, doc.page_count, doc.sections_json = chunk_count, page_count, sections_to_json(sections)
            db.commit()
            log.info("Seeded %s (%d chunks, %d pages)", filename, chunk_count, page_count)
        docs = db.query(Document).filter(Document.user_id == user.id).all()
    elif vector_store.count(user.id) == 0:
        # The vector index is empty although the demo documents exist: the embedding provider changed, or the
        # server runs on a fresh disk (new container, no volume) with the accounts kept in an external database.
        # Regenerate any missing sample file from the repository and re-index everything.
        sources = {filename: source for filename, _doc_type, source in SAMPLES}
        for doc in docs:
            path = resolve_stored_path(doc.stored_path)
            if not path.exists() and doc.filename in sources:
                path.parent.mkdir(parents=True, exist_ok=True)
                if doc.filename.endswith(".pdf"):
                    render_text_to_pdf(SAMPLE_DIR / sources[doc.filename], path)
                else:
                    shutil.copyfile(SAMPLE_DIR / sources[doc.filename], path)
                doc.stored_path = to_stored_path(path)
            if path.exists():
                chunk_count, page_count, sections = await index_document(path, doc.filename, doc.doc_type, doc.id, user.id, doc.subject)
                doc.chunk_count, doc.page_count, doc.sections_json = chunk_count, page_count, sections_to_json(sections)
            else:
                log.warning("Demo document %s is missing on disk and cannot be regenerated", doc.filename)
        db.commit()
        log.info("Re-indexed demo documents (provider %s)", settings.EMBEDDING_PROVIDER)

    from .topic_map import active_topics, build_topic_map, default_subject

    # Older demo data: topics were saved without a subject while the documents say "Biology".
    subj = default_subject(docs)
    legacy = [t for t in active_topics(db, user.id) if (t.subject or "General") == "General"] if subj != "General" else []
    if legacy:
        for t in legacy:
            t.subject = subj
            for child in t.subtopics:
                child.subject = subj
        db.commit()
        log.info("Relabelled %d demo topics to subject %s", len(legacy), subj)

    # Older demo data: attempts graded before spaced repetition existed -> schedule reviews once.
    from .analytics import schedule_reviews
    from .database import QuizAttempt, ReviewItem

    if not db.query(ReviewItem).filter(ReviewItem.user_id == user.id).first():
        last = db.query(QuizAttempt).filter(QuizAttempt.user_id == user.id, QuizAttempt.status == "graded").order_by(QuizAttempt.id.desc()).first()
        if last:
            schedule_reviews(db, user.id, last.id)
            db.commit()
            log.info("Scheduled spaced-repetition reviews for the demo student from attempt %s", last.id)

    if settings.llm_ready and not active_topics(db, user.id):
        try:
            await build_topic_map(db, user)
            log.info("Built demo topic map")
        except Exception as exc:  # noqa: BLE001
            log.warning("Demo topic map not built: %s", exc)
    return user


def _ensure_demo_roles(db: Session, student: User) -> None:
    """Demo teacher with a class the demo student belongs to, and a demo parent linked to the student."""
    teacher = db.query(User).filter(User.email == settings.DEMO_TEACHER_EMAIL).first()
    if teacher is None:
        teacher = User(email=settings.DEMO_TEACHER_EMAIL, password_hash=hash_password(settings.DEMO_PASSWORD), name="Demo Teacher", role="teacher")
        db.add(teacher)
        db.flush()
    cls = db.query(SchoolClass).filter(SchoolClass.code == settings.DEMO_CLASS_CODE).first()
    if cls is None:
        cls = SchoolClass(teacher_id=teacher.id, name="Class 10 Biology", subject="Biology", code=settings.DEMO_CLASS_CODE)
        db.add(cls)
        db.flush()
    if not db.query(ClassMember).filter(ClassMember.class_id == cls.id, ClassMember.student_id == student.id).first():
        db.add(ClassMember(class_id=cls.id, student_id=student.id))
    parent = db.query(User).filter(User.email == settings.DEMO_PARENT_EMAIL).first()
    if parent is None:
        parent = User(email=settings.DEMO_PARENT_EMAIL, password_hash=hash_password(settings.DEMO_PASSWORD), name="Demo Parent", role="parent")
        db.add(parent)
        db.flush()
    if not student.share_code:
        student.share_code = "STUDENT1"
    if not db.query(ParentLink).filter(ParentLink.parent_id == parent.id, ParentLink.student_id == student.id).first():
        db.add(ParentLink(parent_id=parent.id, student_id=student.id))
    db.commit()


def _reset(db: Session) -> None:
    for email in (settings.DEMO_EMAIL, settings.DEMO_TEACHER_EMAIL, settings.DEMO_PARENT_EMAIL):
        user = db.query(User).filter(User.email == email).first()
        if not user:
            continue
        try:
            vector_store.get_client().delete_collection(vector_store.collection_name(user.id))
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(settings.UPLOAD_DIR / str(user.id), ignore_errors=True)
        db.delete(user)
        db.commit()
        log.info("Demo user %s removed", email)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    init_db()
    db = SessionLocal()
    try:
        if "--reset" in sys.argv:
            _reset(db)
        asyncio.run(ensure_demo(db))
    finally:
        db.close()
    print(f"Demo logins: student {settings.DEMO_EMAIL}, teacher {settings.DEMO_TEACHER_EMAIL}, parent {settings.DEMO_PARENT_EMAIL} - password {settings.DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
