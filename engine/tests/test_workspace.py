"""Phase 3.5 tests: feature profiles, the Workspace adapter, the Workspace feature builder, the simulator, end to end."""
import json

import numpy as np
import pandas as pd
import pytest

from engine.adapters.workspace_adapter import (
    WorkspaceAdapter, item_key, parse_time, read_jsonl, users_from_directory,
)
from engine.baseline.profile import DriftConfig, floors
from engine.drift.rules import fit_limits, rule_scores
from engine.drift.scoring import score_users
from engine.evaluation.metrics import alert_threshold
from engine.features.builder import make_labels
from engine.features.catalog import FEATURE_NAMES, ID_COLUMNS, LABEL_COLUMNS
from engine.features.profiles import CERT, PROFILES, WORKSPACE, FeatureProfile, get_profile
from engine.features.workspace_builder import WorkspaceFeatureBuilder, get_builder
from engine.schema.event import EventType, validate_frame
from engine.tests.test_drift import make_features
from simulator.workspace_sim import DOMAIN, SimGeo, simulate, write_sim

OWN = "example.org"
NEW_TYPES = {"drive_view", "drive_download", "drive_edit", "drive_delete", "drive_share", "drive_copy", "oauth_grant"}


# ------------------------------------------------------------------ helpers
def item(app, name, params=(), actor="u1", email="a@example.org", ip="49.1.2.3", time="2026-01-05T04:00:00.000Z",
         qual="1", etype="x"):
    return {"id": {"time": time, "uniqueQualifier": qual, "applicationName": app, "customerId": "C1"},
            "actor": {"callerType": "USER", "email": email, "profileId": actor}, "ipAddress": ip, "ownerDomain": OWN,
            "events": [{"type": etype, "name": name, "parameters": [dict(p) for p in params]}]}


def P(name, value):
    if isinstance(value, bool):
        return {"name": name, "boolValue": value}
    if isinstance(value, list):
        return {"name": name, "multiValue": value}
    return {"name": name, "value": value}


def one(adapter, it):
    df = adapter.convert_items([it])
    assert len(df) == 1, df
    r = df.iloc[0]
    return r["event_type"], r["outcome"], json.loads(r["attributes"])


def adapter(**kw):
    return WorkspaceAdapter("o1", domains=[OWN], secret="s", **kw)


# ------------------------------------------------------------------ profiles and schema
def test_new_event_types_are_in_the_contract():
    assert NEW_TYPES <= {e.value for e in EventType}
    ok = pd.DataFrame({"org_id": ["o"], "user_id": ["u"], "timestamp": ["2026-01-01T00:00:00Z"], "event_type": ["drive_share"]})
    assert validate_frame(ok).iloc[0]["event_type"] == "drive_share"
    with pytest.raises(ValueError):
        validate_frame(ok.assign(event_type="drive_teleport"))


def test_cert_profile_is_the_old_catalogue_exactly():
    assert CERT.names == FEATURE_NAMES
    assert CERT.columns == ID_COLUMNS + FEATURE_NAMES
    assert get_profile() is CERT and get_profile("cert") is CERT and get_profile(WORKSPACE) is WORKSPACE
    assert set(PROFILES) == {"cert", "workspace"}


def test_profile_validation():
    with pytest.raises(ValueError):
        get_profile("nope")
    with pytest.raises(ValueError):
        FeatureProfile("bad", "", (("a", "G", "count", ""), ("a", "G", "count", "")))
    with pytest.raises(ValueError):
        FeatureProfile("bad", "", (("a", "G", "count", ""),), two_sided=frozenset({"zzz"}))


def test_workspace_profile_shape():
    assert len(set(WORKSPACE.names)) == len(WORKSPACE.names)
    assert {"total_events", "active", "first_logon_hour"} <= set(WORKSPACE.names)
    assert set(WORKSPACE.hour_features) == {"first_logon_hour", "last_activity_hour", "active_span_hours"}
    assert WORKSPACE.two_sided == {"first_logon_hour"}
    assert not (set(WORKSPACE.names) & set(LABEL_COLUMNS))
    assert set(WORKSPACE.kind_of.values()) <= {"context", "count", "rare", "hour", "ratio", "size"}


def test_rare_kind_has_a_smaller_variance_floor():
    fl = floors(["suspicious_login_count", "logon_count"], WORKSPACE.kind_of)
    assert fl[0] < fl[1] == 1.0


def test_default_scoring_is_still_cert():
    f = make_features(n_users=8, n_days=60)
    a = score_users(f, DriftConfig())
    b = score_users(f, DriftConfig(), profile="cert")
    pd.testing.assert_frame_equal(a, b)


# ------------------------------------------------------------------ adapter
def test_login_mapping():
    a = adapter()
    t, o, at = one(a, item("login", "login_success", [P("login_type", "google_password"), P("is_suspicious", False)]))
    assert (t, o) == ("logon", "success") and at == {"login_type": "google_password"}
    _, _, at = one(a, item("login", "login_success", [P("is_suspicious", True)]))
    assert at["suspicious"] == 1
    assert one(a, item("login", "login_failure"))[:2] == ("failed_logon", "failure")
    t, o, at = one(a, item("login", "suspicious_login"))
    assert (t, o, at["suspicious"]) == ("failed_logon", "failure", 1)
    assert one(a, item("login", "logout"))[0] == "logoff"
    assert one(a, item("login", "password_edit"))[0] == "password_change"
    assert a.convert_items([item("login", "2sv_disable")]).empty
    assert a.stats["skipped:login:2sv_disable"] == 1


def test_drive_mapping_and_hashing():
    a = adapter()
    for name, want in (("view", "drive_view"), ("download", "drive_download"), ("edit", "drive_edit"),
                       ("delete", "drive_delete"), ("trash", "drive_delete"), ("copy", "drive_copy")):
        t, _, at = one(a, item("drive", name, [P("doc_id", "DOC123"), P("doc_type", "pdf"), P("visibility", "private")]))
        assert t == want
        assert at["doc_hash"] and "DOC123" not in at["doc_hash"] and at["doc_type"] == "pdf"
    assert one(a, item("drive", "trash", [P("doc_id", "D")]))[2]["kind"] == "trash"
    assert a.convert_items([item("drive", "rename", [P("doc_id", "D")])]).empty  # not used in this version
    assert a.convert_items([item("calendar", "create_event")]).empty
    assert a.stats["skipped:app:calendar"] == 1


def test_document_hash_is_stable_keyed_and_per_document():
    h = lambda ad, doc: one(ad, item("drive", "view", [P("doc_id", doc)]))[2]["doc_hash"]  # noqa: E731
    assert h(adapter(), "A") == h(adapter(), "A")
    assert h(adapter(), "A") != h(adapter(), "B")
    assert h(adapter(), "A") != h(WorkspaceAdapter("o1", domains=[OWN], secret="other"), "A")


def test_share_classification():
    a = adapter()
    ext = lambda *p: one(a, item("drive", p[0], p[1:]))[2]["external"]  # noqa: E731
    assert ext("change_document_visibility", P("new_value", ["public_on_the_web"])) == 1
    assert ext("change_document_visibility", P("new_value", ["people_with_link"])) == 1
    assert ext("change_document_visibility", P("new_value", ["people_within_domain_with_link"])) == 0
    assert ext("change_user_access", P("target_user", "x@outside.example"), P("new_value", ["can_view"])) == 1
    assert ext("change_user_access", P("target_user", "y@" + OWN), P("new_value", ["can_view"])) == 0
    assert ext("change_user_access", P("target_user", "y@" + OWN), P("new_value", ["can_edit"]),
               P("visibility_change", "external")) == 1
    # made private, or access removed: not a share
    assert a.convert_items([item("drive", "change_document_visibility", [P("new_value", ["private"])])]).empty
    assert a.convert_items([item("drive", "change_user_access", [P("target_user", "x@o.example"),
                                                                 P("new_value", ["none"])])]).empty


def test_share_uses_owner_domain_when_domains_not_given():
    a = WorkspaceAdapter("o1", secret="s")
    it = item("drive", "change_user_access", [P("target_user", "x@outside.example"), P("new_value", ["can_view"])])
    assert one(a, it)[2]["external"] == 1


def test_oauth_grant():
    a = adapter()
    t, _, at = one(a, item("token", "authorize", [P("app_name", 'Evil "App"'),
                                                  P("scope", ["https://www.googleapis.com/auth/drive"])]))
    assert t == "oauth_grant" and at == {"app": "Evil App", "sensitive": 1}
    _, _, at = one(a, item("token", "authorize", [P("app_name", "Cal"), P("scope", "https://www.googleapis.com/auth/calendar.readonly")]))
    assert at["sensitive"] == 0
    _, _, at = one(a, item("token", "authorize", [P("app_name", "Admin"), P("scope", ["https://www.googleapis.com/auth/admin.directory.user"])]))
    assert at["sensitive"] == 1
    assert a.convert_items([item("token", "revoke", [P("app_name", "x")])]).empty


def test_privacy_nothing_personal_in_events():
    a = adapter()
    it = item("drive", "view", [P("doc_id", "SECRETID"), P("doc_title", "Layoff plan"), P("owner", "boss@example.org"),
                                P("target_user", "friend@outside.example")], email="alice@example.org", actor="777")
    df = a.convert_items([it])
    blob = df.to_csv()
    for bad in ("SECRETID", "Layoff plan", "boss@", "alice@", "friend@", "@"):
        assert bad not in blob, bad
    assert df.iloc[0]["user_id"] == "777"
    assert a.identity_map == {"777": "alice@example.org"}  # for the backend only


def test_user_id_falls_back_to_a_keyed_hash_of_the_email():
    a = adapter()
    it = item("login", "login_failure", actor="", email="Bob@Example.org")
    it["actor"].pop("profileId")
    uid = a.convert_items([it]).iloc[0]["user_id"]
    assert uid.startswith("u_") and "bob" not in uid.lower()
    it2 = item("login", "login_failure", email="bob@example.org")
    it2["actor"].pop("profileId")
    assert adapter().convert_items([it2]).iloc[0]["user_id"] == uid


def test_skips_non_user_actors_and_broken_items():
    a = adapter()
    bad = item("login", "login_failure")
    bad["actor"]["callerType"] = "KEY"
    assert a.convert_items([bad]).empty
    no_time = item("login", "login_failure", time="")
    assert a.convert_items([no_time]).empty
    assert a.stats["skipped:non_user_actor"] == 1 and a.stats["skipped:no_user_or_time"] == 1


def test_time_formats_and_item_key():
    assert parse_time("2026-01-05T04:00:00.123Z") == pd.Timestamp("2026-01-05T04:00:00.123", tz="UTC")
    assert parse_time(1767585600) == pd.Timestamp("2026-01-05T04:00:00", tz="UTC")
    assert parse_time("1767585600") == pd.Timestamp("2026-01-05T04:00:00", tz="UTC")
    assert parse_time("2026-01-05T09:30:00+05:30") == pd.Timestamp("2026-01-05T04:00:00", tz="UTC")
    assert parse_time("garbage") is None and parse_time(None) is None
    assert item_key(item("drive", "view", qual="9")) == item_key(item("drive", "view", qual="9"))
    assert item_key(item("drive", "view", qual="9")) != item_key(item("drive", "view", qual="10"))


def test_geo_lookup_fills_location():
    a = adapter(geo=lambda ip: "RO" if ip.startswith("85.") else "IN")
    df = a.convert_items([item("login", "login_success", ip="85.1.1.1"), item("login", "login_success", ip="49.1.1.1")])
    assert set(df["location"]) == {"RO", "IN"}
    assert adapter().convert_items([item("login", "login_success")]).iloc[0]["location"] is None


def test_empty_input_gives_a_valid_empty_frame():
    df = adapter().convert_items([])
    assert df.empty and "event_type" in df.columns


def test_directory_to_users_has_no_email_or_name():
    users = users_from_directory([{"id": "1", "primaryEmail": "a@example.org", "name": {"fullName": "A B"},
                                   "orgUnitPath": "/Sales", "organizations": [{"department": "Sales", "title": "rep"}]},
                                  {"id": "", "primaryEmail": "nobody@example.org"}], "o1")
    assert users.to_dict("records") == [{"org_id": "o1", "user_id": "1", "role": "rep", "department": "Sales", "group": "/Sales"}]


# ------------------------------------------------------------------ feature builder
def ev(user, ts, etype, ip=None, loc=None, **attrs):
    return {"org_id": "o1", "user_id": user, "timestamp": ts, "event_type": etype, "outcome": "success",
            "device_id": None, "ip_address": ip, "location": loc, "attributes": json.dumps(attrs)}


def test_time_zone_decides_the_day_and_off_hours():
    # 20:00 UTC on Monday 5 Jan = 01:30 on Tuesday 6 Jan in India: a night event on the NEXT local day
    e = pd.DataFrame([ev("u", "2026-01-05T20:00:00Z", "drive_download", doc_hash="a"),
                      ev("u", "2026-01-05T04:00:00Z", "drive_download", doc_hash="b")])  # 09:30 Monday local
    u = WorkspaceFeatureBuilder(tz="UTC")  # read in UTC both events fall on 5 Jan, and 04:00 UTC is "before 07:00"
    u.add_events(e)
    fu = u.finalize().set_index("date")
    assert list(fu.index) == ["2026-01-05"] and fu.loc["2026-01-05", "offhours_drive_download"] == 2
    f = WorkspaceFeatureBuilder(tz="Asia/Kolkata")
    f.add_events(e)
    f = f.finalize().set_index("date")
    assert f.loc["2026-01-05", "drive_download_count"] == 1 and f.loc["2026-01-05", "offhours_drive_download"] == 0
    assert f.loc["2026-01-06", "dow"] == 1 and f.loc["2026-01-06", "offhours_drive_download"] == 1
    with pytest.raises(Exception):
        WorkspaceFeatureBuilder(tz="Mars/Olympus")


def test_new_and_distinct_features():
    rows = [ev("u", "2026-01-05T05:00:00Z", "drive_view", ip="1.1.1.1", loc="IN", doc_hash="a"),
            ev("u", "2026-01-05T05:05:00Z", "drive_view", ip="1.1.1.1", loc="IN", doc_hash="b"),
            ev("u", "2026-01-06T05:00:00Z", "drive_view", ip="2.2.2.2", loc="IN", doc_hash="b"),
            ev("u", "2026-01-06T05:05:00Z", "drive_view", ip="9.9.9.9", loc="RO", doc_hash="c"),
            ev("u", "2026-01-06T05:10:00Z", "oauth_grant", app="Cal", sensitive=0),
            ev("u", "2026-01-07T05:10:00Z", "oauth_grant", app="Cal", sensitive=1),
            ev("u", "2026-01-07T05:20:00Z", "oauth_grant", app="New", sensitive=1)]
    b = WorkspaceFeatureBuilder()
    b.add_events(pd.DataFrame(rows))
    f = b.finalize().set_index("date")
    assert (f.loc["2026-01-05", "drive_unique_docs"], f.loc["2026-01-05", "drive_new_docs"]) == (2, 2)
    assert (f.loc["2026-01-06", "drive_unique_docs"], f.loc["2026-01-06", "drive_new_docs"]) == (2, 1)
    assert (f.loc["2026-01-06", "n_ips"], f.loc["2026-01-06", "n_new_ips"]) == (2, 2)
    assert (f.loc["2026-01-06", "n_countries"], f.loc["2026-01-06", "n_new_countries"]) == (2, 1)
    assert (f.loc["2026-01-06", "oauth_new_apps"], f.loc["2026-01-07", "oauth_new_apps"]) == (1, 1)
    assert f.loc["2026-01-07", "oauth_sensitive_grant_count"] == 2 and f.loc["2026-01-07", "oauth_grant_count"] == 2


def test_peak_hour_sharing_and_suspicious_features():
    rows = [ev("u", f"2026-01-05T05:{m:02d}:00Z", "drive_download", doc_hash=str(m)) for m in range(7)]
    rows += [ev("u", "2026-01-05T09:00:00Z", "drive_download", doc_hash="z")]
    rows += [ev("u", "2026-01-05T05:10:00Z", "drive_share", external=1), ev("u", "2026-01-05T05:11:00Z", "drive_share", external=0)]
    rows += [ev("u", "2026-01-05T05:12:00Z", "failed_logon", suspicious=1), ev("u", "2026-01-05T05:13:00Z", "logon", suspicious=0),
             ev("u", "2026-01-05T05:14:00Z", "logon", suspicious=1)]
    b = WorkspaceFeatureBuilder()
    b.add_events(pd.DataFrame(rows))
    r = b.finalize().iloc[0]
    assert r["drive_download_count"] == 8 and r["drive_peak_hour_downloads"] == 7
    assert (r["drive_share_count"], r["drive_external_share_count"]) == (2, 1)
    assert (r["logon_count"], r["failed_logon_count"], r["suspicious_login_count"]) == (2, 1, 2)
    assert r["first_logon_hour"] == pytest.approx(5 + 13 / 60)


def test_empty_builder_and_bad_input():
    f = WorkspaceFeatureBuilder().finalize()
    assert f.empty and list(f.columns) == WORKSPACE.columns
    with pytest.raises(ValueError):
        WorkspaceFeatureBuilder().add_events(pd.DataFrame({"user_id": ["u"]}))
    assert isinstance(get_builder("workspace", tz="UTC"), WorkspaceFeatureBuilder)
    with pytest.raises(ValueError):
        get_builder("college")


# ------------------------------------------------------------------ simulator and end to end
@pytest.fixture(scope="module")
def world():
    res = simulate(n_users=24, days=100, seed=11, n_insiders=5)
    ad = WorkspaceAdapter("o1", domains=[DOMAIN], secret="t", geo=SimGeo())
    ev_ = ad.convert_items([it for app in res.items.values() for it in app])
    users = users_from_directory(res.directory, "o1").merge(res.truth, on="user_id", how="left")
    fb = WorkspaceFeatureBuilder(tz="Asia/Kolkata")
    fb.add_events(ev_)
    feats = fb.finalize(users)
    return res, ad, ev_, users, feats


def test_simulator_is_deterministic_and_honest_about_truth():
    a, b = simulate(n_users=12, days=70, seed=3, n_insiders=3), simulate(n_users=12, days=70, seed=3, n_insiders=3)
    assert a.items["drive"][:50] == b.items["drive"][:50] and a.truth.equals(b.truth)
    assert a.truth["is_insider"].sum() == 3 and len(a.truth) == 12
    assert len(a.truth_days) == 9  # 3 attack days for each of the 3 attacked accounts
    sub = simulate(n_users=12, days=70, seed=3, n_insiders=3, severity=0.3)
    assert sub.meta["items"]["drive"] != a.meta["items"]["drive"]
    with pytest.raises(ValueError):
        simulate(n_users=4, n_insiders=3)


def test_simulated_raw_items_have_the_reports_api_shape(world):
    res = world[0]
    for app, items in res.items.items():
        assert items, app
        it = items[0]
        assert set(it) >= {"id", "actor", "ipAddress", "events"}
        assert set(it["id"]) >= {"time", "uniqueQualifier", "applicationName", "customerId"} and it["id"]["applicationName"] == app
        assert it["actor"]["callerType"] == "USER"
        assert all({"type", "name", "parameters"} <= set(e) for e in it["events"])
    times = [i["id"]["time"] for i in res.items["drive"]]
    assert times == sorted(times)


def test_adapter_handles_every_simulated_item_and_keeps_all_seven_new_types(world):
    res, ad, ev_, users, feats = world
    total = sum(len(v) for v in res.items.values())
    assert ad.stats["items"] == total
    assert not [k for k in ad.stats if k.startswith("skipped:")]
    assert NEW_TYPES <= set(ev_["event_type"])
    assert len(ev_) >= total  # one event per item here
    blob = ev_.to_csv()
    assert "@" not in blob and "Confidential plan" not in blob
    assert len(ad.identity_map) <= 24 and all("@" in e for e in ad.identity_map.values())


def test_event_files_round_trip(tmp_path, world):
    res = world[0]
    paths = write_sim(res, str(tmp_path))
    items = list(read_jsonl(paths["token"]))
    assert len(items) == len(res.items["token"]) and item_key(items[0]) == item_key(res.items["token"][0])


def test_feature_table_contract(world):
    res, ad, ev_, users, feats = world
    assert list(feats.columns) == WORKSPACE.columns
    assert not (set(feats.columns) & {"is_insider", "in_window", "scenario"})
    for c in WORKSPACE.names:
        if WORKSPACE.kind_of[c] in ("count", "rare"):
            assert (feats[c] >= 0).all(), c
    hrs = feats[WORKSPACE.hour_features]
    assert ((hrs < 0) | (hrs > 24)).sum().sum() == 0
    assert feats.groupby("user_id").apply(lambda g: (pd.to_datetime(g["date"]).diff().dropna().dt.days == 1).all()).all()
    assert set(feats["group"]) == {"/Sales", "/Engineering", "/Finance", "/HR"}
    assert (feats.loc[feats["active"] == 0, "total_events"] == 0).all()


def test_chunk_size_does_not_change_the_features(world):
    res, ad, ev_, users, feats = world
    small = WorkspaceFeatureBuilder(tz="Asia/Kolkata")
    for i in range(0, len(ev_), 997):
        small.add_events(ev_.iloc[i:i + 997])
    pd.testing.assert_frame_equal(small.finalize(users), feats)


def test_attack_days_show_up_in_the_expected_features(world):
    res, ad, ev_, users, feats = world
    td = res.truth_days.merge(feats, on=["user_id", "date"])
    assert len(td) == len(res.truth_days)
    f = feats.set_index(["user_id", "date"])
    base = feats[feats["active"] == 1][WORKSPACE.behaviour].astype(float).median()
    seen = {}
    for r in res.truth_days.itertuples():
        row = f.loc[(r.user_id, r.date)]
        col = {"night_mass_download": "offhours_drive_download", "new_country_takeover": "n_new_countries",
               "external_share_burst": "drive_external_share_count", "rogue_oauth_app": "oauth_sensitive_grant_count",
               "failed_logon_burst": "failed_logon_count"}[r.scenario]
        seen.setdefault(r.scenario, []).append(row[col])
        assert row[col] > base[col] + 1 or (col == "n_new_countries"), (r.scenario, col, row[col])
    assert set(seen) <= set(["night_mass_download", "new_country_takeover", "external_share_burst",
                             "rogue_oauth_app", "failed_logon_burst"])


def test_end_to_end_attacks_are_found_and_rules_run_on_the_profile(world):
    res, ad, ev_, users, feats = world
    s = score_users(feats, DriftConfig(), profile="workspace")
    assert s["risk"].dropna().between(0, 100).all()
    sc = s[s["scored"] == 1]
    thr = alert_threshold(sc["score_raw"].to_numpy(), 0.02)
    atk = sc.merge(res.truth_days, on=["user_id", "date"])
    caught = (atk.groupby("user_id")["score_raw"].max() >= thr).sum()
    assert caught >= 4, f"only {caught} of 5 attacked accounts caught"  # simulated attacks are blatant: expect almost all
    limits = fit_limits(feats, profile="workspace")
    assert set(limits) == set(f for f in WORKSPACE.behaviour if f not in WORKSPACE.hour_features)
    r = rule_scores(feats, limits)
    assert len(r) == int(feats["active"].sum()) and np.isfinite(r["rule_score"]).all()
    hi = s[(s["risk"] >= 90) & (s["top_factors"] != "")]
    assert len(hi) and all(x["group"] in set(WORKSPACE.group_of.values()) for t in hi["top_factors"].head(50)
                           for x in json.loads(t))


def test_workspace_scores_have_no_look_ahead(world):
    res, ad, ev_, users, feats = world
    cut = sorted(feats["date"].unique())[70]
    full = score_users(feats, DriftConfig(), profile="workspace")
    part = score_users(feats[feats["date"] <= cut], DriftConfig(), profile="workspace")
    k = ["user_id", "date"]
    m = part.merge(full, on=k, suffixes=("_p", "_f"))
    assert len(m) == len(part)
    for c in ("spike_raw_np", "drift_raw_np", "score_raw_np", "spike_raw", "score_raw"):
        np.testing.assert_allclose(m[c + "_p"].to_numpy(float), m[c + "_f"].to_numpy(float), equal_nan=True, atol=1e-9)


def test_labels_work_on_workspace_features(world):
    res, ad, ev_, users, feats = world
    lab = make_labels(feats, users)
    assert lab["is_insider"].groupby(lab["user_id"]).max().sum() == 5
    td = res.truth_days.merge(lab, on=["user_id", "date"])
    assert (td["in_window"] == 1).all()


# ------------------------------------------------------------------ regressions found in review
def test_country_code_na_survives_a_csv_round_trip(tmp_path):
    from engine.adapters.cert_io import read_events, write_events
    rows = pd.DataFrame([ev("u", "2026-01-05T05:00:00Z", "logon", ip="1.1.1.1", loc="NA"),
                         ev("u", "2026-01-05T05:05:00Z", "logon", ip="2.2.2.2", loc="IN")])
    path = str(tmp_path / "e.csv.gz")
    write_events([validate_frame(rows)], path)
    back = read_events(path, validate=False)
    assert set(back["location"]) == {"NA", "IN"}
    b = WorkspaceFeatureBuilder()
    b.add_events(back)
    assert b.finalize().iloc[0]["n_countries"] == 2


def test_timestamps_with_and_without_fractions_can_be_mixed():
    rows = pd.DataFrame([ev("u", "2026-01-05T05:00:00+00:00", "logon"), ev("u", "2026-01-05T05:00:01.123+00:00", "logon")])
    b = WorkspaceFeatureBuilder()
    b.add_events(rows)
    assert b.finalize().iloc[0]["logon_count"] == 2


def test_unusable_times_are_skipped_not_kept():
    a = adapter()
    for bad in ("NaT", "nan", "2026", float("nan")):
        assert parse_time(bad) is None, bad
        assert a.convert_items([item("login", "login_failure", time=bad)]).empty
    assert not any(k.startswith("kept:") for k in a.stats)


def test_share_target_given_as_a_list():
    a = adapter()
    inside = item("drive", "change_user_access", [P("target_user", ["y@" + OWN]), P("new_value", ["can_view"])])
    assert one(a, inside)[2]["external"] == 0
    outside = item("drive", "change_user_access", [P("target_domain", "outside.example"), P("new_value", ["can_view"])])
    assert one(a, outside)[2]["external"] == 1


def test_fixed_rules_alert_on_the_first_rare_event():
    from engine.features.profiles import WORKSPACE as W
    rng = np.random.default_rng(0)
    rows = []
    for u in range(6):
        for d in range(40):
            r = {c: 0 for c in W.names}
            r.update({"org_id": "o", "user_id": f"u{u}", "group": "g", "date": f"2026-01-{d % 28 + 1:02d}" if d < 28 else f"2026-02-{d - 27:02d}",
                      "active": 1, "total_events": 10 + int(rng.integers(0, 5)), "logon_count": 1})
            rows.append(r)
    t = pd.DataFrame(rows)
    t.loc[5, "suspicious_login_count"] = 1
    r = rule_scores(t, fit_limits(t, profile="workspace"))
    assert r["rule_score"].iloc[5] > 1 and "suspicious_login_count" in r["rule_features"].iloc[5]
