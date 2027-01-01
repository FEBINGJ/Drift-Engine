import time

import jwt
from sqlalchemy import select

from backend.app.core.security import hash_password, make_token, verify_password, hash_api_key, new_api_key, split_api_key
from backend.tests.helpers import OWNER, PASSWORD, login, make_org


def test_password_hash_roundtrip_and_salt():
    a, b = hash_password("correct horse battery", 1000), hash_password("correct horse battery", 1000)
    assert a != b and verify_password("correct horse battery", a) and not verify_password("wrong", a)
    assert not verify_password("x", "garbage") and not verify_password("x", "bcrypt$1$a$b")


def test_api_key_shape_and_hash():
    key, prefix, h = new_api_key()
    assert split_api_key(key) == prefix and hash_api_key(key) == h and key not in h
    assert split_api_key("dm_short_x") is None and split_api_key("nonsense") is None


def test_login_ok_and_me(client, owner):
    me = client.get("/auth/me", headers=owner).json()
    assert me["email"] == OWNER[0] and me["role"] == "platform_owner" and me["org_id"] is None


def test_login_wrong_password_and_unknown_user_look_the_same(client):
    a = client.post("/auth/login", data={"username": OWNER[0], "password": "nope-nope-nope"})
    b = client.post("/auth/login", data={"username": "nobody@example.org", "password": "nope-nope-nope"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_no_token_or_bad_token_is_401(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401


def test_token_signed_with_another_key_or_expired_is_refused(client, settings):
    token, _ = make_token("another-key-another-key-another-key-xx", 1, 1, 60)
    assert client.get("/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401
    expired, _ = make_token(settings.secret_key, 1, 1, -5)
    assert client.get("/auth/me", headers={"Authorization": "Bearer " + expired}).status_code == 401
    none_alg = jwt.encode({"sub": "1", "ver": 1, "exp": int(time.time()) + 600}, key=None, algorithm="none")
    assert client.get("/auth/me", headers={"Authorization": "Bearer " + none_alg}).status_code == 401


def test_account_locks_after_repeated_failures(client):
    for _ in range(3):
        assert client.post("/auth/login", data={"username": OWNER[0], "password": "bad-bad-bad-bad"}).status_code == 401
    r = client.post("/auth/login", data={"username": OWNER[0], "password": OWNER[1]})
    assert r.status_code == 429          # even the right password is refused while locked


def test_change_password_ends_old_sessions(client, owner):
    r = client.post("/auth/change-password", json={"current_password": OWNER[1], "new_password": "A-brand-new-pass-9"}, headers=owner)
    assert r.status_code == 200
    assert client.get("/auth/me", headers=owner).status_code == 401           # the old token is dead
    new = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert client.get("/auth/me", headers=new).status_code == 200
    assert client.post("/auth/login", data={"username": OWNER[0], "password": OWNER[1]}).status_code == 401


def test_change_password_checks_current_and_strength(client, owner):
    assert client.post("/auth/change-password", json={"current_password": "wrong-wrong-1", "new_password": "A-brand-new-pass-9"}, headers=owner).status_code == 400
    assert client.post("/auth/change-password", json={"current_password": OWNER[1], "new_password": "short"}, headers=owner).status_code == 422
    assert client.post("/auth/change-password", json={"current_password": OWNER[1], "new_password": "aaaaaaaaaaaa"}, headers=owner).status_code == 422


def test_disabled_admin_loses_access_at_once(client, owner, org_a):
    assert client.get("/overview", headers=org_a["admin"]).status_code == 200
    admins = client.get("/orgs/acme/admins", headers=owner).json()
    assert client.patch(f"/admins/{admins[0]['id']}", json={"is_active": False}, headers=owner).status_code == 200
    assert client.get("/overview", headers=org_a["admin"]).status_code == 401
    assert client.post("/auth/login", data={"username": "admin@acme.test", "password": PASSWORD}).status_code == 401


def test_owner_cannot_read_organisation_data_and_admin_cannot_manage_platform(client, owner, org_a):
    for path in ("/overview", "/alerts", "/users", "/scoring/runs"):
        assert client.get(path, headers=owner).status_code == 403, path
    assert client.post("/orgs", json={"org_id": "x1", "name": "X"}, headers=org_a["admin"]).status_code == 403
    assert client.get("/orgs", headers=org_a["admin"]).status_code == 403
    assert client.post("/orgs/acme/admins", json={"email": "z@z.org", "password": PASSWORD}, headers=org_a["admin"]).status_code == 403


def test_every_protected_route_refuses_anonymous_requests(client):
    for method, path in [("get", "/orgs"), ("get", "/alerts"), ("get", "/users"), ("get", "/overview"), ("get", "/audit"),
                         ("post", "/scoring/run"), ("get", "/orgs/acme"), ("post", "/orgs/acme/api-key"),
                         ("post", "/alerts/1/decision"), ("get", "/users/u1"), ("patch", "/admins/1")]:
        assert getattr(client, method)(path).status_code in (401, 422), (method, path)
    for path in ("/ingest/events", "/ingest/users"):
        assert client.post(path, json={"events": [], "users": []}).status_code == 401
