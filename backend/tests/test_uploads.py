"""Phase 6b: the file check, saved mapping, upload history, background processing and scoring after an upload."""
import csv
import io
import json

import pytest
from sqlalchemy import func, select

from backend.app.models import Alert, StoredEvent, Upload
from backend.app.services import mapping as mapping_svc
from backend.app.services import uploads as upl
from backend.tests.helpers import login, make_org, synthetic_events

FIELDS = ["user_id", "timestamp", "event_type", "outcome", "device_id", "ip_address", "location", "attributes"]


def as_csv(events, fields=FIELDS) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(fields)
    for e in events:
        row = []
        for f in fields:
            v = e.get(f, "")
            row.append(json.dumps(v, separators=(",", ":")) if isinstance(v, dict) else v)
        w.writerow(row)
    return buf.getvalue().encode()


def post_file(client, org, path, data, name="events.csv", **form):
    return client.post(path, files={"file": (name, data, "text/csv")}, data=form, headers=org["admin"])


def event_count(app, org_name="acme"):
    with app.state.session_factory() as db:
        return db.scalar(select(func.count()).select_from(StoredEvent))


ODD = (b"Employee,Time,Action,Result,Source IP,Notes\n"
       b"alice@x.org,2026-03-02 09:00:00,LOGIN,ok,10.0.0.1,call me about the budget\n"
       b"alice@x.org,2026-03-02 09:30:00,Download,ok,10.0.0.1,q3 plan\n"
       b"bob@x.org,2026-03-02 10:00:00,LOGIN,fail,10.0.0.2,\n"
       b"bob@x.org,2026-03-02 10:05:00,teleport,ok,10.0.0.2,\n"
       b"bob@x.org,not a time,LOGIN,ok,10.0.0.2,\n")


def test_templates_are_public_and_usable(client, org_a):
    info = client.get("/templates").json()
    assert "logon" in info["event_types"] and set(info["samples"]) == {"workspace", "cert", "users"}
    r = client.get("/templates/workspace.csv")
    assert r.status_code == 200 and r.text.startswith("user_id,timestamp,event_type")
    assert client.get("/templates/nope.csv").status_code == 404
    # the sample files really upload
    for name, kind in (("workspace", ""), ("cert", "")):
        sample = client.get(f"/templates/{name}.csv").content
        r = post_file(client, org_a, "/uploads", sample)
        assert r.status_code == 202, r.text
        done = client.get(f"/uploads/{r.json()['id']}", headers=org_a["admin"]).json()
        assert done["status"] == "done" and done["accepted"] == 6 and done["rejected"] == 0, done
    r = post_file(client, org_a, "/uploads/users", client.get("/templates/users.csv").content)
    assert r.status_code == 200 and r.json()["accepted"] == 2 and r.json()["kind"] == "users"


def test_preview_suggests_and_saves_nothing(client, app, org_a):
    r = post_file(client, org_a, "/uploads/preview", ODD)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["suggested_column_map"] == {"user_id": "Employee", "timestamp": "Time", "event_type": "Action",
                                         "outcome": "Result", "ip_address": "Source IP"}
    assert p["mapping_source"]["column_map"] == "suggested"
    words = {e["word"]: e for e in p["event_types"]}
    assert words["login"]["maps_to"] == "logon" and words["login"]["suggestion"] is None or words["login"]["known"]
    assert words["download"]["known"] and words["download"]["maps_to"] == "drive_download"
    assert not words["teleport"]["known"] and words["teleport"]["suggestion"] is None
    assert p["ignored_columns"] == ["Notes"]
    assert p["would_accept"] == 3 and p["would_reject"] == 2
    assert any("teleport" in w for w in p["warnings"])
    assert any("e-mail" in w for w in p["warnings"])
    assert p["users"] == 2 and p["sample"][0]["event_type"] == "logon"
    # nothing was saved, and the notes column (content) is nowhere in the answer
    assert event_count(app) == 0
    assert "budget" not in json.dumps(p) and "q3 plan" not in json.dumps(p)
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Upload)) == 0


def test_preview_counts_repeats_and_flags_a_file_seen_before(client, app, org_a):
    csv_bytes = as_csv(synthetic_events(n_users=3, days=10))
    r = post_file(client, org_a, "/uploads", csv_bytes)
    assert r.status_code == 202
    first = client.get(f"/uploads/{r.json()['id']}", headers=org_a["admin"]).json()
    assert first["status"] == "done" and first["accepted"] > 50
    p = post_file(client, org_a, "/uploads/preview", csv_bytes).json()
    assert p["would_accept"] == 0 and p["would_skip_as_repeats"] == first["accepted"]
    assert p["same_file_as"] == first["id"] and any("before" in w for w in p["warnings"])
    again = post_file(client, org_a, "/uploads", csv_bytes).json()
    assert again["same_file_as"] == first["id"]
    done = client.get(f"/uploads/{again['id']}", headers=org_a["admin"]).json()
    assert done["accepted"] == 0 and done["duplicates"] == first["accepted"]
    assert done["scoring_status"] == "skipped" and "nothing was scored" in done["note"]


def test_save_mapping_then_upload_uses_it(client, app, org_a):
    p = post_file(client, org_a, "/uploads/preview", ODD).json()
    # a file that cannot be uploaded as-is
    r = post_file(client, org_a, "/uploads", ODD)
    assert r.status_code == 400 and "required column" in r.json()["detail"] and "preview" in r.json()["detail"]
    assert client.get("/mapping", headers=org_a["admin"]).json()["saved"] is False
    body = dict(p["mapping_used"])
    r = client.put("/mapping", json=body, headers=org_a["admin"])
    assert r.status_code == 200 and r.json()["saved"] and r.json()["column_map"]["user_id"] == "Employee"
    up = post_file(client, org_a, "/uploads", ODD).json()
    done = client.get(f"/uploads/{up['id']}", headers=org_a["admin"]).json()
    assert done["status"] == "done" and done["accepted"] == 3 and done["rejected"] == 2, done
    assert done["summary"]["mapping"]["column_map"]["timestamp"] == "Time"
    assert done["summary"]["users"] == 2 and done["summary"]["unknown_event_types"] == {"teleport": 1}
    # the API-key route uses the same saved mapping and shows up in the history too
    r = client.post("/ingest/csv", files={"file": ("odd2.csv", ODD, "text/csv")}, headers=org_a["keyh"])
    assert r.status_code == 200 and r.json()["duplicates"] == 3
    hist = client.get("/uploads", headers=org_a["admin"]).json()
    assert hist["total"] == 2 and [u["source"] for u in hist["items"]] == ["api", "dashboard"]
    # delete it
    assert client.delete("/mapping", headers=org_a["admin"]).json()["saved"] is False


def test_mapping_is_validated(client, org_a):
    h = org_a["admin"]
    assert client.put("/mapping", json={"event_type_map": {"LOGIN": "teleport"}}, headers=h).status_code == 422
    assert client.put("/mapping", json={"column_map": {"password": "pw"}}, headers=h).status_code == 422
    assert client.put("/mapping", json={"outcome_map": {"ok": "fine"}}, headers=h).status_code == 422
    assert client.put("/mapping", json={"timezone": "Mars/Base"}, headers=h).status_code == 422
    assert client.put("/mapping", json={"date_format": "dd/mm"}, headers=h).status_code == 422
    assert client.put("/mapping", json={"surprise": 1}, headers=h).status_code == 422
    r = client.put("/mapping", json={"event_type_map": {" LOGIN ": "Logon"}, "timezone": "Asia/Kolkata",
                                     "date_format": "%d/%m/%Y %H:%M"}, headers=h)
    assert r.status_code == 200 and r.json()["event_type_map"] == {"login": "logon"}
    assert client.get("/mapping").status_code == 401


def test_date_format_and_timezone_in_preview(client, org_a):
    data = b"user_id,timestamp,event_type\nu1,02/03/2026 14:30,logon\nu1,03/03/2026 09:00,logoff\n"
    bad = post_file(client, org_a, "/uploads/preview", data).json()
    assert bad["would_accept"] == 0 and not bad["ready"] and bad["problems"]
    good = post_file(client, org_a, "/uploads/preview", data, date_format="%d/%m/%Y %H:%M", timezone="Asia/Kolkata").json()
    assert good["ready"] and good["would_accept"] == 2
    assert good["first_event"].startswith("2026-03-02T09:00:00")        # 14:30 in Kolkata is 09:00 UTC


def test_rejected_rows_download_has_no_values(client, org_a):
    rows = [{"user_id": "u1", "timestamp": "2026-03-02T09:00:00Z", "event_type": "logon", "ip_address": "SECRETVALUE"},
            {"user_id": "u2", "timestamp": "2026-03-02T09:00:00Z", "event_type": "logon", "ip_address": "10.0.0.1"},
            {"user_id": "u3", "timestamp": "2026-03-02T09:00:00Z", "event_type": "sneaky", "device_id": "x"}]
    up = post_file(client, org_a, "/uploads", as_csv(rows)).json()
    d = client.get(f"/uploads/{up['id']}", headers=org_a["admin"]).json()
    assert d["accepted"] == 1 and d["rejected"] == 2 and d["stored_rejections"] == 2
    text = client.get(f"/uploads/{up['id']}/rejected.csv", headers=org_a["admin"]).text
    assert text.splitlines()[0] == "line_in_file,reason" and "SECRETVALUE" not in text and "sneaky" not in text
    assert text.splitlines()[1].startswith("2,")
    assert "SECRETVALUE" not in json.dumps(d)


def test_bad_files_are_refused_or_recorded(client, org_a):
    assert post_file(client, org_a, "/uploads", b"").status_code == 400
    assert post_file(client, org_a, "/uploads", b"\xff\xfe\x00bad").status_code == 400
    assert post_file(client, org_a, "/uploads/preview", b"").status_code == 400
    assert post_file(client, org_a, "/uploads", ODD, event_type_map="{bad").status_code == 422
    assert post_file(client, org_a, "/uploads", ODD, event_type_map='{"x":"nonsense"}').status_code == 422
    assert post_file(client, org_a, "/uploads", ODD, timezone="Mars/Base").status_code == 422
    # a failing API upload is written to the history as failed
    r = client.post("/ingest/csv", files={"file": ("bad.csv", b"a,b\n1,2\n", "text/csv")}, headers=org_a["keyh"])
    assert r.status_code == 400
    top = client.get("/uploads", headers=org_a["admin"]).json()["items"][0]
    assert top["status"] == "failed" and top["source"] == "api" and "required column" in top["note"]


def test_upload_scores_the_organisation_and_raises_alerts(client, app, org_a):
    events = synthetic_events(n_users=25, days=45)
    up = post_file(client, org_a, "/uploads", as_csv(events)).json()
    assert up["status"] in ("queued", "processing", "done") and up["scoring_status"] == "queued"
    d = client.get(f"/uploads/{up['id']}", headers=org_a["admin"]).json()
    assert d["status"] == "done" and d["scoring_status"] == "done" and d["score_run_id"], d
    runs = client.get("/scoring/runs", headers=org_a["admin"]).json()
    assert runs[0]["trigger"] == "upload" and runs[0]["status"] == "ok"
    alerts = client.get("/alerts", headers=org_a["admin"]).json()
    assert any(a["user_id"] == "u00" for a in (alerts["items"] if isinstance(alerts, dict) else alerts))


def test_score_after_false_and_busy_scoring(client, app, org_a, monkeypatch):
    events = as_csv(synthetic_events(n_users=3, days=10))
    up = post_file(client, org_a, "/uploads", events, score_after="false").json()
    d = client.get(f"/uploads/{up['id']}", headers=org_a["admin"]).json()
    assert d["status"] == "done" and d["scoring_status"] == "skipped"
    assert client.get("/scoring/runs", headers=org_a["admin"]).json() == []
    # scoring busy: waits a few times, then leaves it to the hourly job
    calls = []
    def busy(*a, **k):
        calls.append(1)
        raise upl.ScoreBusy("busy")
    monkeypatch.setattr(upl, "score_org", busy)
    monkeypatch.setattr(upl.time, "sleep", lambda s: None)
    more = as_csv(synthetic_events(n_users=3, days=10, seed=9))
    up = post_file(client, org_a, "/uploads", more).json()
    d = client.get(f"/uploads/{up['id']}", headers=org_a["admin"]).json()
    assert d["status"] == "done" and d["scoring_status"] == "skipped" and "hourly" in d["note"] and len(calls) == 6


def test_one_active_upload_at_a_time_and_stale_ones_are_cleaned(client, app, org_a):
    with app.state.session_factory() as db:
        from backend.app.models import Organisation
        org = db.scalar(select(Organisation).where(Organisation.org_id == "acme"))
        up = upl.new_upload(db, org, None, "dashboard", "events", "x.csv", 1, "0" * 64)
        db.commit()
        uid = up.id
    r = post_file(client, org_a, "/uploads", ODD)
    assert r.status_code == 409 and str(uid) in r.json()["detail"]
    assert upl.mark_interrupted(app.state.session_factory, app.state.settings.data_dir) == 1
    d = client.get(f"/uploads/{uid}", headers=org_a["admin"]).json()
    assert d["status"] == "interrupted" and "Send it again" in d["note"]
    assert post_file(client, org_a, "/uploads/preview", ODD).status_code == 200


def test_uploads_belong_to_their_organisation(client, owner, org_a, org_b):
    up = post_file(client, org_a, "/uploads", as_csv([{"user_id": "u1", "timestamp": "2026-03-02T09:00:00Z",
                                                       "event_type": "logon"}])).json()
    assert client.get(f"/uploads/{up['id']}", headers=org_b["admin"]).status_code == 404
    assert client.get(f"/uploads/{up['id']}/rejected.csv", headers=org_b["admin"]).status_code == 404
    assert client.get("/uploads", headers=org_b["admin"]).json()["total"] == 0
    for path in ("/uploads", "/mapping"):
        assert client.get(path, headers=owner).status_code == 403
        assert client.get(path).status_code == 401
    assert client.get(f"/uploads/{up['id']}", headers=owner).status_code == 403
    assert client.post("/uploads/preview", files={"file": ("a.csv", ODD)}, headers=owner).status_code == 403


def test_temp_file_is_removed_and_listing_paginates(client, app, org_a):
    for i in range(3):
        post_file(client, org_a, "/uploads", as_csv([{"user_id": f"u{i}", "timestamp": "2026-03-02T09:00:00Z",
                                                      "event_type": "logon"}]), score_after="false")
    tmp = app.state.settings.data_dir / "uploads_tmp"
    assert not list(tmp.glob("*.csv"))
    page = client.get("/uploads?limit=2&offset=1", headers=org_a["admin"]).json()
    assert page["total"] == 3 and len(page["items"]) == 2 and page["items"][0]["id"] > page["items"][1]["id"]


def test_clean_filename():
    assert upl.clean_filename("C:\\Users\\me\\logs (final).csv") == "logs _final_.csv"
    assert upl.clean_filename("../../etc/passwd") == "passwd"
    assert upl.clean_filename("") == "upload.csv" and len(upl.clean_filename("a" * 500)) == 120


def test_preview_of_a_file_longer_than_the_check_limit(settings):
    """The check reads only the first rows; stopping early must not break the file (a closed-file error showed up here)."""
    from fastapi.testclient import TestClient
    from backend.app.cli import create_owner
    from backend.app.main import create_app
    from backend.tests.helpers import OWNER
    app = create_app(settings.with_(preview_max_rows=40), migrate_on_start=False)
    with TestClient(app) as c:
        create_owner(settings.with_(preview_max_rows=40), *OWNER)
        org = make_org(c, login(c, *OWNER), "acme", "admin@acme.test")
        data = as_csv(synthetic_events(n_users=5, days=15)) + b"u1,2026-02-02T09:00:00Z,Sign out,,,,,\n"
        r = post_file(c, org, "/uploads/preview", data)
        assert r.status_code == 200, r.text
        p = r.json()
        assert p["rows_total_known"] is False and any("first 40" in w for w in p["warnings"]) and p["ready"]
        # a word that appears only at the very end is still found (words are read from the whole file)
        late = next(e for e in p["event_types"] if e["word"] == "sign out")
        assert late["rows"] == 1 and late["maps_to"] == "logoff" and late["known"]        # mapped by the suggestion
        assert p["mapping_source"]["event_type_map"] == "suggested"
        up = post_file(c, org, "/uploads", data, score_after="false").json()
        d = c.get(f"/uploads/{up['id']}", headers=org["admin"]).json()
        assert d["status"] == "done" and d["accepted"] > 40 and d["rows_read"] == d["accepted"] + 1 and d["rejected"] == 1


def test_unusual_headers_and_object_words_are_still_suggested():
    got = mapping_svc.suggest_columns(["who", "when", "action", "result", "ip"])
    assert got == {"user_id": "who", "timestamp": "when", "event_type": "action", "outcome": "result", "ip_address": "ip"}
    assert mapping_svc.suggest_event_type("view-doc") == "drive_view"
    assert mapping_svc.suggest_event_type("Download_Document") == "drive_download"
    assert mapping_svc.suggest_event_type("edit-doc") == "drive_edit"
    assert mapping_svc.suggest_event_type("login") == "logon"
    assert mapping_svc.suggest_event_type("doc") is None
    assert mapping_svc.suggest_event_type("login_attempt_failed") is None   # no guessing from one word inside it
