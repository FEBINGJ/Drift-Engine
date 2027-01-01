import io

from backend.tests.helpers import ev


def post(client, org, events):
    return client.post("/ingest/events", json={"events": events}, headers=org["keyh"])


def test_valid_events_are_stored_and_users_appear(client, org_a):
    r = post(client, org_a, [ev("u1", 0), ev("u2", 5, "drive_view", ip_address="10.0.0.1", location="IN",
                                              attributes={"doc_hash": "abc", "external": False})])
    assert r.json() == {"received": 2, "accepted": 2, "duplicates": 0, "rejected": 0, "rejected_examples": [], "note": None}
    ov = client.get("/overview", headers=org_a["admin"]).json()
    assert ov["users"] == 2 and ov["events_total"] == 2
    users = client.get("/users", headers=org_a["admin"]).json()
    assert {u["user_id"] for u in users["items"]} == {"u1", "u2"}


def test_sending_the_same_events_again_is_harmless(client, org_a):
    batch = [ev("u1", i) for i in range(5)]
    assert post(client, org_a, batch).json()["accepted"] == 5
    again = post(client, org_a, batch).json()
    assert again["accepted"] == 0 and again["duplicates"] == 5
    assert post(client, org_a, [ev("u1", 99), ev("u1", 99)]).json() == {
        "received": 2, "accepted": 1, "duplicates": 1, "rejected": 0, "rejected_examples": [], "note": None}
    assert client.get("/overview", headers=org_a["admin"]).json()["events_total"] == 6


def test_client_event_id_is_the_dedup_key(client, org_a):
    a = ev("u1", 0, event_id="abc-1")
    b = ev("u1", 7, event_id="abc-1")        # different content, same id: it is the same event
    assert post(client, org_a, [a]).json()["accepted"] == 1
    assert post(client, org_a, [b]).json()["duplicates"] == 1


def test_same_event_in_two_organisations_is_stored_twice(client, org_a, org_b):
    assert post(client, org_a, [ev("u1", 0)]).json()["accepted"] == 1
    assert post(client, org_b, [ev("u1", 0)]).json()["accepted"] == 1


def test_bad_events_are_rejected_one_by_one_with_a_reason(client, org_a):
    bad = [
        ev("u1", 0, etype="made_up"), ev("", 1), {"timestamp": "2026-03-02T09:00:00Z", "event_type": "logon"},
        ev("u1", 2, ip_address="not-an-ip"), ev("u1", 3, outcome="maybe"), "a string", 5,
        {**ev("u1", 4), "timestamp": "yesterday-ish"}, {**ev("u1", 5), "timestamp": "2999-01-01T00:00:00Z"},
        {**ev("u1", 6), "timestamp": "1999-12-31T00:00:00Z"}, ev("x" * 129, 7), ev("u1", 8, device_id="d" * 129),
    ]
    good = ev("u9", 50)
    out = post(client, org_a, bad + [good]).json()
    assert out["accepted"] == 1 and out["rejected"] == len(bad) and out["received"] == len(bad) + 1
    reasons = " | ".join(x["reason"] for x in out["rejected_examples"])
    assert "unknown event_type" in reasons and "not an IP address" in reasons and "in the future" in reasons
    assert [x["index"] for x in out["rejected_examples"]][:3] == [0, 1, 2]


def test_content_never_gets_in(client, org_a):
    cases = [
        {"subject": "Q3 salaries"},                                   # unknown top-level field
        {"attributes": {"email_subject": "Q3 salaries"}},
        {"attributes": {"file_name": "salaries.xlsx"}},
        {"attributes": {"body": "hello"}},
        {"attributes": {"Title": "x"}},                               # not lowercase
        {"attributes": {"doc_title": "Budget"}},
        {"attributes": {"url": "https://example.org/private"}},
        {"attributes": {"note": "x" * 300}},
        {"attributes": {"a": {"nested": "object"}}},
        {"attributes": {f"k{i}": 1 for i in range(25)}},
        {"attributes": {"ok": "x" * 201}},
        {"attributes": "just text"},
    ]
    out = post(client, org_a, [ev("u1", i, **c) for i, c in enumerate(cases)]).json()
    assert out["accepted"] == 0 and out["rejected"] == len(cases), out["rejected_examples"]
    assert "never what was in a file" in out["rejected_examples"][1]["reason"]
    assert client.get("/overview", headers=org_a["admin"]).json()["events_total"] == 0


def test_attributes_that_are_fine(client, org_a):
    out = post(client, org_a, [ev("u1", 0, "drive_share", attributes={"doc_hash": "a1b2", "external": True, "visibility": "anyone",
                                                                      "scopes": ["drive", "mail"], "count": 3, "ratio": 0.5})]).json()
    assert out["accepted"] == 1


def test_batch_size_limit(client, org_a, settings):
    too_many = [ev("u1", i) for i in range(settings.max_batch_events + 1)]
    assert post(client, org_a, too_many).status_code == 413


def test_bad_or_missing_key(client, org_a):
    assert client.post("/ingest/events", json={"events": []}).status_code == 401
    assert client.post("/ingest/events", json={"events": []}, headers={"X-API-Key": "dm_deadbeef_" + "a" * 40}).status_code == 401
    assert client.post("/ingest/events", json={"events": []}, headers={"X-API-Key": org_a["key"][:-1] + "x"}).status_code == 401
    assert client.post("/ingest/events", json={"events": []}, headers={"Authorization": "Bearer " + org_a["key"]}).status_code == 401


def test_naive_timestamps_are_read_as_utc_and_offsets_converted(client, org_a):
    post(client, org_a, [{"user_id": "u1", "timestamp": "2026-03-02T09:00:00", "event_type": "logon"},
                         {"user_id": "u1", "timestamp": "2026-03-02T14:45:00+05:30", "event_type": "logon"}])
    from sqlalchemy import select
    from backend.app.models import StoredEvent
    with client.app.state.session_factory() as db:
        times = sorted(t.isoformat() for t in db.scalars(select(StoredEvent.timestamp)))
    assert times == ["2026-03-02T09:00:00+00:00", "2026-03-02T09:15:00+00:00"]


# ------------------------------------------------------------------------------------------------ CSV
def csv_upload(client, org, text, **form):
    return client.post("/ingest/csv", files={"file": ("events.csv", io.BytesIO(text.encode()), "text/csv")},
                       data=form, headers=org["keyh"])


def test_csv_with_our_column_names(client, org_a):
    text = ("user_id,timestamp,event_type,ip_address\n"
            "u1,2026-03-02T09:00:00Z,logon,10.0.0.1\nu1,2026-03-02T09:05:00Z,drive_view,10.0.0.1\n")
    r = csv_upload(client, org_a, text)
    assert r.status_code == 200 and r.json()["accepted"] == 2
    assert csv_upload(client, org_a, text).json()["duplicates"] == 2          # a re-upload is safe


def test_csv_with_their_columns_words_and_timezone(client, org_a):
    text = ("employee,time,action,result,subject\n"
            "e1,2026-03-02 09:00:00,LOGIN,ok,salary review\n"
            "e1,2026-03-02 09:10:00,USB,ok,private\n"
            "e2,garbage,LOGIN,ok,x\n"
            "e3,2026-03-02 09:00:00,teleport,ok,x\n")
    r = csv_upload(client, org_a, text, column_map='{"user_id":"employee","timestamp":"time","event_type":"action","outcome":"result"}',
                   event_type_map='{"LOGIN":"logon","USB":"device_connect"}', outcome_map='{"ok":"success"}', timezone="Asia/Kolkata")
    out = r.json()
    assert r.status_code == 200 and out["accepted"] == 2 and out["rejected"] == 2 and out["received"] == 4
    assert "subject" in out["note"]                                             # the content column was ignored and said so
    reasons = " ".join(x["reason"] for x in out["rejected_examples"])
    assert "not readable" in reasons and "unknown event_type" in reasons
    from sqlalchemy import select
    from backend.app.models import StoredEvent
    with client.app.state.session_factory() as db:
        first = min(db.scalars(select(StoredEvent.timestamp)))
    assert first.isoformat() == "2026-03-02T03:30:00+00:00"                     # 09:00 India time


def test_csv_errors_are_clear(client, org_a):
    r = csv_upload(client, org_a, "a,b\n1,2\n")
    assert r.status_code == 400 and "required column" in r.json()["detail"]
    assert csv_upload(client, org_a, "user_id,timestamp,event_type\nu,2026-03-02,logon\n", column_map="{not json").status_code == 422
    assert csv_upload(client, org_a, "user_id,timestamp,event_type\nu,2026-03-02,logon\n", column_map='{"bogus":"x"}').status_code == 400
    assert csv_upload(client, org_a, "user_id,timestamp,event_type\nu,2026-03-02,logon\n", timezone="Mars/Base").status_code == 400
    assert client.post("/ingest/csv", files={"file": ("e.csv", io.BytesIO(b""), "text/csv")}, headers=org_a["keyh"]).status_code == 400
    assert client.post("/ingest/csv", files={"file": ("e.csv", io.BytesIO(b"\xff\xfe\x00bad"), "text/csv")}, headers=org_a["keyh"]).status_code == 400


def test_csv_size_limit(client, org_a, settings):
    big = "user_id,timestamp,event_type\n" + "u1,2026-03-02T09:00:00Z,logon\n" * (settings.max_upload_mb * 40000)
    assert len(big) > settings.max_upload_mb * 1024 * 1024
    assert csv_upload(client, org_a, big).status_code == 413


def test_csv_attributes_column_goes_through_the_same_guard(client, org_a):
    text = ('user_id,timestamp,event_type,attributes\n'
            'u1,2026-03-02T09:00:00Z,drive_view,"{""doc_hash"": ""a1""}"\n'
            'u1,2026-03-02T09:01:00Z,drive_view,"{""file_name"": ""salaries.xlsx""}"\n'
            'u1,2026-03-02T09:02:00Z,drive_view,not json\n')
    out = csv_upload(client, org_a, text).json()
    assert out["accepted"] == 1 and out["rejected"] == 2


# ------------------------------------------------------------------------------------------------ users
def test_users_json_and_csv(client, org_a):
    r = client.post("/ingest/users", json={"users": [{"user_id": "u1", "role": "staff", "department": "Sales", "group": "/Sales",
                                                      "email": "U1@acme.test"}, {"user_id": "u2"}]}, headers=org_a["keyh"])
    assert r.json() == {"received": 2, "created": 2, "updated": 0}
    r = client.post("/ingest/users", json={"users": [{"user_id": "u1", "group": "/Support"}]}, headers=org_a["keyh"])
    assert r.json()["updated"] == 1
    one = client.get("/users/u1", headers=org_a["admin"]).json()
    assert one["group"] == "/Support" and one["role"] == "staff" and one["email"] == "u1@acme.test"   # unspecified fields kept
    csv = "user_id,role,group\nu3,staff,/Ops\nu4,staff,/Ops\n,x,y\n"
    out = client.post("/ingest/users/csv", files={"file": ("u.csv", io.BytesIO(csv.encode()), "text/csv")}, headers=org_a["keyh"]).json()
    assert out["created"] == 2 and out["received"] == 3
    assert client.post("/ingest/users/csv", files={"file": ("u.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")}, headers=org_a["keyh"]).status_code == 400
    assert client.post("/ingest/users", json={"users": [{"user_id": "u9", "email": "nope"}]}, headers=org_a["keyh"]).status_code == 422


def test_users_are_per_organisation(client, org_a, org_b):
    client.post("/ingest/users", json={"users": [{"user_id": "same-id", "group": "/A"}]}, headers=org_a["keyh"])
    client.post("/ingest/users", json={"users": [{"user_id": "same-id", "group": "/B"}]}, headers=org_b["keyh"])
    assert client.get("/users/same-id", headers=org_a["admin"]).json()["group"] == "/A"
    assert client.get("/users/same-id", headers=org_b["admin"]).json()["group"] == "/B"
