"""One place that writes the audit log."""
from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from backend.app.models import Admin, AuditEntry, Organisation

_SECRET_WORDS = ("password", "secret", "api_key", "token")


def record(db: Session, action: str, admin: Optional[Admin] = None, org: Optional[Organisation] = None,
           target: Optional[str] = None, detail: Optional[dict] = None, ip: Optional[str] = None) -> None:
    """Add an audit entry to the session (the caller commits). Anything that looks like a secret is dropped."""
    clean = {k: v for k, v in (detail or {}).items() if not any(w in k.lower() for w in _SECRET_WORDS)}
    db.add(AuditEntry(admin_id=admin.id if admin else None,
                      org_pk=org.id if org else (admin.org_pk if admin else None),
                      action=action, target=(target or None) and str(target)[:200], detail=clean, ip=ip))
