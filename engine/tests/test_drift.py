import json

import numpy as np
import pandas as pd
import pytest

from engine.baseline.profile import DriftConfig, row_starts, window_stats
from engine.drift.rules import RULE_FEATURES, fit_limits, rule_scores
from engine.drift.scoring import score_users
from engine.evaluation.metrics import average_precision, evaluate_detector, roc_auc
from engine.features.catalog import BEHAVIOUR_FEATURES, FEATURE_NAMES, ID_COLUMNS


def make_features(n_users=20, n_days=120, groups=("G1",), seed=0, org="o1"):
    """A calm synthetic organisation: Poisson counts, every day active. Returns a Phase 2 shaped table."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2010-01-04", periods=n_days).strftime("%Y-%m-%d")
    rows = []
    for i in range(n_users):
        u = f"U{i:02d}"
        g = groups[i % len(groups)]
        base = pd.DataFrame({"org_id": org, "user_id": u, "date": dates, "group": g})
        for f in FEATURE_NAMES:
            base[f] = 0.0
        base["file_copy_count"] = rng.poisson(2, n_days)
        base["web_count"] = rng.normal(20, 3, n_days).round().clip(0)
        base["email_count"] = rng.poisson(5, n_days)
        base["total_events"] = base["file_copy_count"] + base["web_count"] + base["email_count"] + 1
        base["active"] = 1
        base["user_day_index"] = np.arange(n_days)
        rows.append(base)
    return pd.concat(rows, ignore_index=True)[ID_COLUMNS + FEATURE_NAMES]


def sc(df, **kw):
    return score_users(df, DriftConfig(**kw))


def at(s, user, i):
    r = s[(s["user_id"] == user)].reset_index(drop=True)
    return r.iloc[i]


def test_window_stats_match_a_plain_loop():
    rng = np.random.default_rng(3)
    X = rng.normal(5, 2, (50, 3))
    X[rng.random(X.shape) < 0.2] = np.nan
    users = np.array([0] * 20 + [1] * 30)
    start = row_starts(users)
    for window, lag in ((7, 1), (5, 0), (10, 4)):
        mean, sd, n = window_stats(X, start, window, lag)
        for i in range(len(X)):
            lo, hi = max(i - lag - window + 1, start[i]), i - lag
            seg = X[lo:hi + 1] if hi >= start[i] else X[0:0]
            for j in range(3):
                v = seg[:, j][~np.isnan(seg[:, j])]
                assert n[i, j] == len(v)
                if len(v):
                    assert mean[i, j] == pytest.approx(v.mean())
                if len(v) > 1:
                    assert sd[i, j] == pytest.approx(v.std(ddof=1))


def test_windows_never_cross_users():
    X = np.arange(10, dtype=float).reshape(-1, 1)
    users = np.array([0] * 5 + [1] * 5)
    mean, _, n = window_stats(X, row_starts(users), window=100, lag=1)
    assert n[5, 0] == 0 and np.isnan(mean[5, 0])          # first day of user 1 has no history
    assert mean[6, 0] == 5.0                               # only user 1's own first day


def test_no_look_ahead():
    f = make_features(n_users=12, n_days=100)
    full = sc(f)
    cut = f[f["date"] <= f["date"].unique()[69]]
    part = sc(cut)
    m = part.merge(full, on=["org_id", "user_id", "date"], suffixes=("_p", "_f"))
    assert len(m) == len(part) > 0
    for c in ("spike_raw", "drift_raw", "score_raw", "spike_raw_np", "drift_raw_np", "score_raw_np"):
        np.testing.assert_allclose(m[c + "_p"], m[c + "_f"], equal_nan=True, err_msg=c)


def test_future_values_do_not_change_past_scores():
    f = make_features(n_users=8, n_days=100)
    base = sc(f)
    g = f.copy()
    g.loc[g["date"] > g["date"].unique()[60], "file_copy_count"] += 500  # wild future
    after = sc(g)
    k = ["org_id", "user_id", "date"]
    m = base.merge(after, on=k, suffixes=("_a", "_b"))
    past = m[m["date"] <= f["date"].unique()[60]]
    np.testing.assert_allclose(past["score_raw_np_a"], past["score_raw_np_b"], equal_nan=True)


def test_warm_up_is_not_scored_and_risk_is_0_to_100():
    s = sc(make_features(n_users=6, n_days=60))
    first = s[s["date"] == "2010-01-04"]
    assert (first["scored"] == 0).all() and first["risk"].isna().all()
    scored = s[s["scored"] == 1]
    assert scored["risk"].between(0, 100).all() and scored["risk"].max() == pytest.approx(100.0)
    assert scored["score_raw"].notna().all()


def test_one_big_day_is_a_spike():
    f = make_features(n_users=15, n_days=80)
    mask = (f["user_id"] == "U03") & (f["date"] == f["date"].unique()[60])
    f.loc[mask, "file_copy_count"] = 40
    s = sc(f)
    day = s[(s["user_id"] == "U03") & (s["date"] == f["date"].unique()[60])].iloc[0]
    normal = s[(s["scored"] == 1) & (s["user_id"] != "U03")]["spike_raw"]
    assert day["spike_raw"] > normal.quantile(0.99)
    assert day["risk"] >= 99
    factors = json.loads(day["top_factors"])
    assert factors[0]["feature"] == "file_copy_count" and factors[0]["group"] == "File copying"
    assert factors[0]["value"] == 40 and 1.0 < factors[0]["baseline"] < 3.5


def test_slow_drift_is_caught_by_drift_but_the_short_baseline_absorbs_it():
    f = make_features(n_users=15, n_days=200, seed=5)
    u = f["user_id"] == "U07"
    d = f.loc[u, "date"].unique()
    ramp = np.r_[np.zeros(100), np.linspace(0, 25, 40), np.full(60, 25.0)]       # slow rise, then a new normal
    f.loc[u, "email_count"] = f.loc[u, "email_count"].to_numpy() + ramp.round()
    f["total_events"] = f["file_copy_count"] + f["web_count"] + f["email_count"] + 1
    s = sc(f)
    days = list(f["date"].unique())
    me = s[s["user_id"] == "U07"].set_index("date")
    others = s[s["user_id"] != "U07"]
    assert me["drift_raw"].max() > 2.5 * others["drift_raw"].max()      # the drifting user stands out clearly
    d150 = me.loc[days[150]]                                             # 10 days after the change levelled off
    assert d150["drift_raw"] > 2.5                                       # still flagged by the long reference
    assert d150["spike_raw"] < 1.5                                       # while the short baseline has absorbed it
    assert me.loc[days[199], "drift_raw"] < 0.5 * me["drift_raw"].max()  # by design it becomes the new normal later


def test_hours_direction_and_distinct_families():
    from engine.drift.scoring import feature_scores
    feats = ["first_logon_hour", "last_logoff_hour", "active_span_hours", "file_copy_count"]
    Z = np.array([[-5.0, -5.0, -5.0, -5.0], [5.0, 5.0, 5.0, 5.0], [np.nan] * 4])
    S = feature_scores(Z, feats, cap=10)
    assert S[0].tolist() == [5.0, 0.0, 0.0, 0.0]      # earlier first logon counts; shorter or earlier-ending days do not
    assert S[1].tolist() == [5.0, 5.0, 5.0, 5.0]
    assert S[2].tolist() == [0.0] * 4                 # missing is not a deviation
    f = make_features(n_users=15, n_days=80)
    m = (f["user_id"] == "U03") & (f["date"] == f["date"].unique()[60])
    f.loc[m, ["file_copy_count", "total_events"]] = [40, 80]
    day = sc(f)
    day = day[(day["user_id"] == "U03") & (day["date"] == f["date"].unique()[60])].iloc[0]
    groups = [x["group"] for x in json.loads(day["top_factors"])]
    assert len(groups) == len(set(groups))            # one line per family, never two overlapping counters


def test_a_group_wide_shift_is_cancelled_by_peers_but_one_deviant_is_not():
    f = make_features(n_users=20, n_days=100, groups=("G1", "G2"))
    days = f["date"].unique()
    shift_day, solo_day = days[70], days[85]
    g1 = f["group"] == "G1"
    f.loc[g1 & (f["date"] == shift_day), "file_copy_count"] = 30            # everyone in G1 at once (exam week)
    f.loc[(f["user_id"] == "U00") & (f["date"] == solo_day), "file_copy_count"] = 30  # one user alone
    s = sc(f)
    shift = s[(s["date"] == shift_day) & s["user_id"].isin(f.loc[g1, "user_id"])]
    assert shift["spike_raw_np"].median() > 5
    assert shift["spike_raw"].median() < 0.35 * shift["spike_raw_np"].median()
    solo = s[(s["date"] == solo_day) & (s["user_id"] == "U00")].iloc[0]
    assert solo["spike_raw"] > 0.8 * solo["spike_raw_np"]                      # peers did nothing, nothing is cancelled


def test_small_group_falls_back_to_the_organisation():
    f = make_features(n_users=20, n_days=100, groups=("BIG", "BIG", "BIG", "BIG", "BIG", "BIG", "BIG", "BIG", "tiny", "tiny"))
    shift_day = f["date"].unique()[70]
    f.loc[f["date"] == shift_day, "file_copy_count"] = 30                      # whole organisation shifts
    s = sc(f)
    day = s[s["date"] == shift_day]
    assert day["spike_raw"].median() < 0.35 * day["spike_raw_np"].median()


def test_use_peer_false_changes_the_risk_basis():
    f = make_features(n_users=12, n_days=90)
    a, b = sc(f, use_peer=True), sc(f, use_peer=False)
    assert not np.allclose(a["risk"].fillna(-1), b["risk"].fillna(-1))
    np.testing.assert_allclose(a["score_raw_np"], b["score_raw_np"], equal_nan=True)


def test_inactive_days_are_not_scored_or_returned():
    f = make_features(n_users=6, n_days=60)
    f.loc[f["date"] == f["date"].unique()[30], ["active"]] = 0
    s = sc(f)
    assert f["date"].unique()[30] not in set(s["date"])
    assert set(s.columns) >= {"risk", "signal", "top_factors", "spike_raw_np", "drift_raw_np"}


def test_empty_input():
    f = make_features(n_users=3, n_days=10)
    f["active"] = 0
    assert len(sc(f)) == 0


# ---------------------------------------------------------------- metrics
def test_roc_auc_and_ap_hand_checked():
    s, y = [0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]
    assert roc_auc(s, y) == pytest.approx(0.75)
    assert average_precision(s, y) == pytest.approx(0.8333333, abs=1e-6)
    assert roc_auc([1, 1, 1, 1], [0, 1, 0, 1]) == pytest.approx(0.5)
    assert average_precision([1, 1, 1, 1], [0, 1, 0, 1]) == pytest.approx(0.5)
    assert np.isnan(roc_auc([1, 2], [1, 1]))


def test_evaluate_detector_by_hand():
    dates = pd.date_range("2010-03-01", periods=10).strftime("%Y-%m-%d")
    ins = pd.DataFrame({"user_id": "I", "date": dates, "is_insider": 1, "in_window": [0] * 3 + [1] * 5 + [0] * 2,
                        "s": [1, 1, 1, 1, 1, 9, 1, 1, 1, 1]})
    nor = pd.DataFrame({"user_id": "N", "date": dates, "is_insider": 0, "in_window": 0,
                        "s": [1, 1, 1, 1, 1, 1, 1, 1, 1, 8]})
    df = pd.concat([ins, nor])
    windows = pd.DataFrame({"user_id": ["I"], "window_start": [dates[3]]})
    r = evaluate_detector(df, "s", budget=0.1, windows=windows)        # top 2 of 20 days alert
    assert r["alert_days"] == 2 and r["detected"] == 1 and r["detection_rate"] == 1.0
    assert r["delays"] == [2]                                         # window starts day 3, first alert day 5
    assert r["precision_of_alert_days"] == pytest.approx(0.5)
    assert r["false_alert_days_per_normal_user_per_30_active_days"] == pytest.approx(1 / 10 * 30)


def test_fixed_rules_use_one_limit_for_everyone():
    f = make_features(n_users=15, n_days=60)
    lim = fit_limits(f)
    assert lim["file_copy_count"] >= 1.0 and lim["email_size_mb"] >= 1.0 and lim["offhours_event_share"] >= 0.5
    assert set(lim) == set(RULE_FEATURES)
    f.loc[(f["user_id"] == "U01") & (f["date"] == f["date"].unique()[40]), "file_copy_count"] = 200
    r = rule_scores(f, lim)
    hit = r[(r["user_id"] == "U01") & (r["date"] == f["date"].unique()[40])].iloc[0]
    assert hit["rule_score"] > 1 and "file_copy_count" in hit["rule_features"]
    assert (r["rule_score"] > 1).mean() < 0.1


def test_fixed_rule_detector_only_alerts_when_the_limit_is_exceeded():
    dates = pd.date_range("2010-03-01", periods=10).strftime("%Y-%m-%d")
    ins = pd.DataFrame({"user_id": "I", "date": dates, "is_insider": 1, "in_window": [0] * 5 + [1] * 5,
                        "s": [1.0] * 8 + [3.0, 1.0]})           # 1.0 = "right at the limit" on almost every day
    nor = pd.DataFrame({"user_id": "N", "date": dates, "is_insider": 0, "in_window": 0, "s": [1.0] * 10})
    df = pd.concat([ins, nor])
    windows = pd.DataFrame({"user_id": ["I"], "window_start": [dates[5]]})
    plain = evaluate_detector(df, "s", 0.1, windows)                 # tie at the threshold: everything would alert
    assert plain["alert_days"] == 20
    ruled = evaluate_detector(df, "s", 0.1, windows, floor=1.0)
    assert ruled["alert_days"] == 1 and ruled["detected"] == 1 and ruled["delays"] == [3]
