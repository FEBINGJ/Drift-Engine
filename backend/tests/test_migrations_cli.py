import os

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from backend.app import models  # noqa: F401
from backend.app.cli import create_owner, main, reset_password
from backend.app.core.config import Settings
from backend.app.core.db import Base
from backend.app.core.migrate import upgrade


def _url(tmp_path):
    return os.getenv("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"


def _wipe(url):
    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    engine.dispose()


def test_migration_builds_exactly_the_tables_the_models_describe(tmp_path):
    url = _url(tmp_path)
    _wipe(url)
    upgrade(url)
    upgrade(url)                                   # running it again changes nothing
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
        assert diff == [], diff
        assert set(inspect(engine).get_table_names()) >= {"organisations", "admins", "events", "alerts", "daily_scores",
                                                         "monitored_users", "score_runs", "audit_log", "alembic_version",
                                                         "uploads", "org_mappings", "org_models"}
    finally:
        engine.dispose()
        _wipe(url)


def test_create_owner_rules(tmp_path):
    url = _url(tmp_path)
    _wipe(url)
    s = Settings(database_url=url, secret_key="k" * 48, data_dir=tmp_path, password_iterations=1000)
    upgrade(url)
    import pytest
    with pytest.raises(ValueError, match="valid e-mail"):
        create_owner(s, "nope", "Long-enough-pass-1")
    with pytest.raises(ValueError, match="at least"):
        create_owner(s, "o@example.org", "short")
    assert "created" in create_owner(s, "O@Example.org", "Long-enough-pass-1")
    with pytest.raises(ValueError, match="already exists"):
        create_owner(s, "o@example.org", "Long-enough-pass-1")
    with pytest.raises(ValueError, match="platform owner already exists"):
        create_owner(s, "other@example.org", "Long-enough-pass-1")
    assert "New password" in reset_password(s, "o@example.org", "Another-long-pass-2")
    with pytest.raises(ValueError, match="no admin"):
        reset_password(s, "ghost@example.org", "Another-long-pass-2")
    _wipe(url)


def test_cli_migrate_prints_and_returns_zero(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", _url(tmp_path))
    monkeypatch.setenv("DRIFT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SECRET_KEY", "k" * 48)
    _wipe(_url(tmp_path))
    assert main(["migrate"]) == 0 and "up to date" in capsys.readouterr().out
    _wipe(_url(tmp_path))


def test_settings_secret_is_created_once_and_reused(tmp_path, monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.setenv("DRIFT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    a, b = Settings.from_env(), Settings.from_env()
    assert len(a.secret_key) >= 32 and a.secret_key == b.secret_key and (tmp_path / ".secret_key").is_file()
    assert a.database_url.startswith("sqlite:///") and a.database_url.endswith("drift.db")
    monkeypatch.setenv("SECRET_KEY", "too-short")
    import pytest
    with pytest.raises(SystemExit):
        Settings.from_env()
    monkeypatch.setenv("SECRET_KEY", "change-me-before-real-use")        # the old placeholder is never used as a key
    assert Settings.from_env().secret_key == a.secret_key


def test_health_endpoints(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}


def test_huge_request_body_is_refused_early(settings):
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    small = settings.with_(max_upload_mb=1)
    with TestClient(create_app(small, migrate_on_start=False)) as c:
        r = c.post("/ingest/csv", files={"file": ("big.csv", b"a,b\n" + b"x" * (1024 * 1024 + 200_000))})
        assert r.status_code == 413           # refused on its size, before any login or key check
