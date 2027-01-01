"""Small helpers shared by the backend tests."""
import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np

OWNER = ("owner@example.org", "Owner-password-1")
PASSWORD = "Admin-password-1"


def login(client, email, password):
    r = client.post("/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def make_org(client, owner, org_id, admin_email, profile="workspace", **extra):
    r = client.post("/orgs", json={"org_id": org_id, "name": org_id.title(), "profile": profile, **extra}, headers=owner)
    assert r.status_code == 201, r.text
    key = r.json()["api_key"]
    r = client.post(f"/orgs/{org_id}/admins", json={"email": admin_email, "password": PASSWORD}, headers=owner)
    assert r.status_code == 201, r.text
    return {"org_id": org_id, "key": key, "keyh": {"X-API-Key": key}, "admin": login(client, admin_email, PASSWORD),
            "admin_email": admin_email}


def ev(user="u1", minutes=0, etype="logon", **kw):
    base = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc) + timedelta(minutes=minutes)
    return {"user_id": user, "timestamp": base.isoformat(), "event_type": etype, **kw}


def synthetic_events(n_users=25, days=45, seed=3, attacker="u00", attack_days=2, start=datetime(2026, 1, 5, tzinfo=timezone.utc)):
    """A small Workspace-like history: everyone signs in and works with Drive in office hours.
    The attacker downloads a lot at night during the last `attack_days` days."""
    rng = np.random.default_rng(seed)
    out = []
    for d in range(days):
        day = start + timedelta(days=d)
        if day.weekday() >= 5:
            continue
        for i in range(n_users):
            u = f"u{i:02d}"
            t0 = day + timedelta(hours=9, minutes=int(rng.integers(0, 40)))
            out.append({"user_id": u, "timestamp": t0.isoformat(), "event_type": "logon", "ip_address": f"10.0.{i}.5",
                        "location": "IN", "attributes": {"login_type": "google_password"}})
            for _ in range(int(rng.integers(4, 9))):
                t = t0 + timedelta(minutes=int(rng.integers(5, 400)))
                kind = rng.choice(["drive_view", "drive_edit", "drive_download"], p=[0.6, 0.3, 0.1])
                out.append({"user_id": u, "timestamp": t.isoformat(), "event_type": str(kind), "ip_address": f"10.0.{i}.5",
                            "location": "IN", "attributes": {"doc_hash": f"d{int(rng.integers(0, 40))}", "external": False}})
            if u == attacker and d >= days - attack_days - 1 and day.weekday() < 5:
                for k in range(160):
                    t = day + timedelta(hours=23, minutes=k % 50, seconds=k)
                    out.append({"user_id": u, "timestamp": t.isoformat(), "event_type": "drive_download",
                                "ip_address": "10.0.0.5", "location": "IN",
                                "attributes": {"doc_hash": f"x{k}", "external": False}})
    return out


def send_all(client, org, events, batch=5000):
    for i in range(0, len(events), batch):
        r = client.post("/ingest/events", json={"events": events[i:i + batch]}, headers=org["keyh"])
        assert r.status_code == 200, r.text


class Receiver:
    """A tiny HTTP server that plays the client's own system and records what it is sent."""

    def __init__(self, status=200):
        self.status = status
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.requests.append({"headers": dict(self.headers), "body": body})
                self.send_response(outer.status)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/lock"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()

    def payloads(self):
        return [json.loads(r["body"]) for r in self.requests]
