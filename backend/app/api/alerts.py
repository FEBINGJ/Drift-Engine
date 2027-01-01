"""Alerts: the daily admin flow. List, look closer, and decide: Safe, Suspicious or Lock.

Lock does not lock anything itself. It sends a signed request to the organisation's own system (see services/webhook.py).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.db import utcnow
from backend.app.core.deps import client_ip, get_db, get_settings_dep, require_org_admin
from backend.app.models import ALERT_STATUSES, Admin, Alert, AuditEntry, DailyScore, MonitoredUser, Organisation
from backend.app.schemas.api import AlertDetailOut, AlertOut, AlertPage, DecisionIn
from backend.app.services import audit
from backend.app.services.webhook import send_lock_request

router = APIRouter(prefix="/alerts", tags=["alerts"])


def alerts_to_out(db: Session, org: Organisation, alerts: Iterable[Alert]) -> List[AlertOut]:
    alerts = list(alerts)
    uids = {a.user_id for a in alerts}
    emails = {}
    if uids:
        emails = dict(db.execute(select(MonitoredUser.user_id, MonitoredUser.email).where(
            MonitoredUser.org_pk == org.id, MonitoredUser.user_id.in_(uids))).all())
    admin_ids = {a.decided_by for a in alerts if a.decided_by}
    who = dict(db.execute(select(Admin.id, Admin.email).where(Admin.id.in_(admin_ids))).all()) if admin_ids else {}
    return [AlertOut(id=a.id, user_id=a.user_id, user_email=emails.get(a.user_id), date=a.date, risk=a.risk, drift_risk=a.drift_risk, model_risk=a.model_risk,
                     signal=a.signal,
                     top_factors=a.top_factors or [], status=a.status, lock_delivery=a.lock_delivery,
                     lock_detail=a.lock_detail, note=a.note, decided_by=who.get(a.decided_by), decided_at=a.decided_at,
                     created_at=a.created_at) for a in alerts]


def _own_alert(db: Session, org: Organisation, alert_id: int) -> Alert:
    alert = db.get(Alert, alert_id)
    if alert is None or alert.org_pk != org.id:   # another organisation's alert looks exactly like one that does not exist
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such alert.")
    return alert


@router.get("", response_model=AlertPage)
def list_alerts(status_filter: Optional[str] = Query(default="open", alias="status", description="open, safe, suspicious, locked or all"),
                min_risk: Optional[float] = Query(default=None, ge=0, le=100), user_id: Optional[str] = Query(default=None, max_length=128),
                since: Optional[date] = None, limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
                ctx: tuple[Admin, Organisation] = Depends(require_org_admin), db: Session = Depends(get_db)) -> AlertPage:
    """Highest risk first, then newest."""
    _, org = ctx
    if status_filter not in (None, "all", *ALERT_STATUSES):
        raise HTTPException(422, f"status must be one of {list(ALERT_STATUSES)} or 'all'")
    q = select(Alert).where(Alert.org_pk == org.id)
    if status_filter and status_filter != "all":
        q = q.where(Alert.status == status_filter)
    if min_risk is not None:
        q = q.where(Alert.risk >= min_risk)
    if user_id:
        q = q.where(Alert.user_id == user_id)
    if since:
        q = q.where(Alert.date >= since)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(Alert.risk.desc(), Alert.date.desc(), Alert.id).limit(limit).offset(offset))
    return AlertPage(total=total, items=alerts_to_out(db, org, rows))


@router.get("/{alert_id}", response_model=AlertDetailOut)
def alert_detail(alert_id: int, ctx: tuple[Admin, Organisation] = Depends(require_org_admin),
                 db: Session = Depends(get_db)) -> AlertDetailOut:
    _, org = ctx
    alert = _own_alert(db, org, alert_id)
    base = alerts_to_out(db, org, [alert])[0]
    history = [{"at": e.at.isoformat(), "action": e.action, "detail": e.detail} for e in db.scalars(
        select(AuditEntry).where(AuditEntry.org_pk == org.id, AuditEntry.target == f"alert:{alert.id}").order_by(AuditEntry.id))]
    recent = [{"date": d.isoformat(), "risk": r} for d, r in db.execute(
        select(DailyScore.date, DailyScore.risk).where(
            DailyScore.org_pk == org.id, DailyScore.user_id == alert.user_id, DailyScore.scored.is_(True),
            DailyScore.date > alert.date - timedelta(days=30), DailyScore.date <= alert.date).order_by(DailyScore.date))]
    return AlertDetailOut(**base.model_dump(), history=history, recent_risk=recent)


def _send_lock(db: Session, org: Organisation, alert: Alert, admin: Admin, settings: Settings, request: Request) -> None:
    email = db.scalar(select(MonitoredUser.email).where(MonitoredUser.org_pk == org.id, MonitoredUser.user_id == alert.user_id))
    try:
        delivered, detail = send_lock_request(org, alert, admin.email, email, settings)
    except Exception as exc:                          # the decision is already saved; a failed send must never hide that
        delivered, detail = False, f"the request could not be sent ({type(exc).__name__})"
    alert.lock_delivery = "delivered" if delivered else "failed"
    alert.lock_detail = detail[:300]
    audit.record(db, "lock_delivered" if delivered else "lock_failed", admin=admin, org=org, target=f"alert:{alert.id}",
                 detail={"result": detail}, ip=client_ip(request))


@router.post("/{alert_id}/decision", response_model=AlertOut)
def decide(alert_id: int, body: DecisionIn, request: Request, ctx: tuple[Admin, Organisation] = Depends(require_org_admin),
           db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> AlertOut:
    admin, org = ctx
    alert = _own_alert(db, org, alert_id)
    if alert.status == "locked":
        raise HTTPException(status.HTTP_409_CONFLICT, "This alert is already locked. If the callback failed, use retry-lock.")
    if body.action == "lock" and not (org.lock_callback_url and org.lock_callback_secret):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Lock needs a callback address first: PATCH /orgs/<your org> with lock_callback_url. "
                            "Drift Mining never locks an account itself, it asks your own system to.")
    new_status = {"safe": "safe", "suspicious": "suspicious", "lock": "locked"}[body.action]
    # one conditional UPDATE: if two admins decide at the same moment, only the first can lock, the other gets a clear answer
    res = db.execute(update(Alert).where(Alert.id == alert.id, Alert.org_pk == org.id, Alert.status != "locked")
                     .values(status=new_status, note=body.note, decided_by=admin.id, decided_at=utcnow(),
                             lock_delivery="none", lock_detail=None))
    if not res.rowcount:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This alert was just locked by someone else.")
    db.refresh(alert)
    audit.record(db, "alert_" + alert.status, admin=admin, org=org, target=f"alert:{alert.id}",
                 detail={"note": body.note, "risk": alert.risk}, ip=client_ip(request))
    db.commit()    # the decision is saved before anything is sent, so it is never lost if the receiver is down
    if body.action == "lock":
        _send_lock(db, org, alert, admin, settings, request)
        db.commit()
    return alerts_to_out(db, org, [alert])[0]


@router.post("/{alert_id}/retry-lock", response_model=AlertOut)
def retry_lock(alert_id: int, request: Request, ctx: tuple[Admin, Organisation] = Depends(require_org_admin),
               db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> AlertOut:
    admin, org = ctx
    alert = _own_alert(db, org, alert_id)
    if alert.status != "locked":
        raise HTTPException(status.HTTP_409_CONFLICT, "This alert has not been locked.")
    if alert.lock_delivery == "delivered":
        raise HTTPException(status.HTTP_409_CONFLICT, "The lock request was already delivered.")
    _send_lock(db, org, alert, admin, settings, request)
    db.commit()
    return alerts_to_out(db, org, [alert])[0]
