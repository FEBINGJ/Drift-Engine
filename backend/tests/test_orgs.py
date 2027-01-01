from backend.tests.helpers import PASSWORD, ev, login, make_org


def test_create_org_returns_api_key_once_and_lists_without_it(client, owner):
    r = client.post("/orgs", json={"org_id": "Demo-College", "name": "Demo College", "profile": "cert",
                                   "timezone": "Asia/Kolkata", "sensitivity": "high"}, headers=owner)
    assert r.status_code == 201
    body = r.json()
    assert body["org_id"] == "demo-college" and body["api_key"].startswith("dm_") and body["alert_threshold"] == 95.0
    listing = client.get("/orgs", headers=owner).json()
    assert [o["org_id"] for o in listing] == ["demo-college"] and "api_key" not in listing[0]
    assert "api_key_hash" not in str(listing)


def test_org_validation(client, owner):
    bad = [{"org_id": "x", "name": "X"}, {"org_id": "has space", "name": "X"}, {"org_id": "me", "name": "X"},
           {"org_id": "ok-org", "name": "X", "timezone": "Mars/Base"}, {"org_id": "ok-org", "name": "X", "profile": "other"},
           {"org_id": "ok-org", "name": "X", "sensitivity": "extreme"}]
    for payload in bad:
        assert client.post("/orgs", json=payload, headers=owner).status_code == 422, payload
    assert client.post("/orgs", json={"org_id": "ok-org", "name": "X"}, headers=owner).status_code == 201
    assert client.post("/orgs", json={"org_id": "ok-org", "name": "Again"}, headers=owner).status_code == 409


def test_admin_creation_rules(client, owner, org_a):
    assert client.post("/orgs/acme/admins", json={"email": "ADMIN@acme.test", "password": PASSWORD}, headers=owner).status_code == 409
    assert client.post("/orgs/acme/admins", json={"email": "not-an-email", "password": PASSWORD}, headers=owner).status_code == 422
    assert client.post("/orgs/acme/admins", json={"email": "b@acme.test", "password": "short"}, headers=owner).status_code == 422
    assert client.post("/orgs/nope/admins", json={"email": "c@acme.test", "password": PASSWORD}, headers=owner).status_code == 404


def test_org_admin_sees_only_their_own_organisation(client, owner, org_a, org_b):
    assert client.get("/orgs/acme", headers=org_a["admin"]).status_code == 200
    assert client.get("/orgs/globex", headers=org_a["admin"]).status_code == 404     # looks like it does not exist
    assert client.get("/orgs/nope", headers=org_a["admin"]).status_code == 404
    assert client.patch("/orgs/globex", json={"sensitivity": "high"}, headers=org_a["admin"]).status_code == 404
    assert client.post("/orgs/globex/api-key", headers=org_a["admin"]).status_code == 404


def test_org_admin_can_change_settings_but_not_owner_fields(client, org_a):
    ok = client.patch("/orgs/acme", json={"sensitivity": "low", "timezone": "Asia/Kolkata"}, headers=org_a["admin"])
    assert ok.status_code == 200 and ok.json()["alert_threshold"] == 99.5 and ok.json()["timezone"] == "Asia/Kolkata"
    for field in ({"name": "Hacked"}, {"is_active": False}, {"profile": "cert"}):
        assert client.patch("/orgs/acme", json=field, headers=org_a["admin"]).status_code == 403, field


def test_disabled_organisation_is_locked_out_everywhere(client, owner, org_a):
    assert client.patch("/orgs/acme", json={"is_active": False}, headers=owner).status_code == 200
    assert client.get("/overview", headers=org_a["admin"]).status_code == 403
    assert client.post("/ingest/events", json={"events": [ev()]}, headers=org_a["keyh"]).status_code == 403


def test_rotating_the_api_key_kills_the_old_one(client, org_a):
    assert client.post("/ingest/events", json={"events": [ev()]}, headers=org_a["keyh"]).status_code == 200
    new = client.post("/orgs/acme/api-key", headers=org_a["admin"]).json()["api_key"]
    assert client.post("/ingest/events", json={"events": [ev()]}, headers=org_a["keyh"]).status_code == 401
    assert client.post("/ingest/events", json={"events": [ev()]}, headers={"X-API-Key": new}).status_code == 200


def test_api_key_of_one_org_cannot_write_into_another(client, org_a, org_b):
    r = client.post("/ingest/events", json={"events": [ev(org_id="globex")]}, headers=org_a["keyh"]).json()
    assert r["accepted"] == 0 and r["rejected"] == 1 and "does not match" in r["rejected_examples"][0]["reason"]
    assert client.get("/overview", headers=org_b["admin"]).json()["events_total"] == 0


def test_callback_url_rules_and_one_time_secret(client, org_a):
    for bad in ("ftp://x.org/a", "not a url", "http://user:pw@127.0.0.1/x", "http://169.254.169.254/latest/meta-data"):
        assert client.patch("/orgs/acme", json={"lock_callback_url": bad}, headers=org_a["admin"]).status_code == 422, bad
    r = client.patch("/orgs/acme", json={"lock_callback_url": "http://127.0.0.1:9/lock"}, headers=org_a["admin"]).json()
    assert r["callback_secret"] and r["has_callback_secret"]
    again = client.patch("/orgs/acme", json={"lock_callback_url": "http://127.0.0.1:9/lock2"}, headers=org_a["admin"]).json()
    assert again["callback_secret"] is None            # the secret is shown once, not on every change
    assert "secret" not in str(client.get("/orgs/acme", headers=org_a["admin"]).json()).replace("has_callback_secret", "")
    new = client.post("/orgs/acme/callback-secret", headers=org_a["admin"]).json()["secret"]
    assert new != r["callback_secret"]
    cleared = client.patch("/orgs/acme", json={"lock_callback_url": ""}, headers=org_a["admin"]).json()
    assert cleared["lock_callback_url"] is None and not cleared["has_callback_secret"]
    assert client.post("/orgs/acme/callback-secret", headers=org_a["admin"]).status_code == 409


def test_private_callbacks_can_be_refused_by_the_server(settings):
    from backend.app.services.webhook import validate_callback_url
    import pytest
    assert validate_callback_url("http://127.0.0.1:8080/x", allow_private=True)
    with pytest.raises(ValueError):
        validate_callback_url("http://127.0.0.1:8080/x", allow_private=False)
    with pytest.raises(ValueError):
        validate_callback_url("http://10.1.2.3/x", allow_private=False)


def test_audit_log_scopes(client, owner, org_a, org_b):
    client.patch("/orgs/acme", json={"sensitivity": "high"}, headers=org_a["admin"])
    mine = client.get("/audit", headers=org_a["admin"]).json()
    assert {"login", "org_updated"} <= {e["action"] for e in mine}
    assert all(e["admin_id"] != 1 or e["action"] in ("org_created", "admin_created") for e in mine)   # the owner's logins are not theirs
    theirs = client.get("/audit", headers=org_b["admin"]).json()
    assert not any(e["action"] == "org_updated" for e in theirs)               # another organisation's actions are not visible
    platform = client.get("/audit", headers=owner).json()
    assert {"org_created", "admin_created"} <= {e["action"] for e in platform}
    assert "secret" not in str(platform) and "api_key" not in str(platform).replace("api_key_rotated", "")
