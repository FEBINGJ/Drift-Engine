"""The upload workflow: check a file without saving anything, save it with a record of what happened, score afterwards.

One pipeline serves both the file check (`dry_run=True`) and the real upload, so the check can never promise something the
upload then does differently. The upload record keeps counts, row numbers and grouped reasons, never the rows.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional, Tuple

import pandas as pd
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from backend.app.core.config import Settings
from backend.app.core.db import utcnow
from backend.app.models import OrgMapping, Organisation, StoredEvent, Upload
from backend.app.schemas.api import UserIn
from backend.app.schemas.uploads import EventTypeRow, MappingIn, PreviewOut
from backend.app.services import ingest as ing
from backend.app.services.mapping import (EVENT_TYPES, OUTCOMES, Mapping, resolve, suggest_columns, suggest_event_type,
                                          suggest_outcome)
from backend.app.services.scoring import ScoreBusy, score_org
from engine.adapters.csv_adapter import CsvAdapter, CsvMappingError

log = logging.getLogger("drift.uploads")

MAX_STORED_REJECTIONS = 1000
MAX_REASONS = 30
MAX_TYPE_ROWS = 50
STALE_AFTER = timedelta(hours=2)
USER_CSV_COLUMNS = ["user_id", "role", "department", "group", "email"]
MAX_USERS = 100_000


class FileProblem(Exception):
    """A file that cannot be used, with the HTTP status the API should answer with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ------------------------------------------------------------------------------------------------ small helpers
def clean_filename(name: Optional[str]) -> str:
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    base = re.sub(r"[^A-Za-z0-9 ._-]", "_", base)[:120].strip(" .")
    return base or "upload.csv"


def copy_to(source: BinaryIO, target: Path, limit_bytes: int) -> Tuple[int, str]:
    """Copy an uploaded file to disk, returning (size, sha256). Raises FileProblem when it is empty or too large."""
    h = hashlib.sha256()
    size = 0
    source.seek(0)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "wb") as out:
        while True:
            block = source.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            if size > limit_bytes:
                out.close()
                target.unlink(missing_ok=True)
                raise FileProblem(413, f"The file is larger than {limit_bytes // 1024 // 1024} MB.")
            h.update(block)
            out.write(block)
    if size == 0:
        target.unlink(missing_ok=True)
        raise FileProblem(400, "The file is empty.")
    return size, h.hexdigest()


def hash_stream(source: BinaryIO) -> Tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    source.seek(0)
    for block in iter(lambda: source.read(1024 * 1024), b""):
        size += len(block)
        h.update(block)
    source.seek(0)
    return size, h.hexdigest()


def earlier_upload_with_hash(db: Session, org: Organisation, sha: str, kind: str, before_id: Optional[int] = None) -> Optional[int]:
    q = select(Upload.id).where(Upload.org_pk == org.id, Upload.sha256 == sha, Upload.kind == kind,
                                Upload.status == "done")
    if before_id is not None:
        q = q.where(Upload.id < before_id)
    return db.scalar(q.order_by(Upload.id.desc()).limit(1))


def group_reason(reason: str) -> str:
    """The reason without the values in it (a value could be anything the file held), so it can be stored and counted."""
    if reason.startswith("unknown event_type"):
        return "unknown event_type: the action word is not one of ours (map it in event_type_map)"
    out = re.sub(r"'[^']*'|\"[^\"]*\"|\[[^\]]*\]", "…", reason)
    return out.split(". ")[0][:140]     # the first sentence says what is wrong; the rest is advice


# ------------------------------------------------------------------------------------------------ one pass over a file
@dataclass
class FileResult:
    rows_read: int = 0
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    reasons: Counter = field(default_factory=Counter)
    rejections: List[List[Any]] = field(default_factory=list)
    unknown_types: Counter = field(default_factory=Counter)
    first_event: Optional[datetime] = None
    last_event: Optional[datetime] = None
    users: set = field(default_factory=set)
    sample: List[Dict[str, Any]] = field(default_factory=list)
    ignored_columns: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    truncated: bool = False

    def reject(self, row: int, reason: str) -> None:
        self.rejected += 1
        grouped = group_reason(reason)
        self.reasons[grouped] += 1
        if len(self.rejections) < MAX_STORED_REJECTIONS:
            self.rejections.append([row, grouped])

    def see(self, rec: Dict[str, Any]) -> None:
        ts = rec["timestamp"]
        if self.first_event is None or ts < self.first_event:
            self.first_event = ts
        if self.last_event is None or ts > self.last_event:
            self.last_event = ts
        self.users.add(rec["user_id"])
        if len(self.sample) < 5:
            self.sample.append({"timestamp": ts.isoformat(), "user_id": rec["user_id"], "event_type": rec["event_type"],
                                "outcome": rec["outcome"], "device_id": rec["device_id"], "ip_address": rec["ip_address"],
                                "location": rec["location"], "attributes": rec["attributes"]})

    def summary(self) -> Dict[str, Any]:
        reasons = dict(self.reasons.most_common(MAX_REASONS))
        out: Dict[str, Any] = {"users": len(self.users), "reasons": reasons,
                               "first_event": self.first_event.isoformat() if self.first_event else None,
                               "last_event": self.last_event.isoformat() if self.last_event else None,
                               "ignored_columns": self.ignored_columns[:50]}
        if self.unknown_types:
            out["unknown_event_types"] = dict(self.unknown_types.most_common(10))
        if len(self.reasons) > MAX_REASONS:
            out["more_reasons"] = len(self.reasons) - MAX_REASONS
        return out


def _plain_word(value: Any) -> Optional[str]:
    text = str(value).strip().lower()
    return text if 0 < len(text) <= 40 and ing.check_text(text, "word", 40) is None else None


def _existing_keys(db: Session, org: Organisation, keys: List[str]) -> set:
    found = set()
    for i in range(0, len(keys), 500):
        found.update(db.scalars(select(StoredEvent.event_key).where(StoredEvent.org_pk == org.id,
                                                                    StoredEvent.event_key.in_(keys[i:i + 500]))))
    return found


def run_events_file(db: Session, org: Organisation, source: BinaryIO, mapping: Mapping, settings: Settings, res: FileResult,
                    dry_run: bool, max_rows: Optional[int] = None) -> FileResult:
    """Read the file with `mapping`, check every row with the same rules as the API, and (unless dry_run) save the good ones.
    `res` is filled as it goes, so when the file breaks half way the caller still knows what was saved. May raise
    CsvMappingError, UnicodeDecodeError or pandas ParserError."""
    adapter = CsvAdapter(org.org_id, source, mapping.column_map, mapping.event_type_map, mapping.outcome_map, tz=mapping.tz,
                         keep_row_numbers=True, date_format=mapping.date_format)
    seen: set = set()
    try:
        for frame in adapter.iter_events():
            now = utcnow()
            good: List[Dict[str, Any]] = []
            for index, raw in ing._frame_to_raws(frame):
                rec, problem = ing.normalise_event(raw, org.org_id, now)
                if problem:
                    res.reject(index, problem)
                    if problem.startswith("unknown event_type"):
                        word = _plain_word(raw.get("event_type"))
                        if word:
                            res.unknown_types[word] += 1
                    continue
                res.see(rec)
                good.append(rec)
            if dry_run:
                keys = [r["event_key"] for r in good]
                fresh = [k for k in dict.fromkeys(keys) if k not in seen]
                gone = _existing_keys(db, org, fresh) if fresh else set()
                new = [k for k in fresh if k not in gone]
                res.accepted += len(new)
                res.duplicates += len(keys) - len(new)
                seen.update(fresh)
            elif good:
                accepted, dups = ing.store_events(db, org, good)
                db.commit()
                res.accepted += accepted
                res.duplicates += dups
            res.rows_read = adapter.report.rows_read + adapter.report.lines_skipped
            if max_rows and adapter.report.rows_read >= max_rows:
                res.truncated = True
                break
    finally:
        rep = adapter.report
        res.rows_read = rep.rows_read + rep.lines_skipped
        # rows the reader dropped before the row checks: counted by reason (the report keeps a few examples of each)
        listed = 0
        for text in rep.dropped_examples:
            m = re.match(r"^(\d+) row\(s\): (.*)$", text)
            if m:
                n = int(m.group(1))
                res.reasons["before checking: " + m.group(2)] += n
                listed += n
        if rep.rows_dropped > listed:
            res.reasons["before checking: other unreadable rows"] += rep.rows_dropped - listed
        if rep.lines_skipped:
            res.reasons["line with the wrong number of fields (skipped)"] += rep.lines_skipped
        res.rejected += rep.rows_dropped + rep.lines_skipped
        res.ignored_columns = list(rep.ignored_columns)
        res.notes += rep.notes
        if rep.lines_skipped:
            res.notes.append(f"{rep.lines_skipped} line(s) with the wrong number of fields were skipped")
    return res


# ------------------------------------------------------------------------------------------------ the file check
def _word_counts(source: BinaryIO, column: str, max_rows: Optional[int] = None) -> Counter:
    """How often each distinct (trimmed, lower-case) value appears in one column; reads only that column (the whole file
    unless max_rows is given: a rare action word near the end must still show up in the file check)."""
    counts: Counter = Counter()
    seen_rows = 0
    source.seek(0)
    try:
        # `with` closes the reader properly; one left half-read would close the caller's file when it is garbage collected
        with pd.read_csv(source, dtype=str, keep_default_na=False, usecols=lambda c: str(c).strip() == column,
                         chunksize=20000, on_bad_lines="skip", engine="python", encoding="utf-8-sig") as reader:
            for chunk in reader:
                if chunk.shape[1] == 0:      # the file has no such column
                    return Counter()
                col = chunk.iloc[:, 0].astype("string").str.strip().str.lower()
                counts.update(col[col != ""].value_counts().to_dict())
                seen_rows += len(chunk)
                if max_rows and seen_rows >= max_rows:
                    break
    except (ValueError, pd.errors.EmptyDataError):
        return Counter()
    finally:
        source.seek(0)
    return counts


def _event_type_table(source: BinaryIO, mapping: Mapping, max_rows: Optional[int] = None) -> Tuple[List[EventTypeRow], int]:
    column = (mapping.column_map.get("event_type") or "event_type").strip()
    counts = _word_counts(source, column, max_rows)
    rows: List[EventTypeRow] = []
    emap = {k.strip().lower(): v.strip().lower() for k, v in mapping.event_type_map.items()}
    for word, n in counts.most_common():
        target = emap.get(word, word)
        known = target in EVENT_TYPES
        rows.append(EventTypeRow(word=word[:60], rows=int(n), maps_to=target if known else None, known=known,
                                 suggestion=None if known else suggest_event_type(word)))
    return rows[:MAX_TYPE_ROWS], max(0, len(rows) - MAX_TYPE_ROWS)


def _suggested_outcomes(source: BinaryIO, mapping: Mapping, max_rows: Optional[int] = None) -> Tuple[Dict[str, str], List[str]]:
    """(suggested outcome_map, outcome words that stay unknown). Empty when the file has no outcome column."""
    column = mapping.column_map.get("outcome") or "outcome"
    counts = _word_counts(source, column.strip(), max_rows)
    have = {k.strip().lower() for k in mapping.outcome_map}
    suggested: Dict[str, str] = {}
    unknown: List[str] = []
    for word in counts:
        if word in OUTCOMES or word in have:
            continue
        target = suggest_outcome(word)
        if target:
            suggested[word] = target
        else:
            unknown.append(word[:40])
    return suggested, unknown


def preview(db: Session, org: Organisation, source: BinaryIO, saved: Optional[OrgMapping], settings: Settings,
            column_map=None, event_type_map=None, outcome_map=None, tz=None, date_format=None) -> PreviewOut:
    """Check a file without saving anything: columns, a suggested mapping, the action words, a few rows, and how many rows
    would be accepted, skipped as repeats or rejected."""
    adapter = CsvAdapter(org.org_id, source)
    try:
        header = adapter.read_header()
    except CsvMappingError as exc:
        raise FileProblem(400, str(exc)) from None
    suggested_cols = suggest_columns(header)
    # first pass over the words only, to build the suggested action-word map
    probe = resolve(org, saved, column_map, event_type_map, outcome_map, tz, date_format, suggested_cols)
    table, more = _event_type_table(source, probe)
    suggested_types = {r.word: r.suggestion for r in table if not r.known and r.suggestion}
    suggested_outcomes: Dict[str, str] = {}
    unknown_outcomes: List[str] = []
    if not outcome_map and not (saved and saved.outcome_map):
        suggested_outcomes, unknown_outcomes = _suggested_outcomes(source, probe)
    mapping = resolve(org, saved, column_map, event_type_map, outcome_map, tz, date_format, suggested_cols, suggested_types,
                      suggested_outcomes)
    if mapping.source["event_type_map"] == "suggested":
        table, more = _event_type_table(source, mapping)
    res = FileResult()
    problems: List[str] = []
    warnings: List[str] = []
    try:
        run_events_file(db, org, source, mapping, settings, res, dry_run=True, max_rows=settings.preview_max_rows)
    except CsvMappingError as exc:
        problems.append(str(exc))
    except UnicodeDecodeError:
        raise FileProblem(400, "The file is not UTF-8 text. Save it as CSV (UTF-8).") from None
    except pd.errors.ParserError as exc:
        raise FileProblem(400, f"The file could not be read as CSV: {exc}") from None
    except ValueError as exc:
        raise FileProblem(400, str(exc)) from None
    finally:
        db.rollback()   # the file check never keeps anything

    if res.truncated:
        warnings.append(f"Only the first {settings.preview_max_rows:,} rows were checked for the counts below (the action and result words "
                        f"were read from the whole file); the upload reads the whole file.")
    unknown = [r for r in table if not r.known]
    if unknown:
        shown = ", ".join(f"'{r.word}' ({r.rows:,})" for r in unknown[:5])
        warnings.append(f"{len(unknown) + more} action word(s) are not ours yet, so those rows will be rejected: {shown}. "
                        f"Map them with event_type_map (the file check offers a suggestion where it can).")
    if unknown_outcomes:
        warnings.append(f"Result word(s) {unknown_outcomes[:5]} are not 'success' or 'failure', so those rows will be "
                        f"rejected. Map them with outcome_map.")
    if res.ignored_columns:
        warnings.append("These columns are not event fields and will be ignored (never stored): "
                        + ", ".join(res.ignored_columns[:20]))
    ids = [s["user_id"] for s in res.sample]
    if ids and all("@" in str(i) for i in ids):
        warnings.append("The user ids look like e-mail addresses. That works, but you can replace them with hashed ids "
                        "before uploading (scripts/tools/hash_ids.py, optional).")
    if res.first_event and res.last_event and (res.last_event - res.first_event) < timedelta(days=14):
        warnings.append("The file covers less than two weeks. Each user needs some history before a score appears; "
                        "send more history if you have it.")
    if res.rows_read and not res.accepted and not res.duplicates and not problems:
        problems.append("No row of this file can be accepted with this mapping. See reject_reasons.")
    sha_size, sha = hash_stream(source)
    same = earlier_upload_with_hash(db, org, sha, "events")
    if same:
        warnings.append(f"This exact file was uploaded before (upload {same}). Uploading it again is harmless: repeated events "
                        f"are skipped.")
    return PreviewOut(
        ready=not problems and (res.accepted + res.duplicates) > 0, problems=problems, warnings=warnings, columns=header,
        ignored_columns=res.ignored_columns, suggested_column_map=suggested_cols,
        mapping_used=MappingIn(column_map=mapping.column_map, event_type_map=mapping.event_type_map,
                               outcome_map=mapping.outcome_map, timezone=mapping.tz, date_format=mapping.date_format),
        mapping_source=mapping.source, event_types=table, more_event_types=more, sample=res.sample,
        rows_checked=res.rows_read, rows_total_known=not res.truncated, would_accept=res.accepted,
        would_skip_as_repeats=res.duplicates, would_reject=res.rejected,
        reject_reasons=dict(res.reasons.most_common(MAX_REASONS)), users=len(res.users),
        first_event=res.first_event, last_event=res.last_event, same_file_as=same)


def check_header(org: Organisation, fh: BinaryIO, mapping: Mapping) -> List[str]:
    """The file's columns, after checking that the three required ones are there under this mapping (CsvMappingError if not)."""
    from engine.adapters.csv_adapter import REQUIRED
    adapter = CsvAdapter(org.org_id, fh, mapping.column_map, mapping.event_type_map, mapping.outcome_map, tz=mapping.tz,
                         date_format=mapping.date_format)
    header = adapter.read_header()
    present = set(header)
    missing = [f"{n} (looked for a column called '{mapping.column_map.get(n, n)}')" for n in REQUIRED
               if mapping.column_map.get(n, n) not in present]
    if missing:
        raise CsvMappingError("required column(s) not found: " + "; ".join(missing) + f". The file has: {sorted(present)}.")
    return header


# ------------------------------------------------------------------------------------------------ users file
def parse_users_csv(source: BinaryIO) -> Tuple[List[UserIn], int]:
    """(users, number of unusable rows). Raises FileProblem with the message to show."""
    try:
        df = pd.read_csv(source, dtype=str, keep_default_na=False, encoding="utf-8-sig", nrows=MAX_USERS + 1)
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise FileProblem(400, f"The file could not be read as CSV (UTF-8): {exc}") from None
    df.columns = [c.strip() for c in df.columns]
    if "user_id" not in df.columns:
        raise FileProblem(400, f"The file needs a user_id column; it has {list(df.columns)}.")
    unexpected = [c for c in df.columns if c not in USER_CSV_COLUMNS]
    if unexpected:
        raise FileProblem(400, f"Unexpected column(s) {unexpected}. The users file has only: {USER_CSV_COLUMNS}.")
    if len(df) > MAX_USERS:
        raise FileProblem(413, f"At most {MAX_USERS} users per file.")
    users, bad = [], 0
    for row in df.to_dict("records"):
        uid = (row.get("user_id") or "").strip()
        if not uid or len(uid) > 128:
            bad += 1
            continue
        fields = {c: ((row.get(c) or "").strip() or None) for c in USER_CSV_COLUMNS[1:] if c in df.columns}
        try:
            users.append(UserIn(user_id=uid, **fields))
        except ValueError:
            bad += 1
    if not users:
        raise FileProblem(400, "The file has no usable rows.")
    return users, bad


# ------------------------------------------------------------------------------------------------ records
def new_upload(db: Session, org: Organisation, admin_id: Optional[int], source: str, kind: str, filename: str, size: int,
               sha: str, status: str = "queued", summary: Optional[dict] = None) -> Upload:
    up = Upload(org_pk=org.id, admin_id=admin_id, source=source, kind=kind, filename=clean_filename(filename), bytes=size,
                sha256=sha, status=status, summary=summary or {}, rejections=[])
    db.add(up)
    db.flush()
    return up


def active_upload(db: Session, org: Organisation) -> Optional[int]:
    return db.scalar(select(Upload.id).where(Upload.org_pk == org.id, Upload.kind == "events",
                                             Upload.status.in_(("queued", "processing")),
                                             Upload.created_at > utcnow() - STALE_AFTER).limit(1))


def log_api_upload(db: Session, org: Organisation, filename: str, kind: str, size: int, sha: str, received: int, accepted: int,
                   duplicates: int, rejected: int, examples: List[Tuple[int, str]], note: Optional[str],
                   failed: Optional[str] = None) -> None:
    """A line in the upload history for a file sent with the API key (these run in the request itself)."""
    now = utcnow()
    up = Upload(org_pk=org.id, admin_id=None, source="api", kind=kind, filename=clean_filename(filename), bytes=size, sha256=sha,
                status="failed" if failed else "done", rows_read=received, accepted=accepted, duplicates=duplicates,
                rejected=rejected, note=(failed or note or None) and (failed or note)[:1000], summary={},
                rejections=[[i, group_reason(r)] for i, r in examples[:MAX_STORED_REJECTIONS]],
                scoring_status="none", started_at=now, finished_at=now)
    db.add(up)
    db.commit()


def mark_interrupted(factory: sessionmaker, data_dir: Path) -> int:
    """At start-up: an upload the last server never finished is marked so, and its temporary file is removed."""
    with factory() as db:
        n = db.execute(update(Upload).where(Upload.status.in_(("queued", "processing"))).values(
            status="interrupted", finished_at=utcnow(),
            note="The server stopped while this file was being processed. Send it again: events already saved are not "
                 "duplicated.")).rowcount
        db.execute(update(Upload).where(Upload.scoring_status.in_(("queued", "running"))).values(
            scoring_status="skipped"))
        db.commit()
    tmp = Path(data_dir) / "uploads_tmp"
    if tmp.is_dir():
        for f in tmp.glob("*.csv"):
            f.unlink(missing_ok=True)
    return int(n or 0)


# ------------------------------------------------------------------------------------------------ background work
def process_upload(factory: sessionmaker, settings: Settings, upload_id: int, path: str, score_after: bool) -> None:
    """Runs after the upload request has been answered: reads the saved file, stores the events, then scores."""
    org_pk = None
    try:
        with factory() as db:
            up = db.get(Upload, upload_id)
            if up is None:
                return
            org = db.get(Organisation, up.org_pk)
            org_pk = org.id
            mapping = Mapping.from_dict(up.summary.get("mapping") or {})
            up.status, up.started_at = "processing", utcnow()
            db.commit()
            res = FileResult()
            failure: Optional[str] = None
            try:
                with open(path, "rb") as fh:
                    run_events_file(db, org, fh, mapping, settings, res, dry_run=False)
            except CsvMappingError as exc:
                failure = str(exc)
            except UnicodeDecodeError:
                failure = "The file is not UTF-8 text. Save it as CSV (UTF-8)."
            except pd.errors.ParserError as exc:
                failure = f"The file could not be read as CSV: {exc}"
            except Exception as exc:  # noqa: BLE001  (the upload record must say it failed, whatever went wrong)
                log.exception("upload %s failed", upload_id)
                failure = f"The file could not be processed ({type(exc).__name__}). See the server log."
            db.rollback()
            up = db.get(Upload, upload_id)
            up.rows_read, up.accepted, up.duplicates, up.rejected = res.rows_read, res.accepted, res.duplicates, res.rejected
            up.rejections = res.rejections
            up.summary = {**res.summary(), "mapping": mapping.as_dict()}
            notes = list(res.notes)
            if failure:
                up.status = "failed"
                notes.insert(0, failure + (f" {res.accepted} event(s) were saved before the problem; sending the file again "
                                           f"will not duplicate them." if res.accepted else ""))
            else:
                up.status = "done"
            up.note = "; ".join(notes)[:1000] or None
            up.finished_at = utcnow()
            up.scoring_status = "none"
            db.commit()
            want_score = (not failure) and score_after and settings.score_after_upload and res.accepted > 0
            if not failure and not want_score:
                up.scoring_status = "skipped"
                if res.accepted == 0:
                    up.note = ((up.note + "; ") if up.note else "") + "no new events, so nothing was scored"
                    up.note = up.note[:1000]
                db.commit()
        if want_score:
            _score_after(factory, settings, upload_id, org_pk)
    except Exception:  # noqa: BLE001
        log.exception("processing upload %s", upload_id)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _set_scoring(factory: sessionmaker, upload_id: int, status: str, run_id: Optional[int] = None,
                 note: Optional[str] = None) -> None:
    with factory() as db:
        up = db.get(Upload, upload_id)
        up.scoring_status = status
        if run_id is not None:
            up.score_run_id = run_id
        if note:
            up.note = ((up.note + "; ") if up.note else "")[:600] + note
            up.note = up.note[:1000]
        db.commit()


def _score_after(factory: sessionmaker, settings: Settings, upload_id: int, org_pk: int) -> None:
    for attempt in range(max(1, settings.score_busy_retries)):
        _set_scoring(factory, upload_id, "running" if attempt == 0 else "queued")
        try:
            run = score_org(factory, org_pk, settings, trigger="upload")
            _set_scoring(factory, upload_id, "done", run_id=run["id"])
            return
        except ScoreBusy:
            _set_scoring(factory, upload_id, "queued")
            time.sleep(settings.score_busy_wait_seconds)
        except Exception as exc:  # noqa: BLE001
            _set_scoring(factory, upload_id, "error", note=f"scoring failed ({type(exc).__name__}); see Scoring runs")
            return
    _set_scoring(factory, upload_id, "skipped",
                 note="scoring was busy for a while, so the hourly job will score these events")
