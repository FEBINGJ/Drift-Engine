from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from sqlalchemy import select

from backend.app.models import Alert, DailyScore
from backend.app.services.scoring import _lock_for, run_due_scoring
from backend.tests.helpers import ev, send_all, synthetic_events


@pytest.fixture
def scored(client, org_a):
    send_all(client, org_a, synthetic_events())
    r = client.post("/scoring/run", params={"alert_days": 5}, headers=org_a["admin"])
    assert r.status_code == 200, r.text
    return {"org": org_a, "run": r.json()}


def test_scoring_finds_the_attacker(client, scored):
    run, org = scored["run"], scored["org"]
    assert run["status"] == "ok" and run["events_used"] > 5000 and run["user_days_scored"] > 100
    page = client.get("/alerts", headers=org["admin"]).json()
    assert page["total"] >= 1
    top = page["items"][0]
    assert top["user_id"] == "u00" and top["risk"] >= 98 and top["status"] == "open"
    assert any(f["group"] == "Drive downloads" for f in top["top_factors"])
    assert all(a["risk"] >= 98 for a in page["items"])
    assert [a["risk"] for a in page["items"]] == sorted((a["risk"] for a in page["items"]), reverse=True)


def test_running_again_makes_no_duplicate_alerts(client, scored):
    org = scored["org"]
    before = client.get("/alerts", params={"status": "all", "limit": 200}, headers=org["admin"]).json()["total"]
    again = client.post("/scoring/run", params={"alert_days": 5}, headers=org["admin"]).json()
    assert again["alerts_created"] == 0
    assert client.get("/alerts", params={"status": "all", "limit": 200}, headers=org["admin"]).json()["total"] == before
    runs = client.get("/scoring/runs", headers=org["admin"]).json()
    assert [r["status"] for r in runs] == ["ok", "ok"] and runs[0]["id"] > runs[1]["id"]


def test_default_alert_window_is_the_latest_days_only(client, org_a):
    send_all(client, org_a, synthetic_events(attack_days=2))
    client.post("/scoring/run", headers=org_a["admin"])               # no alert_days: the server's default of 3 days
    dates = {a["date"] for a in client.get("/alerts", params={"status": "all", "limit": 200}, headers=org_a["admin"]).json()["items"]}
    last = max(d for d in (datetime.fromisoformat(e["timestamp"]).date() for e in synthetic_events()))
    assert dates and all((last - datetime.fromisoformat(d).date()).days < 3 for d in dates)


def test_alert_filters_and_paging(client, scored):
    adm = scored["org"]["admin"]
    allp = client.get("/alerts", params={"status": "all", "limit": 200}, headers=adm).json()
    assert client.get("/alerts", params={"limit": 1}, headers=adm).json()["items"][0]["id"] == allp["items"][0]["id"]
    assert len(client.get("/alerts", params={"limit": 1, "offset": 1}, headers=adm).json()["items"]) <= 1
    assert client.get("/alerts", params={"user_id": "u00", "status": "all"}, headers=adm).json()["total"] >= 1
    assert client.get("/alerts", params={"user_id": "nobody", "status": "all"}, headers=adm).json()["total"] == 0
    assert client.get("/alerts", params={"min_risk": 100.1}, headers=adm).status_code == 422
    assert client.get("/alerts", params={"status": "bogus"}, headers=adm).status_code == 422


def test_alert_detail_has_history_and_recent_risk(client, scored):
    adm = scored["org"]["admin"]
    aid = client.get("/alerts", headers=adm).json()["items"][0]["id"]
    client.post(f"/alerts/{aid}/decision", json={"action": "suspicious", "note": "checking with manager"}, headers=adm)
    d = client.get(f"/alerts/{aid}", headers=adm).json()
    assert d["status"] == "suspicious" and d["note"] == "checking with manager" and d["decided_by"] == scored["org"]["admin_email"]
    assert d["history"][-1]["action"] == "alert_suspicious" and d["recent_risk"] and d["recent_risk"][-1]["risk"] >= 98


def test_another_organisation_cannot_see_or_decide_an_alert(client, scored, org_b):
    aid = client.get("/alerts", headers=scored["org"]["admin"]).json()["items"][0]["id"]
    other = org_b["admin"]
    assert client.get(f"/alerts/{aid}", headers=other).status_code == 404
    assert client.post(f"/alerts/{aid}/decision", json={"action": "safe"}, headers=other).status_code == 404
    assert client.post(f"/alerts/{aid}/retry-lock", headers=other).status_code == 404
    assert client.get("/alerts", params={"status": "all"}, headers=other).json()["total"] == 0
    assert client.get("/users/u00", headers=other).status_code == 404
    assert client.get("/users", headers=other).json()["total"] == 0
    assert client.get(f"/alerts/{aid}", headers=scored["org"]["admin"]).json()["status"] == "open"


def test_safe_and_back_to_suspicious_but_validation_holds(client, scored):
    adm = scored["org"]["admin"]
    aid = client.get("/alerts", headers=adm).json()["items"][0]["id"]
    assert client.post(f"/alerts/{aid}/decision", json={"action": "safe"}, headers=adm).json()["status"] == "safe"
    assert client.post(f"/alerts/{aid}/decision", json={"action": "suspicious"}, headers=adm).json()["status"] == "suspicious"
    assert client.post(f"/alerts/{aid}/decision", json={"action": "delete"}, headers=adm).status_code == 422
    assert client.post(f"/alerts/{aid}/decision", json={"action": "safe", "note": "x" * 1001}, headers=adm).status_code == 422
    assert client.post("/alerts/999999/decision", json={"action": "safe"}, headers=adm).status_code == 404
    assert client.get("/alerts", headers=adm).json()["total"] == client.get("/alerts", params={"status": "all"}, headers=adm).json()["total"] - 1


def test_open_alert_can_rise_but_a_decided_one_is_left_alone(client, scored, settings):
    org = scored["org"]
    with client.app.state.session_factory() as db:
        alerts = list(db.scalars(select(Alert).order_by(Alert.risk.desc())))
        assert len(alerts) >= 2
        a_open, a_decided = alerts[0], alerts[1]
        a_open.risk, a_decided.risk, a_decided.status = 1.0, 1.0, "safe"
        db.commit()
        ids = (a_open.id, a_decided.id)
    run = client.post("/scoring/run", params={"alert_days": 5}, headers=org["admin"]).json()
    assert run["alerts_updated"] >= 1
    with client.app.state.session_factory() as db:
        assert db.get(Alert, ids[0]).risk >= 98          # the open one followed the new score
        assert db.get(Alert, ids[1]).risk == 1.0         # the one an admin decided was not touched


def test_scoring_is_refused_while_another_run_is_going(client, scored):
    with client.app.state.session_factory() as db:
        org_pk = db.scalar(select(Alert.org_pk))
    lock = _lock_for(org_pk)
    assert lock.acquire(blocking=False)
    try:
        assert client.post("/scoring/run", headers=scored["org"]["admin"]).status_code == 409
    finally:
        lock.release()


def test_user_list_and_detail(client, scored):
    adm = scored["org"]["admin"]
    users = client.get("/users", headers=adm).json()
    assert users["total"] == 25 and users["items"][0]["user_id"] == "u00" and users["items"][0]["open_alerts"] >= 1
    assert client.get("/users", params={"sort": "user", "limit": 3}, headers=adm).json()["items"][0]["user_id"] == "u00"
    assert client.get("/users", params={"search": "u1"}, headers=adm).json()["total"] == 10          # u10..u19
    assert client.get("/users", params={"search": "%"}, headers=adm).json()["total"] == 0           # not a wildcard
    d = client.get("/users/u00", headers=adm).json()
    assert d["max_risk_30d"] >= 98 and d["risk_series"] and d["alerts"] and d["latest_risk"] is not None
    assert client.get("/users/nobody", headers=adm).status_code == 404


def test_overview(client, scored):
    ov = client.get("/overview", headers=scored["org"]["admin"]).json()
    assert ov["users"] == 25 and ov["events_total"] > 5000 and ov["open_alerts"] >= 1
    assert ov["last_score_run"]["status"] == "ok" and ov["alert_threshold"] == 98.0 and not ov["lock_callback_configured"]


def test_empty_organisation_scores_without_error(client, org_a):
    run = client.post("/scoring/run", headers=org_a["admin"]).json()
    assert run["status"] == "ok" and run["note"] == "no events yet" and run["alerts_created"] == 0


def test_scheduled_job_only_scores_organisations_with_new_events(client, org_a, org_b, settings):
    factory = client.app.state.session_factory
    assert run_due_scoring(factory, settings) == 0                      # nothing has been sent yet
    send_all(client, org_a, synthetic_events(days=30))
    assert run_due_scoring(factory, settings) == 1                      # only acme, which has events
    # the 30 s safety margin: an upload that finished just before the run began is scored again once
    from datetime import timedelta
    from sqlalchemy import select
    from backend.app.models import Organisation
    with factory() as db:                                               # pretend the upload was a minute before the run
        for o in db.scalars(select(Organisation)):
            if o.last_ingest_at is not None:
                o.last_ingest_at = o.last_ingest_at - timedelta(seconds=60)
        db.commit()
    assert run_due_scoring(factory, settings) == 0                      # nothing new since
    client.post("/ingest/events", json={"events": [ev("u00", 0)]}, headers=org_a["keyh"])
    assert run_due_scoring(factory, settings) == 1
    runs = client.get("/scoring/runs", headers=org_a["admin"]).json()
    assert {r["trigger"] for r in runs} == {"schedule"}


def test_a_failing_run_is_recorded_and_does_not_stop_the_others(client, org_a, org_b, settings, monkeypatch):
    send_all(client, org_a, synthetic_events(days=30))
    send_all(client, org_b, synthetic_events(days=30, seed=9))
    from backend.app.services import scoring
    real = scoring.score_frame
    calls = []

    def flaky(features, profile):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return real(features, profile)

    monkeypatch.setattr(scoring, "score_frame", flaky)
    assert run_due_scoring(client.app.state.session_factory, settings) == 1       # one failed, one worked
    statuses = sorted(client.get("/scoring/runs", headers=o["admin"]).json()[0]["status"] for o in (org_a, org_b))
    assert statuses == ["error", "ok"]
    err = [client.get("/scoring/runs", headers=o["admin"]).json()[0] for o in (org_a, org_b)]
    assert any("RuntimeError: boom" in (r["error"] or "") for r in err)


def test_cert_profile_organisation_with_a_time_zone(client, owner):
    from backend.tests.helpers import make_org
    org = make_org(client, owner, "corp", "a@corp.test", profile="cert", timezone="Asia/Kolkata")
    rng = np.random.default_rng(1)
    events, start = [], datetime(2026, 1, 5, tzinfo=timezone.utc)
    for d in range(40):
        day = start + timedelta(days=d)
        if day.weekday() >= 5:
            continue
        for i in range(12):
            t = day + timedelta(hours=3, minutes=30 + int(rng.integers(0, 30)))      # about 09:00-09:30 India time
            events += [{"user_id": f"c{i}", "timestamp": t.isoformat(), "event_type": "logon", "device_id": f"pc{i}"},
                       {"user_id": f"c{i}", "timestamp": (t + timedelta(hours=8)).isoformat(), "event_type": "logoff", "device_id": f"pc{i}"}]
    send_all(client, org, events)
    run = client.post("/scoring/run", headers=org["admin"]).json()
    assert run["status"] == "ok" and run["user_days_scored"] > 100
    with client.app.state.session_factory() as db:
        assert db.scalar(select(DailyScore.id).where(DailyScore.scored.is_(True)).limit(1)) is not None


def test_scheduler_starts_with_one_job_and_stops_cleanly(client, settings):
    from backend.app.jobs.scheduler import start_scheduler
    factory = client.app.state.session_factory
    assert start_scheduler(factory, settings.with_(scheduler_enabled=False)) is None
    assert start_scheduler(factory, settings.with_(scheduler_enabled=True, scoring_interval_minutes=0)) is None
    sched = start_scheduler(factory, settings.with_(scheduler_enabled=True, scoring_interval_minutes=30))
    try:
        jobs = sched.get_jobs()
        assert [j.id for j in jobs] == ["score-organisations"] and jobs[0].max_instances == 1
    finally:
        sched.shutdown(wait=False)
