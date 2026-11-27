"""Teacher classes: create, share a join code, see class-level analytics, export a gradebook.
Students join with the code from their Settings page."""
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..analytics import class_analytics, class_students, generate_code, gradebook_rows, rows_to_csv
from ..auth import get_current_user, require_role
from ..database import ClassMember, SchoolClass, User, get_db
from ..models import ClassCreateIn, ClassOut, JoinClassIn

router = APIRouter(prefix="/classes", tags=["classes"])


def _out(db: Session, c: SchoolClass) -> ClassOut:
    return ClassOut(
        id=c.id,
        name=c.name,
        subject=c.subject,
        code=c.code,
        student_count=db.query(ClassMember).filter(ClassMember.class_id == c.id).count(),
        created_at=c.created_at,
    )


def _own_class(db: Session, teacher: User, class_id: int) -> SchoolClass:
    c = db.query(SchoolClass).filter(SchoolClass.id == class_id, SchoolClass.teacher_id == teacher.id).first()
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Class not found")
    return c


@router.get("", response_model=list[ClassOut])
def list_classes(teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    rows = db.query(SchoolClass).filter(SchoolClass.teacher_id == teacher.id).order_by(SchoolClass.id.desc()).all()
    return [_out(db, c) for c in rows]


@router.post("", response_model=ClassOut, status_code=201)
def create_class(body: ClassCreateIn, teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    code = generate_code(6)
    while db.query(SchoolClass).filter(SchoolClass.code == code).first():
        code = generate_code(6)
    c = SchoolClass(teacher_id=teacher.id, name=body.name.strip(), subject=(body.subject or "General").strip()[:120], code=code)
    db.add(c)
    db.commit()
    db.refresh(c)
    return _out(db, c)


@router.get("/mine")
def my_classes(student: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Classes the current student has joined."""
    rows = (
        db.query(SchoolClass, User)
        .join(ClassMember, ClassMember.class_id == SchoolClass.id)
        .join(User, User.id == SchoolClass.teacher_id)
        .filter(ClassMember.student_id == student.id)
        .all()
    )
    return [{"id": c.id, "name": c.name, "subject": c.subject, "code": c.code, "teacher": t.name} for c, t in rows]


@router.post("/join")
def join_class(body: JoinClassIn, student: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    c = db.query(SchoolClass).filter(SchoolClass.code == body.code.strip().upper()).first()
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No class with that code")
    if not db.query(ClassMember).filter(ClassMember.class_id == c.id, ClassMember.student_id == student.id).first():
        db.add(ClassMember(class_id=c.id, student_id=student.id))
        db.commit()
    return {"id": c.id, "name": c.name, "subject": c.subject, "code": c.code}


@router.delete("/leave/{class_id}", status_code=204)
def leave_class(class_id: int, student: User = Depends(require_role("student")), db: Session = Depends(get_db)):
    db.query(ClassMember).filter(ClassMember.class_id == class_id, ClassMember.student_id == student.id).delete()
    db.commit()
    return None


@router.get("/{class_id}")
def analytics(class_id: int, teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    return class_analytics(db, _own_class(db, teacher, class_id))


@router.delete("/{class_id}", status_code=204)
def delete_class(class_id: int, teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    db.delete(_own_class(db, teacher, class_id))
    db.commit()
    return None


@router.delete("/{class_id}/members/{student_id}", status_code=204)
def remove_member(class_id: int, student_id: int, teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    c = _own_class(db, teacher, class_id)
    db.query(ClassMember).filter(ClassMember.class_id == c.id, ClassMember.student_id == student_id).delete()
    db.commit()
    return None


@router.get("/{class_id}/gradebook")
def gradebook(class_id: int, teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    c = _own_class(db, teacher, class_id)
    return {"class": {"id": c.id, "name": c.name, "code": c.code}, "students": len(class_students(db, c)), "rows": gradebook_rows(db, c)}


@router.get("/{class_id}/gradebook.csv")
def gradebook_csv(class_id: int, teacher: User = Depends(require_role("teacher")), db: Session = Depends(get_db)):
    c = _own_class(db, teacher, class_id)
    return PlainTextResponse(
        rows_to_csv(gradebook_rows(db, c)),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="gapfinder_{c.code}_gradebook.csv"'},
    )
