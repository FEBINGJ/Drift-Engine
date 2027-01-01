"""Sending events and users into an organisation. These endpoints use the organisation's API key (header X-API-Key),
not an admin login: they are for the client's own system, or a script."""
from __future__ import annotations

from typing import Optional

import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api._files import file_checked, json_map
from backend.app.core.config import Settings
from backend.app.core.deps import get_db, get_settings_dep, org_from_api_key
from backend.app.models import OrgMapping, Organisation
from backend.app.schemas.api import EventsIn, IngestOut, UserIn, UsersIn, UsersOut
from backend.app.services import ingest as svc
from backend.app.services import mapping as maps
from backend.app.services import uploads as upl
from engine.adapters.csv_adapter import CsvMappingError

router = APIRouter(prefix="/ingest", tags=["ingest"])

USER_CSV_COLUMNS = upl.USER_CSV_COLUMNS
MAX_USERS = upl.MAX_USERS


_json_map, _file_checked = json_map, file_checked


@router.post("/events", response_model=IngestOut)
def post_events(body: EventsIn, org: Organisation = Depends(org_from_api_key), db: Session = Depends(get_db),
                settings: Settings = Depends(get_settings_dep)) -> IngestOut:
    """Send up to MAX_BATCH_EVENTS events. Valid ones are stored, the rest are listed in `rejected_examples`; sending the
    same event again is harmless (it is counted under `duplicates`)."""
    try:
        return svc.ingest_json(db, org, body.events, settings)
    except svc.BatchTooLarge as exc:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, str(exc)) from None


@router.post("/csv", response_model=IngestOut)
def upload_csv(file: UploadFile = File(...), column_map: Optional[str] = Form(default=None),
               event_type_map: Optional[str] = Form(default=None), outcome_map: Optional[str] = Form(default=None),
               timezone: Optional[str] = Form(default=None), date_format: Optional[str] = Form(default=None),
               org: Organisation = Depends(org_from_api_key),
               db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> IngestOut:
    """Upload a CSV of events. Columns are matched by name, or with `column_map` (our field -> your column);
    `event_type_map` translates your action words to ours; times without an offset are read in `timezone`
    (default: the organisation's). Times must be ISO (2026-03-02 09:00:00, or with Z / +05:30); for another layout give
    `date_format`, for example %d/%m/%Y %H:%M. The layout is never guessed."""
    source = _file_checked(file, settings)
    size, sha = upl.hash_stream(source)
    saved = db.scalar(select(OrgMapping).where(OrgMapping.org_pk == org.id))
    m = maps.resolve(org, saved, _json_map(column_map, "column_map"), _json_map(event_type_map, "event_type_map"),
                     _json_map(outcome_map, "outcome_map"), timezone, date_format)
    failed = None
    try:
        out = svc.ingest_csv(db, org, source, m.column_map, m.event_type_map, m.outcome_map, m.tz, settings, m.date_format)
    except CsvMappingError as exc:
        failed, code = str(exc), status.HTTP_400_BAD_REQUEST
    except UnicodeDecodeError:
        failed, code = "The file is not UTF-8 text. Save it as CSV (UTF-8).", status.HTTP_400_BAD_REQUEST
    except pd.errors.ParserError as exc:
        failed, code = f"The file could not be read as CSV: {exc}", status.HTTP_400_BAD_REQUEST
    except ValueError as exc:  # for example an unknown time zone
        failed, code = str(exc), status.HTTP_400_BAD_REQUEST
    if failed:
        db.rollback()
        upl.log_api_upload(db, org, file.filename or "", "events", size, sha, 0, 0, 0, 0, [], None, failed=failed)
        raise HTTPException(code, failed) from None
    upl.log_api_upload(db, org, file.filename or "", "events", size, sha, out.received, out.accepted, out.duplicates,
                       out.rejected, [(r.index, r.reason) for r in out.rejected_examples], out.note)
    return out


@router.post("/users", response_model=UsersOut)
def post_users(body: UsersIn, org: Organisation = Depends(org_from_api_key), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings_dep)) -> UsersOut:
    """Create or update users (role, department, peer group, optional e-mail). Fields left out are not changed."""
    if len(body.users) > settings.max_batch_events:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"At most {settings.max_batch_events} users per request.")
    try:
        return svc.upsert_users(db, org, body.users)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None


@router.post("/users/csv", response_model=UsersOut)
def upload_users_csv(file: UploadFile = File(...), org: Organisation = Depends(org_from_api_key),
                     db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> UsersOut:
    """A CSV with the columns user_id (required) and role, department, group, email (optional)."""
    source = _file_checked(file, settings)
    size, sha = upl.hash_stream(source)
    try:
        users, bad = upl.parse_users_csv(source)
    except upl.FileProblem as exc:
        raise HTTPException(exc.status, exc.message) from None
    try:
        out = svc.upsert_users(db, org, users)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    out.received += bad
    upl.log_api_upload(db, org, file.filename or "", "users", size, sha, out.received, out.created + out.updated, 0, bad,
                       [], f"{out.created} created, {out.updated} updated")
    return out
