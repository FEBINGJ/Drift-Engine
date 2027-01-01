"""The learned model inside the scoring loop (Phase 6c).

What happens in a scoring run for an organisation:
  1. the Phase 3 drift score is computed as before (always, from the first day, no training needed: this is the safety net);
  2. if the organisation has a trained model and it is switched on, the same user-days are also scored by the model
     (autoencoder, trained on the organisation's own history), and the two are blended:

         model_risk  = percentile of the model's reconstruction error among the organisation's scored days
         risk        = percentile of  (1 - w) * drift_risk + w * model_risk     (w = model_weight, default 0.7)

     The final percentile keeps the meaning of the alert levels ("top 2% of days at medium"), which a plain average of two
     percentiles would blur. Both parts are stored next to the final risk so the admin can see which one raised a day.
  3. when there is no model yet, or the last one is old and there is enough newer data, a model is trained first (a few seconds
     to a minute) inside the same run, from the same features, so a first big upload is scored with its own model straight away.

The model can never break scoring: anything that goes wrong with it (PyTorch missing, a damaged model, inputs that no longer
match) is written to the run's note and the run carries on with the drift score alone.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.db import utcnow
from backend.app.models import DailyScore, OrgModelRow, Organisation
from engine.baseline.profile import DriftConfig
from engine.drift.scoring import percentile_risk
from engine.features.profiles import get_profile
from engine.models.autoencoder import AEConfig
from engine.models.explain import top_factors as ae_top_factors
from engine.models.org_model import NotEnoughHistory, OrgModel, train_org_model
from engine.models.representation import build_frame

log = logging.getLogger("drift.model")

RETRY_AFTER_FAILURE = timedelta(hours=24)
STALE_TRAINING = timedelta(hours=2)
KEEP_WEIGHTS = 2          # the newest ready model and the one before it keep their weights


class ModelUnavailable(Exception):
    """PyTorch is not installed, so no model can be trained or used."""


def torch_available() -> bool:
    try:
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


# ------------------------------------------------------------------------------------------------ looking things up
def current_model(db: Session, org: Organisation) -> Optional[OrgModelRow]:
    return db.scalar(select(OrgModelRow).where(OrgModelRow.org_pk == org.id, OrgModelRow.status == "ready")
                     .order_by(OrgModelRow.version.desc()).limit(1))


def latest_attempt(db: Session, org: Organisation) -> Optional[OrgModelRow]:
    return db.scalar(select(OrgModelRow).where(OrgModelRow.org_pk == org.id).order_by(OrgModelRow.version.desc()).limit(1))


def training_now(db: Session, org: Organisation) -> Optional[OrgModelRow]:
    return db.scalar(select(OrgModelRow).where(OrgModelRow.org_pk == org.id, OrgModelRow.status == "training",
                                               OrgModelRow.started_at > utcnow() - STALE_TRAINING).limit(1))


def expected_signature(org: Organisation) -> str:
    prof = get_profile(org.profile)
    return OrgModel.signature_for(prof.behaviour, 2 * len(prof.behaviour))


def mark_interrupted(factory) -> int:
    """At start-up: a model that was still `training` when the last server stopped is failed."""
    with factory() as db:
        n = db.execute(update(OrgModelRow).where(OrgModelRow.status == "training").values(
            status="failed", finished_at=utcnow(), note="The server stopped during training; it will be tried again.")).rowcount
        db.commit()
    return int(n or 0)


# ------------------------------------------------------------------------------------------------ when to train
def _newest_day(features: pd.DataFrame) -> Optional[date]:
    if features.empty:
        return None
    return pd.to_datetime(features["date"]).max().date()


def due(db: Session, org: Organisation, features: pd.DataFrame, settings: Settings) -> Tuple[bool, str]:
    """Should a model be trained now? (the answer and the reason, for the run's note)"""
    if not org.model_enabled:
        return False, "model switched off"
    act = features[features["active"] == 1]
    # a cheap look before the expensive one: the exact check (scored days only) happens when training starts
    if (len(act) < settings.model_min_user_days or act["user_id"].nunique() < settings.model_min_users
            or act["date"].nunique() < settings.model_min_days):
        return False, "history still too small for a model"
    newest = _newest_day(features)
    cur, last = current_model(db, org), latest_attempt(db, org)
    if training_now(db, org) is not None:
        return False, "a model is being trained"
    if cur is None:
        if last is not None and last.status == "failed" and last.finished_at is not None:
            if last.last_date and newest and newest <= last.last_date:
                return False, "the last attempt failed and there is no newer data"
            # "not enough history" can only change with new data, so it is tried again as soon as there is some;
            # any other failure waits a day so that a broken setup does not retry on every upload
            if (last.stats or {}).get("reason") != "history" and utcnow() - last.finished_at < RETRY_AFTER_FAILURE:
                return False, "the last attempt failed; trying again later"
        return True, "no model yet"
    if cur.signature != expected_signature(org):
        return True, "the model no longer matches the organisation's feature set"
    if (utcnow() - cur.finished_at >= timedelta(days=settings.model_retrain_days) and newest and cur.last_date
            and newest >= cur.last_date + timedelta(days=3)):
        return True, "the model is old and newer data exists"
    return False, "model up to date"


# ------------------------------------------------------------------------------------------------ training
def _federated_start(org: Organisation, settings: Settings):
    """The Phase 5 global model, when this organisation uses the cert profile and the file is there and fits."""
    if org.profile != "cert":
        return None, None
    path = Path(settings.federated_model_path) if settings.federated_model_path else (
        Path(settings.data_dir) / "processed" / "federated" / "federated_global.pt")
    if not path.is_file():
        return None, None
    try:
        from engine.models.autoencoder import Autoencoder
        ae = Autoencoder.load(str(path))
        if ae.n_inputs != 2 * len(get_profile("cert").behaviour):
            return None, f"the federated model at {path.name} takes {ae.n_inputs} inputs; not used"
        return ae, None
    except Exception as exc:  # noqa: BLE001
        return None, f"the federated model could not be loaded ({type(exc).__name__}); not used"


def train_and_store(db: Session, org: Organisation, features: pd.DataFrame, settings: Settings, trigger: str,
                    row: Optional[OrgModelRow] = None) -> OrgModelRow:
    """Train a model from `features` and store it. Returns the row: status ready, or failed with the reason in `note`."""
    if not torch_available():
        raise ModelUnavailable("PyTorch is not installed on the server (python -m pip install torch)")
    if row is None:
        version = (db.scalar(select(func.max(OrgModelRow.version)).where(OrgModelRow.org_pk == org.id)) or 0) + 1
        row = OrgModelRow(org_pk=org.id, version=version, status="training", trigger=trigger, profile=org.profile, stats={})
        db.add(row)
        db.commit()
    t0 = time.time()
    try:
        frame = build_frame(features, DriftConfig(), get_profile(org.profile))
        row.last_date = _newest_day(features)
        init, init_note = _federated_start(org, settings)
        model = train_org_model(frame, AEConfig(epochs=settings.model_epochs), init=init,
                                min_user_days=settings.model_min_user_days, min_users=settings.model_min_users,
                                min_days=settings.model_min_days)
        st = model.stats
        row.signature, row.init, row.n_inputs = model.signature(), st["init"], model.n_inputs
        row.train_days, row.val_days, row.users = st["train_days"], st["val_days"], st["users"]
        row.first_date, row.val_error, row.epochs_run = date.fromisoformat(st["first_date"]), st["val_error"], st.get("epochs_run")
        row.stats = {**st, "seconds": round(time.time() - t0, 1)}
        row.weights, row.status, row.note = model.to_bytes(), "ready", init_note
        row.finished_at = utcnow()
        db.commit()
        _retire_old(db, org, row)
    except NotEnoughHistory as exc:
        db.rollback()
        row = db.get(OrgModelRow, row.id)
        row.status, row.note, row.finished_at = "failed", str(exc)[:1000], utcnow()
        row.stats = {"reason": "history"}
        row.last_date = row.last_date or _newest_day(features)
        db.commit()
    except Exception as exc:  # noqa: BLE001 (a failed training is recorded, it never breaks scoring)
        db.rollback()
        log.exception("training a model for %s failed", org.org_id)
        row = db.get(OrgModelRow, row.id)
        row.status, row.note, row.finished_at = "failed", f"training failed ({type(exc).__name__}: {str(exc)[:200]})", utcnow()
        row.last_date = row.last_date or _newest_day(features)
        db.commit()
    return row


def _retire_old(db: Session, org: Organisation, newest: OrgModelRow) -> None:
    rows = list(db.scalars(select(OrgModelRow).where(OrgModelRow.org_pk == org.id, OrgModelRow.status.in_(("ready", "retired")))
                           .order_by(OrgModelRow.version.desc())))
    for i, r in enumerate(rows):
        if i >= 1 and r.status == "ready":
            r.status = "retired"
        if i >= KEEP_WEIGHTS:
            r.weights = None
    db.commit()


def maybe_train(db: Session, org: Organisation, features: pd.DataFrame, settings: Settings, trigger: str = "auto") -> Optional[str]:
    """Train when due. Returns a sentence for the run's note (or None when nothing happened)."""
    ok, why = due(db, org, features, settings)
    if not ok:
        return None
    try:
        row = train_and_store(db, org, features, settings, trigger)
    except ModelUnavailable as exc:
        return f"model not trained: {exc}"
    if row.status == "ready":
        return f"model v{row.version} trained ({why}; {row.train_days:,} user-days, {row.stats.get('seconds', 0)} s, {row.init} start)"
    return f"model not trained: {row.note}"


# ------------------------------------------------------------------------------------------------ using the model
def blend(db: Session, org: Organisation, features: pd.DataFrame, scores: pd.DataFrame,
          settings: Settings) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Add drift_risk and model_risk to the Phase 3 table and replace `risk` by the blend. Never raises."""
    info: Dict[str, Any] = {"version": None, "note": None}
    scores = scores.copy()
    scores["drift_risk"] = scores["risk"]
    scores["model_risk"] = np.nan
    try:
        w = float(org.model_weight)
        row = current_model(db, org) if org.model_enabled else None
        if row is None or w <= 0 or row.weights is None:
            return scores, info
        model = OrgModel.from_bytes(row.weights)
        if model.signature() != expected_signature(org):
            info["note"] = f"model v{row.version} not used: it was trained for a different feature set"
            return scores, info
        if not torch_available():
            info["note"] = "model not used: PyTorch is not installed"
            return scores, info
        prof = get_profile(org.profile)
        cfg = DriftConfig()
        frame = build_frame(features, cfg, prof)
        same = (len(frame.keys) == len(scores)
                and (frame.keys["user_id"].to_numpy() == scores["user_id"].to_numpy()).all()
                and (pd.to_datetime(frame.keys["date"]).to_numpy() == pd.to_datetime(scores["date"]).to_numpy()).all())
        if not same:
            info["note"] = f"model v{row.version} not used: its rows did not line up with the drift scores"
            return scores, info
        P = frame.personal("sqrt").astype(np.float32)
        recon = model.autoencoder().reconstruct(P)
        err = model.errors(P)
        scored = scores["scored"].to_numpy() == 1
        org_arr = scores["org_id"].to_numpy()
        m_risk = percentile_risk(err, scored, org_arr)
        d_risk = scores["drift_risk"].to_numpy(dtype=float)
        final = percentile_risk(np.where(scored, (1 - w) * np.nan_to_num(d_risk) + w * np.nan_to_num(m_risk), np.nan), scored, org_arr)
        scores["model_risk"], scores["risk"] = m_risk, final
        # on days where the model is the stronger voice, the explanation comes from the model
        hi = np.where(scored & (final >= cfg.factors_min_risk) & (np.nan_to_num(m_risk) > np.nan_to_num(d_risk)))[0]
        if len(hi):
            facts = ae_top_factors(P, recon, frame.personal_columns(), hi, direction="above")
            scores["top_factors"] = scores["top_factors"].astype(object)
            for i, f in zip(hi, facts):
                items = [{**it, "source": "model"} for it in json.loads(f)]
                scores.at[i, "top_factors"] = json.dumps(items) if items else scores.at[i, "top_factors"]
        info["version"] = row.version
    except Exception as exc:  # noqa: BLE001
        log.exception("the model could not be used for %s", org.org_id)
        info["note"] = f"model not used ({type(exc).__name__}); scores are the drift score alone"
        scores["risk"] = scores["drift_risk"]
        scores["model_risk"] = np.nan
        info["version"] = None
    return scores, info


# ------------------------------------------------------------------------------------------------ for the status page
def history_counts(db: Session, org: Organisation) -> Dict[str, int]:
    """What the last scoring run left in daily_scores: a cheap view of how much scored history exists."""
    n, users, days = db.execute(select(func.count(), func.count(func.distinct(DailyScore.user_id)),
                                       func.count(func.distinct(DailyScore.date)))
                                .where(DailyScore.org_pk == org.id, DailyScore.scored.is_(True))).one()
    return {"scored_user_days": int(n), "users": int(users), "days": int(days)}


# ------------------------------------------------------------------------------------------------ the manual path
def start_manual(db: Session, org: Organisation) -> OrgModelRow:
    """Create the `training` row for a manual request (the caller commits and starts `train_now` in the background)."""
    version = (db.scalar(select(func.max(OrgModelRow.version)).where(OrgModelRow.org_pk == org.id)) or 0) + 1
    row = OrgModelRow(org_pk=org.id, version=version, status="training", trigger="manual", profile=org.profile, stats={})
    db.add(row)
    db.flush()
    return row


def train_now(factory, settings: Settings, org_pk: int, row_id: int, rescore: bool = True) -> None:
    """Background job for POST /model/train: train from the stored events, then score again so the new model is used."""
    from backend.app.services import scoring   # imported here: scoring imports this module

    lock = scoring._lock_for(org_pk)
    if not lock.acquire(blocking=False):
        with factory() as db:
            row = db.get(OrgModelRow, row_id)
            row.status, row.finished_at = "failed", utcnow()
            row.note = "The organisation was being scored at that moment. Try again in a minute."
            db.commit()
        return
    try:
        with factory() as db:
            org = db.get(Organisation, org_pk)
            row = db.get(OrgModelRow, row_id)
            try:
                features = scoring.load_features(db, org, settings)
                if features is None:
                    row.status, row.finished_at, row.note = "failed", utcnow(), "There are no events to train on yet."
                    db.commit()
                    return
                train_and_store(db, org, features, settings, "manual", row=row)
            except ModelUnavailable as exc:
                row = db.get(OrgModelRow, row_id)
                row.status, row.finished_at, row.note = "failed", utcnow(), str(exc)[:1000]
                db.commit()
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                row = db.get(OrgModelRow, row_id)
                row.status, row.finished_at, row.note = "failed", utcnow(), f"training failed ({type(exc).__name__})"
                db.commit()
    finally:
        lock.release()
    if rescore:
        try:
            scoring.score_org(factory, org_pk, settings, trigger="manual")
        except Exception:  # noqa: BLE001 (a busy or failed re-score is visible in the run list)
            log.warning("scoring after manual training did not run for organisation %s", org_pk)
