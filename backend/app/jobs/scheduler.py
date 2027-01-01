"""The scheduled scoring job (APScheduler). It runs inside the API process, so run ONE server process (no --workers)."""
from __future__ import annotations

import logging
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import Settings
from backend.app.services.scoring import run_due_scoring

log = logging.getLogger("drift.scheduler")


def start_scheduler(factory: sessionmaker, settings: Settings) -> Optional[BackgroundScheduler]:
    if not settings.scheduler_enabled or settings.scoring_interval_minutes <= 0:
        log.info("scheduled scoring is off")
        return None
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(run_due_scoring, "interval", minutes=settings.scoring_interval_minutes, args=[factory, settings],
                      id="score-organisations", max_instances=1, coalesce=True, misfire_grace_time=300)
    scheduler.start()
    log.info("scheduled scoring every %s minutes", settings.scoring_interval_minutes)
    return scheduler
