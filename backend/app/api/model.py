"""The learned model of an organisation (Phase 6c): see its state, switch it, change its weight, train it now.

Everything here belongs to the organisation's own admin; the platform owner is not accepted. A change to the switch or the
weight is used from the next scoring run (POST /scoring/run, an upload, or the hourly job).
"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.deps import client_ip, get_db, get_settings_dep, require_org_admin
from backend.app.models import Admin, OrgModelRow, Organisation
from backend.app.schemas.api import ModelEligibility, ModelSettingsIn, ModelStatusOut, ModelVersionOut
from backend.app.services import audit, orgmodel

router = APIRouter(prefix="/model", tags=["model"])
Ctx = tuple[Admin, Organisation]


def _version_out(r: OrgModelRow) -> ModelVersionOut:
    return ModelVersionOut(version=r.version, status=r.status, trigger=r.trigger, init=r.init, train_days=r.train_days,
                           val_days=r.val_days, users=r.users, first_date=r.first_date, last_date=r.last_date,
                           val_error=None if r.val_error is None else round(r.val_error, 6), epochs_run=r.epochs_run,
                           seconds=(r.stats or {}).get("seconds"), note=r.note, started_at=r.started_at, finished_at=r.finished_at)


def _status(db: Session, org: Organisation, settings: Settings) -> ModelStatusOut:
    have = orgmodel.history_counts(db, org)
    elig = ModelEligibility(have_user_days=have["scored_user_days"], have_users=have["users"], have_days=have["days"],
                            need_user_days=settings.model_min_user_days, need_users=settings.model_min_users,
                            need_days=settings.model_min_days,
                            enough=(have["scored_user_days"] >= settings.model_min_user_days and have["users"] >= settings.model_min_users
                                    and have["days"] >= settings.model_min_days))
    cur = orgmodel.current_model(db, org)
    recent = list(db.scalars(select(OrgModelRow).where(OrgModelRow.org_pk == org.id).order_by(OrgModelRow.version.desc()).limit(10)))
    return ModelStatusOut(enabled=org.model_enabled, weight=org.model_weight, torch_available=orgmodel.torch_available(),
                          in_use=_version_out(cur) if cur else None, training=orgmodel.training_now(db, org) is not None,
                          eligibility=elig, attempts=[_version_out(r) for r in recent], retrain_after_days=settings.model_retrain_days)


@router.get("", response_model=ModelStatusOut)
def model_status(ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings_dep)) -> ModelStatusOut:
    """Is there a model, how much history is there against what is needed, and the last training attempts."""
    return _status(db, ctx[1], settings)


@router.patch("", response_model=ModelStatusOut)
def change_model(body: ModelSettingsIn, request: Request, ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings_dep)) -> ModelStatusOut:
    """Switch the model on or off, or change how much it counts in the final risk (0 = drift score only, 1 = model only)."""
    admin, org = ctx
    changes = {}
    if body.enabled is not None and body.enabled != org.model_enabled:
        org.model_enabled = body.enabled
        changes["enabled"] = body.enabled
    if body.weight is not None and body.weight != org.model_weight:
        org.model_weight = float(body.weight)
        changes["weight"] = float(body.weight)
    if changes:
        audit.record(db, "model_settings_changed", admin=admin, org=org, detail=changes, ip=client_ip(request))
        db.commit()
    return _status(db, org, settings)


@router.post("/train", status_code=status.HTTP_202_ACCEPTED, response_model=ModelStatusOut)
def train(request: Request, background: BackgroundTasks, ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings_dep)) -> ModelStatusOut:
    """Train a new model now, from the stored events, then score again. Returns at once; follow it with GET /model."""
    admin, org = ctx
    if not orgmodel.torch_available():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "PyTorch is not installed on the server, so no model can be trained.")
    if orgmodel.training_now(db, org) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A model is already being trained. Wait for it to finish.")
    row = orgmodel.start_manual(db, org)
    audit.record(db, "model_training_started", admin=admin, org=org, target=f"model:{row.version}", ip=client_ip(request))
    db.commit()
    background.add_task(orgmodel.train_now, request.app.state.session_factory, settings, org.id, row.id, True)
    return _status(db, org, settings)
