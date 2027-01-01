"""Step 2 - the Phase 6b gate. Checks the database the demo (step 1) left behind, and the optional hashing tool.

    python scripts/phase6b/step2_phase6b_check.py

It reads the same database as the server (DATABASE_URL, or data/drift.db). The last line is PHASE 6B COMPLETE if
every check passes.
"""
import csv
import json
import os
import subprocess
import sys
import tempfile

from _common import DEMO_ORG, ROOT, SENTINEL_BAD_IP, SENTINEL_CONTENT, SENTINEL_SUBJECT, SUMMARY, fail

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import String, cast, func, or_, select

from backend.app import models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.core.db import Base, make_engine, make_session_factory
from backend.app.models import Alert, OrgMapping, Organisation, ScoreRun, StoredEvent, Upload

BAD = []


def check(ok, label, detail=""):
    print(f"  {'OK  ' if ok else 'FAIL'}  {label}" + (f"  ({detail})" if detail else ""))
    if not ok:
        BAD.append(label)


def main():
    s = Settings.from_env()
    if not os.path.isfile(SUMMARY):
        fail("the demo has not run (no outputs/phase6b/demo_summary.json). Run step 1 first.")
    summ = json.load(open(SUMMARY, encoding="utf-8"))
    engine = make_engine(s.database_url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    check(diff == [], "the database tables match the code (migration 0002 is applied)", str(diff)[:120] if diff else "")
    with make_session_factory(engine)() as db:
        org = db.scalar(select(Organisation).where(Organisation.org_id == DEMO_ORG))
        if org is None:
            fail("run step 1 first.")
        ups = list(db.scalars(select(Upload).where(Upload.org_pk == org.id, Upload.kind == "events").order_by(Upload.id)))
        check(len(ups) >= 3, "the upload history has the demo's uploads", f"{len(ups)} event uploads")
        u1 = next((u for u in ups if u.id == summ["upload1"]["id"]), None)
        u2 = next((u for u in ups if u.id == summ["upload2"]["id"]), None)
        u3 = next((u for u in ups if u.id == summ["upload3"]["id"]), None)
        check(bool(u1 and u2 and u3), "the three demo uploads are in the history")
        if not (u1 and u2 and u3):
            fail("the history does not match the demo summary; run step 1 again.")
        check(all(u.status == "done" for u in (u1, u2, u3)), "all three finished (status done)")
        again = bool(summ.get("rerun"))     # a second run of the demo saves nothing new, so it scores nothing
        check(u1.source == "dashboard" and (u1.scoring_status == "done" and u1.score_run_id is not None or again),
              "upload 1 was scored right after it was saved" + (" (repeat run: nothing new to score)" if again else ""))
        check((u2.scoring_status == "done" or again) and u2.rejected == 3 and len(u2.rejections) == 3,
              "upload 2: the 3 bad rows were refused and listed")
        check(u3.accepted == 0 and u3.duplicates >= u2.accepted, "upload 3 (same file again) added nothing, every event was a repeat")
        runs = list(db.scalars(select(ScoreRun).where(ScoreRun.org_pk == org.id, ScoreRun.trigger == "upload")))
        check(len(runs) >= 1 and all(r.status == "ok" for r in runs), "scoring runs started by uploads finished OK", f"{len(runs)} runs")
        check(db.scalar(select(OrgMapping).where(OrgMapping.org_pk == org.id)) is not None, "the mapping is saved for the organisation")
        n_events = db.scalar(select(func.count()).select_from(StoredEvent).where(StoredEvent.org_pk == org.id))
        distinct = db.scalar(select(func.count(func.distinct(StoredEvent.event_key))).where(StoredEvent.org_pk == org.id))
        check(n_events == distinct and n_events >= summ["history_rows"] * 0.99, "events stored once each", f"{n_events:,}")
        # content must be nowhere: not in events, not in the upload records
        leak = db.scalar(select(func.count()).select_from(StoredEvent).where(
            StoredEvent.org_pk == org.id,
            or_(StoredEvent.location.contains(SENTINEL_CONTENT), StoredEvent.device_id.contains(SENTINEL_CONTENT),
                StoredEvent.ip_address.contains(SENTINEL_CONTENT),
                cast(StoredEvent.attributes, String).contains(SENTINEL_CONTENT))))
        check(leak == 0, "the document-name column was never stored (not in any event field)")
        blob = json.dumps([[u.summary, u.rejections, u.note, u.filename] for u in ups], default=str)
        check(SENTINEL_CONTENT not in blob and SENTINEL_BAD_IP not in blob and SENTINEL_SUBJECT not in blob,
              "the upload records hold no values from the file (not the ignored column, not the refused values)")
        check(db.scalar(select(func.count()).select_from(Alert).where(Alert.org_pk == org.id)) > 0, "alerts were raised from the uploaded data")
    check(summ["upload2"]["upload_to_scored_seconds"] < 600, "an upload is scored within minutes",
          f"{summ['upload2']['upload_to_scored_seconds']} s for the last two days")

    # the optional hashing tool, end to end
    tool = os.path.join(ROOT, "scripts", "tools", "hash_ids.py")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.csv")
        with open(src, "w", newline="", encoding="utf-8") as fh:
            fh.write("user_id,timestamp,event_type,ip_address\nalice@x.org,2026-03-02T09:00:00Z,logon,203.0.113.9\n"
                     "bob@x.org,2026-03-02T09:01:00Z,logon,203.0.113.9\nalice@x.org,2026-03-02T09:02:00Z,logoff,203.0.113.9\n")
        r = subprocess.run([sys.executable, "-I", tool, "in.csv", "out.csv", "--ip-columns", "ip_address"], cwd=tmp,
                           capture_output=True, text=True)
        ok = r.returncode == 0
        rows = list(csv.DictReader(open(os.path.join(tmp, "out.csv"), encoding="utf-8"))) if ok else []
        check(ok and len(rows) == 3 and rows[0]["user_id"] == rows[2]["user_id"] != rows[1]["user_id"]
              and "alice" not in open(os.path.join(tmp, "out.csv"), encoding="utf-8").read(),
              "hash_ids.py hashes ids consistently and leaves no original behind")

    print()
    if BAD:
        print(f"PHASE 6B NOT COMPLETE: {len(BAD)} check(s) failed.")
        sys.exit(1)
    print("PHASE 6B COMPLETE")


if __name__ == "__main__":
    main()
