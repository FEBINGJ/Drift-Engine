"""The dashboard's first screen (counts and sync status) and the audit log."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.db import utcnow
from backend.app.core.deps import current_admin, get_db, require_org_admin
from backend.app.models import Admin, Alert, AuditEntry, MonitoredUser, Organisation, ScoreRun, StoredEvent
from backend.app.schemas.api import AuditOut, OverviewOut, ScoreRunOut
from backend.app.services.scoring import alert_threshold

router = APIRouter(tags=["overview"])

# what the platform owner may see of the audit log: management actions, never an organisation's alert decisions
OWNER_ACTIONS = {"login", "login_failed", "password_changed", "org_created", "org_updated", "api_key_rotated",
                 "callback_secret_rotated", "admin_created", "admin_updated"}


@router.get("/overview", response_model=OverviewOut)
def overview(ctx: tuple[Admin, Organisation] = Depends(require_org_admin), db: Session = Depends(get_db)) -> OverviewOut:
    _, org = ctx
    users = db.scalar(select(func.count()).select_from(MonitoredUser).where(MonitoredUser.org_pk == org.id)) or 0
    total = db.scalar(select(func.count()).select_from(StoredEvent).where(StoredEvent.org_pk == org.id)) or 0
    day = db.scalar(select(func.count()).select_from(StoredEvent).where(
        StoredEvent.org_pk == org.id, StoredEvent.timestamp >= utcnow() - timedelta(hours=24))) or 0
    last_event = db.scalar(select(func.max(StoredEvent.timestamp)).where(StoredEvent.org_pk == org.id))
    by_status = dict(db.execute(select(Alert.status, func.count()).where(Alert.org_pk == org.id).group_by(Alert.status)).all())
    run = db.scalar(select(ScoreRun).where(ScoreRun.org_pk == org.id).order_by(ScoreRun.id.desc()).limit(1))
    return OverviewOut(org_id=org.org_id, name=org.name, users=users, events_total=total, events_last_24h=day,
                       last_event_at=last_event, last_ingest_at=org.last_ingest_at, open_alerts=by_status.get("open", 0),
                       alerts_by_status=by_status, last_score_run=ScoreRunOut.model_validate(run) if run else None,
                       alert_threshold=alert_threshold(org), lock_callback_configured=bool(org.lock_callback_url))


@router.get("/audit", response_model=list[AuditOut])
def audit_log(limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0),
              action: Optional[str] = Query(default=None, max_length=50), admin: Admin = Depends(current_admin),
              db: Session = Depends(get_db)) -> list[AuditOut]:
    """Organisation admins see their organisation's log. The platform owner sees management actions only."""
    q = select(AuditEntry)
    if admin.role == "org_admin":
        q = q.where(AuditEntry.org_pk == admin.org_pk)
    else:
        q = q.where(AuditEntry.action.in_(OWNER_ACTIONS))
    if action:
        q = q.where(AuditEntry.action == action)
    return [AuditOut.model_validate(e) for e in db.scalars(q.order_by(AuditEntry.id.desc()).limit(limit).offset(offset))]
