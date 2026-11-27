"""LMS integration: a per-teacher API key lets Moodle, Canvas, Google Classroom scripts or any
LMS connector pull class gradebooks as JSON or CSV without a browser session.

    curl -H "X-API-Key: <key>" https://<backend>/api/lms/classes
    curl -H "X-API-Key: <key>" "https://<backend>/api/lms/gradebook.csv?class_code=BIO101"
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..analytics import class_analytics, class_students, gradebook_rows, rows_to_csv
from ..auth import get_api_key_user, require_role
from ..database import SchoolClass, User, get_db

router = APIRouter(prefix="/lms", tags=["lms"])


def _mask(key: str) -> str:
    return key[:6] + "…" + key[-4:] if key and len(key) > 12 else "••••"


@router.get("/key")
def key_status(teacher: User = Depends(require_role("teacher"))):
    return {"has_key": bool(teacher.api_key), "masked": _mask(teacher.api_key) if teacher.api_key else None}


@router.post("/key")
def create_key(teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    """Create or rotate the key. The full key is returned only by this call."""
    key = "gf_" + secrets.token_urlsafe(30)
    teacher.api_key = key
    db.commit()
    return {"api_key": key, "masked": _mask(key)}


@router.delete("/key", status_code=204)
def delete_key(teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    teacher.api_key = None
    db.commit()
    return None


# ---- machine endpoints (X-API-Key) ----


def _class_by_code(db: Session, teacher: User, code: str) -> SchoolClass:
    c = db.query(SchoolClass).filter(SchoolClass.code == code.strip().upper(), SchoolClass.teacher_id == teacher.id).first()
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Class not found for this key")
    return c


@router.get("/classes")
def lms_classes(teacher: User = Depends(get_api_key_user), db: Session = Depends(get_db)):
    rows = db.query(SchoolClass).filter(SchoolClass.teacher_id == teacher.id).all()
    return [{"code": c.code, "name": c.name, "subject": c.subject, "students": len(class_students(db, c))} for c in rows]


@router.get("/analytics")
def lms_analytics(class_code: str = Query(...), teacher: User = Depends(get_api_key_user), db: Session = Depends(get_db)):
    return class_analytics(db, _class_by_code(db, teacher, class_code))


@router.get("/gradebook")
def lms_gradebook(class_code: str = Query(...), teacher: User = Depends(get_api_key_user), db: Session = Depends(get_db)):
    c = _class_by_code(db, teacher, class_code)
    return {"class": {"code": c.code, "name": c.name, "subject": c.subject}, "rows": gradebook_rows(db, c)}


@router.get("/gradebook.csv")
def lms_gradebook_csv(class_code: str = Query(...), teacher: User = Depends(get_api_key_user), db: Session = Depends(get_db)):
    c = _class_by_code(db, teacher, class_code)
    return PlainTextResponse(rows_to_csv(gradebook_rows(db, c)), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="gapfinder_{c.code}_gradebook.csv"'})
