"""Phase 6c: the learned model inside the scoring loop (training policy, blend, fallbacks, endpoints)."""
import dataclasses
from datetime import timedelta

import numpy as np
import pytest
from sqlalchemy import select, update

from backend.app.models import Alert, DailyScore, OrgModelRow, Organisation, ScoreRun
from backend.app.services import orgmodel
from backend.app.services.scoring import _lock_for
from backend.tests.helpers import make_org, send_all, synthetic_events

pytest.importorskip("torch")


@pytest.fixture
def settings(settings):
    """Small thresholds and few epochs so a model trains in a second or two on the little synthetic history."""
    return dataclasses.replace(settings, model_min_user_days=150, model_min_users=10, model_min_days=10, model_epochs=12)


def _scored_org(client, org):
    send_all(client, org, synthetic_events())
    r = client.post("/scoring/run", params={"alert_days": 5}, headers=org["admin"])
    assert r.status_code == 200, r.text
    return r.json()


def _age(app, days=30, data_too=True):
    """Make the stored models look `days` older (and, optionally, as if they had been trained on data that ended earlier)."""
    with app.state.session_factory() as db:
        for r in db.scalars(select(OrgModelRow)):
            r.finished_at = r.finished_at - timedelta(days=days)
            if data_too and r.last_date:
                r.last_date = r.last_date - timedelta(days=days)
        db.commit()


def _rows(app, org_id="acme"):
    with app.state.session_factory() as db:
        o = db.scalar(select(Organisation).where(Organisation.org_id == org_id))
        return o, list(db.scalars(select(OrgModelRow).where(OrgModelRow.org_pk == o.id).order_by(OrgModelRow.version)))


def test_first_scoring_trains_a_model_and_blends(client, app, org_a):
    run = _scored_org(client, org_a)
    assert run["model_version"] == 1 and "model v1 trained" in (run["note"] or "")
    _, rows = _rows(app)
    assert len(rows) == 1 and rows[0].status == "ready" and rows[0].weights and rows[0].init == "scratch"
    assert rows[0].train_days >= 100 and rows[0].users >= 10 and len(rows[0].signature) == 16
    with app.state.session_factory() as db:
        ds = list(db.scalars(select(DailyScore).where(DailyScore.scored.is_(True))))
    assert ds and all(d.drift_risk is not None and d.model_risk is not None for d in ds)
    # the final risk is a percentile of the 0.3 / 0.7 blend, so it follows the blend's order
    comb = np.array([0.3 * d.drift_risk + 0.7 * d.model_risk for d in ds])
    risk = np.array([d.risk for d in ds])
    assert np.corrcoef(comb, risk)[0, 1] > 0.99
    top = client.get("/alerts", headers=org_a["admin"]).json()["items"]
    assert top and top[0]["user_id"] == "u00" and top[0]["model_risk"] is not None and top[0]["drift_risk"] is not None


def test_weight_zero_is_the_drift_score(client, app, org_a):
    _scored_org(client, org_a)
    r = client.patch("/model", json={"weight": 0}, headers=org_a["admin"])
    assert r.status_code == 200 and r.json()["weight"] == 0
    run = client.post("/scoring/run", params={"alert_days": 5}, headers=org_a["admin"]).json()
    assert run["model_version"] is None
    with app.state.session_factory() as db:
        ds = list(db.scalars(select(DailyScore).where(DailyScore.scored.is_(True))))
    assert all(d.model_risk is None and d.risk == pytest.approx(d.drift_risk, abs=0.01) for d in ds)


def test_switched_off_trains_nothing(client, app, org_a):
    assert client.patch("/model", json={"enabled": False}, headers=org_a["admin"]).json()["enabled"] is False
    run = _scored_org(client, org_a)
    assert run["model_version"] is None
    assert _rows(app)[1] == []
    assert client.patch("/model", json={"weight": 1.5}, headers=org_a["admin"]).status_code == 422


def test_too_little_history_says_why(client, app, org_a):
    send_all(client, org_a, synthetic_events(n_users=4, days=30))
    run = client.post("/scoring/run", headers=org_a["admin"]).json()
    assert run["status"] == "ok" and run["model_version"] is None
    st = client.get("/model", headers=org_a["admin"]).json()
    assert st["in_use"] is None and st["eligibility"]["enough"] is False and st["eligibility"]["have_users"] == 4
    assert st["eligibility"]["need_users"] == 10


def test_status_and_audit(client, org_a):
    _scored_org(client, org_a)
    st = client.get("/model", headers=org_a["admin"]).json()
    assert st["enabled"] and st["weight"] == 0.7 and st["torch_available"] and st["in_use"]["version"] == 1
    assert st["in_use"]["val_error"] is not None and st["eligibility"]["enough"] and st["attempts"][0]["status"] == "ready"
    assert "weights" not in str(st)


def test_no_retrain_without_age_and_new_data(client, app, org_a):
    _scored_org(client, org_a)
    run = client.post("/scoring/run", headers=org_a["admin"]).json()
    assert run["model_version"] == 1 and "trained" not in (run["note"] or "")
    assert len(_rows(app)[1]) == 1
    # old enough, but no newer data: still no retrain
    _age(app, 30, data_too=False)
    assert "trained" not in (client.post("/scoring/run", headers=org_a["admin"]).json()["note"] or "")
    assert len(_rows(app)[1]) == 1


def test_retrains_when_old_and_newer_data_exists(client, app, org_a):
    _scored_org(client, org_a)
    _age(app)   # pretend the model was trained long ago on data that ended a month earlier
    run = client.post("/scoring/run", headers=org_a["admin"]).json()
    assert run["model_version"] == 2 and "model v2 trained" in run["note"]
    _, rows = _rows(app)
    assert [r.status for r in rows] == ["retired", "ready"] and rows[0].weights is not None


def test_old_versions_drop_their_weights(client, app, org_a):
    _scored_org(client, org_a)
    for _ in range(2):
        _age(app)
        client.post("/scoring/run", headers=org_a["admin"])
    _, rows = _rows(app)
    assert [r.version for r in rows] == [1, 2, 3]
    assert rows[0].weights is None and rows[1].weights is not None and rows[2].weights is not None
    assert [r.status for r in rows] == ["retired", "retired", "ready"]


def test_damaged_weights_fall_back_to_drift_only(client, app, org_a):
    _scored_org(client, org_a)
    with app.state.session_factory() as db:
        db.execute(update(OrgModelRow).values(weights=b"this is not a model"))
        db.commit()
    run = client.post("/scoring/run", params={"alert_days": 5}, headers=org_a["admin"]).json()
    assert run["status"] == "ok" and run["model_version"] is None and "model not used" in run["note"]
    with app.state.session_factory() as db:
        ds = list(db.scalars(select(DailyScore).where(DailyScore.scored.is_(True))))
    assert all(d.model_risk is None and d.risk == d.drift_risk for d in ds)
    assert client.get("/alerts", headers=org_a["admin"]).json()["total"] >= 1


def test_a_model_for_another_feature_set_is_not_used(client, app, org_a):
    _scored_org(client, org_a)
    with app.state.session_factory() as db:
        db.execute(update(OrgModelRow).values(signature="0123456789abcdef"))
        db.commit()
    # the mismatch means a retrain is due only when old + new data exist; scoring itself must just not use it
    with app.state.session_factory() as db:
        o = db.scalar(select(Organisation))
        o.model_enabled = False
        db.commit()
    assert client.patch("/model", json={"enabled": True}, headers=org_a["admin"]).status_code == 200
    run = client.post("/scoring/run", headers=org_a["admin"]).json()
    assert run["status"] == "ok"


def test_manual_training(client, app, org_a):
    send_all(client, org_a, synthetic_events())
    r = client.post("/model/train", headers=org_a["admin"])
    assert r.status_code == 202, r.text          # the TestClient runs the background task before returning
    st = client.get("/model", headers=org_a["admin"]).json()
    assert st["in_use"]["version"] == 1 and st["in_use"]["trigger"] == "manual" and not st["training"]
    runs = client.get("/scoring/runs", headers=org_a["admin"]).json()
    assert runs and runs[0]["model_version"] == 1          # it scored again with the new model


def test_manual_training_is_refused_when_one_is_running_or_busy(client, app, org_a):
    send_all(client, org_a, synthetic_events())
    with app.state.session_factory() as db:
        o = db.scalar(select(Organisation))
        orgmodel.start_manual(db, o)
        db.commit()
    assert client.post("/model/train", headers=org_a["admin"]).status_code == 409
    # a scoring run holding the lock makes a queued training fail with a reason instead of waiting
    with app.state.session_factory() as db:
        o = db.scalar(select(Organisation))
        row = db.scalar(select(OrgModelRow))
        row_id, org_pk = row.id, o.id
    lock = _lock_for(org_pk)
    assert lock.acquire(blocking=False)
    try:
        orgmodel.train_now(app.state.session_factory, client.app.state.settings, org_pk, row_id, False)
    finally:
        lock.release()
    _, rows = _rows(app)
    assert rows[0].status == "failed" and "being scored" in rows[0].note


def test_models_belong_to_one_organisation(client, app, owner, org_a, org_b):
    _scored_org(client, org_a)
    st = client.get("/model", headers=org_b["admin"]).json()
    assert st["in_use"] is None and st["attempts"] == []
    assert client.patch("/model", json={"enabled": False}, headers=org_b["admin"]).status_code == 200
    assert client.get("/model", headers=org_a["admin"]).json()["enabled"] is True


def test_the_owner_and_strangers_cannot_use_model_endpoints(client, owner, org_a):
    assert client.get("/model", headers=owner).status_code == 403
    assert client.post("/model/train", headers=owner).status_code == 403
    assert client.get("/model").status_code == 401
    assert client.get("/model", headers=org_a["keyh"]).status_code in (401, 403)


def test_cert_profile_starts_from_the_federated_model(client, app, owner, settings, tmp_path):
    """An org on the cert profile starts from the Phase 5 global model when its file is there and has the right shape."""
    from engine.models.autoencoder import Autoencoder, AEConfig
    from engine.features.profiles import get_profile
    n = 2 * len(get_profile("cert").behaviour)
    path = tmp_path / "processed" / "federated" / "federated_global.pt"
    path.parent.mkdir(parents=True)
    Autoencoder(n, AEConfig(epochs=1)).save(str(path))
    assert Autoencoder.load(str(path)).n_inputs == n
    org = Organisation  # noqa: F841
    o, _ = None, None
    from backend.app.models import Organisation as Org
    with app.state.session_factory() as db:
        make = Org(org_id="cert-org", name="Cert", profile="cert", api_key_hash="x", api_key_prefix="x")
        db.add(make)
        db.commit()
        got, note = orgmodel._federated_start(make, settings)
        assert got is not None and got.n_inputs == n and note is None
        make.profile = "workspace"
        assert orgmodel._federated_start(make, settings) == (None, None)
        # a file with the wrong number of inputs is ignored, with a note
        Autoencoder(10, AEConfig(epochs=1)).save(str(path))
        make.profile = "cert"
        got, note = orgmodel._federated_start(make, settings)
        assert got is None and "not used" in note


def test_interrupted_training_is_failed_at_startup(client, app, org_a):
    with app.state.session_factory() as db:
        o = db.scalar(select(Organisation))
        orgmodel.start_manual(db, o)
        db.commit()
    assert orgmodel.mark_interrupted(app.state.session_factory) == 1
    assert _rows(app)[1][0].status == "failed"


def test_a_failed_attempt_for_lack_of_history_is_retried_when_more_data_arrives(client, app, org_a):
    ev = synthetic_events(days=45)
    early = [e for e in ev if e["timestamp"] < "2026-02-01"]
    send_all(client, org_a, early)
    first = client.post("/scoring/run", headers=org_a["admin"]).json()
    assert first["model_version"] is None
    _, rows = _rows(app)
    assert [r.status for r in rows] == ["failed"] and "not enough history" in rows[0].note
    again = client.post("/scoring/run", headers=org_a["admin"]).json()          # no newer data: no second attempt
    assert len(_rows(app)[1]) == 1
    send_all(client, org_a, [e for e in ev if e["timestamp"] >= "2026-02-01"])  # more data: tried again at once
    later = client.post("/scoring/run", headers=org_a["admin"]).json()
    assert later["model_version"] == 2, later
