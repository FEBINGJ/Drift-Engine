"""Settings, read from environment variables (see .env.example). Nothing here needs to be set for a first run.

`Settings.from_env()` is called once when the app is created, so tests can build their own `Settings(...)`.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional, Tuple

ROOT = Path(__file__).resolve().parents[3]  # the project folder (the one that holds backend/ and engine/)

# How many days of a risk percentile an alert must reach, by the organisation's "sensitivity" setting.
# risk is a percentile inside the organisation (Phase 3), so 98 means "among the top 2% of user-days".
SENSITIVITY_THRESHOLDS = {"low": 99.5, "medium": 98.0, "high": 95.0}


def _bool(value: Optional[str], default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        raise SystemExit(f"Setting {name}={raw!r} must be a whole number.") from None


def _load_or_create_secret(data_dir: Path) -> str:
    """The signing key for login tokens. Created once and kept in data/.secret_key so a restart does not log everyone out."""
    path = data_dir / ".secret_key"
    if path.is_file():
        value = path.read_text(encoding="utf-8").strip()
        if len(value) >= 32:
            return value
    data_dir.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(48)
    path.write_text(value, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:  # Windows: permissions work differently, the file is still in the user's own folder
        pass
    return value


@dataclass(frozen=True)
class Settings:
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'drift.db').as_posix()}"
    secret_key: str = ""
    token_minutes: int = 480
    # scoring
    scheduler_enabled: bool = True
    scoring_interval_minutes: int = 60          # 0 turns the scheduled job off (manual runs still work)
    score_lookback_days: int = 200              # calendar days of events read for each scoring run
    score_keep_days: int = 120                  # days of daily scores kept for the user page
    alert_lookback_days: int = 3                # a scheduled run raises alerts for the last N days of data
    max_new_alerts_per_run: int = 500
    # uploads
    max_batch_events: int = 5000
    max_upload_mb: int = 50
    model_min_user_days: int = 500              # Phase 6c: smallest history (scored user-days) a model is trained on
    model_min_users: int = 10                   # ... users with scores
    model_min_days: int = 21                    # ... different days with scores
    model_retrain_days: int = 7                 # an older model is retrained once at least 3 newer days of data exist
    model_epochs: int = 100                     # training stops earlier when validation stops improving
    federated_model_path: Optional[str] = None  # cert profile: start from this Phase 5 global model (default: data/processed/federated/federated_global.pt)
    preview_max_rows: int = 100_000             # a file check reads at most this many rows
    score_after_upload: bool = True             # a dashboard upload starts scoring by itself when it has new events
    score_busy_retries: int = 6                 # if a scoring run is already going, try again this many times ...
    score_busy_wait_seconds: float = 10.0       # ... waiting this long between tries (then the hourly job picks it up)
    # lock callback
    allow_private_callbacks: bool = True        # a college or company system is usually on a private network; turn off if hosted publicly
    callback_timeout_seconds: float = 10.0
    callback_retry_delays: Tuple[float, ...] = (0.5, 1.5)
    # logins
    password_iterations: int = 600_000
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    cors_origins: Tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    data_dir: Path = field(default_factory=lambda: ROOT / "data")

    def with_(self, **changes) -> "Settings":
        return replace(self, **changes)

    @classmethod
    def from_env(cls) -> "Settings":
        base = cls()
        data_dir = Path(os.getenv("DRIFT_DATA_DIR") or base.data_dir)
        database_url = os.getenv("DATABASE_URL") or f"sqlite:///{(data_dir / 'drift.db').as_posix()}"
        secret = os.getenv("SECRET_KEY", "").strip()
        if secret in ("", "change-me-before-real-use"):
            secret = _load_or_create_secret(data_dir)
        elif len(secret) < 32:
            raise SystemExit("SECRET_KEY must be at least 32 characters (or leave it unset to have one created).")
        origins = os.getenv("CORS_ORIGINS")
        return cls(
            database_url=database_url,
            secret_key=secret,
            token_minutes=_int("TOKEN_MINUTES", base.token_minutes),
            scheduler_enabled=_bool(os.getenv("SCHEDULER_ENABLED"), base.scheduler_enabled),
            scoring_interval_minutes=_int("SCORING_INTERVAL_MINUTES", base.scoring_interval_minutes),
            score_lookback_days=_int("SCORE_LOOKBACK_DAYS", base.score_lookback_days),
            score_keep_days=_int("SCORE_KEEP_DAYS", base.score_keep_days),
            alert_lookback_days=_int("ALERT_LOOKBACK_DAYS", base.alert_lookback_days),
            max_new_alerts_per_run=_int("MAX_NEW_ALERTS_PER_RUN", base.max_new_alerts_per_run),
            max_batch_events=_int("MAX_BATCH_EVENTS", base.max_batch_events),
            max_upload_mb=_int("MAX_UPLOAD_MB", base.max_upload_mb),
            preview_max_rows=_int("PREVIEW_MAX_ROWS", base.preview_max_rows),
            model_min_user_days=_int("MODEL_MIN_USER_DAYS", base.model_min_user_days),
            model_min_users=_int("MODEL_MIN_USERS", base.model_min_users),
            model_min_days=_int("MODEL_MIN_DAYS", base.model_min_days),
            model_retrain_days=_int("MODEL_RETRAIN_DAYS", base.model_retrain_days),
            model_epochs=_int("MODEL_EPOCHS", base.model_epochs),
            federated_model_path=os.getenv("FEDERATED_MODEL_PATH") or base.federated_model_path,
            score_after_upload=_bool(os.getenv("SCORE_AFTER_UPLOAD"), base.score_after_upload),
            allow_private_callbacks=_bool(os.getenv("ALLOW_PRIVATE_CALLBACKS"), base.allow_private_callbacks),
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()) if origins else base.cors_origins,
            data_dir=data_dir,
        )


def get_settings() -> Settings:
    return Settings.from_env()
