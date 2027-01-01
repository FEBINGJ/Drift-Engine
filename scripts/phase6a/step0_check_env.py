"""Step 0 - check that the backend packages work on this computer, before anything is created.

    python scripts/phase6a/step0_check_env.py

It builds the whole API in a temporary folder (a throw-away database), creates an owner, logs in and sends one event.
Nothing of yours is touched (no database or secret key is created). Prints READY FOR PHASE 6A at the end.
"""
import importlib
import os
import sys
import tempfile
import warnings
from pathlib import Path

from _common import ROOT, fail  # noqa: F401

warnings.filterwarnings("ignore", message=".*httpx.*")   # a notice about the test client of the web framework, not about your setup

PACKAGES = [("fastapi", "FastAPI"), ("uvicorn", "uvicorn (the web server)"), ("sqlalchemy", "SQLAlchemy"),
            ("alembic", "Alembic (database migrations)"), ("apscheduler", "APScheduler"), ("jwt", "PyJWT (login tokens)"),
            ("multipart", "python-multipart (file upload)"), ("httpx", "httpx")]


def ok(label, detail=""):
    print(f"  OK    {label}" + (f": {detail}" if detail else ""))


def main():
    print(f"Python {sys.version.split()[0]}\n")
    missing = []
    for mod, label in PACKAGES:
        try:
            m = importlib.import_module(mod)
            ok(label, getattr(m, "__version__", ""))
        except ImportError:
            missing.append(label)
            print(f"  MISSING {label}")
    if missing:
        fail("run:  python -m pip install -r requirements.txt   and then this step again.")
    if importlib.import_module("apscheduler").__version__.split(".")[0] != "3":
        fail("APScheduler 4 is installed but this project uses version 3:  python -m pip install \"apscheduler<4\"")

    from fastapi.testclient import TestClient
    from backend.app.cli import create_owner
    from backend.app.core.config import Settings
    from backend.app.main import create_app

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        s = Settings(database_url=f"sqlite:///{tmp.replace(os.sep, '/')}/check.db", secret_key="x" * 48,
                     data_dir=Path(tmp), scheduler_enabled=False, password_iterations=1000)
        with TestClient(create_app(s, migrate_on_start=True)) as c:        # migrate_on_start also tests Alembic
            ok("database migration", "tables created with Alembic in a temporary database")
            create_owner(s, "check@example.org", "A-long-test-password-1")
            r = c.post("/auth/login", data={"username": "check@example.org", "password": "A-long-test-password-1"})
            if r.status_code != 200:
                fail(f"login failed in the self-test: {r.text}")
            owner = {"Authorization": "Bearer " + r.json()["access_token"]}
            ok("login", "platform owner can log in and gets a token")
            o = c.post("/orgs", json={"org_id": "selftest", "name": "Self test", "profile": "workspace"}, headers=owner).json()
            e = c.post("/ingest/events", json={"events": [{"user_id": "u1", "timestamp": "2026-03-02T09:00:00Z", "event_type": "logon"}]},
                       headers={"X-API-Key": o["api_key"]}).json()
            if e.get("accepted") != 1:
                fail(f"sending an event failed in the self-test: {e}")
            ok("API key and event upload", "1 event accepted")
        db_url = os.getenv("DATABASE_URL") or Settings().database_url   # reads settings without creating the secret-key file
    ok("settings", "database: " + (db_url.split("@")[-1] if "@" in db_url else db_url))
    print("\nREADY FOR PHASE 6A")
    print("Next: python scripts/phase6a/step1_setup.py")


if __name__ == "__main__":
    main()
