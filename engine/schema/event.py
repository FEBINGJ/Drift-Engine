"""The common event format: the contract between any client app and the engine."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

import pandas as pd
from pydantic import BaseModel, Field, field_validator


class EventType(str, Enum):
    LOGON = "logon"
    LOGOFF = "logoff"
    FAILED_LOGON = "failed_logon"
    PASSWORD_CHANGE = "password_change"
    DEVICE_CONNECT = "device_connect"
    DEVICE_DISCONNECT = "device_disconnect"
    FILE_COPY = "file_copy"
    EMAIL_SEND = "email_send"
    WEB_VISIT = "web_visit"
    ATTENDANCE_MARKED = "attendance_marked"
    GATE_ENTRY = "gate_entry"
    GATE_EXIT = "gate_exit"
    # Google Workspace (Phase 3.5)
    DRIVE_VIEW = "drive_view"
    DRIVE_DOWNLOAD = "drive_download"
    DRIVE_EDIT = "drive_edit"
    DRIVE_DELETE = "drive_delete"
    DRIVE_SHARE = "drive_share"
    DRIVE_COPY = "drive_copy"
    OAUTH_GRANT = "oauth_grant"


class Outcome(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"


class Event(BaseModel):
    """One thing a user did. Activity only, never content."""

    org_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    timestamp: datetime
    event_type: EventType
    outcome: Outcome = Outcome.SUCCESS
    device_id: Optional[str] = None
    ip_address: Optional[str] = None
    location: Optional[str] = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp")
    @classmethod
    def _to_utc(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc)


class UserRecord(BaseModel):
    """Who a user is, used for peer-group comparison."""

    org_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    role: Optional[str] = None
    department: Optional[str] = None  # department, or class/section for a college
    group: Optional[str] = None  # peer group used for comparison


EVENT_COLUMNS = [
    "org_id", "user_id", "timestamp", "event_type", "outcome",
    "device_id", "ip_address", "location", "attributes",
]
REQUIRED_COLUMNS = ["org_id", "user_id", "timestamp", "event_type"]


def validate_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Check a DataFrame of events against the contract and return it in canonical form.

    Raises ValueError if a required column is missing or an event type is unknown.
    Timestamps are converted to UTC, a missing outcome becomes "success",
    and missing optional columns are added as empty.
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")
    valid = {e.value for e in EventType}
    unknown = sorted(set(df["event_type"].astype(str)) - valid)
    if unknown:
        raise ValueError(f"unknown event types: {unknown}")
    out = df.copy()
    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=True)
    if "outcome" not in out.columns:
        out["outcome"] = Outcome.SUCCESS.value
    for col in EVENT_COLUMNS:
        if col not in out.columns:
            out[col] = None
    return out[EVENT_COLUMNS]
