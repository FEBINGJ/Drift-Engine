"""Step 1 - the upload workflow over real HTTP: an organisation's own CSV export, checked, mapped, uploaded and scored.

    (the server must be running:  python -m uvicorn backend.app.main:app --port 8000)
    python scripts/phase6b/step1_upload_demo.py

The simulated Workspace events from Phase 3.5 are turned into what a real organisation's export looks like: its own column
names (Employee, When, Action, Result, Source IP ...), its own words ("Sign in", "Download"), times in day/month/year in
local time, and an extra column holding a document name that must never be stored. Then, as the organisation's admin:
  1. the file check (nothing saved): what it found, what it suggests, what would go wrong with the time layout
  2. the file check again with the date layout, then the mapping is saved
  3. upload 1 (history): processed in the background, scored right after
  4. upload 2 (the last two days plus 3 deliberately bad rows): the bad rows are refused and explained
  5. upload 2 again: every event is a repeat, nothing is doubled
  6. the users file, the upload history and the alerts
Safe to run again (the organisation is reused; events already stored are skipped).
"""
import argparse
import getpass
import io
import json
import os
import time

import httpx
import pandas as pd

from _common import (DEMO_ADMIN, DEMO_ORG, SENTINEL_BAD_IP, SENTINEL_CONTENT, SENTINEL_SUBJECT, SUMMARY, fail, sim_dir)

WORDS = {"logon": "Sign in", "logoff": "Sign out", "failed_logon": "Sign in failed", "password_change": "Password changed",
         "drive_view": "View", "drive_edit": "Edit", "drive_download": "Download", "drive_copy": "Copy",
         "drive_share": "Share", "drive_delete": "Delete", "oauth_grant": "App authorised"}
DATE_FORMAT = "%d/%m/%Y %H:%M:%S"
ZONE = "Asia/Kolkata"


def need(resp, what, ok=(200, 201, 202)):
    if resp.status_code not in ok:
        fail(f"{what} failed (HTTP {resp.status_code}): {resp.text[:500]}")
    return resp.json()


def export_like_an_organisation(ev: pd.DataFrame) -> pd.DataFrame:
    """The same events, the way an organisation's own system might export them."""
    ts = pd.to_datetime(ev["timestamp"], utc=True, format="ISO8601").dt.tz_convert(ZONE)
    out = pd.DataFrame({
        "Employee": ev["user_id"], "When": ts.dt.strftime(DATE_FORMAT), "Action": ev["event_type"].map(WORDS),
        "Result": ev["outcome"].map({"success": "OK", "failure": "FAILED"}), "Machine": ev["device_id"],
        "Source IP": ev["ip_address"], "Country": ev["location"], "Metadata": ev["attributes"],
        "Doc Name": SENTINEL_CONTENT + ".docx"})
    return out


def csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode()


def wait_for(http, headers, upload_id, what, want_scoring=True, timeout=900):
    t0 = time.time()
    while time.time() - t0 < timeout:
        u = need(http.get(f"/uploads/{upload_id}", headers=headers), f"reading upload {upload_id}")
        finished = u["status"] in ("done", "failed", "interrupted")
        scored = (not want_scoring) or u["scoring_status"] in ("done", "error", "skipped", "none")
        if finished and scored:
            return u, time.time() - t0
        time.sleep(0.5)
    fail(f"{what} did not finish within {timeout} s.")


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
    http = httpx.Client(base_url=a.url, timeout=600)
    try:
        need(http.get("/health"), "reaching the server")
    except httpx.HTTPError:
        fail(f"cannot reach the server at {a.url}. Start it in another terminal:  python -m uvicorn backend.app.main:app --port 8000")

    email = os.getenv("DRIFT_OWNER_EMAIL") or input("Platform owner e-mail (from the Phase 6a setup): ")
    password = os.getenv("DRIFT_OWNER_PASSWORD") or getpass.getpass("Platform owner password: ")
    r = http.post("/auth/login", data={"username": email, "password": password})
    if r.status_code != 200:
        fail("the platform owner login was refused (wrong e-mail or password).")
    owner = {"Authorization": "Bearer " + r.json()["access_token"]}
    r = http.post("/orgs", json={"org_id": DEMO_ORG, "name": "Upload Demo (simulated Workspace export)", "profile": "workspace",
                                 "timezone": ZONE, "sensitivity": "medium"}, headers=owner)
    print(f"0. Organisation '{DEMO_ORG}' " + ("created." if r.status_code == 201 else "already existed: reused."))
    if r.status_code != 201:
        need(r, "creating the organisation", ok=(409,))
    admin_password = "Demo-" + os.urandom(6).hex()
    r = http.post(f"/orgs/{DEMO_ORG}/admins", json={"email": DEMO_ADMIN, "password": admin_password}, headers=owner)
    if r.status_code != 201:
        admins = need(http.get(f"/orgs/{DEMO_ORG}/admins", headers=owner), "listing admins")
        aid = next(x["id"] for x in admins if x["email"] == DEMO_ADMIN)
        need(http.patch(f"/admins/{aid}", json={"new_password": admin_password, "is_active": True}, headers=owner), "resetting the demo admin")
    r = http.post("/auth/login", data={"username": DEMO_ADMIN, "password": admin_password})
    admin = {"Authorization": "Bearer " + need(r, "demo admin login")["access_token"]}

    # ---- the organisation's export
    ev = pd.read_csv(ev_path, dtype=str, keep_default_na=False)
    ts = pd.to_datetime(ev["timestamp"], utc=True, format="ISO8601")
    cut = ts.max().normalize() - pd.Timedelta(days=2)
    history, recent = export_like_an_organisation(ev[ts < cut]), export_like_an_organisation(ev[ts >= cut])
    bad = pd.DataFrame([
        {**recent.iloc[0].to_dict(), "Source IP": SENTINEL_BAD_IP},
        {**recent.iloc[1].to_dict(), "Action": "Teleport"},
        {**recent.iloc[2].to_dict(), "Metadata": json.dumps({"subject": SENTINEL_SUBJECT})}])
    recent_file = csv_bytes(pd.concat([recent, bad], ignore_index=True))
    history_file = csv_bytes(history)
    print(f"   Export built: {len(history):,} history rows, {len(recent):,} recent rows + 3 bad ones. Columns: "
          f"{', '.join(history.columns)}")

    # ---- 1. file check, as it is (a mapping saved by an earlier run of this demo is forgotten first)
    need(http.delete("/mapping", headers=admin), "forgetting an old mapping")
    t = need(http.get("/templates"), "templates")
    print(f"1. The sample files and format guide are public: {', '.join(t['samples'])}.")
    chk = need(http.post("/uploads/preview", files={"file": ("history.csv", history_file, "text/csv")}, headers=admin), "file check")
    print("   File check (nothing is saved). Suggested column map:")
    for k, v in chk["suggested_column_map"].items():
        print(f"      {k:<11} <- {v}")
    print(f"   Ignored (never stored): {chk['ignored_columns']}")
    print(f"   Rows that would be accepted: {chk['would_accept']:,}  rejected: {chk['would_reject']:,}  ready: {chk['ready']}")
    for r_, n in list(chk["reject_reasons"].items())[:3]:
        print(f"      {n:,} x {r_}")
    if chk["ready"]:
        fail("expected the check to find the day/month/year times unreadable; the time handling has changed.")
    print("   -> the times are day/month/year, which is never guessed. Telling it the layout:")

    # ---- 2. check with the layout, save the mapping
    chk = need(http.post("/uploads/preview", files={"file": ("history.csv", history_file, "text/csv")},
                         data={"date_format": DATE_FORMAT, "timezone": ZONE}, headers=admin), "file check with the layout")
    print(f"2. Check with the layout: ready {chk['ready']}; of the first {chk['rows_checked']:,} rows it would accept "
          f"{chk['would_accept']:,} and reject {chk['would_reject']}; {chk['users']} users, {chk['first_event'][:10]} to "
          f"{chk['last_event'][:10]} (the counts cover the rows checked, the words the whole file).")
    print("   Action words found -> ours:")
    for e in chk["event_types"][:12]:
        print(f"      {e['word']:<18}{e['rows']:>8,}  -> {e['maps_to']}")
    if not chk["ready"] or chk["would_reject"]:
        fail("the check did not come out clean with the layout; see the numbers above.")
    saved = need(http.put("/mapping", json=chk["mapping_used"], headers=admin), "saving the mapping")
    print(f"   Mapping saved ({len(saved['column_map'])} columns, {len(saved['event_type_map'])} action words, "
          f"{len(saved['outcome_map'])} result words).")

    # ---- 3. upload 1
    t0 = time.time()
    up = need(http.post("/uploads", files={"file": ("history.csv", history_file, "text/csv")}, headers=admin), "upload 1")
    print(f"3. Upload 1 accepted at once (HTTP 202, id {up['id']}, status '{up['status']}'); processing in the background ...")
    u1, secs1 = wait_for(http, admin, up["id"], "upload 1")
    print(f"   Done in {secs1:.1f} s: {u1['status']}; saved {u1['accepted']:,}, repeats {u1['duplicates']:,}, rejected {u1['rejected']}; "
          f"scoring {u1['scoring_status']}" + (f" (run {u1['score_run_id']})" if u1["score_run_id"] else "") + ".")
    if u1["status"] != "done" or u1["rejected"] or (u1["accepted"] and u1["scoring_status"] != "done"):
        fail(f"upload 1 did not finish cleanly: {u1.get('note')}")
    if not u1["accepted"]:
        print("   (this is a repeat of an earlier run of the demo: everything was already saved, so nothing was scored again)")

    # ---- 4. upload 2 with bad rows
    t1 = time.time()
    up = need(http.post("/uploads", files={"file": ("recent.csv", recent_file, "text/csv")}, headers=admin), "upload 2")
    u2, secs2 = wait_for(http, admin, up["id"], "upload 2")
    upload_to_alert = time.time() - t1
    print(f"4. Upload 2 (the last two days + 3 bad rows): saved {u2['accepted']:,}, rejected {u2['rejected']}, "
          f"scoring {u2['scoring_status']}. Upload to scored: {upload_to_alert:.1f} s.")
    for reason, n in u2["summary"]["reasons"].items():
        print(f"      {n} x {reason}")
    rej = http.get(f"/uploads/{u2['id']}/rejected.csv", headers=admin).text
    print("   rejected.csv (line numbers and reasons, never the values):")
    for line in rej.strip().splitlines():
        print("      " + line)
    if u2["rejected"] != 3 or u2["status"] != "done" or (u2["accepted"] and u2["scoring_status"] != "done"):
        fail("expected exactly the 3 deliberately bad rows to be rejected.")

    # ---- 5. same file again
    up = need(http.post("/uploads", files={"file": ("recent.csv", recent_file, "text/csv")}, headers=admin), "upload 2 again")
    u3, _ = wait_for(http, admin, up["id"], "the repeated upload")
    print(f"5. The same file again: saved {u3['accepted']}, repeats {u3['duplicates']:,}, rejected {u3['rejected']}; "
          f"flagged as the same file as upload {u3['same_file_as']}; scoring {u3['scoring_status']}.")
    if u3["accepted"] != 0 or u3["same_file_as"] != u2["id"]:
        fail("a repeated file must add nothing and be recognised.")

    # ---- 6. users, history, alerts
    users = pd.read_csv(users_path, dtype=str).fillna("")
    ubytes = users[["user_id", "role", "department", "group"]].to_csv(index=False).encode()
    uu = need(http.post("/uploads/users", files={"file": ("users.csv", ubytes, "text/csv")}, headers=admin), "users upload")
    print(f"6. Users file: {uu['summary']['created']} created, {uu['summary']['updated']} updated.")
    hist = need(http.get("/uploads", headers=admin), "history")
    print(f"   Upload history ({hist['total']} entries, newest first):")
    for h in hist["items"]:
        print(f"      #{h['id']:<3}{h['kind']:<7}{h['filename']:<14}{h['status']:<8}saved {h['accepted']:>8,}  repeats {h['duplicates']:>8,}  "
              f"rejected {h['rejected']:>3}  scoring {h['scoring_status']}")
    run = need(http.post("/scoring/run", params={"alert_days": 200}, headers=admin), "a final scoring run with all alerts")
    page = need(http.get("/alerts", params={"limit": 200}, headers=admin), "alerts")
    insiders = set(users.loc[users["is_insider"].str.lower() == "true", "user_id"]) if "is_insider" in users else set()
    alerted = {x["user_id"] for x in need(http.get("/alerts", params={"status": "all", "limit": 200}, headers=admin), "alerts")["items"]}
    print(f"   Alerts open: {page['total']}. Answer key (read only now): {len(insiders & alerted)} of {len(insiders)} attacked accounts "
          f"are among the alerts.")
    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump({"org": DEMO_ORG, "history_rows": int(len(history)), "recent_rows": int(len(recent)),
                   "upload1": {"id": u1["id"], "accepted": u1["accepted"], "seconds": round(secs1, 1)},
                   "rerun": not u1["accepted"],
                   "upload2": {"id": u2["id"], "accepted": u2["accepted"], "rejected": u2["rejected"],
                               "upload_to_scored_seconds": round(upload_to_alert, 1)},
                   "upload3": {"id": u3["id"], "accepted": u3["accepted"], "duplicates": u3["duplicates"]},
                   "alerts_open": page["total"], "insiders": len(insiders), "insiders_found": len(insiders & alerted),
                   "final_run_alerts": run["alerts_created"] + run["alerts_updated"]}, f, indent=1)
    print(f"\nDemo admin (to try the API at {a.url}/docs):  {DEMO_ADMIN}   password: {admin_password}")
    print("Next: python scripts/phase6b/step2_phase6b_check.py")


if __name__ == "__main__":
    main()
