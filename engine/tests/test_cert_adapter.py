import json
import os

import pandas as pd
import pytest

from engine.adapters.cert_adapter import (
    CertAdapter, CertFormatError, convert_chunk, find_answers, read_answers, read_ldap,
)
from engine.adapters.cert_http import iter_http_events
from engine.adapters.cert_io import read_events, write_events
from engine.adapters.cert_slice import select_users
from engine.schema.event import EVENT_COLUMNS, validate_frame
from engine.tests.mock_cert import SENTINEL, build_mock_cert


@pytest.fixture()
def mock(tmp_path):
    raw = str(tmp_path / "raw")
    info = build_mock_cert(raw)
    return raw, os.path.join(raw, "r4.2"), info


def _all_org(users, org="cert-a"):
    return {u: org for u in users}


def test_logon_and_device_mapping(mock):
    _, cert, info = mock
    ad = CertAdapter(cert, user_org=_all_org(info["users"]))
    df = ad.load_events(("logon", "device"))
    assert set(df["event_type"]) <= {"logon", "logoff", "device_connect", "device_disconnect"}
    assert {"logon", "logoff", "device_connect"} <= set(df["event_type"])
    assert (df["org_id"] == "cert-a").all()
    assert df["device_id"].str.startswith("PC-").all()
    assert str(df["timestamp"].dt.tz) == "UTC"


def test_user_filter_and_org_mapping(mock):
    _, cert, info = mock
    mapping = {info["users"][0]: "cert-a", info["users"][1]: "cert-b"}
    df = CertAdapter(cert, user_org=mapping).load_events(("logon",))
    assert set(df["user_id"]) == set(mapping)
    assert set(df.groupby("user_id")["org_id"].first()) == {"cert-a", "cert-b"}


def test_no_selection_keeps_everyone_in_adapter_org(mock):
    _, cert, info = mock
    df = CertAdapter(cert, org_id="cert").load_events(("logon",))
    assert set(df["user_id"]) == set(info["users"])
    assert (df["org_id"] == "cert").all()


def test_content_never_kept(mock):
    _, cert, info = mock
    ad = CertAdapter(cert, user_org=_all_org(info["users"]))
    df = ad.load_events()
    assert not df.astype(str).apply(lambda c: c.str.contains(SENTINEL)).any().any()
    assert not df["attributes"].str.contains("@").any()  # no addresses either


def test_email_external_counts(mock):
    _, cert, info = mock
    df = CertAdapter(cert, user_org=_all_org(info["users"])).load_events(("email",))
    attrs = df["attributes"].map(json.loads)
    assert (attrs.map(lambda a: a["recipients"]) >= 2).all()
    assert attrs.map(lambda a: a["external"]).max() == 1
    assert attrs.map(lambda a: a["external"]).min() == 0
    assert attrs.map(lambda a: a["attachments"]).max() == 2
    assert set(attrs.iloc[0]) == {"recipients", "external", "size", "attachments"}


def test_file_extension_only(mock):
    _, cert, info = mock
    df = CertAdapter(cert, user_org=_all_org(info["users"])).load_events(("file",))
    exts = {json.loads(a)["ext"] for a in df["attributes"]}
    assert exts <= {"doc", "pdf", "zip", "jpg"}
    assert all(set(json.loads(a)) == {"ext"} for a in df["attributes"])


def test_ldap_latest_snapshot_and_no_names(mock):
    _, cert, info = mock
    ldap = read_ldap(cert)
    assert len(ldap) == len(info["users"])
    assert ldap.set_index("user_id").loc[info["users"][1], "role"] == "Director"
    assert not any("name" in c or "email" in c for c in ldap.columns)
    users = CertAdapter(cert, user_org=_all_org(info["users"][:5])).load_users()
    assert list(users.columns) == ["org_id", "user_id", "role", "department", "group"]
    assert len(users) == 5


def test_answers_from_directory_and_archive(tmp_path):
    for as_archive in (False, True):
        raw = str(tmp_path / f"raw{as_archive}")
        info = build_mock_cert(raw, answers_as_archive=as_archive)
        path = find_answers(raw)
        assert path is not None and (path.endswith(".tar.bz2") == as_archive)
        ans = read_answers(path)
        assert sorted(ans["user_id"]) == sorted(info["insiders"])  # the 5.2 row is filtered out
        assert ans["start"].notna().all() and str(ans["start"].dt.tz) == "UTC"
        assert (ans["end"] > ans["start"]).all()


def test_answers_wrong_dataset_shows_values(mock):
    raw, _, _ = mock
    with pytest.raises(CertFormatError, match="dataset"):
        read_answers(find_answers(raw), dataset="9.9")


def test_http_stream_from_multistream_archive(mock):
    raw, _, info = mock
    stats = {}
    mapping = _all_org(info["users"][:10])
    parts = list(iter_http_events(os.path.join(raw, "r4.2.tar.bz2"), mapping, chunksize=50, stats=stats))
    df = pd.concat(parts, ignore_index=True)
    assert set(df["user_id"]) == set(mapping)
    assert (df["event_type"] == "web_visit").all()
    assert set(json.loads(a)["domain"] for a in df["attributes"]) <= {f"site{i}.com" for i in range(4)}
    assert not df.astype(str).apply(lambda c: c.str.contains(SENTINEL)).any().any()
    assert stats["rows_read"] == len(info["users"]) * 15  # whole http.csv was read
    assert stats["chunks"] > 1
    assert stats["events"] == len(df) == 10 * 15


def test_http_limit_chunks(mock):
    raw, _, info = mock
    stats = {}
    list(iter_http_events(os.path.join(raw, "r4.2.tar.bz2"), _all_org(info["users"]), chunksize=50,
                          limit_chunks=2, stats=stats))
    assert stats["chunks"] == 2 and stats["rows_read"] == 100


def test_select_users_balanced_and_deterministic(mock):
    raw, cert, info = mock
    ad = CertAdapter(cert)
    users = ad.load_users()
    ins = read_answers(find_answers(raw))
    a = select_users(users, ins, n_orgs=2, normals_per_org=10, seed=7)
    b = select_users(users, ins, n_orgs=2, normals_per_org=10, seed=7)
    assert a.equals(b)
    assert set(a["org_id"]) == {"cert-a", "cert-b"}
    assert a["is_insider"].sum() == 2
    assert a.groupby("org_id")["is_insider"].sum().tolist() == [1, 1]
    sizes = a.groupby("org_id").size()
    assert abs(sizes["cert-a"] - sizes["cert-b"]) <= 1
    assert a["user_id"].is_unique
    assert a.loc[a["is_insider"], ["insider_start", "insider_end"]].notna().all().all()


def test_select_users_department_split_keeps_departments_together(mock):
    raw, cert, _ = mock
    users = CertAdapter(cert).load_users()
    ins = read_answers(find_answers(raw))
    sel = select_users(users, ins, n_orgs=3, normals_per_org=10, split="department")
    assert (sel.groupby("department")["org_id"].nunique() == 1).all()


def test_format_error_shows_actual_columns(tmp_path):
    cert = tmp_path / "r4.2"
    cert.mkdir()
    (cert / "logon.csv").write_text("a,b,c\n1,2,3\n")
    with pytest.raises(CertFormatError, match=r"Columns found: \['a', 'b', 'c'\]"):
        list(CertAdapter(str(cert)).iter_events("logon"))


def test_header_case_and_spaces_are_tolerated(tmp_path):
    cert = tmp_path / "r4.2"
    cert.mkdir()
    (cert / "logon.csv").write_text("ID,Date,User,PC,Activity\n{1},01/04/2010 08:00:00,U1,PC1,Logon\n")
    df = CertAdapter(str(cert)).load_events(("logon",))
    assert df["event_type"].tolist() == ["logon"]


def test_bad_dates_and_unknown_activity_are_dropped():
    chunk = pd.DataFrame({"date": ["01/04/2010 08:00:00", "garbage", "01/05/2010 09:00:00"],
                          "user": ["U1", "U1", "U1"], "pc": ["P", "P", "P"],
                          "activity": ["Logon", "Logon", "Weird"]})
    out = convert_chunk(chunk, "logon", {"U1": "o"})
    assert len(out) == 1 and out["event_type"].iloc[0] == "logon"


def test_output_passes_contract_and_roundtrips(mock, tmp_path):
    _, cert, info = mock
    ad = CertAdapter(cert, user_org=_all_org(info["users"]))
    path = str(tmp_path / "out" / "events_logon.csv.gz")
    n = write_events(ad.iter_events("logon"), path)
    assert n > 0 and not os.path.exists(path + ".part")
    df = read_events(path)
    assert list(df.columns) == EVENT_COLUMNS and len(df) == n
    validate_frame(df)


def test_write_events_empty_makes_header_only_file(tmp_path):
    path = str(tmp_path / "e.csv.gz")
    assert write_events([], path) == 0
    assert len(read_events(path, validate=False)) == 0
