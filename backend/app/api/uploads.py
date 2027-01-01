"""The admin's upload workflow (for the dashboard): check a file, save a mapping, upload, follow what happened.

These use the admin login (not the API key). The platform owner is not accepted: uploads belong to the organisation.
Flow: POST /uploads/preview (nothing is saved) -> PUT /mapping (keep what the check suggested, after your changes)
-> POST /uploads (returns at once, the file is processed in the background) -> GET /uploads/{id} until `status` is done
and `scoring_status` is done.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Optional
from uuid import uuid4

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api._files import file_checked, json_map
from backend.app.core.config import Settings
from backend.app.core.db import utcnow
from backend.app.core.deps import client_ip, get_db, get_settings_dep, require_org_admin
from backend.app.models import Admin, OrgMapping, Organisation, Upload
from backend.app.schemas.uploads import MappingIn, MappingOut, PreviewOut, UploadListOut, UploadOut
from backend.app.services import audit
from backend.app.services import mapping as maps
from backend.app.services import ingest as ing
from backend.app.services import uploads as upl
from engine.adapters.csv_adapter import CsvMappingError

router = APIRouter(prefix="/uploads", tags=["uploads"])
mapping_router = APIRouter(prefix="/mapping", tags=["uploads"])

Ctx = tuple[Admin, Organisation]


def _upload_out(db: Session, up: Upload) -> UploadOut:
    same = upl.earlier_upload_with_hash(db, _org_of(db, up), up.sha256, up.kind, before_id=up.id)
    return UploadOut(id=up.id, source=up.source, kind=up.kind, filename=up.filename, bytes=up.bytes, status=up.status,
                     rows_read=up.rows_read, accepted=up.accepted, duplicates=up.duplicates, rejected=up.rejected,
                     note=up.note, summary=up.summary or {}, scoring_status=up.scoring_status, score_run_id=up.score_run_id,
                     stored_rejections=len(up.rejections or []), same_file_as=same, created_at=up.created_at,
                     started_at=up.started_at, finished_at=up.finished_at)


def _org_of(db: Session, up: Upload) -> Organisation:
    return db.get(Organisation, up.org_pk)


def _mapping_args(column_map, event_type_map, outcome_map):
    cm, et, om = (json_map(column_map, "column_map") or {}, json_map(event_type_map, "event_type_map") or {},
                  json_map(outcome_map, "outcome_map") or {})
    try:
        maps.check_map_shapes(cm, et, om)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return cm or None, et or None, om or None


def _zone_and_format(timezone: Optional[str], date_format: Optional[str]):
    try:
        return (maps.check_timezone(timezone) if timezone else None,
                maps.check_date_format(date_format) if date_format else None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def _saved(db: Session, org: Organisation) -> Optional[OrgMapping]:
    return db.scalar(select(OrgMapping).where(OrgMapping.org_pk == org.id))


# ------------------------------------------------------------------------------------------------ the file check
@router.post("/preview", response_model=PreviewOut)
def check_file(file: UploadFile = File(..., description="the CSV you plan to upload"),
               column_map: Optional[str] = Form(default=None), event_type_map: Optional[str] = Form(default=None),
               outcome_map: Optional[str] = Form(default=None), timezone: Optional[str] = Form(default=None),
               date_format: Optional[str] = Form(default=None), ctx: Ctx = Depends(require_org_admin),
               db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> PreviewOut:
    """Check a file WITHOUT saving anything. You get the columns found, a suggested mapping, your action words and what they
    map to, a few rows as they would be stored, and how many rows would be accepted, skipped as repeats or rejected (and why).
    Pass the mapping fields to try a different mapping; leave them out to see the saved mapping, or the suggestions."""
    _, org = ctx
    cm, et, om = _mapping_args(column_map, event_type_map, outcome_map)
    zone, fmt = _zone_and_format(timezone, date_format)
    source = file_checked(file, settings)
    try:
        return upl.preview(db, org, source, _saved(db, org), settings, cm, et, om, zone, fmt)
    except upl.FileProblem as exc:
        raise HTTPException(exc.status, exc.message) from None


# ------------------------------------------------------------------------------------------------ uploading
@router.post("", response_model=UploadOut, status_code=status.HTTP_202_ACCEPTED)
def upload_events(request: Request, background: BackgroundTasks, file: UploadFile = File(...),
                  column_map: Optional[str] = Form(default=None), event_type_map: Optional[str] = Form(default=None),
                  outcome_map: Optional[str] = Form(default=None), timezone: Optional[str] = Form(default=None),
                  date_format: Optional[str] = Form(default=None),
                  score_after: bool = Form(default=True, description="score the organisation when the events are saved"),
                  ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings_dep)) -> UploadOut:
    """Upload an events file. The answer comes at once (202) with an upload id; the file is read in the background. The
    saved mapping is used unless you give a mapping here (a part you give replaces that part of the saved one)."""
    admin, org = ctx
    cm, et, om = _mapping_args(column_map, event_type_map, outcome_map)
    zone, fmt = _zone_and_format(timezone, date_format)
    busy = upl.active_upload(db, org)
    if busy:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Upload {busy} is still being processed. Wait for it to finish.")
    file_checked(file, settings)
    mapping = maps.resolve(org, _saved(db, org), cm, et, om, zone, fmt)
    # a quick look at the header now, so an obviously wrong file is refused here and not found out later
    try:
        header = upl.check_header(org, file.file, mapping)
    except CsvMappingError as exc:
        raise HTTPException(400, f"{exc} Use POST /uploads/preview to see a suggested mapping.") from None
    except UnicodeDecodeError:
        raise HTTPException(400, "The file is not UTF-8 text. Save it as CSV (UTF-8).") from None
    except pd.errors.ParserError as exc:
        raise HTTPException(400, f"The file could not be read as CSV: {exc}") from None
    target = Path(settings.data_dir) / "uploads_tmp" / f"{org.id}-{uuid4().hex}.csv"
    try:
        size, sha = upl.copy_to(file.file, target, settings.max_upload_mb * 1024 * 1024)
    except upl.FileProblem as exc:
        raise HTTPException(exc.status, exc.message) from None
    up = upl.new_upload(db, org, admin.id, "dashboard", "events", file.filename or "", size, sha,
                        summary={"mapping": mapping.as_dict(), "mapping_source": mapping.source, "columns": header[:50]})
    up.scoring_status = "queued" if (score_after and settings.score_after_upload) else "none"
    audit.record(db, "upload_started", admin=admin, org=org, target=str(up.id),
                 detail={"filename": up.filename, "bytes": size}, ip=client_ip(request))
    db.commit()
    background.add_task(upl.process_upload, request.app.state.session_factory, settings, up.id, str(target), score_after)
    return _upload_out(db, up)


@router.post("/users", response_model=UploadOut)
def upload_users(request: Request, file: UploadFile = File(...), ctx: Ctx = Depends(require_org_admin),
                 db: Session = Depends(get_db), settings: Settings = Depends(get_settings_dep)) -> UploadOut:
    """Upload a users file (columns user_id, role, department, group, email; only user_id is required). Done in the request."""
    admin, org = ctx
    source = file_checked(file, settings)
    size, sha = upl.hash_stream(source)
    try:
        users, bad = upl.parse_users_csv(source)
        out = ing.upsert_users(db, org, users)
    except upl.FileProblem as exc:
        raise HTTPException(exc.status, exc.message) from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    now = utcnow()
    up = upl.new_upload(db, org, admin.id, "dashboard", "users", file.filename or "", size, sha, status="done",
                        summary={"created": out.created, "updated": out.updated})
    up.rows_read, up.accepted, up.rejected = out.received + bad, out.created + out.updated, bad
    up.started_at = up.finished_at = now
    up.scoring_status = "none"
    audit.record(db, "users_uploaded", admin=admin, org=org, target=str(up.id),
                 detail={"created": out.created, "updated": out.updated}, ip=client_ip(request))
    db.commit()
    return _upload_out(db, up)


# ------------------------------------------------------------------------------------------------ history
@router.get("", response_model=UploadListOut)
def list_uploads(limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
                 ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db)) -> UploadListOut:
    """The organisation's uploads, newest first (dashboard uploads and API-key uploads)."""
    _, org = ctx
    total = db.scalar(select(func.count()).select_from(Upload).where(Upload.org_pk == org.id)) or 0
    rows = db.scalars(select(Upload).where(Upload.org_pk == org.id).order_by(Upload.id.desc()).offset(offset).limit(limit))
    return UploadListOut(total=total, items=[_upload_out(db, u) for u in rows])


def _own_upload(db: Session, org: Organisation, upload_id: int) -> Upload:
    up = db.get(Upload, upload_id)
    if up is None or up.org_pk != org.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such upload.")
    return up


@router.get("/{upload_id}", response_model=UploadOut)
def get_upload(upload_id: int, ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db)) -> UploadOut:
    """One upload: its state (queued, processing, done, failed, interrupted), counts, grouped reasons, and the scoring that followed."""
    _, org = ctx
    return _upload_out(db, _own_upload(db, org, upload_id))


@router.get("/{upload_id}/rejected.csv")
def rejected_rows(upload_id: int, ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db)) -> Response:
    """The line numbers that were refused, and why (without the values), so they can be fixed in the source file.
    At most 1000 lines are kept."""
    _, org = ctx
    up = _own_upload(db, org, upload_id)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["line_in_file", "reason"])
    for row, reason in up.rejections or []:
        w.writerow([row, reason])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="upload-{up.id}-rejected.csv"'})


# ------------------------------------------------------------------------------------------------ saved mapping
def _mapping_out(saved: Optional[OrgMapping], org: Organisation) -> MappingOut:
    if saved is None:
        return MappingOut(saved=False, timezone=org.timezone)
    return MappingOut(saved=True, column_map=saved.column_map, event_type_map=saved.event_type_map,
                      outcome_map=saved.outcome_map, timezone=saved.timezone or org.timezone, date_format=saved.date_format,
                      updated_at=saved.updated_at)


@mapping_router.get("", response_model=MappingOut)
def get_mapping(ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db)) -> MappingOut:
    """The saved mapping (or an empty one: files are then read by the exact column names)."""
    _, org = ctx
    return _mapping_out(_saved(db, org), org)


@mapping_router.put("", response_model=MappingOut)
def put_mapping(body: MappingIn, request: Request, ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db)) -> MappingOut:
    """Save the mapping that later uploads use (replaces the saved one). Typical use: send `mapping_used` from a file check."""
    admin, org = ctx
    try:
        maps.check_map_shapes(body.column_map, body.event_type_map, body.outcome_map)
        zone = maps.check_timezone(body.timezone) if body.timezone else None
        fmt = maps.check_date_format(body.date_format) if body.date_format else None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    row = _saved(db, org)
    if row is None:
        row = OrgMapping(org_pk=org.id)
        db.add(row)
    row.column_map = body.column_map
    row.event_type_map = {k.strip().lower(): v.strip().lower() for k, v in body.event_type_map.items()}
    row.outcome_map = {k.strip().lower(): v.strip().lower() for k, v in body.outcome_map.items()}
    row.timezone, row.date_format, row.updated_by = zone, fmt, admin.id
    audit.record(db, "mapping_saved", admin=admin, org=org, detail={"columns": len(row.column_map),
                                                                   "event_words": len(row.event_type_map)},
                 ip=client_ip(request))
    db.commit()
    db.refresh(row)
    return _mapping_out(row, org)


@mapping_router.delete("", response_model=MappingOut)
def delete_mapping(request: Request, ctx: Ctx = Depends(require_org_admin), db: Session = Depends(get_db)) -> MappingOut:
    """Forget the saved mapping."""
    admin, org = ctx
    row = _saved(db, org)
    if row is not None:
        db.delete(row)
        audit.record(db, "mapping_deleted", admin=admin, org=org, ip=client_ip(request))
        db.commit()
    return _mapping_out(None, org)
