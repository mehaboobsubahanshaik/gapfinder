from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import create_token, get_current_user, hash_password, verify_password
from ..config import settings
from ..database import ClassMember, SchoolClass, User, get_db
from ..limits import usage_today
from ..models import AuthOut, LoginIn, RegisterIn, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_out(u: User, db: Session) -> UserOut:
    classes: list[dict] = []
    if u.role == "student":
        rows = db.query(SchoolClass).join(ClassMember, ClassMember.class_id == SchoolClass.id).filter(ClassMember.student_id == u.id).all()
    elif u.role == "teacher":
        rows = db.query(SchoolClass).filter(SchoolClass.teacher_id == u.id).all()
    else:
        rows = []
    classes = [{"id": c.id, "name": c.name, "code": c.code, "subject": c.subject} for c in rows]
    return UserOut(id=u.id, email=u.email, name=u.name, role=u.role, share_code=u.share_code if u.role == "student" else None, classes=classes)


@router.post("/register", response_model=AuthOut, status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if settings.INVITE_CODE and body.invite_code.strip() != settings.INVITE_CODE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A valid invite code is required to register.")
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        name=(body.name.strip() or body.email.split("@")[0])[:120],
        role=body.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return AuthOut(token=create_token(user), user=_user_out(user, db))


@router.post("/login", response_model=AuthOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password.")
    return AuthOut(token=create_token(user), user=_user_out(user, db))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_out(user, db)


@router.get("/usage")
def usage(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"limits": usage_today(db, user.id), "invite_required": bool(settings.INVITE_CODE)}


@router.get("/config")
def public_config():
    """Unauthenticated: tells the login page whether sign-up needs an invite code."""
    return {
        "invite_required": bool(settings.INVITE_CODE),
        "demo_email": settings.DEMO_EMAIL,
        "demo_password": settings.DEMO_PASSWORD,
        "demo_accounts": [
            {"role": "student", "email": settings.DEMO_EMAIL, "password": settings.DEMO_PASSWORD},
            {"role": "teacher", "email": settings.DEMO_TEACHER_EMAIL, "password": settings.DEMO_PASSWORD},
            {"role": "parent", "email": settings.DEMO_PARENT_EMAIL, "password": settings.DEMO_PASSWORD},
        ],
        "llm_ready": settings.llm_ready,
    }
