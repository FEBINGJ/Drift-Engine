"""FastAPI entry point.

    python -m uvicorn backend.app.main:app --port 8000        (run ONE process: the scheduler lives inside it)

Interactive documentation: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import secrets

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from backend.app.api import alerts, auth, ingest, model, orgs, overview, scoring, templates, uploads, users
from backend.app.core.config import Settings
from backend.app.core.limits import BodyLimitMiddleware
from backend.app.core.security import hash_password
from backend.app.core.db import Base, make_engine, make_session_factory
from backend.app.core.migrate import upgrade
from backend.app.jobs.scheduler import start_scheduler
from backend.app.services import orgmodel
from backend.app.services import uploads as upl_services

log = logging.getLogger("drift")


def create_app(settings: Optional[Settings] = None, migrate_on_start: bool = True) -> FastAPI:
    """Build the app. Tests pass their own Settings (and a temporary database)."""
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if migrate_on_start:
            upgrade(settings.database_url)
        else:
            Base.metadata.create_all(app.state.engine)
        upl_services.mark_interrupted(app.state.session_factory, settings.data_dir)
        orgmodel.mark_interrupted(app.state.session_factory)
        app.state.scheduler = start_scheduler(app.state.session_factory, settings)
        yield
        if app.state.scheduler is not None:
            app.state.scheduler.shutdown(wait=False)
        app.state.engine.dispose()

    app = FastAPI(title="Drift Mining API", version="0.4.0", lifespan=lifespan,
                  description="Behaviour drift detection: events in, risk scores and alerts out. "
                              "Log in at /auth/login (admins) or send X-API-Key (client systems).")
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)
    app.state.session_factory = make_session_factory(app.state.engine)
    app.state.scheduler = None
    app.state.dummy_hash = hash_password(secrets.token_urlsafe(16), settings.password_iterations)

    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"],
                       allow_headers=["*"], allow_credentials=False)

    app.add_middleware(BodyLimitMiddleware, upload_bytes=settings.max_upload_mb * 1024 * 1024)

    for module in (auth, ingest, scoring, users, alerts, overview, uploads, templates, model):
        app.include_router(module.router)
    app.include_router(uploads.mapping_router)
    app.include_router(orgs.router)
    app.include_router(orgs.admins_router)

    @app.get("/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["system"])
    def ready(request: Request) -> JSONResponse:
        try:
            with request.app.state.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "database unreachable"}, status_code=503)
        return JSONResponse({"status": "ready"})

    return app


app = create_app()
