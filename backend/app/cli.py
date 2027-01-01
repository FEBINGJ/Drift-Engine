"""Small admin commands that need no running server.

    python -m backend.app.cli migrate                    create or update the database tables
    python -m backend.app.cli create-owner               make the platform owner account (asks for e-mail and password)
    python -m backend.app.cli reset-password EMAIL       set a new password for any admin (asks for it)
"""
from __future__ import annotations

import argparse
import getpass
import sys
from typing import Optional

from sqlalchemy import select

from backend.app.core.config import Settings
from backend.app.core.db import make_engine, make_session_factory
from backend.app.core.migrate import upgrade
from backend.app.core.security import PasswordTooWeak, check_password_rules, hash_password
from backend.app.models import Admin
from backend.app.services import audit

import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def create_owner(settings: Settings, email: str, password: str) -> str:
    """Create the platform owner. Returns a message. Raises ValueError if it cannot."""
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("that is not a valid e-mail address")
    try:
        check_password_rules(password, email)
    except PasswordTooWeak as exc:
        raise ValueError(str(exc)) from None
    engine = make_engine(settings.database_url)
    try:
        with make_session_factory(engine)() as db:
            if db.scalar(select(Admin).where(Admin.email == email)):
                raise ValueError(f"an admin with the e-mail {email} already exists")
            if db.scalar(select(Admin).where(Admin.role == "platform_owner")):
                raise ValueError("a platform owner already exists (use reset-password to change their password)")
            admin = Admin(email=email, password_hash=hash_password(password, settings.password_iterations),
                          role="platform_owner")
            db.add(admin)
            db.flush()
            audit.record(db, "owner_created", admin=admin, target=email)
            db.commit()
    finally:
        engine.dispose()
    return f"Platform owner {email} created."


def reset_password(settings: Settings, email: str, password: str) -> str:
    try:
        check_password_rules(password, email)
    except PasswordTooWeak as exc:
        raise ValueError(str(exc)) from None
    engine = make_engine(settings.database_url)
    try:
        with make_session_factory(engine)() as db:
            admin = db.scalar(select(Admin).where(Admin.email == email.strip().lower()))
            if admin is None:
                raise ValueError("no admin with that e-mail")
            admin.password_hash = hash_password(password, settings.password_iterations)
            admin.token_version += 1
            admin.failed_logins, admin.locked_until, admin.is_active = 0, None, True
            audit.record(db, "password_reset_cli", admin=admin)
            db.commit()
    finally:
        engine.dispose()
    return f"New password set for {email}."


def _ask_password() -> str:
    first = getpass.getpass("Password (10 characters or more): ")
    if first != getpass.getpass("Type it again: "):
        raise ValueError("the two passwords are different")
    return first


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m backend.app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    co = sub.add_parser("create-owner")
    co.add_argument("--email")
    rp = sub.add_parser("reset-password")
    rp.add_argument("email")
    args = ap.parse_args(argv)
    settings = Settings.from_env()
    try:
        if args.cmd == "migrate":
            upgrade(settings.database_url)
            print("Database is up to date.")
        elif args.cmd == "create-owner":
            upgrade(settings.database_url)
            email = args.email or input("Platform owner e-mail: ")
            print(create_owner(settings, email, _ask_password()))
        else:
            upgrade(settings.database_url)
            print(reset_password(settings, args.email, _ask_password()))
    except ValueError as exc:
        print(f"\nSTOP: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
