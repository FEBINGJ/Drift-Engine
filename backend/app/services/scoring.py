"""Scoring an organisation: events in the database -> daily features -> Phase 3 drift scores -> alerts.

This is the only place where the backend calls the engine's scorer, so a different scorer (for example the federated
autoencoder of Phases 4 and 5) can be plugged in by replacing `score_frame` below.

Rules worth knowing
- Each run reads the last `score_lookback_days` days of events (counted back from the newest event), rebuilds the features,
  scores every active user-day, and replaces the stored daily scores.
- risk is a percentile inside the organisation, so the alert level (sensitivity) decides HOW MANY days alert, roughly
  the top 2% of user-days at "medium". It is a ranking for the admin, not a probability.
- Alerts are only raised for the last `alert_lookback_days` days of data (or `alert_days` on a manual run), so a first
  upload of months of history does not flood the admin.
- An existing alert is never duplicated (one alert per user per day). While it is still open its risk can rise as the day
  fills up; once an admin has decided it, it is left alone.
- Our scores only count increases, so a day that is still in progress can delay an alert but not invent one.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterator, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import SENSITIVITY_THRESHOLDS, Settings
from backend.app.core.db import utcnow
from backend.app.models import Alert, DailyScore, MonitoredUser, Organisation, ScoreRun, StoredEvent
from backend.app.services import orgmodel
from engine.baseline.profile import DriftConfig
from engine.drift.scoring import score_users
from engine.features.profiles import get_profile
from engine.features.workspace_builder import get_builder

log = logging.getLogger("drift.scoring")

CHUNK = 50_000
_locks: Dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


class ScoreBusy(Exception):
    """A scoring run for this organisation is already going."""


def _lock_for(org_pk: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(org_pk, threading.Lock())


def alert_threshold(org: Organisation) -> float:
    return SENSITIVITY_THRESHOLDS.get(org.sensitivity, SENSITIVITY_THRESHOLDS["medium"])


def _event_chunks(db: Session, org: Organisation, cutoff: datetime) -> Iterator[pd.DataFrame]:
    stmt = (select(StoredEvent.user_id, StoredEvent.timestamp, StoredEvent.event_type, StoredEvent.device_id,
                   StoredEvent.ip_address, StoredEvent.location, StoredEvent.attributes)
            .where(StoredEvent.org_pk == org.id, StoredEvent.timestamp >= cutoff)
            .execution_options(yield_per=CHUNK))
    cols = ["user_id", "timestamp", "event_type", "device_id", "ip_address", "location", "attributes"]
    rows: List[tuple] = []
    for r in db.execute(stmt):
        rows.append(tuple(r))
        if len(rows) >= CHUNK:
            yield _to_frame(rows, cols, org)
            rows = []
    if rows:
        yield _to_frame(rows, cols, org)


def _to_frame(rows: List[tuple], cols: List[str], org: Organisation) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=cols)
    ts = pd.to_datetime(df["timestamp"], utc=True)
    if org.profile == "cert" and org.timezone != "UTC":
        # the CERT feature builder reads hours as they are in the timestamp, so give it the organisation's local wall clock
        # (labelled UTC): 09:00 in India must count as 09:00, not 03:30.
        ts = ts.dt.tz_convert(org.timezone).dt.tz_localize(None).dt.tz_localize("UTC")
    df["timestamp"] = ts.map(lambda t: t.isoformat())
    df["attributes"] = df["attributes"].map(lambda a: json.dumps(a or {}))
    df.insert(0, "org_id", org.org_id)
    return df


def make_builder(org: Organisation):
    if org.profile == "workspace":
        return get_builder("workspace", tz=org.timezone)
    return get_builder("cert")


def _users_frame(db: Session, org: Organisation) -> pd.DataFrame:
    rows = db.execute(select(MonitoredUser.user_id, MonitoredUser.role, MonitoredUser.department, MonitoredUser.group)
                      .where(MonitoredUser.org_pk == org.id)).all()
    df = pd.DataFrame(rows, columns=["user_id", "role", "department", "group"]).fillna("")
    df.insert(0, "org_id", org.org_id)
    return df


def score_frame(features: pd.DataFrame, profile: str) -> pd.DataFrame:
    """The one place the scorer is called. Returns the engine's per-user-day score table."""
    return score_users(features, DriftConfig(), profile=get_profile(profile))


def _factors(value: Any) -> list:
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except ValueError:
            return []
    return []


def _num(x: Any) -> Optional[float]:
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 2)


def load_features(db: Session, org: Organisation, settings: Settings, run: Optional[ScoreRun] = None):
    """The feature table of the scoring window (None when there are no events). Counts the events into `run` if given."""
    last_event = db.scalar(select(func.max(StoredEvent.timestamp)).where(StoredEvent.org_pk == org.id))
    if last_event is None:
        return None
    cutoff = last_event - timedelta(days=settings.score_lookback_days)
    builder = make_builder(org)
    for chunk in _event_chunks(db, org, cutoff):
        builder.add_events(chunk)
        if run is not None:
            run.events_used += len(chunk)
    features = builder.finalize(_users_frame(db, org))
    return None if features.empty else features


def _work(db: Session, org: Organisation, run: ScoreRun, settings: Settings, alert_days: Optional[int],
          trigger: str = "manual") -> None:
    has_events = db.scalar(select(StoredEvent.id).where(StoredEvent.org_pk == org.id).limit(1))
    if not has_events:
        run.note = "no events yet"
        return
    features = load_features(db, org, settings, run)
    if features is None:
        run.note = "no events in the scoring window"
        return
    db.commit()    # keep what the run has counted so far, whatever happens while a model is trained
    notes: List[str] = []
    trained = orgmodel.maybe_train(db, org, features, settings, trigger="auto")   # never raises; at most a note
    if trained:
        notes.append(trained)
    scores = score_frame(features, org.profile)
    if scores.empty:
        run.note = "no active user-days to score"
        return
    scores, minfo = orgmodel.blend(db, org, features, scores, settings)
    run.model_version = minfo["version"]
    if minfo["note"]:
        notes.append(minfo["note"])
    scores = scores.copy()
    scores["date"] = pd.to_datetime(scores["date"]).dt.date
    last_day: date = scores["date"].max()

    # ---- daily scores: replace the stored ones
    keep_from = last_day - timedelta(days=settings.score_keep_days)
    keep = scores[scores["date"] >= keep_from]
    db.execute(delete(DailyScore).where(DailyScore.org_pk == org.id))
    now = utcnow()
    batch: List[dict] = []

    def flush() -> None:
        if batch:
            db.execute(DailyScore.__table__.insert(), batch)
            batch.clear()

    for r in keep.itertuples(index=False):
        batch.append({"org_pk": org.id, "user_id": str(r.user_id), "date": r.date, "scored": bool(r.scored),
                      "risk": _num(r.risk) if r.scored else None,
                      "signal": (r.signal or None) if r.scored else None,
                      "top_factors": _factors(r.top_factors), "computed_at": now,
                      "drift_risk": _num(r.drift_risk) if r.scored else None,
                      "model_risk": _num(r.model_risk) if r.scored else None})
        if len(batch) >= 5000:
            flush()
    flush()
    run.user_days_scored = int(scores["scored"].sum())

    # ---- alerts
    threshold = alert_threshold(org)
    since = last_day - timedelta(days=(alert_days or settings.alert_lookback_days) - 1)
    cand = scores[(scores["scored"] == 1) & (scores["risk"] >= threshold) & (scores["date"] >= since)]
    cand = cand.sort_values(["risk", "date"], ascending=[False, False])
    existing = {(a.user_id, a.date): a for a in db.scalars(select(Alert).where(Alert.org_pk == org.id, Alert.date >= since))}
    created = updated = skipped = 0
    for r in cand.itertuples(index=False):
        key = (str(r.user_id), r.date)
        risk = round(float(r.risk), 2)
        old = existing.get(key)
        if old is not None:
            if old.status == "open" and risk > old.risk:
                # only while it is still open in the database: an admin may have decided it a moment ago
                res = db.execute(update(Alert).where(Alert.id == old.id, Alert.status == "open")
                                 .values(risk=risk, signal=r.signal or None, top_factors=_factors(r.top_factors),
                                         drift_risk=_num(r.drift_risk), model_risk=_num(r.model_risk)))
                updated += res.rowcount or 0
            continue
        if created >= settings.max_new_alerts_per_run:
            skipped += 1
            continue
        db.add(Alert(org_pk=org.id, user_id=key[0], date=r.date, risk=risk, signal=r.signal or None,
                     top_factors=_factors(r.top_factors), status="open", drift_risk=_num(r.drift_risk),
                     model_risk=_num(r.model_risk)))
        created += 1
    run.alerts_created, run.alerts_updated = created, updated
    if skipped:
        notes.append(f"{skipped} more day(s) were above the alert level but the limit of "
                     f"{settings.max_new_alerts_per_run} new alerts per run was reached; the highest risks were kept")
    if notes:
        run.note = "; ".join(notes)[:500]


def score_org(factory: sessionmaker, org_pk: int, settings: Settings, trigger: str = "manual",
              alert_days: Optional[int] = None) -> Dict[str, Any]:
    """Score one organisation now. Returns the run as a dict. Raises ScoreBusy if a run for it is already going."""
    lock = _lock_for(org_pk)
    if not lock.acquire(blocking=False):
        raise ScoreBusy(f"organisation {org_pk} is already being scored")
    try:
        db = factory()
        try:
            org = db.get(Organisation, org_pk)
            if org is None:
                raise LookupError("no such organisation")
            # while we hold the lock any "running" row is left over from a server that stopped in the middle of a run
            db.execute(update(ScoreRun).where(ScoreRun.org_pk == org.id, ScoreRun.status == "running")
                       .values(status="error", error="abandoned: the server stopped during this run", finished_at=utcnow()))
            run = ScoreRun(org_pk=org.id, trigger=trigger, status="running")
            db.add(run)
            db.commit()
            run_id = run.id
            try:
                _work(db, org, run, settings, alert_days, trigger)
                run.status, run.finished_at = "ok", utcnow()
                db.commit()
            except Exception as exc:
                db.rollback()
                failed = db.get(ScoreRun, run_id)
                failed.status, failed.finished_at, failed.error = "error", utcnow(), f"{type(exc).__name__}: {exc}"[:500]
                db.commit()
                log.exception("scoring failed for %s", org.org_id)
                raise
            return {c.name: getattr(run, c.name) for c in ScoreRun.__table__.columns}
        finally:
            db.close()
    finally:
        lock.release()


def run_due_scoring(factory: sessionmaker, settings: Settings) -> int:
    """The scheduled job: score every active organisation that has received events since its last run started."""
    done = 0
    with factory() as db:
        orgs = list(db.execute(select(Organisation.id, Organisation.org_id, Organisation.last_ingest_at)
                               .where(Organisation.is_active.is_(True))).all())
        last_start = dict(db.execute(select(ScoreRun.org_pk, func.max(ScoreRun.started_at))
                                     .where(ScoreRun.status == "ok").group_by(ScoreRun.org_pk)).all())
    for pk, name, last_ingest in orgs:
        started = last_start.get(pk)
        # a 30 s margin: an upload that was still being saved when the last run began is not lost
        if last_ingest is None or (started is not None and last_ingest <= started - timedelta(seconds=30)):
            continue
        try:
            score_org(factory, pk, settings, trigger="schedule")
            done += 1
        except ScoreBusy:
            log.info("scoring of %s skipped: a run is already going", name)
        except Exception:  # already logged inside; one organisation failing must not stop the others
            continue
    return done
