import json

import numpy as np
import pandas as pd
import pytest

from engine.features.builder import DailyFeatureBuilder, build_features_from_files, make_labels
from engine.features.catalog import FEATURE_NAMES, FEATURES, ID_COLUMNS, domain_regex
from engine.adapters.cert_io import write_events


def ev(user, ts, etype, pc="PC1", attrs=None, org="o1"):
    return {"org_id": org, "user_id": user, "timestamp": f"2010-01-{ts[:2]}T{ts[3:]}:00+00:00",
            "event_type": etype, "device_id": pc,
            "attributes": json.dumps(attrs) if attrs is not None else "{}"}


# Monday 04 Jan 2010 ... Saturday 09 Jan 2010
EVENTS = [
    ev("U1", "04 08:30", "logon"), ev("U1", "04 17:30", "logoff"),
    ev("U1", "04 10:00", "file_copy", attrs={"ext": "zip"}), ev("U1", "04 11:00", "file_copy", attrs={"ext": "doc"}),
    ev("U1", "04 12:00", "email_send", attrs={"recipients": 3, "external": 1, "size": 1048576, "attachments": 2}),
    ev("U1", "04 13:00", "web_visit", attrs={"domain": "monster.com"}),
    ev("U1", "04 13:05", "web_visit", attrs={"domain": "example.com"}),
    ev("U1", "04 13:10", "web_visit", attrs={"domain": "example.com"}),
    ev("U1", "05 23:30", "logon", pc="PC2"),
    ev("U1", "05 23:40", "web_visit", pc="PC2", attrs={"domain": "example.com"}),
    ev("U1", "05 23:45", "web_visit", pc="PC2", attrs={"domain": "dropbox.com"}),
    ev("U1", "07 06:00", "logon"),
    ev("U1", "09 10:00", "device_connect"),
    ev("U2", "05 09:00", "logon", org="o2"),
]


@pytest.fixture()
def feats():
    b = DailyFeatureBuilder()
    b.add_events(pd.DataFrame(EVENTS))
    return b.finalize()


def row(f, user, date):
    r = f[(f["user_id"] == user) & (f["date"] == date)]
    assert len(r) == 1
    return r.iloc[0]


def test_columns_and_catalog():
    assert len(set(FEATURE_NAMES)) == len(FEATURE_NAMES) == len(FEATURES)
    f = DailyFeatureBuilder()
    f.add_events(pd.DataFrame(EVENTS))
    assert list(f.finalize().columns) == ID_COLUMNS + FEATURE_NAMES


def test_dense_calendar(feats):
    u1 = feats[feats["user_id"] == "U1"]
    assert u1["date"].tolist() == [f"2010-01-0{d}" for d in range(4, 10)]  # Mon..Sat, no gaps
    assert len(feats[feats["user_id"] == "U2"]) == 1
    wed = row(feats, "U1", "2010-01-06")
    assert wed["active"] == 0 and wed["total_events"] == 0 and np.isnan(wed["first_logon_hour"])
    assert wed["user_day_index"] == 2


def test_monday_values(feats):
    r = row(feats, "U1", "2010-01-04")
    expect = dict(logon_count=1, logoff_count=1, first_logon_hour=8.5, last_logoff_hour=17.5, active_span_hours=9.0,
                  offhours_logon_count=0, n_pcs=1, n_new_pcs=1, file_copy_count=2, file_unique_ext=2,
                  file_risky_ext_count=1, email_count=1, email_recipients_total=3, email_external_recipients=1,
                  email_external_count=1, email_size_mb=1.0, email_attachment_count=2, web_count=3,
                  web_unique_domains=2, web_new_domains=2, web_job_site_count=1, web_cloud_storage_count=0,
                  total_events=8, offhours_event_share=0.0, dow=0, is_weekend=0, user_day_index=0, active=1,
                  failed_logon_count=0, device_connect_count=0)
    for k, v in expect.items():
        assert r[k] == pytest.approx(v), k


def test_tuesday_after_hours_and_new_things(feats):
    r = row(feats, "U1", "2010-01-05")
    assert r["offhours_logon_count"] == 1 and r["first_logon_hour"] == 23.5 and np.isnan(r["last_logoff_hour"])
    assert r["n_pcs"] == 1 and r["n_new_pcs"] == 1  # PC2 is new
    assert r["web_count"] == 2 and r["offhours_web"] == 2
    assert r["web_unique_domains"] == 2 and r["web_new_domains"] == 1  # dropbox is new, example.com is not
    assert r["web_cloud_storage_count"] == 1
    assert r["offhours_event_share"] == 1.0 and r["active_span_hours"] == pytest.approx(0.25)


def test_early_morning_and_weekend_are_off_hours(feats):
    thu = row(feats, "U1", "2010-01-07")
    assert thu["offhours_logon_count"] == 1 and thu["n_pcs"] == 1 and thu["n_new_pcs"] == 0
    sat = row(feats, "U1", "2010-01-09")
    assert sat["is_weekend"] == 1 and sat["dow"] == 5
    assert sat["device_connect_count"] == 1 and sat["offhours_device_connect"] == 1


def test_work_hours_are_configurable():
    b = DailyFeatureBuilder(work_start=9, work_end=17)
    b.add_events(pd.DataFrame(EVENTS))
    assert row(b.finalize(), "U1", "2010-01-04")["offhours_logon_count"] == 1  # 08:30 is now early


def test_chunk_size_does_not_change_result(feats):
    df = pd.DataFrame(EVENTS)
    for size in (1, 3, 5):
        b = DailyFeatureBuilder()
        for i in range(0, len(df), size):
            b.add_events(df.iloc[i:i + size])
        pd.testing.assert_frame_equal(b.finalize(), feats)


def test_order_of_chunks_does_not_matter(feats):
    b = DailyFeatureBuilder()
    b.add_events(pd.DataFrame(EVENTS[::-1]))
    pd.testing.assert_frame_equal(b.finalize(), feats)


def test_counts_are_integers_and_have_no_gaps(feats):
    for c in FEATURE_NAMES:
        if c in ("first_logon_hour", "last_logoff_hour", "active_span_hours"):
            continue
        assert feats[c].notna().all(), c
    assert feats["logon_count"].dtype == "int64"


def test_org_and_group_from_users(feats):
    assert set(feats["org_id"]) == {"o1", "o2"}
    users = pd.DataFrame({"user_id": ["U1", "U2"], "org_id": ["o1", "o2"], "group": ["Sales", "HR"]})
    b = DailyFeatureBuilder()
    b.add_events(pd.DataFrame(EVENTS))
    f = b.finalize(users)
    assert f.loc[f["user_id"] == "U1", "group"].eq("Sales").all()


def test_labels_are_separate_and_correct(feats):
    users = pd.DataFrame({"user_id": ["U1", "U2"], "is_insider": ["True", "False"],
                          "insider_start": ["2010-01-05 00:00:00", None], "insider_end": ["2010-01-07 12:00:00", None]})
    lab = make_labels(feats, users)
    assert "is_insider" not in feats.columns and "in_window" not in feats.columns
    u1 = lab[lab["user_id"] == "U1"].set_index("date")
    assert u1["in_window"].tolist() == [0, 1, 1, 1, 0, 0]
    assert (lab[lab["user_id"] == "U1"]["is_insider"] == 1).all()
    assert (lab[lab["user_id"] == "U2"][["is_insider", "in_window"]] == 0).all().all()


def test_missing_columns_and_empty():
    with pytest.raises(ValueError, match="missing columns"):
        DailyFeatureBuilder().add_events(pd.DataFrame({"user_id": ["a"]}))
    f = DailyFeatureBuilder().finalize()
    assert len(f) == 0 and list(f.columns) == ID_COLUMNS + FEATURE_NAMES


def test_domain_regex_matches_subdomains_only():
    import re
    rx = re.compile(domain_regex(["box.com"]))
    assert rx.search("box.com") and rx.search("app.box.com")
    assert not rx.search("sandbox.com") and not rx.search("box.com.evil.org")


def test_reads_phase1_event_files(tmp_path):
    p = str(tmp_path / "events_x.csv.gz")
    write_events([pd.DataFrame(EVENTS)[["org_id", "user_id", "timestamp", "event_type", "device_id", "attributes"]]
                  .assign(outcome="success", ip_address=None, location=None)
                  .pipe(lambda d: d.assign(timestamp=pd.to_datetime(d["timestamp"], utc=True)))], p)
    f = build_features_from_files([p], chunksize=4)
    b = DailyFeatureBuilder()
    b.add_events(pd.DataFrame(EVENTS))
    pd.testing.assert_frame_equal(f, b.finalize())
