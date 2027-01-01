"""The database tables. Activity only, never content (see docs/backend.md for what is stored)."""
from __future__ import annotations

import datetime as _dt
from datetime import datetime
from typing import Optional

from sqlalchemy import (JSON, BigInteger, Boolean, Date, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint,
                        true)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.db import Base, UTCDateTime, utcnow

# a 64-bit id on PostgreSQL, a plain integer id on SQLite (SQLite only auto-numbers INTEGER primary keys)
BigId = BigInteger().with_variant(Integer, "sqlite")
Json = JSON().with_variant(JSONB, "postgresql")

PROFILES = ("cert", "workspace")
SENSITIVITIES = ("low", "medium", "high")
ROLES = ("platform_owner", "org_admin")
ALERT_STATUSES = ("open", "safe", "suspicious", "locked")


class Organisation(Base):
    __tablename__ = "organisations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)  # the short name used in events and URLs
    name: Mapped[str] = mapped_column(String(200))
    profile: Mapped[str] = mapped_column(String(20), default="cert")           # which feature profile scores this organisation
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")           # days and "off hours" are read in this zone
    sensitivity: Mapped[str] = mapped_column(String(10), default="medium")
    api_key_prefix: Mapped[str] = mapped_column(String(8), unique=True, index=True)
    api_key_hash: Mapped[str] = mapped_column(String(64))
    lock_callback_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    lock_callback_secret: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_ingest_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    model_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())    # Phase 6c: use the learned model
    model_weight: Mapped[float] = mapped_column(Float, default=0.7, server_default="0.7")        # its share of the final risk (0 to 1)

    admins: Mapped[list["Admin"]] = relationship(back_populates="organisation")


class Admin(Base):
    __tablename__ = "admins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20))
    org_pk: Mapped[Optional[int]] = mapped_column(ForeignKey("organisations.id"), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1)       # raised on password change: older tokens stop working
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    organisation: Mapped[Optional[Organisation]] = relationship(back_populates="admins")


class MonitoredUser(Base):
    """A person (or account) whose activity is monitored. `email` is optional and only there so the admin knows who to lock."""
    __tablename__ = "monitored_users"
    __table_args__ = (UniqueConstraint("org_pk", "user_id", name="uq_user_per_org"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(128))
    role: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    department: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    group: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)   # the peer group
    email: Mapped[Optional[str]] = mapped_column(String(254), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class StoredEvent(Base):
    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("org_pk", "event_key", name="uq_event_key"),
        Index("ix_events_org_user_time", "org_pk", "user_id", "timestamp"),
        Index("ix_events_org_time", "org_pk", "timestamp"),
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"))
    user_id: Mapped[str] = mapped_column(String(128))
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime)
    event_type: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(10), default="success")
    device_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    attributes: Mapped[dict] = mapped_column(Json, default=dict)
    event_key: Mapped[str] = mapped_column(String(64))   # de-duplication key: the client's event_id, or a hash of the event
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DailyScore(Base):
    __tablename__ = "daily_scores"
    __table_args__ = (
        UniqueConstraint("org_pk", "user_id", "date", name="uq_score_day"),
        Index("ix_scores_org_date", "org_pk", "date"),
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"))
    user_id: Mapped[str] = mapped_column(String(128))
    date: Mapped[_dt.date] = mapped_column(Date)
    scored: Mapped[bool] = mapped_column(Boolean, default=False)    # false during the user's warm-up days
    risk: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    signal: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # "spike" or "drift"
    top_factors: Mapped[list] = mapped_column(Json, default=list)
    drift_risk: Mapped[Optional[float]] = mapped_column(Float, nullable=True)   # the Phase 3 score alone (Phase 6c)
    model_risk: Mapped[Optional[float]] = mapped_column(Float, nullable=True)   # the learned model alone; empty without a model
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("org_pk", "user_id", "date", name="uq_alert_day"),
        Index("ix_alerts_org_status", "org_pk", "status"),
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"))
    user_id: Mapped[str] = mapped_column(String(128))
    date: Mapped[_dt.date] = mapped_column(Date)
    risk: Mapped[float] = mapped_column(Float)
    signal: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    top_factors: Mapped[list] = mapped_column(Json, default=list)
    drift_risk: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    model_risk: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open")
    lock_delivery: Mapped[str] = mapped_column(String(10), default="none")  # none, delivered or failed
    lock_detail: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    decided_by: Mapped[Optional[int]] = mapped_column(ForeignKey("admins.id"), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class ScoreRun(Base):
    __tablename__ = "score_runs"
    __table_args__ = (Index("ix_runs_org_started", "org_pk", "started_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"))
    trigger: Mapped[str] = mapped_column(String(10))        # "schedule", "manual" or "upload"
    status: Mapped[str] = mapped_column(String(10))         # running, ok or error
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    events_used: Mapped[int] = mapped_column(Integer, default=0)
    user_days_scored: Mapped[int] = mapped_column(Integer, default=0)
    alerts_created: Mapped[int] = mapped_column(Integer, default=0)
    alerts_updated: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    model_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # the learned model used, if any (Phase 6c)


class AuditEntry(Base):
    """Who did what, and when. Never holds passwords, keys or secrets."""
    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_org_time", "org_pk", "at"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey("admins.id"), nullable=True)
    org_pk: Mapped[Optional[int]] = mapped_column(ForeignKey("organisations.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(50))
    target: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    detail: Mapped[dict] = mapped_column(Json, default=dict)
    ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)


class OrgMapping(Base):
    """How an organisation's own CSV columns and words map to ours. Saved once, reused by every later upload."""
    __tablename__ = "org_mappings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"), unique=True)
    column_map: Mapped[dict] = mapped_column(Json, default=dict)         # our field -> their column
    event_type_map: Mapped[dict] = mapped_column(Json, default=dict)     # their action word -> our event type
    outcome_map: Mapped[dict] = mapped_column(Json, default=dict)        # their result word -> success / failure
    timezone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)      # for times without an offset
    date_format: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)   # for times that are not ISO 8601
    updated_by: Mapped[Optional[int]] = mapped_column(ForeignKey("admins.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


UPLOAD_STATUSES = ("queued", "processing", "done", "failed", "interrupted")
SCORING_STATUSES = ("none", "queued", "running", "done", "error", "skipped")


class Upload(Base):
    """One file sent in: what it was, what came of it. Counts and row numbers only, never the rows themselves."""
    __tablename__ = "uploads"
    __table_args__ = (Index("ix_uploads_org_id", "org_pk", "id"), Index("ix_uploads_org_hash", "org_pk", "sha256"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"))
    admin_id: Mapped[Optional[int]] = mapped_column(ForeignKey("admins.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(10))                     # "dashboard" (admin login) or "api" (API key)
    kind: Mapped[str] = mapped_column(String(10))                       # "events" or "users"
    filename: Mapped[str] = mapped_column(String(120))
    bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="queued")
    rows_read: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    summary: Mapped[dict] = mapped_column(Json, default=dict)           # time range, users, reasons, mapping used ...
    rejections: Mapped[list] = mapped_column(Json, default=list)        # [[row, reason], ...], capped
    scoring_status: Mapped[str] = mapped_column(String(10), default="none")
    score_run_id: Mapped[Optional[int]] = mapped_column(ForeignKey("score_runs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)


MODEL_STATUSES = ("training", "ready", "failed", "retired")


class OrgModelRow(Base):
    """One trained model of an organisation (Phase 6c). Weights are plain arrays, never a pickle."""
    __tablename__ = "org_models"
    __table_args__ = (UniqueConstraint("org_pk", "version", name="uq_model_version"), Index("ix_models_org_id", "org_pk", "id"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_pk: Mapped[int] = mapped_column(ForeignKey("organisations.id"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="training")
    trigger: Mapped[str] = mapped_column(String(10))                    # "auto", "manual"
    profile: Mapped[str] = mapped_column(String(20))
    signature: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)   # what the inputs mean (features, order)
    init: Mapped[str] = mapped_column(String(10), default="scratch")    # "scratch" or "federated"
    n_inputs: Mapped[int] = mapped_column(Integer, default=0)
    train_days: Mapped[int] = mapped_column(Integer, default=0)         # user-days trained on
    val_days: Mapped[int] = mapped_column(Integer, default=0)           # user-days kept back to stop training
    users: Mapped[int] = mapped_column(Integer, default=0)
    first_date: Mapped[Optional[_dt.date]] = mapped_column(Date, nullable=True)
    last_date: Mapped[Optional[_dt.date]] = mapped_column(Date, nullable=True)   # newest day of data seen
    val_error: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    epochs_run: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    stats: Mapped[dict] = mapped_column(Json, default=dict)
    weights: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)  # dropped for old versions
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime, nullable=True)
