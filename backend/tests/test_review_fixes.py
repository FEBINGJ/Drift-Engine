"""Regression tests for the problems found in the independent review of Phase 6a."""
import io
import time

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.services.webhook import validate_callback_url
from backend.tests.helpers import OWNER, PASSWORD, Receiver, ev, login, send_all, synthetic_events


def post(client, org, events):
    return client.post("/ingest/events", json={"events": events}, headers=org["keyh"])


def csv_upload(client, org, text, **form):
    return client.post("/ingest/csv", files={"file": ("events.csv", io.BytesIO(text.encode()), "text/csv")},
                       data=form, headers=org["keyh"])


# ------------------------------------------------------------------ request size, counted as the bytes arrive
def test_body_limit_counts_streamed_bytes_without_a_content_length(settings):
    small = settings.with_(max_upload_mb=1)
    with TestClient(create_app(small, migrate_on_start=False)) as c:
        def chunks():
            for _ in range(40):
                yield b"x" * 4096                              # 160 KB with no Content-Length header
        r = c.post("/auth/login", content=chunks(), headers={"Content-Type": "application/x-www-form-urlencoded"})
        assert r.status_code == 413                            # logins are limited to 64 KB
        r = c.post("/auth/login", data={"username": "a@b.test", "password": "p" * 100_000})
        assert r.status_code == 413


# ------------------------------------------------------------------ one bad event never breaks the batch
def test_strange_events_are_rejected_one_by_one_never_an_error(client, org_a):
    nested = {"a": {}}
    cur = nested["a"]
    for _ in range(500):
        cur["a"] = {}
        cur = cur["a"]
    strange = [
        {**ev("u1", 0), "timestamp": "9999-12-31T23:59:59Z"}, {**ev("u1", 1), "timestamp": "0001-01-01T00:00:00Z"},
        {**ev("u1", 2), "attributes": nested}, {**ev("u1", 3), "attributes": {"login_type": ["a"] * 500}},
        {**ev("u1", 4), "attributes": {"login_type": "a\x00b"}}, ev("u1\x00", 5), ev("u1", 6, ip_address="fe80::1%eth0"),
        ev("u" * 129, 7), {**ev("u1", 8), "timestamp": 1e30}, {**ev("u1", 9), "timestamp": ["x"]},
        {**ev("u1", 10), "event_type": {"a": 1}},
    ]
    r = client.post("/ingest/events", headers=org_a["keyh"], content=(
        b'{"events":[{"user_id":"n1","timestamp":"2026-03-02T09:00:00Z","event_type":"logon","attributes":{"login_type":NaN}},'
        b'{"user_id":"n2","timestamp":"2026-03-02T09:00:00Z","event_type":"logon","attributes":{"login_type":Infinity}}]}'))
    if r.status_code == 200:                                       # NaN and Infinity never get in, either way
        assert r.json()["rejected"] == 2 and r.json()["accepted"] == 0
    else:
        assert r.status_code == 422
    r = post(client, org_a, strange + [ev("good", 50)])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["accepted"] == 1 and out["rejected"] == len(strange)


def test_content_filters_catch_more_names_and_sentences(client, org_a):
    cases = [
        {"attributes": {"contents": "x"}}, {"attributes": {"messages": "x"}}, {"attributes": {"filenames": "x"}},
        {"attributes": {"page_title": "x"}}, {"attributes": {"docname": "x"}}, {"attributes": {"note": "x"}},
        {"attributes": {"memo": "x"}}, {"attributes": {"login_type": "please send me the quarterly salary figures"}},
        {"location": "the office on the second floor near the lift"}, {"device_id": "a b c d e"},
    ]
    out = post(client, org_a, [ev("u1", i, **c) for i, c in enumerate(cases)]).json()
    assert out["accepted"] == 0 and out["rejected"] == len(cases)


def test_accepted_count_counts_only_new_rows(client, org_a):
    batch = [ev("u1", i) for i in range(5)]
    assert post(client, org_a, batch).json()["accepted"] == 5
    again = post(client, org_a, batch + [ev("u1", 99)]).json()
    assert again["accepted"] == 1 and again["duplicates"] == 5


def test_same_event_id_with_other_content_is_a_duplicate(client, org_a):
    a = {**ev("u1", 0), "event_id": "abc-1"}
    b = {**ev("u1", 30, etype="drive_view"), "event_id": "abc-1"}
    assert post(client, org_a, [a]).json()["accepted"] == 1
    assert post(client, org_a, [b]).json()["duplicates"] == 1


# ------------------------------------------------------------------ users
def test_users_unknown_fields_blank_ids_and_paths(client, org_a):
    h = org_a["keyh"]
    assert client.post("/ingest/users", json={"users": [{"user_id": "u1", "salary": 5}]}, headers=h).status_code == 422
    assert client.post("/ingest/users", json={"users": [{"user_id": "   "}]}, headers=h).status_code == 422
    assert client.post("/ingest/users", json={"users": [{"user_id": "a/b", "email": "ab@acme.test"}]}, headers=h).status_code == 200
    got = client.get("/users/a/b", headers=org_a["admin"])
    assert got.status_code == 200 and got.json()["user_id"] == "a/b"
    r = client.post("/ingest/users/csv", files={"file": ("u.csv", io.BytesIO(b"user_id,email,salary\nu1,a@b.test,9\n"), "text/csv")}, headers=h)
    assert r.status_code == 400 and "salary" in r.json()["detail"]


def test_user_upsert_twice_in_a_row_is_fine(client, org_a):
    for _ in range(3):
        r = client.post("/ingest/users", json={"users": [{"user_id": "u1", "email": "u1@acme.test"}]}, headers=org_a["keyh"])
        assert r.status_code == 200
    assert client.get("/users/u1", headers=org_a["admin"]).json()["email"] == "u1@acme.test"


# ------------------------------------------------------------------ CSV
def test_csv_dates_are_never_guessed(client, org_a):
    text = "user_id,timestamp,event_type\nu1,02/03/2026 09:00,logon\nu1,2026-03-02 09:05:00,logon\n"
    out = csv_upload(client, org_a, text).json()
    assert out["accepted"] == 1 and out["rejected"] == 1                   # the slash date is not ISO, so not guessed
    out = csv_upload(client, org_a, "user_id,timestamp,event_type\nu2,02/03/2026 09:00,logon\n", date_format="%d/%m/%Y %H:%M").json()
    assert out["accepted"] == 1
    ev_ = client.get("/users/u2", headers=org_a["admin"]).json()
    assert "2026-03-02" in str(ev_.get("first_seen", "2026-03-02"))


def test_csv_ragged_lines_and_dst_gaps_are_reported(client, org_a):
    text = "user_id,timestamp,event_type\nu1,2026-03-02T09:00:00Z,logon\nu1,2026-03-02T09:01:00Z,logon,extra,fields\n"
    out = csv_upload(client, org_a, text).json()
    assert out["accepted"] == 1 and out["rejected"] == 1 and "wrong number of fields" in out["note"]
    gap = "user_id,timestamp,event_type\nu1,2026-03-08 02:30:00,logon\nu1,2026-03-08 04:30:00,logon\n"
    out = csv_upload(client, org_a, gap, timezone="America/New_York").json()
    assert out["accepted"] == 1 and "daylight-saving" in out["note"]


def test_csv_header_with_endless_columns_is_refused(client, org_a):
    r = csv_upload(client, org_a, ",".join(f"c{i}" for i in range(5000)) + "\n1,2\n")
    assert r.status_code == 400 and "does not look like an event file" in r.json()["detail"]


def test_timezone_names_are_checked(client, owner, org_a):
    assert client.patch("/orgs/acme", json={"timezone": "A" * 70}, headers=owner).status_code == 422
    assert client.patch("/orgs/acme", json={"timezone": "Asia/Kolkata\n"}, headers=owner).status_code == 422
    assert client.patch("/orgs/acme", json={"timezone": "Asia/Kolkata"}, headers=owner).status_code == 200


# ------------------------------------------------------------------ accounts
def test_old_token_does_not_come_back_when_an_admin_is_enabled_again(client, owner, org_a):
    admin_id = client.get("/orgs/acme/admins", headers=owner).json()[0]["id"]
    assert client.patch(f"/admins/{admin_id}", json={"is_active": False}, headers=owner).status_code == 200
    assert client.patch(f"/admins/{admin_id}", json={"is_active": True}, headers=owner).status_code == 200
    assert client.get("/overview", headers=org_a["admin"]).status_code == 401      # the token from before is dead
    assert client.get("/overview", headers=login(client, "admin@acme.test", PASSWORD)).status_code == 200


def test_wrong_current_password_counts_towards_the_lockout(client, owner):
    for _ in range(3):
        assert client.post("/auth/change-password", json={"current_password": "wrong-wrong-1", "new_password": "A-brand-new-pass-9"},
                           headers=owner).status_code == 400
    r = client.post("/auth/change-password", json={"current_password": OWNER[1], "new_password": "A-brand-new-pass-9"}, headers=owner)
    assert r.status_code == 429
    assert client.post("/auth/login", data={"username": OWNER[0], "password": OWNER[1]}).status_code == 429


def test_admin_of_a_disabled_organisation_is_refused_everywhere(client, owner, org_a):
    client.patch("/orgs/acme", json={"is_active": False}, headers=owner)
    for path in ("/auth/me", "/orgs/acme", "/audit", "/overview", "/alerts"):
        assert client.get(path, headers=org_a["admin"]).status_code == 403, path


# ------------------------------------------------------------------ Lock callback
@pytest.mark.parametrize("url", ["http://169.254.169.254/latest", "http://[::ffff:169.254.169.254]/", "http://100.64.0.1/x",
                                 "http://0.0.0.0/x", "http://[fe80::1]/x", "http://224.0.0.1/x"])
def test_metadata_and_special_addresses_are_never_allowed(url):
    with pytest.raises(ValueError):
        validate_callback_url(url, allow_private=True)


def test_strict_mode_blocks_everything_not_public():
    for url in ("http://127.0.0.1/x", "http://10.1.2.3/x", "http://192.168.1.1/x", "http://[::1]/x", "http://[::ffff:10.0.0.1]/x"):
        with pytest.raises(ValueError):
            validate_callback_url(url, allow_private=False)


def test_callback_url_with_control_characters_is_refused():
    for bad in ("http://127.0.0.1/a\x7fb", "http://127.0.0.1/a b", "http://127.0.0.1/\ud800", "http://127.0.0.1/" + "a" * 600):
        with pytest.raises(ValueError):
            validate_callback_url(bad, allow_private=True)


@pytest.fixture
def alert_ctx(client, org_a):
    send_all(client, org_a, synthetic_events())
    client.post("/scoring/run", params={"alert_days": 5}, headers=org_a["admin"])
    return {"org": org_a, "aid": client.get("/alerts", headers=org_a["admin"]).json()["items"][0]["id"]}


def test_a_receiver_that_answers_with_a_huge_body_still_counts_as_delivered(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Big(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(200)
            self.send_header("Content-Length", str(5_000_000))
            self.end_headers()
            try:
                self.wfile.write(b"x" * 5_000_000)
            except OSError:
                pass

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Big)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert client.patch("/orgs/acme", json={"lock_callback_url": f"http://127.0.0.1:{srv.server_port}/x"},
                            headers=org["admin"]).status_code == 200
        t = time.time()
        r = client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"])
        assert r.status_code == 200 and r.json()["lock_delivery"] == "delivered" and time.time() - t < 3
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_send_that_blows_up_is_recorded_as_failed(client, alert_ctx, monkeypatch):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    with Receiver(200) as rx:
        client.patch("/orgs/acme", json={"lock_callback_url": rx.url}, headers=org["admin"])
        from backend.app.api import alerts as alerts_api

        def boom(*a, **k):
            raise RuntimeError("boom")
        monkeypatch.setattr(alerts_api, "send_lock_request", boom)
        r = client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"])
        assert r.status_code == 200
        out = r.json()
        assert out["status"] == "locked" and out["lock_delivery"] == "failed"      # never left as "none" after a lock


def test_second_lock_decision_is_a_clean_409(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    with Receiver(200) as rx:
        client.patch("/orgs/acme", json={"lock_callback_url": rx.url}, headers=org["admin"])
        assert client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"]).status_code == 200
        assert client.post(f"/alerts/{aid}/decision", json={"action": "safe"}, headers=org["admin"]).status_code == 409
        assert len(rx.payloads()) == 1


def test_scoring_never_overwrites_a_decided_alert(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    assert client.post(f"/alerts/{aid}/decision", json={"action": "safe", "note": "checked"}, headers=org["admin"]).status_code == 200
    client.post("/scoring/run", params={"alert_days": 5}, headers=org["admin"])
    a = client.get(f"/alerts/{aid}", headers=org["admin"]).json()
    assert a["status"] == "safe" and a["note"] == "checked"
