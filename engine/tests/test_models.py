"""Phase 4 tests: representations, time split, autoencoder, baselines, explanations.

torch / scikit-learn / xgboost tests are skipped (not failed) when the library is missing.
"""
import json

import numpy as np
import pandas as pd
import pytest

from engine.baseline.profile import DriftConfig
from engine.drift.scoring import score_users
from engine.evaluation.metrics import roc_auc
from engine.models.explain import family_errors, families_of, top_factors
from engine.models.representation import Column, RawScaler, build_frame
from engine.models.splits import TimeSplit, make_split
from engine.tests.test_drift import make_features

KEYS = ["org_id", "user_id", "date"]


def make_case(n_users=24, n_days=200, insiders=(0, 1, 2), start=150, seed=3):
    """Calm organisation; the insiders copy many files and browse much more from day `start` on."""
    f = make_features(n_users=n_users, n_days=n_days, groups=("G1", "G2"), seed=seed)
    f["user_day_index"] = f["user_day_index"].astype(int)
    lab = f[KEYS].copy()
    lab["is_insider"] = 0
    lab["in_window"] = 0
    dates = sorted(f["date"].unique())
    for k in insiders:
        u = f"U{k:02d}"
        m = (f["user_id"] == u) & (f["date"] >= dates[start])
        f.loc[m, "file_copy_count"] = f.loc[m, "file_copy_count"] + 25
        f.loc[m, "total_events"] = f.loc[m, "total_events"] + 25
        lab.loc[lab["user_id"] == u, "is_insider"] = 1
        lab.loc[(lab["user_id"] == u) & (lab["date"] >= dates[start]), "in_window"] = 1
    return f, lab


@pytest.fixture(scope="module")
def case():
    f, lab = make_case()
    frame = build_frame(f, DriftConfig())
    keys = frame.keys[frame.scored].reset_index(drop=True).merge(lab, on=KEYS, how="left")
    split = make_split(keys["date"], test_frac=0.3, val_frac=0.15)
    m = split.masks(keys["date"])
    return f, frame, keys, split, m


# ---------------------------------------------------------------- representation
def test_personal_is_between_0_and_1_and_has_both_signals(case):
    _, frame, _, _, _ = case
    for t in ("sqrt", "none"):
        P = frame.personal(t)[frame.scored]
        assert P.shape == (frame.scored.sum(), 2 * len(frame.features))
        assert np.isfinite(P).all() and P.min() >= 0 and P.max() <= 1
    assert len(frame.personal_columns()) == 2 * len(frame.features) == len(frame.raw_columns()) * 2
    with pytest.raises(ValueError):
        frame.personal("log")


def test_personal_matches_phase3_scoring(case):
    """Our per-feature numbers, grouped and combined the Phase 3 way, give the Phase 3 raw spike score."""
    f, frame, _, _, _ = case
    s3 = score_users(f, DriftConfig())
    assert (s3[KEYS].to_numpy() == frame.keys[KEYS].to_numpy()).all()  # same rows, same order
    from engine.drift.scoring import group_matrix, raw_score
    G, _ = group_matrix(frame.spike, frame.features, frame.profile.group_of)
    got = np.where(frame.scored, raw_score(G), np.nan)
    np.testing.assert_allclose(got, s3["spike_raw"].to_numpy(), equal_nan=True)


def test_personal_has_no_look_ahead():
    f, _ = make_case()
    full = build_frame(f, DriftConfig())
    cut_date = sorted(f["date"].unique())[120]
    part = build_frame(f[f["date"] <= cut_date], DriftConfig())
    m = part.keys.merge(full.keys.reset_index().rename(columns={"index": "i"}), on=KEYS)
    assert len(m) == part.n
    np.testing.assert_allclose(part.personal(), full.personal()[m["i"].to_numpy()], equal_nan=True)


def test_raw_scaler_uses_only_what_it_was_fitted_on():
    rng = np.random.default_rng(0)
    X = np.abs(rng.normal(5, 2, (500, 3)))
    kinds = {"a": "count", "b": "hour", "c": "ratio"}
    s = RawScaler(["a", "b", "c"], kinds).fit(X[:300])
    Z = s.transform(X[:300])
    assert abs(Z[:, 0].mean()) < 1e-9 and abs(Z[:, 0].std() - 1) < 1e-6   # standardised on train
    assert not np.allclose(s.transform(X[300:]).mean(axis=0), 0, atol=1e-9)  # other rows are NOT re-centred
    s2 = RawScaler.from_dict(json.loads(json.dumps(s.to_dict())))
    np.testing.assert_allclose(s2.transform(X), s.transform(X))
    with pytest.raises(RuntimeError):
        RawScaler(["a"], {}).transform(X[:, :1])


def test_raw_scaler_survives_constant_and_missing_columns():
    X = np.zeros((50, 2))
    X[:, 1] = np.nan
    s = RawScaler(["a", "b"], {"a": "count", "b": "hour"}).fit(X)
    Z = s.transform(np.array([[3.0, np.nan], [0.0, 5.0]]))
    assert np.isfinite(Z).all() and Z[0, 1] == 0.0
    assert abs(Z).max() <= 10


# ---------------------------------------------------------------- split
def test_time_split_is_chronological_and_disjoint(case):
    _, _, keys, split, m = case
    assert m["train"].any() and m["val"].any() and m["test"].any()
    assert (m["train"].astype(int) + m["val"].astype(int) + m["test"].astype(int) == 1).all()
    d = keys["date"].to_numpy()
    assert d[m["train"]].max() < d[m["val"]].min() and d[m["val"]].max() < d[m["test"]].min()
    assert split.cutoff == d[m["test"]].min()


def test_time_split_rejects_bad_input():
    with pytest.raises(ValueError):
        make_split(["2020-01-01"] * 5)
    with pytest.raises(ValueError):
        make_split([f"2020-01-{i:02d}" for i in range(1, 21)], test_frac=1.0)
    s = TimeSplit("2020-01-10", "2020-01-15")
    assert s.masks(["2020-01-09", "2020-01-10", "2020-01-15"])["test"].tolist() == [False, False, True]


# ---------------------------------------------------------------- autoencoder
torch = pytest.importorskip("torch")
from engine.models.autoencoder import AEConfig, Autoencoder  # noqa: E402

FAST = AEConfig(hidden=(16, 8), latent=4, epochs=40, patience=8, batch_size=128)


def blob(n=800, d=10, seed=0):
    rng = np.random.default_rng(seed)
    z = rng.normal(size=(n, 3))
    W = rng.normal(size=(3, d))
    return (z @ W * 0.3 + rng.normal(scale=0.05, size=(n, d))).astype(np.float32)


def test_autoencoder_learns_and_flags_outliers():
    X = blob()
    ae = Autoencoder(10, FAST)
    h = ae.fit(X[:600], X[600:])
    assert h["train"][-1] < 0.5 * h["train"][0]
    out = X[:50].copy()
    out[:, 4] += 5.0
    assert ae.score(out).mean() > 5 * ae.score(X[:50]).mean()
    assert ae.errors(X[:5]).shape == (5, 10)


def test_same_seed_same_model():
    X = blob()
    a, b = Autoencoder(10, FAST), Autoencoder(10, FAST)
    a.fit(X[:600], X[600:])
    b.fit(X[:600], X[600:])
    np.testing.assert_allclose(a.score(X), b.score(X), rtol=1e-5, atol=1e-8)
    c = Autoencoder(10, AEConfig(**{**FAST.to_dict(), "seed": 99, "hidden": (16, 8)}))
    c.fit(X[:600], X[600:])
    assert not np.allclose(a.score(X), c.score(X))


def test_parameters_roundtrip_for_federated_learning():
    X = blob()
    a = Autoencoder(10, FAST)
    a.fit(X[:600], X[600:], epochs=5)
    params = a.get_parameters()
    assert all(isinstance(p, np.ndarray) for p in params) and len(params) == 12  # 6 linear layers x (weight, bias)
    b = Autoencoder(10, AEConfig(**{**FAST.to_dict(), "seed": 5, "hidden": (16, 8)}))
    assert not np.allclose(b.score(X), a.score(X))
    b.set_parameters(params)
    np.testing.assert_allclose(b.score(X), a.score(X), rtol=1e-6)
    params[0] = params[0] + 1.0  # the exported copy is independent of the model
    np.testing.assert_allclose(b.score(X), a.score(X), rtol=1e-6)
    with pytest.raises(ValueError):
        b.set_parameters(params[:-1])
    bad = [p.copy() for p in params]
    bad[0] = bad[0][:, :3]
    with pytest.raises(ValueError):
        b.set_parameters(bad)


def test_local_training_can_start_from_global_weights():
    X = blob()
    g = Autoencoder(10, FAST)
    g.fit(X[:600], X[600:], epochs=20)
    local = Autoencoder(10, AEConfig(**{**FAST.to_dict(), "seed": 4, "hidden": (16, 8)}))
    h = local.fit(X[:300], epochs=1, init_params=g.get_parameters())
    assert h["epochs_run"] == 1
    # one local epoch from the global weights stays close to the global model; a fresh model is far away
    fresh = Autoencoder(10, FAST)
    assert np.abs(local.score(X) - g.score(X)).mean() < np.abs(fresh.score(X) - g.score(X)).mean()


def test_architecture_has_a_linear_summary_layer():
    net = Autoencoder(10, FAST).net
    kinds = [type(m).__name__ for m in net]
    assert kinds == ["Linear", "ReLU", "Linear", "ReLU", "Linear",       # encoder: 10 -> 16 -> 8 -> 4
                     "Linear", "ReLU", "Linear", "ReLU", "Linear"]       # decoder: 4 -> 8 -> 16 -> 10 (no ReLU on the summary)


def test_building_a_model_leaves_the_global_random_state_alone():
    torch.manual_seed(123)
    before = torch.rand(3)
    torch.manual_seed(123)
    Autoencoder(10, FAST)
    assert torch.equal(torch.rand(3), before)


def test_repeated_fit_calls_shuffle_differently():
    X = blob(300)
    a = Autoencoder(10, FAST)
    a.fit(X, epochs=1)
    p1 = a.get_parameters()
    b = Autoencoder(10, FAST)
    b.fit(X, epochs=1)
    b.fit(X, epochs=1)
    c = Autoencoder(10, FAST)
    c.set_parameters(p1)
    c._fits = 0
    c.fit(X, epochs=1)  # same batches as b's first call -> the second call of b differs from c replaying the first
    assert not np.allclose(b.get_parameters()[0], c.get_parameters()[0])


def test_early_stopping_keeps_the_best_epoch():
    Xtr = blob(200)
    Xva = (blob(200, seed=5) + 3).astype(np.float32)  # validation days unlike the training days: val loss only rises
    ae = Autoencoder(10, AEConfig(hidden=(16, 8), latent=4, epochs=60, patience=3, batch_size=64))
    h = ae.fit(Xtr, Xva)
    assert h["stopped_early"] and h["epochs_run"] < 60
    best = h["val"][h["best_epoch"]]
    now = float(((ae.reconstruct(Xva) - Xva) ** 2).mean())
    assert now == pytest.approx(best, rel=1e-4)  # the model was restored to its best epoch


def test_save_and_load(tmp_path):
    X = blob()
    a = Autoencoder(10, FAST)
    a.fit(X[:600], X[600:], epochs=5)
    path = str(tmp_path / "ae.pt")
    a.save(path)
    b = Autoencoder.load(path)
    np.testing.assert_allclose(a.score(X), b.score(X), rtol=1e-6)
    assert b.cfg.hidden == (16, 8)


def test_empty_training_data_is_an_error():
    with pytest.raises(ValueError):
        Autoencoder(10, FAST).fit(np.zeros((0, 10), dtype=np.float32))


# ---------------------------------------------------------------- explanations
def test_factors_point_at_the_family_that_broke():
    cols = [Column(f"{f}|spike", f, "spike", g) for f, g in
            (("a1", "A"), ("a2", "A"), ("b1", "B"), ("c1", "C"))]
    X = np.array([[0.1, 0.1, 0.9, 0.1]])
    recon = np.array([[0.1, 0.1, 0.1, 0.1]])
    out = json.loads(top_factors(X, recon, cols, [0])[0])
    assert out[0]["group"] == "B" and out[0]["feature"] == "b1" and out[0]["share"] == 1.0
    assert out[0]["value"] == 0.9 and out[0]["expected"] == 0.1
    assert json.loads(top_factors(X, X, cols, [0])[0]) == []  # a perfect rebuild explains nothing
    # a behaviour that was LOWER than the model expected is not a reason to flag the day (direction="above")
    low = np.array([[0.1, 0.1, 0.0, 0.1]])
    exp = np.array([[0.1, 0.1, 0.5, 0.1]])
    assert json.loads(top_factors(low, exp, cols, [0], direction="above")[0]) == []
    assert json.loads(top_factors(low, exp, cols, [0], direction="both")[0])[0]["group"] == "B"
    with pytest.raises(ValueError):
        top_factors(X, recon, cols, [0], direction="up")
    err = (recon - X) ** 2
    fe = family_errors(err, cols)
    assert families_of(cols) == ["A", "B", "C"] and fe.shape == (1, 3) and fe[0].sum() == pytest.approx(err.sum())


def test_shares_sum_to_at_most_one():
    rng = np.random.default_rng(0)
    cols = [Column(f"f{i}", f"f{i}", "", f"G{i % 4}") for i in range(12)]
    X, R = rng.random((20, 12)), rng.random((20, 12))
    for row in top_factors(X, R, cols, range(20), top=4, min_share=0.0):
        assert sum(i["share"] for i in json.loads(row)) <= 1.0 + 0.05


# ---------------------------------------------------------------- baselines
def test_isolation_forest_flags_outliers():
    pytest.importorskip("sklearn")
    from engine.models.baselines import fit_isolation_forest, isolation_scores
    X = blob()
    m = fit_isolation_forest(X, n_estimators=50)
    out = X[:50].copy()
    out[:, 2] += 6
    assert isolation_scores(m, out).mean() > isolation_scores(m, X[:50]).mean()
    with pytest.raises(ValueError):
        fit_isolation_forest(np.zeros((0, 3)))


def test_xgboost_needs_labels_and_uses_them():
    pytest.importorskip("xgboost")
    from engine.models.baselines import fit_xgboost, xgboost_scores
    rng = np.random.default_rng(0)
    X = rng.normal(size=(1500, 6))
    y = (X[:, 0] + X[:, 1] > 2.2).astype(int)
    assert y.sum() > 10
    with pytest.raises(ValueError):
        fit_xgboost(X, np.zeros(len(X), dtype=int))
    few = np.zeros(len(X), dtype=int)
    few[:3] = 1
    with pytest.raises(ValueError):  # three malicious days are not enough to learn from
        fit_xgboost(X, few)
    m, info = fit_xgboost(X[:1000], y[:1000])
    assert info["train_positives"] == int(y[:1000].sum()) and info["train_rows"] == 1000 and info["scale_pos_weight"] > 1
    assert roc_auc(xgboost_scores(m, X[1250:]), y[1250:]) > 0.9


# ---------------------------------------------------------------- end to end on a small organisation
def test_models_rank_future_insider_days_high(case):
    pytest.importorskip("sklearn")
    from engine.models.baselines import fit_isolation_forest, isolation_scores
    f, frame, keys, split, m = case
    P = frame.personal()[frame.scored]
    y = keys["in_window"].to_numpy()
    assert y[m["test"]].sum() > 0
    ae = Autoencoder(P.shape[1], AEConfig(hidden=(32, 16), latent=6, epochs=40, patience=8))
    ae.fit(P[m["train"]], P[m["val"]])
    auc_ae = roc_auc(ae.score(P[m["test"]]), y[m["test"]])
    iforest = fit_isolation_forest(P[m["train"]], n_estimators=100)
    auc_if = roc_auc(isolation_scores(iforest, P[m["test"]]), y[m["test"]])
    assert auc_ae > 0.9 and auc_if > 0.9
    # the explanation names the family that was really changed (file copying lives in "USB / devices" or "Files")
    cols = frame.personal_columns()
    rows = np.where(m["test"] & (y == 1))[0][:30]
    facs = [json.loads(x) for x in top_factors(P[rows], ae.reconstruct(P[rows]), cols, range(len(rows)))]
    hits = [any(i["feature"].startswith(("file_copy", "total_events")) for i in fs[:2]) for fs in facs if fs]
    assert np.mean(hits) > 0.7


# ---------------------------------------------------------------------------------------------- Phase 6c: org_model
def _org_frame(days=40, users=14, seed=0):
    """A small made-up frame: users with a steady daily pattern and one big spike on the last day of user 0."""
    import numpy as np
    import pandas as pd
    from engine.models.representation import Frame
    from engine.baseline.profile import DriftConfig
    from engine.features.profiles import get_profile
    prof = get_profile("cert")
    F = len(prof.behaviour)
    rng = np.random.default_rng(seed)
    n = users * days
    keys = pd.DataFrame({"org_id": "o", "user_id": np.repeat([f"u{i}" for i in range(users)], days),
                         "date": np.tile(pd.date_range("2026-01-01", periods=days).date, users)})
    keys["group"] = ""
    spike = np.clip(rng.gamma(1.0, 0.6, (n, F)), 0, 10)
    drift = np.clip(rng.gamma(1.0, 0.4, (n, F)), 0, 10)
    spike[days - 1, :] = 10.0
    scored = np.ones(n, dtype=bool)
    return Frame(keys, scored, np.zeros((n, F)), spike, drift, list(prof.behaviour), prof, DriftConfig())


def test_org_model_trains_saves_and_ranks_an_unusual_day():
    import numpy as np
    from engine.models.org_model import OrgModel, train_org_model
    from engine.models.autoencoder import AEConfig
    frame = _org_frame()
    m = train_org_model(frame, AEConfig(epochs=25, patience=5), min_user_days=100, min_users=5, min_days=10)
    assert m.n_inputs == 2 * len(frame.features) and m.stats["init"] == "scratch" and m.stats["val_days"] > 0
    assert m.stats["last_date"] == "2026-02-09" and m.stats["users"] == 14
    P = frame.personal("sqrt")
    err = m.errors(P)
    assert err[39] > np.quantile(err, 0.99)                          # the made-up spike is among the hardest to rebuild
    back = OrgModel.from_bytes(m.to_bytes())                         # arrays only, no pickle, and the same answers
    assert np.allclose(back.errors(P), err, atol=1e-6) and back.signature() == m.signature() and back.stats == m.stats
    assert OrgModel.signature_for(frame.features, m.n_inputs) == m.signature()
    assert OrgModel.signature_for(frame.features[:-1], m.n_inputs) != m.signature()


def test_org_model_refuses_a_history_that_is_too_small_and_says_why():
    import pytest
    from engine.models.org_model import NotEnoughHistory, train_org_model
    with pytest.raises(NotEnoughHistory) as e:
        train_org_model(_org_frame(days=8, users=4))
    msg = str(e.value)
    assert "32 scored user-days (need 500)" in msg and "4 users" in msg and "8 days" in msg


def test_org_model_time_split_validates_on_the_last_days():
    import numpy as np
    from engine.models.org_model import split_by_time
    dates = np.repeat(np.arange(30), 3)
    tr, va = split_by_time(dates, np.ones(90, bool), 0.2)
    assert dates[tr].max() < dates[va].min() and va.sum() == 18 and not (tr & va).any()


def test_org_model_can_start_from_a_federated_model_and_keeps_it_if_not_improved():
    import numpy as np
    from engine.models.autoencoder import AEConfig, Autoencoder
    from engine.models.org_model import train_org_model
    frame = _org_frame()
    P = frame.personal("sqrt").astype("float32")
    glob = Autoencoder(P.shape[1], AEConfig(epochs=15, patience=5))
    glob.fit(P[:400], P[400:])
    m = train_org_model(frame, init=glob, min_user_days=100, min_users=5, min_days=10)
    assert m.stats["init"] == "federated" and isinstance(m.stats["fine_tune_improved"], bool)
    wrong = Autoencoder(10, AEConfig(epochs=1))
    import pytest
    with pytest.raises(ValueError):
        train_org_model(frame, init=wrong, min_user_days=100, min_users=5, min_days=10)
