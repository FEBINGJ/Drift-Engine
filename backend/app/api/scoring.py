"""Run scoring now, and see what the recent runs did. (The scheduler runs the same job every hour.)"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.deps import client_ip, get_db, get_settings_dep, require_org_admin
from backend.app.models import Admin, Organisation, ScoreRun
from backend.app.schemas.api import ScoreRunOut
from backend.app.services import audit
from backend.app.services.scoring import ScoreBusy, score_org

router = APIRouter(prefix="/scoring", tags=["scoring"])


@router.post("/run", response_model=ScoreRunOut)
def run_now(request: Request, alert_days: Optional[int] = Query(default=None, ge=1, le=365,
            description="Raise alerts for this many of the latest days of data (default: the server's setting, 3)."),
            ctx: tuple[Admin, Organisation] = Depends(require_org_admin), db: Session = Depends(get_db),
            settings: Settings = Depends(get_settings_dep)) -> ScoreRunOut:
    admin, org = ctx
    audit.record(db, "scoring_started", admin=admin, org=org, detail={"alert_days": alert_days}, ip=client_ip(request))
    db.commit()
    try:
        run = score_org(request.app.state.session_factory, org.id, settings, trigger="manual", alert_days=alert_days)
    except ScoreBusy:
        raise HTTPException(status.HTTP_409_CONFLICT, "A scoring run for your organisation is already going. Try again soon.") from None
    except Exception as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR,
                            f"Scoring failed: {type(exc).__name__}. See /scoring/runs and the server log.") from exc
    return ScoreRunOut(**run)


@router.get("/runs", response_model=list[ScoreRunOut])
def recent_runs(limit: int = Query(default=20, ge=1, le=100), ctx: tuple[Admin, Organisation] = Depends(require_org_admin),
                db: Session = Depends(get_db)) -> list[ScoreRunOut]:
    _, org = ctx
    rows = db.scalars(select(ScoreRun).where(ScoreRun.org_pk == org.id).order_by(ScoreRun.id.desc()).limit(limit))
    return [ScoreRunOut.model_validate(r) for r in rows]
