"""Monitored users of the admin's organisation: who is there, and how their risk has moved."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.deps import get_db, require_org_admin
from backend.app.models import Admin, Alert, DailyScore, MonitoredUser, Organisation
from backend.app.schemas.api import UserDetail, UserPage, UserSummary
from backend.app.api.alerts import alerts_to_out

router = APIRouter(prefix="/users", tags=["users"])


def _latest_day(db: Session, org: Organisation):
    return db.scalar(select(func.max(DailyScore.date)).where(DailyScore.org_pk == org.id))


@router.get("", response_model=UserPage)
def list_users(search: Optional[str] = Query(default=None, max_length=100), sort: str = Query(default="risk", pattern="^(risk|user)$"),
               limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
               ctx: tuple[Admin, Organisation] = Depends(require_org_admin), db: Session = Depends(get_db)) -> UserPage:
    """Users, the riskiest of the last 30 days first (or by id with sort=user)."""
    _, org = ctx
    latest = _latest_day(db, org)
    base = select(MonitoredUser).where(MonitoredUser.org_pk == org.id)
    if search:
        like = search.strip()
        base = base.where(MonitoredUser.user_id.contains(like, autoescape=True) | MonitoredUser.email.contains(like, autoescape=True))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    if latest is not None:
        mx = (select(DailyScore.user_id.label("uid"), func.max(DailyScore.risk).label("mx"))
              .where(DailyScore.org_pk == org.id, DailyScore.date > latest - timedelta(days=30))
              .group_by(DailyScore.user_id).subquery())
        q = base.outerjoin(mx, mx.c.uid == MonitoredUser.user_id).add_columns(mx.c.mx)
        q = q.order_by(mx.c.mx.desc().nulls_last(), MonitoredUser.user_id) if sort == "risk" else q.order_by(MonitoredUser.user_id)
    else:
        q = base.add_columns(func.cast(None, DailyScore.risk.type).label("mx")).order_by(MonitoredUser.user_id)
    rows = db.execute(q.limit(limit).offset(offset)).all()
    ids = [r[0].user_id for r in rows]
    last_risk, open_counts = {}, {}
    if ids and latest is not None:
        for uid, d, risk in db.execute(select(DailyScore.user_id, DailyScore.date, DailyScore.risk).where(
                DailyScore.org_pk == org.id, DailyScore.user_id.in_(ids), DailyScore.scored.is_(True),
                DailyScore.date > latest - timedelta(days=30)).order_by(DailyScore.date)):
            last_risk[uid] = (d, risk)   # ordered by date, so the last one written is the latest
    if ids:
        open_counts = dict(db.execute(select(Alert.user_id, func.count()).where(
            Alert.org_pk == org.id, Alert.status == "open", Alert.user_id.in_(ids)).group_by(Alert.user_id)).all())
    items = []
    for u, mx_value in rows:
        d, r = last_risk.get(u.user_id, (None, None))
        items.append(UserSummary(user_id=u.user_id, email=u.email, role=u.role, department=u.department, group=u.group,
                                 latest_date=d, latest_risk=r, max_risk_30d=mx_value, open_alerts=open_counts.get(u.user_id, 0)))
    return UserPage(total=total, items=items)


@router.get("/{user_id:path}", response_model=UserDetail)
def user_detail(user_id: str, days: int = Query(default=90, ge=7, le=365),
                ctx: tuple[Admin, Organisation] = Depends(require_org_admin), db: Session = Depends(get_db)) -> UserDetail:
    _, org = ctx
    u = db.scalar(select(MonitoredUser).where(MonitoredUser.org_pk == org.id, MonitoredUser.user_id == user_id))
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such user.")
    latest = _latest_day(db, org)
    series = []
    if latest is not None:
        series = [{"date": d.isoformat(), "risk": r, "signal": s, "scored": sc, "drift_risk": dr, "model_risk": mr}
                  for d, r, s, sc, dr, mr in db.execute(
            select(DailyScore.date, DailyScore.risk, DailyScore.signal, DailyScore.scored, DailyScore.drift_risk,
                   DailyScore.model_risk).where(
                DailyScore.org_pk == org.id, DailyScore.user_id == user_id, DailyScore.date > latest - timedelta(days=days))
            .order_by(DailyScore.date))]
    alerts = list(db.scalars(select(Alert).where(Alert.org_pk == org.id, Alert.user_id == user_id)
                             .order_by(Alert.date.desc()).limit(100)))
    scored = [p for p in series if p["scored"] and p["risk"] is not None]
    last_30 = [p["risk"] for p in scored[-30:]]
    return UserDetail(user_id=u.user_id, email=u.email, role=u.role, department=u.department, group=u.group,
                      latest_date=scored[-1]["date"] if scored else None, latest_risk=scored[-1]["risk"] if scored else None,
                      max_risk_30d=max(last_30) if last_30 else None,
                      open_alerts=sum(1 for a in alerts if a.status == "open"), risk_series=series,
                      alerts=alerts_to_out(db, org, alerts))
