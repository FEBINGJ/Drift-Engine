import json
import socket

import pytest

from backend.app.core.security import verify_signature
from backend.tests.helpers import Receiver, send_all, synthetic_events


@pytest.fixture
def alert_ctx(client, org_a):
    send_all(client, org_a, synthetic_events())
    client.post("/ingest/users", json={"users": [{"user_id": "u00", "email": "u00@acme.test"}]}, headers=org_a["keyh"])
    client.post("/scoring/run", params={"alert_days": 5}, headers=org_a["admin"])
    aid = client.get("/alerts", headers=org_a["admin"]).json()["items"][0]["id"]
    return {"org": org_a, "aid": aid}


def configure(client, org, url):
    r = client.patch("/orgs/acme", json={"lock_callback_url": url}, headers=org["admin"])
    assert r.status_code == 200, r.text
    return r.json()["callback_secret"]


def test_lock_needs_a_callback_address_and_changes_nothing_without_it(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    r = client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"])
    assert r.status_code == 409 and "never locks an account itself" in r.json()["detail"]
    assert client.get(f"/alerts/{aid}", headers=org["admin"]).json()["status"] == "open"


def test_lock_sends_a_signed_request_the_receiver_can_verify(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    with Receiver(200) as rx:
        secret = configure(client, org, rx.url)
        out = client.post(f"/alerts/{aid}/decision", json={"action": "lock", "note": "confirmed with user's manager"},
                          headers=org["admin"]).json()
        assert out["status"] == "locked" and out["lock_delivery"] == "delivered" and "HTTP 200" in out["lock_detail"]
        assert len(rx.requests) == 1
        req = rx.requests[0]
        h = {k.lower(): v for k, v in req["headers"].items()}
        assert verify_signature(secret, h["x-drift-timestamp"], req["body"], h["x-drift-signature"])
        assert not verify_signature("wrong-secret", h["x-drift-timestamp"], req["body"], h["x-drift-signature"])
        assert not verify_signature(secret, h["x-drift-timestamp"], req["body"] + b" ", h["x-drift-signature"])   # body changed
        assert h["x-drift-event"] == "lock_requested" and h["x-drift-delivery"] == f"lock-{aid}"
        p = json.loads(req["body"])
        assert p["user_id"] == "u00" and p["user_email"] == "u00@acme.test" and p["org_id"] == "acme"
        assert p["requested_by"] == org["admin_email"] and p["alert_id"] == aid
        assert "top_factors" not in p and "note" not in p                      # the receiver gets what it needs, nothing more
    assert client.post(f"/alerts/{aid}/decision", json={"action": "safe"}, headers=org["admin"]).status_code == 409


def test_a_failing_receiver_is_retried_and_the_decision_is_kept(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    with Receiver(503) as rx:
        configure(client, org, rx.url)
        out = client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"]).json()
        assert out["status"] == "locked" and out["lock_delivery"] == "failed" and "503" in out["lock_detail"]
        assert len(rx.requests) == 3                                          # first try plus two retries
        rx.status = 200
        again = client.post(f"/alerts/{aid}/retry-lock", headers=org["admin"]).json()
        assert again["lock_delivery"] == "delivered"
        assert client.post(f"/alerts/{aid}/retry-lock", headers=org["admin"]).status_code == 409   # already delivered


def test_a_refusing_receiver_is_not_hammered(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    with Receiver(403) as rx:
        configure(client, org, rx.url)
        out = client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"]).json()
        assert out["lock_delivery"] == "failed" and len(rx.requests) == 1     # a 4xx is final


def test_unreachable_receiver(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                                                  # nothing listens on this port now
    configure(client, org, f"http://127.0.0.1:{port}/lock")
    out = client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"]).json()
    assert out["status"] == "locked" and out["lock_delivery"] == "failed" and "could not reach" in out["lock_detail"]


def test_a_redirect_is_not_followed(client, alert_ctx):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    hits = []

    class Target(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    target = HTTPServer(("127.0.0.1", 0), Target)
    threading.Thread(target=target.serve_forever, daemon=True).start()

    class Redirector(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.send_response(307)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/internal")
            self.end_headers()

        def log_message(self, *a):
            pass

    red = HTTPServer(("127.0.0.1", 0), Redirector)
    threading.Thread(target=red.serve_forever, daemon=True).start()
    try:
        org, aid = alert_ctx["org"], alert_ctx["aid"]
        configure(client, org, f"http://127.0.0.1:{red.server_port}/lock")
        out = client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"]).json()
        assert out["lock_delivery"] == "failed" and hits == []
    finally:
        red.shutdown(); target.shutdown()


def test_lock_is_recorded_in_the_audit_log_without_secrets(client, alert_ctx):
    org, aid = alert_ctx["org"], alert_ctx["aid"]
    with Receiver(200) as rx:
        secret = configure(client, org, rx.url)
        client.post(f"/alerts/{aid}/decision", json={"action": "lock"}, headers=org["admin"])
    log = client.get("/audit", headers=org["admin"]).json()
    actions = [e["action"] for e in log]
    assert "alert_locked" in actions and "lock_delivered" in actions
    assert secret not in json.dumps(log)
