"""Step 1 - the model in the loop, over real HTTP, on a new organisation ("ws-model").

    (the server must be running:  python -m uvicorn backend.app.main:app --port 8000)
    python scripts/phase6c/step1_model_demo.py

The simulated Workspace events (Phase 3.5) are uploaded in three slices, the way an organisation's history builds up:
  A. the first ~25 days      -> scored with the drift score only; the model says how much more history it needs
  B. up to about the middle  -> the first scoring after this upload finds enough history and trains the model by itself
  C. the rest                -> scored by the blend of the drift score and the model
Then the days AFTER the model's training data (days it has never seen) are checked against the simulation's answer key:
how well drift score, model score and the blend rank the attacked days. THESE NUMBERS ARE FROM SIMULATED DATA ONLY. The
accuracy chapter uses CERT (Phase 9). The answer key is read only at the end, to measure; the system never sees it.
Safe to run again: it finds the model already there and only repeats the measurement.
"""
import argparse
import getpass
import io
import json
import os
import time

import httpx
import numpy as np
import pandas as pd

from _common import DEMO_ADMIN, DEMO_ORG, SUMMARY, fail, sim_dir

CUTS = (25, 63)          # calendar days from the first event: end of slice A, end of slice B


def need(resp, what, ok=(200, 201, 202)):
    if resp.status_code not in ok:
        fail(f"{what} failed (HTTP {resp.status_code}): {resp.text[:500]}")
    return resp.json()


def wait_for(http, headers, upload_id, what, timeout=900):
    t0 = time.time()
    while time.time() - t0 < timeout:
        u = need(http.get(f"/uploads/{upload_id}", headers=headers), f"reading upload {upload_id}")
        if u["status"] in ("done", "failed", "interrupted") and u["scoring_status"] in ("done", "error", "skipped", "none"):
            return u, time.time() - t0
        time.sleep(0.5)
    fail(f"{what} did not finish within {timeout} s.")


def auc(y, s):
    """Area under the ROC curve (rank form). y: bool array, s: scores."""
    s = pd.Series(s).rank().to_numpy()
    n1, n0 = int(y.sum()), int((~y).sum())
    if n1 == 0 or n0 == 0:
        return float("nan")
    return float((s[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def upload(http, admin, name, df):
    data = df.to_csv(index=False).encode()
    up = need(http.post("/uploads", files={"file": (name, data, "text/csv")}, headers=admin), f"upload {name}")
    u, secs = wait_for(http, admin, up["id"], name)
    if u["status"] != "done" or u["rejected"]:
        fail(f"{name} did not finish cleanly: {u.get('note')} (rejected {u['rejected']})")
    return u, secs


def last_run(http, admin):
    return need(http.get("/scoring/runs", params={"limit": 1}, headers=admin), "scoring runs")[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    d = sim_dir(a.root)
    paths = {k: os.path.join(d, v) for k, v in (("ev", "events_workspace.csv.gz"), ("users", "users.csv"),
                                                  ("labels", "user_day_labels.csv.gz"))}
    for p in paths.values():
        if not os.path.isfile(p):
            fail(f"{p} not found. Run the Phase 3.5 steps 1 and 2 first (they create the simulated Workspace data).")
    http = httpx.Client(base_url=a.url, timeout=900)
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
    r = http.post("/orgs", json={"org_id": DEMO_ORG, "name": "Model Demo (simulated Workspace export)", "profile": "workspace",
                                 "sensitivity": "medium"}, headers=owner)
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

    st = need(http.get("/model", headers=admin), "model status")
    rerun = st["in_use"] is not None
    ev = pd.read_csv(paths["ev"], dtype=str, keep_default_na=False).drop(columns=["org_id"], errors="ignore")
    users = pd.read_csv(paths["users"], dtype=str).fillna("")
    ts = pd.to_datetime(ev["timestamp"], utc=True, format="ISO8601")
    day0 = ts.min().normalize()
    day_no = ((ts - day0).dt.days).to_numpy()
    print(f"   {len(ev):,} simulated events, {users.shape[0]} users, {day0.date()} to {ts.max().date()} ({int(day_no.max()) + 1} days).")
    print(f"   Model settings: enabled {st['enabled']}, weight {st['weight']} (share of the model in the final risk), "
          f"needs {st['eligibility']['need_user_days']} scored user-days, {st['eligibility']['need_users']} users, "
          f"{st['eligibility']['need_days']} days.  PyTorch available: {st['torch_available']}")
    if not st["torch_available"]:
        fail("PyTorch is not installed in the server's Python (python -m pip install torch). Phase 5 needed it, so it should be there.")

    uu = need(http.post("/uploads/users", files={"file": ("users.csv", users[["user_id", "role", "department", "group"]]
                                                          .to_csv(index=False).encode(), "text/csv")}, headers=admin), "users upload")
    print(f"1. Users file: {uu['summary']['created']} created, {uu['summary']['updated']} updated.")

    if rerun:
        print("   (the model already exists from an earlier run: skipping the three uploads, only measuring again)")
    else:
        # ---- slice A
        a_df = ev[day_no < CUTS[0]]
        u, secs = upload(http, admin, "slice_a.csv", a_df)
        run = last_run(http, admin)
        st = need(http.get("/model", headers=admin), "model status")
        e = st["eligibility"]
        print(f"2. Slice A (first {CUTS[0]} days, {len(a_df):,} events): saved {u['accepted']:,} in {secs:.1f} s, scoring {u['scoring_status']}.")
        print(f"   Model: {'in use' if st['in_use'] else 'none yet'}. Scored history so far: {e['have_user_days']:,} user-days "
              f"(need {e['need_user_days']}), {e['have_users']} users (need {e['need_users']}), {e['have_days']} days (need {e['need_days']}).")
        print(f"   Run {run['id']} note: {run['note']}")
        if st["in_use"] or e["enough"]:
            fail("slice A should be too little history for a model; the thresholds have changed.")
        # ---- slice B
        b_df = ev[(day_no >= CUTS[0]) & (day_no < CUTS[1])]
        t0 = time.time()
        u, secs = upload(http, admin, "slice_b.csv", b_df)
        run = last_run(http, admin)
        st = need(http.get("/model", headers=admin), "model status")
        print(f"3. Slice B (days {CUTS[0]} to {CUTS[1] - 1}, {len(b_df):,} events): saved {u['accepted']:,}, upload-to-scored {time.time() - t0:.1f} s.")
        m = st["in_use"]
        if not m:
            fail(f"no model was trained after slice B. Run note: {run['note']}. Model attempts: {st['attempts'][:1]}")
        print(f"   The scoring run trained the model by itself: v{m['version']}, {m['init']} start, {m['train_days']:,} training days + "
              f"{m['val_days']:,} validation days, {m['users']} users, data {m['first_date']} to {m['last_date']}, "
              f"{m['epochs_run']} epochs, {m['seconds']} s, validation error {m['val_error']}.")
        print(f"   Run {run['id']} note: {run['note']}")
        # ---- slice C
        c_df = ev[day_no >= CUTS[1]]
        t0 = time.time()
        u, secs = upload(http, admin, "slice_c.csv", c_df)
        run = last_run(http, admin)
        print(f"4. Slice C (the remaining {int(day_no.max()) + 1 - CUTS[1]} days, {len(c_df):,} events): saved {u['accepted']:,}, "
              f"upload-to-scored {time.time() - t0:.1f} s; scored with model v{run['model_version']}.")
        if run["model_version"] != m["version"]:
            fail("slice C was not scored with the trained model.")

    # ---- measure
    st = need(http.get("/model", headers=admin), "model status")
    m = st["in_use"]
    last_trained = pd.Timestamp(m["last_date"])
    labels = pd.read_csv(paths["labels"], dtype={"user_id": str})
    labels["date"] = pd.to_datetime(labels["date"])
    rows = []
    for uid in users["user_id"]:
        s = need(http.get(f"/users/{uid}", params={"days": 365}, headers=admin), f"user {uid}")["risk_series"]
        rows += [{"user_id": uid, **p} for p in s if p["scored"] and p["drift_risk"] is not None]
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df = df.merge(labels[["user_id", "date", "in_window"]], on=["user_id", "date"], how="left").fillna({"in_window": 0})
    df["y"] = df["in_window"].astype(int) == 1
    test = df[(df["date"] > last_trained) & df["model_risk"].notna()]
    print(f"5. Answer key, read only now. Days the model never saw (after {last_trained.date()}): {len(test):,} scored user-days, "
          f"{int(test['y'].sum())} of them attacked.")
    if test["y"].sum() == 0:
        fail("no attacked days after the model's training data; the simulation or the cuts have changed.")
    table = {}
    print("   Ranking attacked days above normal ones (AUC, 1.0 is perfect, 0.5 is chance) - SIMULATED data:")
    for w in (0.0, 0.3, 0.5, 0.7, 1.0):
        comb = (1 - w) * test["drift_risk"] + w * test["model_risk"]
        table[w] = auc(test["y"].to_numpy(), comb.to_numpy())
        tag = {0.0: "  (drift score alone)", 0.7: "  (the default)", 1.0: "  (model alone)"}.get(w, "")
        print(f"      model weight {w:.1f}: AUC {table[w]:.3f}{tag}")
    print("   (for reference the final risk the system stored, at weight "
          f"{st['weight']}: AUC {auc(test['y'].to_numpy(), test['risk'].to_numpy()):.3f})")

    # ---- the weight is a real switch
    need(http.patch("/model", json={"weight": 0}, headers=admin), "changing the weight")
    run = need(http.post("/scoring/run", params={"alert_days": 1}, headers=admin), "scoring at weight 0")
    s0 = need(http.get(f"/users/{test.iloc[0]['user_id']}", params={"days": 365}, headers=admin), "user")["risk_series"]
    same = all(p["model_risk"] is None and abs(p["risk"] - p["drift_risk"]) < 0.01 for p in s0 if p["scored"])
    print(f"6. Weight set to 0 and scored again: the final risk equals the drift score for every scored day of a user: {same}; "
          f"run used model {run['model_version']}.")
    need(http.patch("/model", json={"weight": st["weight"]}, headers=admin), "restoring the weight")
    run = need(http.post("/scoring/run", params={"alert_days": 1}, headers=admin), "scoring at the original weight")
    print(f"   Weight back to {st['weight']} and scored again (run {run['id']}, model v{run['model_version']}).")
    if not same or run["model_version"] != m["version"]:
        fail("changing the weight did not behave as expected.")

    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    with open(SUMMARY, "w", encoding="utf-8") as f:
        json.dump({"org": DEMO_ORG, "rerun": rerun, "model_version": m["version"], "model_init": m["init"],
                   "train_days": m["train_days"], "val_days": m["val_days"], "model_last_date": m["last_date"],
                   "test_user_days": int(len(test)), "test_attacked": int(test["y"].sum()),
                   "auc_by_weight": {str(k): round(v, 4) for k, v in table.items()}, "data": "simulated"}, f, indent=1)
    print(f"\nDemo admin (to try the API at {a.url}/docs):  {DEMO_ADMIN}   password: {admin_password}")
    print("Next: python scripts/phase6c/step2_phase6c_check.py")


if __name__ == "__main__":
    main()
