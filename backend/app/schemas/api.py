"""Request and response shapes of the API (pydantic)."""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

ORG_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")
RESERVED_ORG_IDS = {"me", "new", "admin", "api"}


# ----------------------------------------------------------------------------------------------------------- auth
class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
    org_id: Optional[str] = None


class AdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    role: str
    org_id: Optional[str] = None
    is_active: bool
    last_login_at: Optional[datetime] = None


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


class AdminCreateIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("not a valid e-mail address")
        return v


class AdminUpdateIn(BaseModel):
    is_active: Optional[bool] = None
    new_password: Optional[str] = None


# ----------------------------------------------------------------------------------------------------------- organisations
class OrgCreateIn(BaseModel):
    org_id: str
    name: str = Field(min_length=1, max_length=200)
    profile: Literal["cert", "workspace"] = "cert"
    timezone: str = "UTC"
    sensitivity: Literal["low", "medium", "high"] = "medium"

    @field_validator("org_id")
    @classmethod
    def _org_id(cls, v: str) -> str:
        v = v.strip().lower()
        if not ORG_ID_RE.match(v) or v in RESERVED_ORG_IDS:
            raise ValueError("org_id must be 2-40 characters: lowercase letters, digits, - or _, starting with a letter or digit")
        return v


class OrgUpdateIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    profile: Optional[Literal["cert", "workspace"]] = None
    is_active: Optional[bool] = None
    timezone: Optional[str] = None
    sensitivity: Optional[Literal["low", "medium", "high"]] = None
    lock_callback_url: Optional[str] = Field(default=None, max_length=500)  # "" removes it


class OrgOut(BaseModel):
    org_id: str
    name: str
    profile: str
    timezone: str
    sensitivity: str
    alert_threshold: float
    is_active: bool
    lock_callback_url: Optional[str] = None
    has_callback_secret: bool = False
    created_at: datetime
    last_ingest_at: Optional[datetime] = None
    users: int = 0
    events: int = 0


class OrgCreatedOut(OrgOut):
    api_key: str  # shown once


class SecretOut(BaseModel):
    org_id: str
    secret: str  # shown once


class ApiKeyOut(BaseModel):
    org_id: str
    api_key: str  # shown once


# ----------------------------------------------------------------------------------------------------------- ingest
class EventsIn(BaseModel):
    events: list[Any]


class RejectedItem(BaseModel):
    index: int
    reason: str


class IngestOut(BaseModel):
    received: int
    accepted: int
    duplicates: int
    rejected: int
    rejected_examples: list[RejectedItem] = []
    note: Optional[str] = None


class UserIn(BaseModel):
    model_config = ConfigDict(extra="forbid")   # an unknown field is an error, so content cannot ride along
    user_id: str = Field(min_length=1, max_length=128)
    role: Optional[str] = Field(default=None, max_length=100)
    department: Optional[str] = Field(default=None, max_length=100)
    group: Optional[str] = Field(default=None, max_length=100)
    email: Optional[str] = Field(default=None, max_length=254)


    @field_validator("user_id", "role", "department", "group", "email")
    @classmethod
    def _clean(cls, v):
        if v is None:
            return v
        v = v.strip()
        if any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise ValueError("must not contain control characters")
        return v

    @field_validator("user_id")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v:
            raise ValueError("user_id must not be blank")
        return v


class UsersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    users: list[UserIn]


class UsersOut(BaseModel):
    received: int
    created: int
    updated: int


# ----------------------------------------------------------------------------------------------------------- scoring
class ScoreRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    trigger: str
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    events_used: int
    user_days_scored: int
    alerts_created: int
    alerts_updated: int
    model_version: Optional[int] = None
    note: Optional[str] = None
    error: Optional[str] = None


# ----------------------------------------------------------------------------------------------------------- alerts and users
class AlertOut(BaseModel):
    id: int
    user_id: str
    user_email: Optional[str] = None
    date: date
    risk: float
    drift_risk: Optional[float] = None
    model_risk: Optional[float] = None
    signal: Optional[str] = None
    top_factors: list = []
    status: str
    lock_delivery: str
    lock_detail: Optional[str] = None
    note: Optional[str] = None
    decided_by: Optional[str] = None
    decided_at: Optional[datetime] = None
    created_at: datetime


class AlertPage(BaseModel):
    total: int
    items: list[AlertOut]


class DecisionIn(BaseModel):
    action: Literal["safe", "suspicious", "lock"]
    note: Optional[str] = Field(default=None, max_length=1000)


class AlertDetailOut(AlertOut):
    history: list[dict] = []
    recent_risk: list[dict] = []


class UserSummary(BaseModel):
    user_id: str
    email: Optional[str] = None
    role: Optional[str] = None
    department: Optional[str] = None
    group: Optional[str] = None
    latest_date: Optional[date] = None
    latest_risk: Optional[float] = None
    max_risk_30d: Optional[float] = None
    open_alerts: int = 0


class UserPage(BaseModel):
    total: int
    items: list[UserSummary]


class UserDetail(UserSummary):
    risk_series: list[dict] = []
    alerts: list[AlertOut] = []


class OverviewOut(BaseModel):
    org_id: str
    name: str
    users: int
    events_total: int
    events_last_24h: int
    last_event_at: Optional[datetime] = None
    last_ingest_at: Optional[datetime] = None
    open_alerts: int
    alerts_by_status: dict[str, int]
    last_score_run: Optional[ScoreRunOut] = None
    alert_threshold: float
    lock_callback_configured: bool


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    at: datetime
    admin_id: Optional[int] = None
    action: str
    target: Optional[str] = None
    detail: dict = {}


class OrgUpdatedOut(OrgOut):
    callback_secret: Optional[str] = None  # only set when a new secret was just created: shown once


# ----------------------------------------------------------------------------------------------------------- the model (6c)
class ModelVersionOut(BaseModel):
    version: int
    status: str
    trigger: str
    init: Optional[str] = None
    train_days: Optional[int] = None
    val_days: Optional[int] = None
    users: Optional[int] = None
    first_date: Optional[date] = None
    last_date: Optional[date] = None
    val_error: Optional[float] = None
    epochs_run: Optional[int] = None
    seconds: Optional[float] = None
    note: Optional[str] = None
    started_at: datetime
    finished_at: Optional[datetime] = None


class ModelEligibility(BaseModel):
    have_user_days: int
    have_users: int
    have_days: int
    need_user_days: int
    need_users: int
    need_days: int
    enough: bool


class ModelStatusOut(BaseModel):
    enabled: bool
    weight: float
    torch_available: bool
    in_use: Optional[ModelVersionOut] = None
    training: bool
    eligibility: ModelEligibility
    attempts: list[ModelVersionOut] = []
    retrain_after_days: int


class ModelSettingsIn(BaseModel):
    enabled: Optional[bool] = None
    weight: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="share of the model in the final risk, 0 to 1")
