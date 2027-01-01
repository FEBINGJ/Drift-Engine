"""Organisations, their API keys, the lock callback and their admins.

The platform owner creates organisations and admins. An organisation admin manages their own organisation's settings.
The platform owner can NOT read an organisation's users, events or alerts (those endpoints need an organisation admin).
"""
from __future__ import annotations

import re

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.deps import client_ip, current_admin, get_db, get_settings_dep, require_owner
from backend.app.core.security import (PasswordTooWeak, check_password_rules, hash_password, new_api_key,
                                       new_callback_secret)
from backend.app.models import Admin, MonitoredUser, Organisation, StoredEvent
from backend.app.schemas.api import (AdminCreateIn, AdminOut, AdminUpdateIn, ApiKeyOut, OrgCreatedOut, OrgCreateIn, OrgOut,
                                     OrgUpdatedOut, OrgUpdateIn, SecretOut)
from backend.app.services import audit
from backend.app.services.scoring import alert_threshold
from backend.app.services.webhook import validate_callback_url

router = APIRouter(prefix="/orgs", tags=["organisations"])
admins_router = APIRouter(prefix="/admins", tags=["organisations"])


def _check_timezone(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", name or ""):
        raise HTTPException(422, "unknown time zone. Use a name like 'UTC' or 'Asia/Kolkata'.")
    try:
        pd.Timestamp("2026-01-01", tz="UTC").tz_convert(name)
    except Exception:
        raise HTTPException(422,
                            f"unknown time zone '{name}'. Use a name like 'UTC' or 'Asia/Kolkata'.") from None
    return name


def org_out(db: Session, org: Organisation) -> OrgOut:
    users = db.scalar(select(func.count()).select_from(MonitoredUser).where(MonitoredUser.org_pk == org.id)) or 0
    events = db.scalar(select(func.count()).select_from(StoredEvent).where(StoredEvent.org_pk == org.id)) or 0
    return OrgOut(org_id=org.org_id, name=org.name, profile=org.profile, timezone=org.timezone,
                  sensitivity=org.sensitivity, alert_threshold=alert_threshold(org), is_active=org.is_active,
                  lock_callback_url=org.lock_callback_url, has_callback_secret=bool(org.lock_callback_secret),
                  created_at=org.created_at, last_ingest_at=org.last_ingest_at, users=users, events=events)


def get_org_for(db: Session, org_id: str, admin: Admin) -> Organisation:
    """The organisation, if this admin may manage it. Anything else is a plain 404 (it does not reveal which ids exist)."""
    org = db.scalar(select(Organisation).where(Organisation.org_id == org_id.lower()))
    if org is None or (admin.role == "org_admin" and admin.org_pk != org.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such organisation.")
    return org


@router.post("", response_model=OrgCreatedOut, status_code=status.HTTP_201_CREATED)
def create_org(body: OrgCreateIn, request: Request, owner: Admin = Depends(require_owner),
               db: Session = Depends(get_db)) -> OrgCreatedOut:
    _check_timezone(body.timezone)
    key, prefix, key_hash = new_api_key()
    org = Organisation(org_id=body.org_id, name=body.name.strip(), profile=body.profile, timezone=body.timezone,
                       sensitivity=body.sensitivity, api_key_prefix=prefix, api_key_hash=key_hash)
    db.add(org)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"An organisation called '{body.org_id}' already exists.") from None
    audit.record(db, "org_created", admin=owner, org=org, target=org.org_id, ip=client_ip(request))
    db.commit()
    return OrgCreatedOut(**org_out(db, org).model_dump(), api_key=key)


@router.get("", response_model=list[OrgOut])
def list_orgs(owner: Admin = Depends(require_owner), db: Session = Depends(get_db)) -> list[OrgOut]:
    return [org_out(db, o) for o in db.scalars(select(Organisation).order_by(Organisation.org_id))]


@router.get("/{org_id}", response_model=OrgOut)
def get_org(org_id: str, admin: Admin = Depends(current_admin), db: Session = Depends(get_db)) -> OrgOut:
    return org_out(db, get_org_for(db, org_id, admin))


@router.patch("/{org_id}", response_model=OrgUpdatedOut)
def update_org(org_id: str, body: OrgUpdateIn, request: Request, admin: Admin = Depends(current_admin),
               db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> OrgUpdatedOut:
    org = get_org_for(db, org_id, admin)
    owner_only = {"name": body.name, "profile": body.profile, "is_active": body.is_active}
    if admin.role != "platform_owner" and any(v is not None for v in owner_only.values()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the platform owner can change the name, profile or active state.")
    changed, secret = [], None
    if body.name is not None:
        org.name = body.name.strip()
        changed.append("name")
    if body.profile is not None and body.profile != org.profile:
        org.profile = body.profile
        changed.append("profile")
    if body.is_active is not None:
        org.is_active = body.is_active
        changed.append("is_active")
    if body.timezone is not None:
        org.timezone = _check_timezone(body.timezone)
        changed.append("timezone")
    if body.sensitivity is not None:
        org.sensitivity = body.sensitivity
        changed.append("sensitivity")
    if body.lock_callback_url is not None:
        if body.lock_callback_url.strip() == "":
            org.lock_callback_url = org.lock_callback_secret = None
        else:
            try:
                org.lock_callback_url = validate_callback_url(body.lock_callback_url, settings.allow_private_callbacks)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            if not org.lock_callback_secret:
                org.lock_callback_secret = secret = new_callback_secret()
        changed.append("lock_callback_url")
    audit.record(db, "org_updated", admin=admin, org=org, target=org.org_id, detail={"fields": changed}, ip=client_ip(request))
    db.commit()
    return OrgUpdatedOut(**org_out(db, org).model_dump(), callback_secret=secret)


@router.post("/{org_id}/api-key", response_model=ApiKeyOut)
def rotate_api_key(org_id: str, request: Request, admin: Admin = Depends(current_admin),
                   db: Session = Depends(get_db)) -> ApiKeyOut:
    """A new API key. The old one stops working at once. The key is shown only in this answer."""
    org = get_org_for(db, org_id, admin)
    key, prefix, key_hash = new_api_key()
    org.api_key_prefix, org.api_key_hash = prefix, key_hash
    audit.record(db, "api_key_rotated", admin=admin, org=org, target=org.org_id, ip=client_ip(request))
    db.commit()
    return ApiKeyOut(org_id=org.org_id, api_key=key)


@router.post("/{org_id}/callback-secret", response_model=SecretOut)
def rotate_callback_secret(org_id: str, request: Request, admin: Admin = Depends(current_admin),
                           db: Session = Depends(get_db)) -> SecretOut:
    """A new secret for signing lock callbacks. Shown only in this answer; update the receiving system with it."""
    org = get_org_for(db, org_id, admin)
    if not org.lock_callback_url:
        raise HTTPException(status.HTTP_409_CONFLICT, "Set the callback address first.")
    org.lock_callback_secret = new_callback_secret()
    audit.record(db, "callback_secret_rotated", admin=admin, org=org, target=org.org_id, ip=client_ip(request))
    db.commit()
    return SecretOut(org_id=org.org_id, secret=org.lock_callback_secret)


# ---------------------------------------------------------------------------------------------------- admins
@router.post("/{org_id}/admins", response_model=AdminOut, status_code=status.HTTP_201_CREATED)
def create_admin(org_id: str, body: AdminCreateIn, request: Request, owner: Admin = Depends(require_owner),
                 db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> AdminOut:
    org = get_org_for(db, org_id, owner)
    try:
        check_password_rules(body.password, body.email)
    except PasswordTooWeak as exc:
        raise HTTPException(422, str(exc)) from None
    admin = Admin(email=body.email, password_hash=hash_password(body.password, settings.password_iterations),
                  role="org_admin", org_pk=org.id)
    db.add(admin)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An admin with this e-mail already exists.") from None
    audit.record(db, "admin_created", admin=owner, org=org, target=body.email, ip=client_ip(request))
    db.commit()
    return AdminOut(id=admin.id, email=admin.email, role=admin.role, org_id=org.org_id, is_active=admin.is_active)


@router.get("/{org_id}/admins", response_model=list[AdminOut])
def list_admins(org_id: str, owner: Admin = Depends(require_owner), db: Session = Depends(get_db)) -> list[AdminOut]:
    org = get_org_for(db, org_id, owner)
    return [AdminOut(id=a.id, email=a.email, role=a.role, org_id=org.org_id, is_active=a.is_active,
                     last_login_at=a.last_login_at)
            for a in db.scalars(select(Admin).where(Admin.org_pk == org.id).order_by(Admin.id))]


@admins_router.patch("/{admin_id}", response_model=AdminOut)
def update_admin(admin_id: int, body: AdminUpdateIn, request: Request, owner: Admin = Depends(require_owner),
                 db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> AdminOut:
    """Disable or enable an organisation admin, or set a new password for them (the platform owner only)."""
    target = db.get(Admin, admin_id)
    if target is None or target.role != "org_admin":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such organisation admin.")
    changed = []
    if body.is_active is not None:
        if target.is_active != body.is_active:
            target.token_version += 1       # old login tokens must not come back to life when the admin is re-enabled
        target.is_active = body.is_active
        changed.append("is_active")
    if body.new_password is not None:
        try:
            check_password_rules(body.new_password, target.email)
        except PasswordTooWeak as exc:
            raise HTTPException(422, str(exc)) from None
        target.password_hash = hash_password(body.new_password, settings.password_iterations)
        target.token_version += 1
        target.failed_logins, target.locked_until = 0, None
        changed.append("password")
    audit.record(db, "admin_updated", admin=owner, target=target.email, detail={"fields": changed},
                 org=db.get(Organisation, target.org_pk), ip=client_ip(request))
    db.commit()
    org = db.get(Organisation, target.org_pk)
    return AdminOut(id=target.id, email=target.email, role=target.role, org_id=org.org_id if org else None,
                    is_active=target.is_active, last_login_at=target.last_login_at)
