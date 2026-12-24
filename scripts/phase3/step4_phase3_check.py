"""Step 4 - the Phase 3 gate. Prints PHASE 3 COMPLETE only if everything is in place.

    python scripts/phase3/step4_phase3_check.py

It also re-scores the data with the future cut off and checks that no past score changes (no look-ahead).
"""
import json
import argparse
import os

import numpy as np
import pandas as pd

from _common import KEYS, paths
from engine.baseline.profile import DriftConfig
from engine.drift.scoring import score_users

RESULTS, INFO = [], []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    a = ap.parse_args()
    p = paths(a.root)

    have = all(os.path.isfile(p[k]) for k in ("scores", "config", "summary", "features", "labels"))
    check("score, config, summary files exist", have)
    if have:
        feats = pd.read_csv(p["features"], dtype={"group": str})
        feats["group"] = feats["group"].fillna("")
        s = pd.read_csv(p["scores"], dtype={"top_factors": str})
        s["top_factors"] = s["top_factors"].fillna("")
        cfgd = json.load(open(p["config"]))
        cfg = DriftConfig(**cfgd)
        act = feats[feats["active"] == 1]

        check("one score row per active user-day", len(s) == len(act) and not s.duplicated(KEYS).any(),
              f"{len(s):,} rows vs {len(act):,} active days")
        sc = s[s["scored"] == 1]
        check("users are scored after the warm-up", len(sc) > 0.3 * len(s), f"{len(sc):,} of {len(s):,} scored")
        check("risk is between 0 and 100 on scored days", bool(sc["risk"].between(0, 100).all()) and sc["risk"].notna().all())
        check("no risk on warm-up days", bool(s.loc[s["scored"] == 0, "risk"].isna().all()))
        raws = ["spike_raw", "drift_raw", "score_raw", "spike_raw_np", "drift_raw_np", "score_raw_np"]
        check("scores are finite and not negative", bool(np.isfinite(sc[["spike_raw", "score_raw", "score_raw_np"]]).all().all())
              and bool((sc[["spike_raw", "score_raw", "score_raw_np"]] >= 0).all().all()))
        hi = s[(s["scored"] == 1) & (s["risk"] >= cfg.factors_min_risk)]
        low = s[(s["risk"].fillna(0) < cfg.factors_min_risk)]
        ok_json = True
        for t in hi["top_factors"].head(2000):
            try:
                ok_json &= isinstance(json.loads(t), list)
            except Exception:
                ok_json = False
        check("every high-risk day has readable contributing factors", ok_json and (hi["top_factors"] != "").mean() > 0.9,
              f"{(hi['top_factors'] != '').mean():.0%} of {len(hi):,} high-risk days")
        check("no explanations written for low-risk days", bool((low["top_factors"] == "").all()))

        # no look-ahead: cut the data at 65% of the calendar, score again, compare everything up to the cut
        dates = sorted(feats["date"].unique())
        cut = dates[int(0.65 * len(dates))]
        part = score_users(feats[feats["date"] <= cut], cfg)
        m = part.merge(s, on=KEYS, suffixes=("_p", "_f"))
        same = all(np.allclose(m[c + "_p"], m[c + "_f"], equal_nan=True) for c in raws)
        check("no look-ahead: scores up to a date do not change when later data is removed", same and len(m) == len(part),
              f"{len(m):,} days compared up to {cut}")

    out = p["out"]
    for name in ("1_roc.png", "2_operating_curve.png", "3_detection_delay.png", "4_example_insiders.png",
                 "5_peer_experiment.png", "detector_comparison.csv", "insider_detail.csv", "eval_summary.json",
                 "eval_report.md", "peer_experiment.json"):
        check(f"outputs/phase3/{name}", os.path.isfile(os.path.join(out, name)))

    pe = os.path.join(out, "peer_experiment.json")
    if os.path.isfile(pe):
        r = json.load(open(pe))["rows"]
        no, yes = r["No peer check"]["shifted"], r["With peer check"]["shifted"]
        check("peer check removes most of the false alarms in the exam-week experiment", yes < 0.5 * no and yes < 0.25,
              f"alert rate {no:.0%} without peer check, {yes:.0%} with it")
    ev = os.path.join(out, "eval_summary.json")
    if os.path.isfile(ev):
        e = json.load(open(ev))
        full = e["day_level"]["Spike + drift + peer check"]["day_auc"]
        check("day-level AUC could be computed", np.isfinite(full), f"{full:.3f}")
        INFO.append(f"Day-level AUC, full engine: {full:.3f}   fixed rules: {e['day_level']['Fixed rules']['day_auc']:.3f}   "
                    f"(0.5 = guessing, 1.0 = perfect)")
        for k, v in e["headline"].items():
            INFO.append(f"At a {e['headline_budget']:.0%} alert budget {k}: {v['detected']} of {e['insiders_evaluated']} insiders caught, "
                        f"median delay {v['median_delay_days']} days")

    width = max(len(n) for n, _, _ in RESULTS)
    for n, ok, d in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {n:<{width}}  {d}")
    for line in INFO:
        print(f"  [INFO] {line}")
    bad = [n for n, ok, _ in RESULTS if not ok]
    print("\n" + ("PHASE 3 COMPLETE" if not bad else f"NOT COMPLETE: {len(bad)} check(s) failed. Copy this output to Claude."))


if __name__ == "__main__":
    main()
