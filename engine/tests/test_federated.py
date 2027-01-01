"""Phase 5 tests: federated averaging with Flower, the privacy guard, fine-tuning, and the comparison helpers."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("torch")
flwr = pytest.importorskip("flwr")

from flwr.app import ArrayRecord, ConfigRecord, Message, MetricRecord, RecordDict  # noqa: E402

from engine.federated.client import OrgClient  # noqa: E402
from engine.federated.compare import org_percentile, relative_to_threshold, summarise, insider_windows  # noqa: E402
from engine.federated.personalise import fine_tune, validation_threshold  # noqa: E402
from engine.federated.simulation import LocalGrid, PrivacyViolation, run_federated  # noqa: E402
from engine.federated.strategy import make_strategy  # noqa: E402
from engine.models.autoencoder import AEConfig, Autoencoder  # noqa: E402

FAST = AEConfig(hidden=(16, 8), latent=4, epochs=30, patience=5, batch_size=128)


def blob(n, d=10, seed=0, shift=0.0):
    rng = np.random.default_rng(seed)
    z = rng.normal(size=(n, 3))
    W = np.random.default_rng(99).normal(size=(3, d))
    return (z @ W * 0.3 + rng.normal(scale=0.05, size=(n, d)) + shift).astype(np.float32)


def toy_handler(delta, n, extra=None, bad_shape=False):
    """A fake organisation: adds `delta` to every weight and reports `n` examples."""
    def h(msg):
        if msg.metadata.message_type == "train":
            arrays = [(a + delta).astype(np.float32) for a in msg.content["arrays"].to_numpy_ndarrays()]
            if bad_shape:
                arrays = arrays + [np.zeros(7, dtype=np.float32)]
            content = {"arrays": ArrayRecord(arrays), "metrics": MetricRecord({"num-examples": n, "train_loss": 1.0})}
            if extra:
                content.update(extra)
            return Message(content=RecordDict(content), reply_to=msg)
        return Message(content=RecordDict({"metrics": MetricRecord({"num-examples": n, "eval_loss": 1.0})}), reply_to=msg)
    return h


def run_toy(handlers, rounds=2):
    shapes = [(3,), (2, 2)]
    grid = LocalGrid(handlers, weight_shapes=shapes)
    strat = make_strategy(len(handlers))
    res = strat.start(grid, ArrayRecord([np.zeros(3, dtype=np.float32), np.zeros((2, 2), dtype=np.float32)]), num_rounds=rounds)
    return res, grid, strat


# ---------------------------------------------------------------- aggregation
def test_fedavg_is_a_weighted_average_by_number_of_days():
    res, _, strat = run_toy({1: toy_handler(1.0, 10), 2: toy_handler(2.0, 20), 3: toy_handler(3.0, 30)}, rounds=1)
    expect = (1 * 10 + 2 * 20 + 3 * 30) / 60
    np.testing.assert_allclose(res.arrays.to_numpy_ndarrays()[0], np.full(3, expect))
    np.testing.assert_allclose(strat.round_arrays[1].to_numpy_ndarrays()[1], np.full((2, 2), expect))


def test_every_round_is_remembered():
    _, _, strat = run_toy({1: toy_handler(1.0, 10), 2: toy_handler(1.0, 10)}, rounds=3)
    assert sorted(strat.round_arrays) == [1, 2, 3]
    np.testing.assert_allclose(strat.round_arrays[2].to_numpy_ndarrays()[0], np.full(3, 2.0))


# ---------------------------------------------------------------- privacy guard and log
def test_only_weights_and_numbers_travel_and_everything_is_logged():
    _, grid, _ = run_toy({1: toy_handler(1.0, 10), 2: toy_handler(1.0, 10)}, rounds=2)
    log = grid.comm_frame()
    assert set(log["records"]) <= {"arrays,config", "arrays,metrics", "metrics", "arrays"}
    assert set(log["direction"]) == {"down", "up"} and set(log["organisation"]) == {"node-1", "node-2"}
    tr = log[log["type"] == "train"]
    assert sorted(tr["round"].unique()) == [1, 2]  # the round number is read from Flower's config record
    assert (tr[tr["direction"] == "down"]["bytes"].to_numpy() == tr[tr["direction"] == "up"]["bytes"].to_numpy()).all()
    assert tr["bytes"].max() == (3 + 4) * 4


def test_guard_rejects_extra_records_wrong_shapes_and_unknown_metrics():
    rows = ArrayRecord([np.zeros((50, 3), dtype=np.float32)])
    with pytest.raises(PrivacyViolation):
        run_toy({1: toy_handler(1.0, 10, extra={"rows": rows}), 2: toy_handler(1.0, 10)})
    with pytest.raises(PrivacyViolation):
        run_toy({1: toy_handler(1.0, 10, bad_shape=True), 2: toy_handler(1.0, 10)})
    with pytest.raises(PrivacyViolation):
        run_toy({1: toy_handler(1.0, 10, extra={"metrics": MetricRecord({"num-examples": 5, "user_count": 3})}),
                 2: toy_handler(1.0, 10)})


def test_guard_rejects_hidden_bytes_wrong_dtype_bad_numbers_and_config_tampering():
    from flwr.app import Array
    good = np.zeros(3, dtype=np.float32)

    def with_arrays(arrs, metrics=None):
        def h(msg):
            if msg.metadata.message_type != "train":
                return toy_handler(1.0, 10)(msg)
            m = metrics or {"num-examples": 10, "train_loss": 1.0}
            return Message(content=RecordDict({"arrays": arrs(msg), "metrics": MetricRecord(m)}), reply_to=msg)
        return h

    ok2 = toy_handler(1.0, 10)

    def hidden(msg):  # trailing bytes after a valid float32 array
        a = Array(good)
        a.data = a.data + b"secret rows"
        b = Array(np.zeros((2, 2), dtype=np.float32))
        return ArrayRecord.__new__(ArrayRecord) if False else _record([a, b])

    def f64(msg):
        return _record([Array(np.zeros(3)), Array(np.zeros((2, 2)))])

    for bad in (with_arrays(hidden), with_arrays(f64)):
        with pytest.raises(PrivacyViolation):
            run_toy({1: bad, 2: ok2})
    for m in ({"num-examples": 10 ** 9, "train_loss": 1.0}, {"num-examples": -5, "train_loss": 1.0},
              {"num-examples": 10, "train_loss": float("nan")}, {"num-examples": 10, "train_loss": -1.0}):
        def ok_arrays(msg):
            return _record([Array(np.zeros(3, dtype=np.float32)), Array(np.zeros((2, 2), dtype=np.float32))])
        with pytest.raises(PrivacyViolation):
            run_toy({1: with_arrays(ok_arrays, m), 2: ok2})


def _record(arrays):
    rec = ArrayRecord()
    for i, a in enumerate(arrays):
        rec[str(i)] = a
    return rec


def test_one_organisation_cannot_change_what_another_receives():
    seen = []

    def tamper(msg):
        if msg.metadata.message_type == "train":
            try:
                msg.content["config"]["planted"] = 1
            except Exception:
                pass
        return toy_handler(1.0, 10)(msg)

    def spy(msg):
        if msg.metadata.message_type == "train":
            seen.append(dict(msg.content["config"]))
        return toy_handler(1.0, 10)(msg)

    run_toy({1: tamper, 2: spy}, rounds=1)
    assert seen and all("planted" not in c for c in seen)


def test_unequal_organisations_are_weighted_by_their_days_end_to_end():
    d = {"a": (blob(100, seed=1), blob(30, seed=2)), "b": (blob(500, seed=3), blob(30, seed=4)),
         "c": (blob(900, seed=5), blob(30, seed=6))}
    res = run_federated(d, FAST, rounds=1, local_epochs=2)
    init = Autoencoder(10, FAST).get_parameters()
    mine = []
    for o in sorted(d):  # replay what each organisation does in round 1 and average by days
        c = OrgClient(o, d[o][0], d[o][1], FAST, 2)
        c.model.fit(d[o][0], None, epochs=2, init_params=init)
        mine.append((c.model.get_parameters(), len(d[o][0])))
    total = sum(n for _, n in mine)
    manual = [sum(p[i] * n for p, n in mine) / total for i in range(len(init))]
    for a, b in zip(res.final_arrays, manual):
        np.testing.assert_allclose(a, b, rtol=1e-4, atol=1e-6)
    plain = [sum(p[i] for p, _ in mine) / 3 for i in range(len(init))]
    assert max(np.abs(a - b).max() for a, b in zip(res.final_arrays, plain)) > 1e-4  # not an unweighted average


# ---------------------------------------------------------------- the client
def test_client_returns_weights_of_the_global_shape_and_a_count_only():
    X = blob(300)
    c = OrgClient("o", X[:200], X[200:], FAST, local_epochs=1)
    g = Autoencoder(10, FAST).get_parameters()
    msg = Message(content=RecordDict({"arrays": ArrayRecord(g), "config": ConfigRecord({"local-epochs": 1})}),
                  dst_node_id=1, message_type="train", group_id="1")
    from flwr.app import Metadata
    import time
    msg = Message(content=msg.content, metadata=Metadata(run_id=0, message_id="x", src_node_id=0, dst_node_id=1,
                  reply_to_message_id="", group_id="1", created_at=time.time(), ttl=60.0, message_type="train"))
    reply = c(msg)
    assert [a.shape for a in reply.content["arrays"].to_numpy_ndarrays()] == [a.shape for a in g]
    assert dict(reply.content["metrics"])["num-examples"] == 200
    assert set(reply.content.keys()) == {"arrays", "metrics"}


# ---------------------------------------------------------------- end to end
def test_federated_training_beats_the_untrained_model_and_matches_pooled_data():
    parts = {o: blob(600, seed=s) for o, s in (("a", 1), ("b", 2), ("c", 3))}
    data = {o: (x[:450], x[450:]) for o, x in parts.items()}
    res = run_federated(data, FAST, rounds=12, local_epochs=10)
    h = res.history
    assert len(h) == 12 and h["eval_loss"].iloc[-1] < 0.5 * h["eval_loss"].iloc[0]
    assert res.best_round == int(h.loc[h["eval_loss"].idxmin(), "round"])
    assert res.n_params == sum(a.size for a in res.best_arrays)
    assert set(res.comm["organisation"]) == {"a", "b", "c"}
    # the federated model scores unseen data from each organisation about as well as a model trained on all data pooled
    fed = Autoencoder(10, FAST)
    fed.set_parameters(res.best_arrays)
    pooled = Autoencoder(10, FAST)
    pooled.fit(np.vstack([d[0] for d in data.values()]), np.vstack([d[1] for d in data.values()]))
    test = np.vstack([blob(300, seed=s + 10) for s in (1, 2, 3)])
    assert fed.score(test).mean() < 3 * pooled.score(test).mean() + 1e-3


def test_federated_needs_two_organisations_and_matching_columns():
    with pytest.raises(ValueError):
        run_federated({"a": (blob(100), blob(30))}, FAST, rounds=1)
    with pytest.raises(ValueError):
        run_federated({"a": (blob(100), blob(30)), "b": (blob(100, d=8), blob(30, d=8))}, FAST, rounds=1)


def test_every_organisation_needs_validation_days():
    with pytest.raises(ValueError, match="validation"):
        run_federated({"a": (blob(100), blob(30)), "b": (blob(100, seed=2), None)}, FAST, rounds=1)
    with pytest.raises(ValueError, match="validation"):
        fine_tune(Autoencoder(10, FAST).get_parameters(), blob(100), None, FAST)


def test_run_does_not_modify_the_organisations_data():
    X = blob(200)
    copy = X.copy()
    run_federated({"a": (X, blob(50, seed=9)), "b": (blob(200, seed=5), blob(50, seed=6))}, FAST, rounds=2, local_epochs=1)
    np.testing.assert_array_equal(X, copy)


# ---------------------------------------------------------------- fine-tuning and thresholds
def test_fine_tuning_never_leaves_an_organisation_worse_off_on_its_validation_days():
    g = Autoencoder(10, FAST)
    g.fit(blob(600, seed=1), blob(200, seed=2))
    own_tr, own_va = blob(400, seed=7, shift=0.5), blob(150, seed=8, shift=0.5)
    model, improved = fine_tune(g.get_parameters(), own_tr, own_va, FAST, epochs=10)
    assert model.errors(own_va).mean() <= g.errors(own_va).mean() + 1e-9
    assert improved  # data with a different centre: fine-tuning clearly helps
    # data the global model already fits perfectly: nothing to gain, global model may be kept but never worse
    m2, _ = fine_tune(g.get_parameters(), blob(300, seed=1), blob(100, seed=2), FAST, epochs=3)
    assert m2.errors(blob(100, seed=2)).mean() <= g.errors(blob(100, seed=2)).mean() * 1.05


def test_validation_threshold():
    s = np.arange(100.0)
    assert validation_threshold(s, 0.02) == pytest.approx(np.quantile(s, 0.98))
    assert validation_threshold(np.array([np.nan, 1.0, 2.0]), 0.5) == pytest.approx(1.5)
    with pytest.raises(ValueError):
        validation_threshold(np.array([np.nan]))


# ---------------------------------------------------------------- comparison helpers
def make_test_frame():
    rng = np.random.default_rng(0)
    rows = []
    for org in ("a", "b"):
        for u in range(15):
            for d in range(30):
                bad = (u == 0 and d >= 20)
                rows.append({"org_id": org, "user_id": f"{org}{u}", "date": f"2026-01-{d + 1:02d}",
                             "is_insider": int(u == 0), "in_window": int(bad),
                             "m_good": rng.random() + (3 if bad else 0) + (5 if org == "b" else 0),   # right ranking, different scale
                             "m_bad": rng.random()})
    return pd.DataFrame(rows)


def test_org_percentile_removes_scale_differences_between_organisations():
    df = make_test_frame()
    pct = org_percentile(df["m_good"].to_numpy(), df["org_id"].to_numpy())
    assert pct.min() > 0 and pct.max() == 100.0
    for o in ("a", "b"):
        assert pct[df["org_id"] == o].mean() == pytest.approx(50.0, abs=1.0)


def test_summarise_ranks_the_good_model_above_the_bad_one():
    df = make_test_frame()
    thr = {"good": {"a": 3.0, "b": 8.0}, "bad": {"a": 0.98, "b": 0.98}}
    out = summarise(df, {"good": "m_good", "bad": "m_bad"}, thr, budgets=(0.02, 0.05))
    g, b = out[out["regime"] == "good"], out[out["regime"] == "bad"]
    assert g["day_auc"].iloc[0] > 0.9 and b["day_auc"].iloc[0] < 0.7
    assert g[g["budget"] == 0.05]["detected"].iloc[0] == 2 and b[b["budget"] == 0.05]["detected"].iloc[0] < 2
    dep = g[g["view"].str.startswith("deployable")]
    assert len(dep) == 1 and dep["alert_rate"].iloc[0] < 0.2
    assert len(insider_windows(df)) == 2 and set(out["view"]) >= {"equal budget 2.0%", "equal budget 5.0%"}


def test_relative_threshold_uses_each_organisations_own_number():
    r = relative_to_threshold(np.array([2.0, 2.0]), np.array(["a", "b"]), {"a": 1.0, "b": 4.0})
    np.testing.assert_allclose(r, [2.0, 0.5])
