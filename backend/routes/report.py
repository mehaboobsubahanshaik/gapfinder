import json

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import RevisionPlan, User, get_db
from ..diagnostic import build_revision_plan, dashboard, gap_report
from ..limits import consume
from ..llm import LLMError, llm_http_error, require_llm
from ..models import DashboardOut, GapReportOut, PlanIn, PlanOut

router = APIRouter(tags=["diagnosis"])


@router.get("/gap-report", response_model=GapReportOut)
def get_gap_report(subject: Optional[str] = Query(None), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return gap_report(db, user, subject or None)


def _plan_out(p: RevisionPlan) -> PlanOut:
    return PlanOut(id=p.id, days=p.days, hours_per_day=p.hours_per_day, created_at=p.created_at, attempt_id=p.attempt_id, plan=json.loads(p.plan_json))


@router.post("/plan", response_model=PlanOut)
async def create_plan(body: PlanIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_llm()
    consume(db, user.id, "plan")
    try:
        plan = await build_revision_plan(db, user, body.days, body.hours_per_day)
    except LLMError as exc:
        db.rollback()
        raise llm_http_error(exc)
    return _plan_out(plan)


@router.get("/plan", response_model=PlanOut)
def latest_plan(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.query(RevisionPlan).filter(RevisionPlan.user_id == user.id).order_by(RevisionPlan.id.desc()).first()
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No revision plan yet")
    return _plan_out(p)


@router.get("/plan/history", response_model=list[PlanOut])
def plan_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(RevisionPlan).filter(RevisionPlan.user_id == user.id).order_by(RevisionPlan.id.desc()).limit(10).all()
    return [_plan_out(p) for p in rows]


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return dashboard(db, user)
