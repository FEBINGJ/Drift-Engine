"""Step 5 - look at the data: 4 charts, a summary and a short report in outputs/phase1/.

    python scripts/phase1/step5_eda.py

Reads the event files from steps 3 and 4 in chunks (only a few columns), so it stays light on memory.
Uses events_http.csv.gz if step 4 has been done; works without it.
"""
import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from _common import event_file, fail, guarded, paths  # noqa: E402

SOURCES = ["logon", "device", "file", "email", "http"]
COLORS = {"logon": "#2f6fdb", "device": "#e08a1e", "file": "#2a9d6f", "email": "#8a5cd0", "http": "#888888"}


def aggregate(path, chunksize=1_000_000):
    """Per (user, day, event_type) counts, and logon counts per (user, hour)."""
    days, hours = [], []
    for ch in pd.read_csv(path, usecols=["user_id", "timestamp", "event_type"], dtype=str, chunksize=chunksize):
        ts = pd.to_datetime(ch["timestamp"], utc=True)
        ch = ch.assign(day=ts.dt.strftime("%Y-%m-%d"))
        days.append(ch.groupby(["user_id", "day", "event_type"]).size().rename("n").reset_index())
        lg = ch[ch["event_type"] == "logon"]
        if len(lg):
            hours.append(lg.assign(hour=ts[lg.index].dt.hour).groupby(["user_id", "hour"]).size().rename("n").reset_index())
    d = pd.concat(days).groupby(["user_id", "day", "event_type"], as_index=False)["n"].sum() if days else None
    h = pd.concat(hours).groupby(["user_id", "hour"], as_index=False)["n"].sum() if hours else None
    return d, h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    p = paths(a.root)
    if not os.path.isfile(p["users"]):
        fail("data/processed/users.csv not found. Run steps 2 and 3 first.")
    users = pd.read_csv(p["users"], dtype=str)
    users["is_insider"] = users["is_insider"].astype(str).str.lower() == "true"
    os.makedirs(p["out"], exist_ok=True)

    day_parts, hour_parts, used = [], [], []
    for src in SOURCES:
        f = event_file(p, src)
        if not os.path.isfile(f):
            continue
        print(f"reading {os.path.basename(f)} ...", flush=True)
        d, h = aggregate(f)
        if d is not None:
            d["source"] = src
            day_parts.append(d)
            used.append(src)
        if h is not None:
            hour_parts.append(h)
    if not day_parts:
        fail("no event files found. Run step 3 first.")
    daily = pd.concat(day_parts, ignore_index=True)
    daily["date"] = pd.to_datetime(daily["day"])
    hours = pd.concat(hour_parts).groupby(["user_id", "hour"], as_index=False)["n"].sum() if hour_parts else None

    # --- user-day table (also the input for Phase 2 features)
    wide = daily.pivot_table(index=["user_id", "day"], columns="event_type", values="n", aggfunc="sum", fill_value=0)
    wide = wide.reset_index().merge(users[["user_id", "org_id", "is_insider"]], on="user_id", how="left")
    wide.to_csv(os.path.join(p["out"], "user_day_counts.csv.gz"), index=False, compression="gzip")

    ins_ids = set(users.loc[users["is_insider"], "user_id"])
    span_days = int((daily["date"].max() - daily["date"].min()).days) + 1

    # --- chart 1: events per day by source
    fig, ax = plt.subplots(figsize=(10, 4.2))
    for src in used:
        s = daily[daily["source"] == src].groupby("date")["n"].sum()
        ax.plot(s.index, s.values, label=src, color=COLORS[src], lw=1.2)
    ax.set_yscale("log")
    ax.set_title("Events per day by source (chosen users)")
    ax.set_ylabel("events (log scale)")
    ax.legend(ncol=len(used), frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "1_events_per_day.png"), dpi=130)
    plt.close(fig)

    # --- chart 2: logon hour profile, insider vs normal
    fig, ax = plt.subplots(figsize=(8, 4))
    if hours is not None and len(hours):
        hh = hours.assign(ins=hours["user_id"].isin(ins_ids))
        for flag, name, col in ((False, "normal users", "#2f6fdb"), (True, "insiders", "#d6453d")):
            g = hh[hh["ins"] == flag].groupby("hour")["n"].sum().reindex(range(24), fill_value=0)
            if g.sum() > 0:
                ax.plot(range(24), g.values / g.sum() * 100, marker="o", ms=3, label=name, color=col)
    ax.set_xlabel("hour of day")
    ax.set_ylabel("% of logons")
    ax.set_title("When do people log on?")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "2_logon_hours.png"), dpi=130)
    plt.close(fig)

    # --- chart 3: insider activity inside vs outside the insider window
    cols = [c for c in ("device_connect", "file_copy") if c in wide.columns]
    wide["day_dt"] = pd.to_datetime(wide["day"])
    wide["act"] = wide[cols].sum(axis=1) if cols else 0
    ratios = []
    for _, u in users[users["is_insider"]].iterrows():
        s, e = pd.to_datetime(u["insider_start"], utc=True), pd.to_datetime(u["insider_end"], utc=True)
        if pd.isna(s) or pd.isna(e):
            continue
        s, e = s.tz_localize(None).normalize(), e.tz_localize(None).normalize()
        w = wide[wide["user_id"] == u["user_id"]]
        inside = w.loc[(w["day_dt"] >= s) & (w["day_dt"] <= e), "act"].sum() / max((e - s).days + 1, 1)
        outside = w.loc[(w["day_dt"] < s) | (w["day_dt"] > e), "act"].sum() / max(span_days - ((e - s).days + 1), 1)
        ratios.append({"user_id": u["user_id"], "inside_per_day": inside, "outside_per_day": outside,
                       "ratio": inside / outside if outside > 0 else np.nan})
    rdf = pd.DataFrame(ratios)
    fig, ax = plt.subplots(figsize=(8, 4))
    if len(rdf):
        r = rdf["ratio"].replace([np.inf], np.nan).dropna()
        ax.hist(r.clip(upper=10), bins=20, color="#d6453d")
        ax.axvline(1, color="#333", ls="--", lw=1)
        ax.set_xlabel("activity per day inside the insider window / outside it (capped at 10)")
        ax.set_ylabel("insiders")
        ax.set_title("Do insiders really change? (device connects + file copies)")
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "3_insider_window.png"), dpi=130)
    plt.close(fig)

    # --- chart 4: users and insiders per org
    g = users.groupby("org_id").agg(users=("user_id", "size"), insiders=("is_insider", "sum"))
    fig, ax = plt.subplots(figsize=(6, 4))
    x = np.arange(len(g))
    ax.bar(x - 0.2, g["users"], 0.4, label="users", color="#2f6fdb")
    ax.bar(x + 0.2, g["insiders"], 0.4, label="insiders", color="#d6453d")
    ax.set_xticks(x)
    ax.set_xticklabels(g.index)
    ax.set_title("Users and insiders per organisation")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(p["out"], "4_users_per_org.png"), dpi=130)
    plt.close(fig)

    # --- summary
    totals = daily.groupby("source")["n"].sum().to_dict()
    active = daily.groupby("user_id")["day"].nunique()
    summary = {
        "sources_used": used,
        "events_by_source": {k: int(v) for k, v in totals.items()},
        "date_range": [str(daily["date"].min().date()), str(daily["date"].max().date())],
        "users": int(len(users)), "insiders": int(users["is_insider"].sum()),
        "users_with_events": int(active.size),
        "median_active_days_per_user": float(active.median()),
        "insiders_measured": int(len(rdf)),
        "insiders_more_active_in_window": int((rdf["ratio"] > 1).sum()) if len(rdf) else 0,
        "median_window_ratio": float(rdf["ratio"].replace([np.inf], np.nan).median()) if len(rdf) else None,
        "http_included": "http" in used,
    }
    with open(os.path.join(p["out"], "eda_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    lines = ["# Phase 1 data report", "",
             f"- Date range: {summary['date_range'][0]} to {summary['date_range'][1]}",
             f"- Users: {summary['users']} ({summary['insiders']} insiders) in {users['org_id'].nunique()} organisations",
             f"- Users with events: {summary['users_with_events']}; median active days per user: {summary['median_active_days_per_user']:.0f}",
             "- Events: " + ", ".join(f"{k} {v:,}" for k, v in totals.items()),
             f"- web visits (http) included: {summary['http_included']}",
             f"- Insiders measured: {summary['insiders_measured']}; more active inside their window: "
             f"{summary['insiders_more_active_in_window']}; median in/out ratio: {summary['median_window_ratio']}",
             "", "Charts: 1_events_per_day.png, 2_logon_hours.png, 3_insider_window.png, 4_users_per_org.png",
             "Table for Phase 2: user_day_counts.csv.gz (one row per user per active day)"]
    with open(os.path.join(p["out"], "eda_report.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nWrote files to {p['out']}")


if __name__ == "__main__":
    guarded(main)
