"""Step 2 - the whole flow over real HTTP, using the simulated Google Workspace data from Phase 3.5.

    (the server must be running:  python -m uvicorn backend.app.main:app --port 8000)
    python scripts/phase6a/step2_demo.py

What it does, as a client system and an admin would:
  1. logs in as the platform owner and creates the organisation "ws-demo" (or reuses it) with an admin account
  2. uploads the 60 users, then the first ~118 days of events as a CSV file, and the last 2 days through the JSON API
     (sending the same batch twice shows that duplicates are skipped)
  3. sets the Lock callback address to a small receiver started by this script (it plays the client's own system)
  4. runs scoring and lists the alerts
  5. as the admin: marks one alert Safe, one Suspicious, and Locks the top one; the receiver checks the signature
Safe to run again: events already stored are skipped. The simulator's answer key (which users were attacked) is read only
at the end, to report how many of them were among the alerts. It is never sent to the platform.
"""
import argparse
import getpass
import io
import json
import os
import sys
import time

import httpx
import pandas as pd

from _common import DEMO_ADMIN, DEMO_ORG, RECEIVER_PORT, SUMMARY, fail, sim_dir
from _receiver import LockReceiver


def need(resp, what, ok=(200, 201)):
    if resp.status_code not in ok:
        fail(f"{what} failed (HTTP {resp.status_code}): {resp.text[:400]}")
    return resp.json()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    d = sim_dir(a.root)
    ev_path, users_path = os.path.join(d, "events_workspace.csv.gz"), os.path.join(d, "users.csv")
    for p in (ev_path, users_path):
        if not os.path.isfile(p):
            fail(f"{p} not found. Run the Phase 3.5 steps 1 and 2 first (they create the simulated Workspace data).")
    http = httpx.Client(base_url=a.url, timeout=300)
    try:
        need(http.get("/health"), "reaching the server")
    except httpx.HTTPError:
        fail(f"cannot reach the server at {a.url}. Start it in another terminal:  python -m uvicorn backend.app.main:app --port 8000")

    email = os.getenv("DRIFT_OWNER_EMAIL") or input("Platform owner e-mail (from step 1): ")
    password = os.getenv("DRIFT_OWNER_PASSWORD") or getpass.getpass("Platform owner password: ")
    r = http.post("/auth/login", data={"username": email, "password": password})
    if r.status_code != 200:
        fail("the platform owner login was refused (wrong e-mail or password).")
    owner = {"Authorization": "Bearer " + r.json()["access_token"]}
    print("1. Logged in as platform owner.")

    # ---- organisation, admin, API key
    r = http.post("/orgs", json={"org_id": DEMO_ORG, "name": "Demo College (simulated Workspace)", "profile": "workspace",
                                 "timezone": "Asia/Kolkata", "sensitivity": "medium"}, headers=owner)
    if r.status_code == 201:
        api_key = r.json()["api_key"]
        print(f"   Organisation '{DEMO_ORG}' created.")
    else:
        need(r, "creating the organisation", ok=(409,))
        api_key = need(http.post(f"/orgs/{DEMO_ORG}/api-key", headers=owner), "new API key")["api_key"]
        print(f"   Organisation '{DEMO_ORG}' already existed: reusing it with a new API key (the old key stopped working).")
    admin_password = "Demo-" + os.urandom(6).hex()
    r = http.post(f"/orgs/{DEMO_ORG}/admins", json={"email": DEMO_ADMIN, "password": admin_password}, headers=owner)
    if r.status_code != 201:
        admins = need(http.get(f"/orgs/{DEMO_ORG}/admins", headers=owner), "listing admins")
        aid = next(x["id"] for x in admins if x["email"] == DEMO_ADMIN)
        need(http.patch(f"/admins/{aid}", json={"new_password": admin_password, "is_active": True}, headers=owner), "resetting the demo admin")
    key = {"X-API-Key": api_key}
    r = http.post("/auth/login", data={"username": DEMO_ADMIN, "password": admin_password})
    admin = {"Authorization": "Bearer " + need(r, "demo admin login")["access_token"]}

    # ---- users, history by CSV, last two days by JSON
    users = pd.read_csv(users_path, dtype=str).fillna("")
    need(http.post("/ingest/users", json={"users": users[["user_id", "role", "department", "group"]].to_dict("records")},
                   headers=key), "uploading users")
    print(f"2. Uploaded {len(users)} users (role, department, peer group; no insider labels).")
    ev = pd.read_csv(ev_path, dtype=str, keep_default_na=False)
    ts = pd.to_datetime(ev["timestamp"], utc=True, format="ISO8601")
    cut = ts.max().normalize() - pd.Timedelta(days=2)
    history, live = ev[ts < cut], ev[ts >= cut]
    buf = io.BytesIO(history.drop(columns=["org_id"]).to_csv(index=False).encode())
    t0 = time.time()
    out = need(http.post("/ingest/csv", files={"file": ("history.csv", buf, "text/csv")}, headers=key), "CSV upload")
    print(f"   CSV upload of {len(history):,} events: accepted {out['accepted']:,}, duplicates {out['duplicates']:,}, "
          f"rejected {out['rejected']} ({time.time() - t0:.1f} s).")
    rows = []
    for rec in live.to_dict("records"):
        rec.pop("org_id", None)
        rec = {k: (v if v != "" else None) for k, v in rec.items()}
        rec["attributes"] = json.loads(rec["attributes"]) if rec.get("attributes") else {}
        rows.append(rec)
    acc = dup = rej = 0
    first_batch = rows[:2000]
    for i in range(0, len(rows), 2000):
        o = need(http.post("/ingest/events", json={"events": rows[i:i + 2000]}, headers=key), "JSON upload")
        acc, dup, rej = acc + o["accepted"], dup + o["duplicates"], rej + o["rejected"]
    print(f"   JSON API upload of the last 2 days, {len(rows):,} events: accepted {acc:,}, duplicates {dup:,}, rejected {rej}.")
    again = need(http.post("/ingest/events", json={"events": first_batch}, headers=key), "re-sending a batch")
    print(f"   Sending one batch a second time: accepted {again['accepted']}, duplicates {again['duplicates']:,} (it is skipped, not doubled).")
    if rej or again["accepted"]:
        fail("unexpected rejections or double counting; see the numbers above.")

    # ---- the lock receiver plays the client's own system
    secret = {"value": ""}
    try:
        rx = LockReceiver(RECEIVER_PORT, lambda: secret["value"]).start()
    except OSError:
        fail(f"port {RECEIVER_PORT} is busy (is a previous demo still running, or did one just finish? Close it, or wait a minute, and try again).")
    try:
        need(http.patch(f"/orgs/{DEMO_ORG}", json={"lock_callback_url": rx.url}, headers=admin), "setting the callback")
        secret["value"] = need(http.post(f"/orgs/{DEMO_ORG}/callback-secret", headers=admin), "callback secret")["secret"]
        print(f"3. Lock callback set to {rx.url} (a receiver inside this script).")

        # ---- scoring and alerts
        t0 = time.time()
        run = need(http.post("/scoring/run", params={"alert_days": 200}, headers=admin), "scoring")
        print(f"4. Scoring ran in {time.time() - t0:.1f} s: {run['events_used']:,} events read, {run['user_days_scored']:,} user-days "
              f"scored, {run['alerts_created']} new alerts.")
        page = need(http.get("/alerts", params={"limit": 200}, headers=admin), "listing alerts")
        items = page["items"]
        print(f"   Open alerts: {page['total']}. Highest risk first:")
        print(f"   {'user':<12}{'date':<12}{'risk':>6}  {'signal':<7} main reason")
        for x in items[:8]:
            why = x["top_factors"][0]["group"] if x["top_factors"] else "-"
            print(f"   {x['user_id']:<12}{x['date']:<12}{x['risk']:>6.1f}  {x['signal'] or '':<7} {why}")
        if len(items) < 3:
            fail("fewer than 3 alerts: nothing to decide on. Something is wrong with the data or scoring.")

        # ---- decisions
        need(http.post(f"/alerts/{items[2]['id']}/decision", json={"action": "safe", "note": "demo: reviewed, normal work"}, headers=admin), "Safe")
        need(http.post(f"/alerts/{items[1]['id']}/decision", json={"action": "suspicious", "note": "demo: asked the manager"}, headers=admin), "Suspicious")
        locked = need(http.post(f"/alerts/{items[0]['id']}/decision", json={"action": "lock", "note": "demo: confirmed"}, headers=admin), "Lock")
        time.sleep(0.3)
        valid = bool(rx.requests) and all(v for _, v in rx.requests)
        print(f"5. Decisions: #{items[2]['id']} Safe, #{items[1]['id']} Suspicious, #{items[0]['id']} Lock.")
        print(f"   Lock delivery: {locked['lock_delivery']} - {locked['lock_detail']}. The receiver got {len(rx.requests)} request(s); "
              f"signature {'VALID' if valid else 'INVALID'}.")
        if rx.requests:
            p = rx.requests[0][0]
            print(f"   It was told: lock user {p.get('user_id')} (alert {p.get('alert_id')}, risk {p.get('risk')}, asked by {p.get('requested_by')}).")
    finally:
        rx.stop()

    ov = need(http.get("/overview", headers=admin), "overview")
    truth = pd.read_csv(users_path, dtype=str).fillna("")
    insiders = set(truth.loc[truth["is_insider"].str.lower() == "true", "user_id"]) if "is_insider" in truth else set()
    alerted = {x["user_id"] for x in need(http.get("/alerts", params={"status": "all", "limit": 200}, headers=admin), "alerts")["items"]}
    found = len(insiders & alerted)
    print(f"\nOverview: {ov['users']} users, {ov['events_total']:,} events, {ov['open_alerts']} open alerts, alert level {ov['alert_threshold']}.")
    print(f"Answer key (read only now): {found} of {len(insiders)} attacked accounts appear among the alerts.")
    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump({"org": DEMO_ORG, "events_sent": int(len(ev)), "events_stored": ov["events_total"], "users": ov["users"],
                   "insiders": len(insiders), "insiders_found": found,
                   "lock_delivery": locked["lock_delivery"], "receiver_requests": len(rx.requests),
                   "receiver_signature_valid": valid, "lock_alert_id": items[0]["id"], "demo_admin": DEMO_ADMIN}, f, indent=1)
    print(f"\nDemo admin (to try the API at {a.url}/docs):  {DEMO_ADMIN}   password: {admin_password}")
    print("   (a new password is set every time this step runs)")
    print("Next: python scripts/phase6a/step3_phase6a_check.py")


if __name__ == "__main__":
    main()
