"""Step 3 - the Phase 6a gate. Checks the database the demo (step 2) left behind, and the code around it.

    python scripts/phase6a/step3_phase6a_check.py

It reads the same database as the server (DATABASE_URL, or data/drift.db). The last line is PHASE 6A COMPLETE if
every check passes.
"""
import json
import os
import sys

from _common import DEMO_ORG, SUMMARY, fail

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select

from backend.app import models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.core.db import Base, make_engine, make_session_factory
from backend.app.models import (Admin, Alert, AuditEntry, DailyScore, MonitoredUser, Organisation, ScoreRun, StoredEvent)

BAD = []


def check(ok, label, detail=""):
    print(f"  {'OK  ' if ok else 'FAIL'}  {label}" + (f"  ({detail})" if detail else ""))
    if not ok:
        BAD.append(label)


def main():
    s = Settings.from_env()
    if not os.path.isfile(SUMMARY):
        fail("the demo has not run (no outputs/phase6a/demo_summary.json). Run step 2 first.")
    summ = json.load(open(SUMMARY, encoding="utf-8"))
    engine = make_engine(s.database_url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    check(diff == [], "the database tables match the code (migrations are up to date)", str(diff)[:120] if diff else "")
    with make_session_factory(engine)() as db:
        org = db.scalar(select(Organisation).where(Organisation.org_id == DEMO_ORG))
        check(org is not None, f"organisation {DEMO_ORG} exists")
        if org is None:
            fail("run step 2 first.")
        n_events = db.scalar(select(func.count()).select_from(StoredEvent).where(StoredEvent.org_pk == org.id))
        check(n_events == summ["events_stored"] and n_events > 100_000, "events stored", f"{n_events:,} in the database")
        distinct = db.scalar(select(func.count(func.distinct(StoredEvent.event_key))).where(StoredEvent.org_pk == org.id))
        check(distinct == n_events, "no event is stored twice")
        check(n_events >= summ["events_sent"] * 0.99, "almost every event sent was stored (identical repeats are merged)",
              f"{n_events:,} of {summ['events_sent']:,}")
        users = db.scalar(select(func.count()).select_from(MonitoredUser).where(MonitoredUser.org_pk == org.id))
        check(users == summ["users"] and users >= 50, "users", str(users))
        grouped = db.scalar(select(func.count()).select_from(MonitoredUser).where(MonitoredUser.org_pk == org.id, MonitoredUser.group != ""))
        check(grouped >= users * 0.9, "users have their peer group", f"{grouped} of {users}")
        run = db.scalar(select(ScoreRun).where(ScoreRun.org_pk == org.id, ScoreRun.status == "ok").order_by(ScoreRun.id.desc()))
        check(run is not None and run.user_days_scored > 1000, "a scoring run finished", f"{run.user_days_scored if run else 0:,} user-days")
        scores = db.scalar(select(func.count()).select_from(DailyScore).where(DailyScore.org_pk == org.id, DailyScore.scored.is_(True)))
        check(scores > 1000, "daily scores stored", f"{scores:,}")
        risks = [r for (r,) in db.execute(select(DailyScore.risk).where(DailyScore.org_pk == org.id, DailyScore.scored.is_(True)))]
        check(all(0 <= r <= 100 for r in risks), "every risk is between 0 and 100")
        by = dict(db.execute(select(Alert.status, func.count()).where(Alert.org_pk == org.id).group_by(Alert.status)).all())
        check(sum(by.values()) >= 20, "alerts were raised", str(by))
        check(all(by.get(k, 0) >= 1 for k in ("safe", "suspicious", "locked")), "the admin decided one alert each way (Safe, Suspicious, Lock)")
        locked = db.get(Alert, summ["lock_alert_id"])
        check(locked is not None and locked.status == "locked" and locked.lock_delivery == "delivered", "the Lock request was delivered",
              f"{locked.lock_delivery if locked else '-'}")
        check(summ["receiver_requests"] == 1 and summ["receiver_signature_valid"] is True,
              "the receiving system got one request and its signature verified")
        dup_alerts = db.execute(select(Alert.user_id, Alert.date).where(Alert.org_pk == org.id).group_by(Alert.user_id, Alert.date)
                                .having(func.count() > 1)).all()
        check(not dup_alerts, "one alert per user per day")
        check(summ["insiders_found"] >= summ["insiders"] // 2, "the alerts include most of the attacked accounts",
              f"{summ['insiders_found']} of {summ['insiders']}")
        admin = db.scalar(select(Admin).where(Admin.email == summ["demo_admin"]))
        check(admin is not None and admin.password_hash.startswith("pbkdf2_sha256$"), "passwords are stored hashed")
        check(org.api_key_hash and len(org.api_key_hash) == 64 and "dm_" not in org.api_key_hash, "the API key is stored as a hash only")
        text = json.dumps([e.detail for e in db.scalars(select(AuditEntry))], default=str)
        check(org.lock_callback_secret and org.lock_callback_secret not in text, "no secret appears in the audit log")
        actions = {a for (a,) in db.execute(select(AuditEntry.action).where(AuditEntry.org_pk == org.id))}
        check({"alert_locked", "lock_delivered", "alert_safe", "alert_suspicious", "scoring_started"} <= actions,
              "the audit log records the decisions and the lock")
    engine.dispose()
    print()
    if BAD:
        print(f"NOT COMPLETE: {len(BAD)} check(s) failed")
        sys.exit(1)
    print("PHASE 6A COMPLETE")
    print("Next: Phase 6b (the Workspace connector) needs your Google Workspace domain; or Phase 7 (dashboard).")


if __name__ == "__main__":
    main()
