"""Login for the two roles (platform owner, organisation admin)."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.db import utcnow
from backend.app.core.deps import client_ip, current_admin, get_db, get_settings_dep
from backend.app.core.security import (PasswordTooWeak, check_password_rules, hash_password, make_token,
                                       verify_password)
from backend.app.models import Admin, Organisation
from backend.app.schemas.api import AdminOut, ChangePasswordIn, TokenOut
from backend.app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])

BAD_LOGIN = "Wrong e-mail or password."


def admin_out(db: Session, admin: Admin) -> AdminOut:
    org = db.get(Organisation, admin.org_pk) if admin.org_pk else None
    return AdminOut(id=admin.id, email=admin.email, role=admin.role, org_id=org.org_id if org else None,
                    is_active=admin.is_active, last_login_at=admin.last_login_at)


def _count_failure(db: Session, admin: Admin, settings: Settings, now) -> None:
    """Count a wrong password in the database itself (one atomic UPDATE), so parallel guesses cannot share one count."""
    db.execute(update(Admin).where(Admin.id == admin.id).values(failed_logins=Admin.failed_logins + 1))
    db.flush()
    db.refresh(admin)
    if admin.failed_logins >= settings.login_max_failures:
        admin.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
        admin.failed_logins = 0


@router.post("/login", response_model=TokenOut)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings_dep)) -> TokenOut:
    email = form.username.strip().lower()
    admin = db.scalar(select(Admin).where(Admin.email == email))
    now = utcnow()
    if admin is None:
        verify_password(form.password, request.app.state.dummy_hash)  # same time as a real check, so the answer does not show who exists
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, BAD_LOGIN)
    if admin.locked_until and admin.locked_until > now:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Too many wrong passwords. Try again in {settings.login_lock_minutes} minutes.")
    ok = verify_password(form.password, admin.password_hash)
    if not ok or not admin.is_active:
        if not ok:
            _count_failure(db, admin, settings, now)
        audit.record(db, "login_failed", admin=admin, ip=client_ip(request))
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, BAD_LOGIN)
    admin.failed_logins, admin.locked_until, admin.last_login_at = 0, None, now
    audit.record(db, "login", admin=admin, ip=client_ip(request))
    db.commit()
    token, expires = make_token(settings.secret_key, admin.id, admin.token_version, settings.token_minutes)
    org = db.get(Organisation, admin.org_pk) if admin.org_pk else None
    return TokenOut(access_token=token, expires_in=expires, role=admin.role, org_id=org.org_id if org else None)


@router.get("/me", response_model=AdminOut)
def me(admin: Admin = Depends(current_admin), db: Session = Depends(get_db)) -> AdminOut:
    return admin_out(db, admin)


@router.post("/change-password", response_model=TokenOut)
def change_password(body: ChangePasswordIn, request: Request, admin: Admin = Depends(current_admin),
                    db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> TokenOut:
    if admin.locked_until and admin.locked_until > utcnow():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"Too many wrong passwords. Try again in {settings.login_lock_minutes} minutes.")
    if not verify_password(body.current_password, admin.password_hash):
        _count_failure(db, admin, settings, utcnow())
        audit.record(db, "password_change_failed", admin=admin, ip=client_ip(request))
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The current password is wrong.")
    try:
        check_password_rules(body.new_password, admin.email)
    except PasswordTooWeak as exc:
        raise HTTPException(422, str(exc)) from None
    admin.password_hash = hash_password(body.new_password, settings.password_iterations)
    admin.token_version += 1   # every older login token stops working
    audit.record(db, "password_changed", admin=admin, ip=client_ip(request))
    db.commit()
    token, expires = make_token(settings.secret_key, admin.id, admin.token_version, settings.token_minutes)
    org = db.get(Organisation, admin.org_pk) if admin.org_pk else None
    return TokenOut(access_token=token, expires_in=expires, role=admin.role, org_id=org.org_id if org else None)
