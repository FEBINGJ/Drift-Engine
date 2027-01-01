"""Step 1 - create (or update) the database tables and the platform owner account.

    python scripts/phase6a/step1_setup.py

Uses the database in DATABASE_URL, or a file at data/drift.db if that is not set (nothing to install).
Asks for an e-mail and a password for the platform owner (10 characters or more). Safe to run again.
For a script: set DRIFT_OWNER_EMAIL and DRIFT_OWNER_PASSWORD instead of being asked.
"""
import getpass
import os

from _common import fail

from sqlalchemy import select

from backend.app.cli import create_owner
from backend.app.core.config import Settings
from backend.app.core.db import make_engine, make_session_factory
from backend.app.core.migrate import upgrade
from backend.app.models import Admin


def main():
    s = Settings.from_env()
    where = s.database_url.split("@")[-1] if "@" in s.database_url else s.database_url
    print(f"Database: {where}")
    try:
        upgrade(s.database_url)
    except Exception as exc:  # noqa: BLE001
        fail(f"cannot open or update the database ({type(exc).__name__}: {exc}). If you use PostgreSQL, is it running and is "
             f"DATABASE_URL right?")
    print("  OK    tables are up to date")
    engine = make_engine(s.database_url)
    try:
        with make_session_factory(engine)() as db:
            owner = db.scalar(select(Admin).where(Admin.role == "platform_owner"))
    finally:
        engine.dispose()
    if owner:
        print(f"  OK    platform owner already exists: {owner.email}")
        print("        (forgot the password?  python -m backend.app.cli reset-password " + owner.email + ")")
    else:
        email = os.getenv("DRIFT_OWNER_EMAIL") or input("Platform owner e-mail: ")
        password = os.getenv("DRIFT_OWNER_PASSWORD")
        if not password:
            password = getpass.getpass("Password (10 characters or more): ")
            if password != getpass.getpass("Type it again: "):
                fail("the two passwords are different. Run this step again.")
        try:
            print("  OK   ", create_owner(s, email, password))
        except ValueError as exc:
            fail(str(exc))
    print("\nStep 1 done.")
    print("Next: start the server in a SECOND terminal (leave it running):")
    print("        python -m uvicorn backend.app.main:app --port 8000")
    print("      then, in this terminal:  python scripts/phase6a/step2_demo.py")


if __name__ == "__main__":
    main()
