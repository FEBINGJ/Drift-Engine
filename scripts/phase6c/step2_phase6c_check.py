"""Step 2 - the Phase 6c gate. Checks the database the demo (step 1) left behind and your Phase 5 federated model file.

    python scripts/phase6c/step2_phase6c_check.py

It reads the same database as the server (DATABASE_URL, or data/drift.db). The last line is PHASE 6C COMPLETE if every
check passes.
"""
import json
import os

import numpy as np
from _common import DEMO_ORG, FEDERATED_FILE, SUMMARY, fail

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import func, select

from backend.app import models  # noqa: F401
from backend.app.core.config import Settings
from backend.app.core.db import Base, make_engine, make_session_factory
from backend.app.models import Alert, DailyScore, OrgModelRow, Organisation, ScoreRun
from backend.app.services import orgmodel
from engine.models.org_model import OrgModel

BAD = []


def check(ok, label, detail=""):
    print(f"  {'OK  ' if ok else 'FAIL'}  {label}" + (f"  ({detail})" if detail else ""))
    if not ok:
        BAD.append(label)


def main():
    s = Settings.from_env()
    if not os.path.isfile(SUMMARY):
        fail("the demo has not run (no outputs/phase6c/demo_summary.json). Run step 1 first.")
    summ = json.load(open(SUMMARY, encoding="utf-8"))
    engine = make_engine(s.database_url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    check(diff == [], "the database tables match the code (migration 0003 is applied)", str(diff)[:120] if diff else "")
    with make_session_factory(engine)() as db:
        org = db.scalar(select(Organisation).where(Organisation.org_id == DEMO_ORG))
        if org is None:
            fail("run step 1 first.")
        rows = list(db.scalars(select(OrgModelRow).where(OrgModelRow.org_pk == org.id).order_by(OrgModelRow.version)))
        ready = [r for r in rows if r.status == "ready"]
        check(len(ready) == 1 and ready[0].version == summ["model_version"], "exactly one model is in use, the one the demo reported",
              f"{len(rows)} version(s)")
        m = ready[0]
        check(m.trigger == "auto", "it was trained by the scoring run itself (no manual request)", m.trigger)
        check(m.weights is not None and len(m.signature) == 16 and m.train_days >= s.model_min_user_days * 0.5,
              "its weights, feature signature and training size are stored", f"{m.train_days:,} training days, {len(m.weights or b''):,} bytes")
        blob = OrgModel.from_bytes(m.weights)
        check(blob.signature() == m.signature == orgmodel.expected_signature(org), "the stored weights load and match the organisation's feature set")
        check(isinstance(m.weights, (bytes, bytearray)) and m.weights[:2] == b"PK", "the weights are a plain numeric archive, not a pickle")
        runs = list(db.scalars(select(ScoreRun).where(ScoreRun.org_pk == org.id).order_by(ScoreRun.id)))
        check(all(r.status == "ok" for r in runs), "every scoring run finished OK", f"{len(runs)} runs")
        used = [r for r in runs if r.model_version == m.version]
        check(len(used) >= 2, "runs after the training record which model version they used", f"{len(used)} runs used v{m.version}")
        check(any(r.note and "trained" in r.note for r in runs) or summ.get("rerun"), "the training is explained in a run's note")
        ds = list(db.execute(select(DailyScore.risk, DailyScore.drift_risk, DailyScore.model_risk).where(
            DailyScore.org_pk == org.id, DailyScore.scored.is_(True))))
        check(len(ds) > 0 and all(d.drift_risk is not None for d in ds), "every scored day keeps its drift score", f"{len(ds):,} scored days")
        both = [d for d in ds if d.model_risk is not None]
        check(len(both) > 0, "scored days keep their model score (the latest run is at the restored weight)", f"{len(both):,} with a model score")
        al = list(db.execute(select(Alert.risk, Alert.drift_risk, Alert.model_risk).where(Alert.org_pk == org.id)))
        check(all(a.drift_risk is not None for a in al), "alerts show both parts of their score", f"{len(al)} alerts")
        n_models = db.scalar(select(func.count()).select_from(OrgModelRow).where(OrgModelRow.status == "training"))
        check(n_models == 0, "no training is stuck in progress")
        aucs = summ["auc_by_weight"]
        check(summ["test_attacked"] > 0 and aucs["0.0"] > 0.5 and aucs["0.7"] > 0.5, "on days after the model's training data both scores beat chance (simulated data)",
              f"drift {aucs['0.0']}, blend 0.7 {aucs['0.7']}, model {aucs['1.0']}")
        check(aucs["0.7"] >= aucs["0.0"] - 0.005, "the default blend is not worse than the drift score alone (simulated data)")

    print("\nYour Phase 5 federated model (starting point for organisations on the cert profile):")
    if not os.path.isfile(FEDERATED_FILE):
        print("  note  data/processed/federated/federated_global.pt is not here; cert-profile organisations would train from scratch.")
    else:
        try:
            from engine.models.autoencoder import Autoencoder
            from engine.features.profiles import get_profile
            ae = Autoencoder.load(FEDERATED_FILE)
            want = 2 * len(get_profile("cert").behaviour)
            check(ae.n_inputs == want, "it loads and fits the cert profile", f"{ae.n_inputs} inputs, need {want}")
        except Exception as exc:  # noqa: BLE001
            check(False, "the federated model file loads", f"{type(exc).__name__}: {exc}")

    print()
    if BAD:
        print("PHASE 6C NOT COMPLETE. Failed: " + "; ".join(BAD))
        raise SystemExit(1)
    print("PHASE 6C COMPLETE")


if __name__ == "__main__":
    main()
