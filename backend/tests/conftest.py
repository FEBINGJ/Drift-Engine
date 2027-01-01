"""Shared fixtures for the backend tests.

By default every test gets its own SQLite file. To run the same tests on PostgreSQL:
    set TEST_DATABASE_URL=postgresql+psycopg2://drift:drift@localhost:5433/drift_test      (an EMPTY test database)
Every table is dropped and recreated before each test, so never point it at a database you care about.
"""
import os

import pytest
from fastapi.testclient import TestClient

from backend.app.cli import create_owner
from backend.app.core.config import Settings
from backend.app.core.db import Base
from backend.app.main import create_app
from backend.tests.helpers import OWNER, login


def _database_url(tmp_path) -> str:
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        from sqlalchemy import create_engine
        engine = create_engine(url)
        from backend.app import models  # noqa: F401
        Base.metadata.drop_all(engine)
        engine.dispose()
        return url
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(database_url=_database_url(tmp_path), secret_key="k" * 48, data_dir=tmp_path, scheduler_enabled=False,
                    password_iterations=1000, callback_retry_delays=(0.0, 0.0), login_max_failures=3,
                    callback_timeout_seconds=3.0)


@pytest.fixture
def app(settings):
    return create_app(settings, migrate_on_start=False)


@pytest.fixture
def client(app, settings):
    with TestClient(app) as c:
        create_owner(settings, *OWNER)
        yield c


@pytest.fixture
def owner(client):
    return login(client, *OWNER)


@pytest.fixture
def org_a(client, owner):
    """Organisation 'acme' (workspace profile) with an admin; returns a dict with api key and admin headers."""
    from backend.tests.helpers import make_org
    return make_org(client, owner, "acme", "admin@acme.test", profile="workspace")


@pytest.fixture
def org_b(client, owner):
    from backend.tests.helpers import make_org
    return make_org(client, owner, "globex", "admin@globex.test", profile="workspace")
