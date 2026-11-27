"""Parent progress views. A student shares a code; a parent account links it and gets a read-only
overview (gap tiers, attempts, upcoming reviews). Parents never see uploaded files or answers."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..analytics import child_overview, generate_code, parent_children, student_summary
from ..auth import require_role
from ..database import ParentLink, User, get_db
from ..models import LinkChildIn

router = APIRouter(prefix="/family", tags=["family"])


def _ensure_share_code(db: Session, student: User) -> str:
    if not student.share_code:
        code = generate_code(8)
        while db.query(User).filter(User.share_code == code).first():
            code = generate_code(8)
        student.share_code = code
        db.commit()
    return student.share_code


@router.get("/share-code")
def get_share_code(student: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    return {"share_code": _ensure_share_code(db, student)}


@router.post("/share-code/rotate")
def rotate_share_code(student: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    student.share_code = None
    db.commit()
    return {"share_code": _ensure_share_code(db, student)}


@router.get("/parents")
def my_parents(student: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    rows = db.query(User).join(ParentLink, ParentLink.parent_id == User.id).filter(ParentLink.student_id == student.id).all()
    return [{"id": p.id, "name": p.name, "email": p.email} for p in rows]


@router.post("/link")
def link_child(body: LinkChildIn, parent: User = Depends(require_role("parent")), db: Session = Depends(get_db)):
    student = db.query(User).filter(User.share_code == body.share_code.strip().upper(), User.role == "student").first()
    if student is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No student with that share code")
    if not db.query(ParentLink).filter(ParentLink.parent_id == parent.id, ParentLink.student_id == student.id).first():
        db.add(ParentLink(parent_id=parent.id, student_id=student.id))
        db.commit()
    return {"student_id": student.id, "name": student.name}


@router.get("/children")
def children(parent: User = Depends(require_role("parent")), db: Session = Depends(get_db)):
    return [student_summary(db, s) for s in parent_children(db, parent)]


def _linked_child(db: Session, parent: User, student_id: int) -> User:
    link = db.query(ParentLink).filter(ParentLink.parent_id == parent.id, ParentLink.student_id == student_id).first()
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This student is not linked to your account")
    return db.get(User, student_id)


@router.get("/children/{student_id}")
def child(student_id: int, parent: User = Depends(require_role("parent")), db: Session = Depends(get_db)):
    return child_overview(db, _linked_child(db, parent, student_id))


@router.delete("/children/{student_id}", status_code=204)
def unlink(student_id: int, parent: User = Depends(require_role("parent")), db: Session = Depends(get_db)):
    db.query(ParentLink).filter(ParentLink.parent_id == parent.id, ParentLink.student_id == student_id).delete()
    db.commit()
    return None
