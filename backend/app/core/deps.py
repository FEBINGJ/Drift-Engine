"""FastAPI dependencies: database session, who is logged in, which organisation an API key belongs to."""
from __future__ import annotations

import hmac
from typing import Iterator, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.security import decode_token, hash_api_key, split_api_key
from backend.app.models import Admin, Organisation

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def client_ip(request: Request) -> Optional[str]:
    return request.client.host if request.client else None


def _unauthorised(detail: str = "Not logged in or the login has expired.") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def current_admin(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings_dep)) -> Admin:
    if not token:
        raise _unauthorised()
    claims = decode_token(settings.secret_key, token)
    if claims is None:
        raise _unauthorised()
    admin = db.get(Admin, int(claims["sub"]))
    # the admin row is the truth: a disabled admin or a changed password ends the session immediately
    if admin is None or not admin.is_active or admin.token_version != int(claims["ver"]):
        raise _unauthorised()
    if admin.role == "org_admin" and admin.org_pk is not None:
        org = db.get(Organisation, admin.org_pk)
        if org is None or not org.is_active:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This organisation is disabled.")
    return admin


def require_owner(admin: Admin = Depends(current_admin)) -> Admin:
    if admin.role != "platform_owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the platform owner can do this.")
    return admin


def require_org_admin(admin: Admin = Depends(current_admin), db: Session = Depends(get_db)) -> tuple[Admin, Organisation]:
    """An organisation admin and their own organisation. The platform owner is deliberately NOT accepted: the owner manages
    organisations but does not read their users, events or alerts."""
    if admin.role != "org_admin" or admin.org_pk is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an organisation admin can do this.")
    org = db.get(Organisation, admin.org_pk)
    if org is None or not org.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This organisation is disabled.")
    return admin, org


def org_from_api_key(x_api_key: Optional[str] = Header(default=None), db: Session = Depends(get_db)) -> Organisation:
    bad = HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid API key (send it in the X-API-Key header).")
    if not x_api_key:
        raise bad
    prefix = split_api_key(x_api_key)
    if prefix is None:
        raise bad
    org = db.scalar(select(Organisation).where(Organisation.api_key_prefix == prefix))
    if org is None or not hmac.compare_digest(org.api_key_hash, hash_api_key(x_api_key)):
        raise bad
    if not org.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This organisation is disabled.")
    return org
