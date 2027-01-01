"""Checking and storing incoming events and users.

The rules that matter:
- Activity only, never content. Only the listed event fields are accepted (an unknown field is an error, not ignored),
  and `attributes` may not contain keys that sound like content (subject, body, title, file name, message, password ...).
- The organisation always comes from the API key. A client cannot write into another organisation.
- Sending the same event twice is harmless: events are de-duplicated on the client's `event_id`, or on a hash of the event.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from backend.app.core.config import Settings
from backend.app.core.db import utcnow
from backend.app.models import MonitoredUser, Organisation, StoredEvent
from backend.app.schemas.api import IngestOut, RejectedItem, UserIn, UsersOut
from engine.adapters.csv_adapter import CsvAdapter
from engine.schema import Event, EventType

EVENT_FIELDS = {"org_id", "user_id", "timestamp", "event_type", "outcome", "device_id", "ip_address", "location",
                "attributes", "event_id"}
ATTR_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
# An attribute key containing one of these fragments (underscores ignored) is refused: it would carry content, not activity.
# This is a guard rail, not a guarantee (a determined client can call a column anything); the real rule is in docs/backend.md.
FORBIDDEN_FRAGMENTS = ("content", "body", "subject", "title", "message", "msg", "filename", "filepath", "docname", "password",
                       "passwd", "secret", "token", "snippet", "payload", "comment", "caption", "description", "url", "href",
                       "link", "memo", "note", "text", "path")
MAX_ATTR_KEYS = 20
MAX_ATTR_BYTES = 2000
MAX_STR = 64
EARLIEST = datetime(2000, 1, 1, tzinfo=timezone.utc)
MAX_EXAMPLES = 20


class BatchTooLarge(ValueError):
    pass


MAX_WORDS = 3          # a text value of more than 3 words looks like a sentence, not a flag, an enum or an id


def _is_forbidden_key(key: str) -> bool:
    flat = key.replace("_", "")
    return any(f in flat for f in FORBIDDEN_FRAGMENTS)


def check_text(value: str, what: str, limit: int) -> Optional[str]:
    """None if a text value is acceptable: no control characters, short, and not a sentence."""
    if len(value) > limit:
        return f"{what} is longer than {limit} characters"
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return f"{what} contains a control character"
    if value.count(" ") >= MAX_WORDS:
        return (f"{what} has more than {MAX_WORDS - 1} spaces: it looks like free text. Drift Mining stores flags, counts, "
                f"enums and hashed ids, not sentences")
    return None


def check_attributes(attrs: Any) -> Optional[str]:
    """None if the attributes are acceptable, otherwise the reason they are not."""
    if attrs is None:
        return None
    if not isinstance(attrs, dict):
        return "attributes must be an object"
    if len(attrs) > MAX_ATTR_KEYS:
        return f"attributes has {len(attrs)} keys; at most {MAX_ATTR_KEYS}"
    for key, value in attrs.items():
        if not isinstance(key, str) or not ATTR_KEY_RE.match(key):
            return f"attribute key {key!r} must be lowercase letters, digits and _ (starting with a letter, 40 characters at most)"
        if _is_forbidden_key(key):
            return (f"attribute key '{key}' sounds like content. Drift Mining stores what a user did, never what was in a "
                    f"file, message or page. Send a count, a flag or a hashed id instead")
        values = value if isinstance(value, list) else [value]
        if isinstance(value, list) and len(value) > 20:
            return f"attribute '{key}' is a list of more than 20 items"
        for v in values:
            if v is None or isinstance(v, (bool, int)):
                continue
            if isinstance(v, float):
                if not math.isfinite(v):
                    return f"attribute '{key}' is not a finite number"
                continue
            if isinstance(v, str):
                problem = check_text(v, f"attribute '{key}'", MAX_STR)
                if problem:
                    return problem
                continue
            return f"attribute '{key}' must be a text, number, true/false or a list of those"
    if len(json.dumps(attrs, default=str)) > MAX_ATTR_BYTES:
        return f"attributes are larger than {MAX_ATTR_BYTES} bytes"
    return None


def _event_key(rec: Dict[str, Any], event_id: Optional[str]) -> str:
    if event_id:
        return hashlib.sha256(("id:" + event_id).encode("utf-8")).hexdigest()
    body = json.dumps([rec["user_id"], rec["timestamp"].isoformat(timespec="microseconds"), rec["event_type"],
                       rec["outcome"], rec["device_id"], rec["ip_address"], rec["location"], rec["attributes"]],
                      sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _short(text: str, n: int = 160) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def normalise_event(raw: Any, org_id: str, now: Optional[datetime] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """(record ready to store, None) or (None, reason it was refused). Never raises: an event that breaks a check in some
    unforeseen way is refused on its own, it does not take the rest of the batch down."""
    try:
        return _normalise(raw, org_id, now or utcnow())
    except Exception as exc:  # noqa: BLE001  (RecursionError from deeply nested JSON, OverflowError from extreme dates ...)
        return None, f"the event could not be read ({type(exc).__name__})"


def _normalise(raw: Any, org_id: str, now: datetime) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(raw, dict):
        return None, "each event must be an object"
    extra = sorted(set(raw) - EVENT_FIELDS)
    if extra:
        return None, (f"unknown field(s) {extra}. Accepted fields: {sorted(EVENT_FIELDS - {'org_id'})}. "
                      f"Unknown fields are refused on purpose, so that content cannot slip in")
    if raw.get("org_id") not in (None, "", org_id):
        return None, "org_id does not match the organisation of your API key"
    event_id = raw.get("event_id")
    if event_id is not None and (not isinstance(event_id, (str, int)) or len(str(event_id)) > 128 or str(event_id) == ""):
        return None, "event_id must be text of 1 to 128 characters"
    attrs = raw.get("attributes")
    if isinstance(attrs, str):  # a CSV column holds JSON text
        try:
            attrs = json.loads(attrs) if attrs.strip() else {}
        except ValueError:
            return None, "attributes is not valid JSON"
    problem = check_attributes(attrs)
    if problem:
        return None, problem
    try:
        uid = raw.get("user_id")
        ev = Event(org_id=org_id, user_id="" if uid is None else str(uid).strip(), timestamp=raw.get("timestamp"),
                   event_type=raw.get("event_type"), outcome=raw.get("outcome") or "success",
                   device_id=raw.get("device_id"), ip_address=raw.get("ip_address"), location=raw.get("location"),
                   attributes=attrs or {})
    except ValidationError as exc:
        err = exc.errors()[0]
        where = ".".join(str(p) for p in err["loc"])
        if where == "event_type":
            return None, f"unknown event_type {raw.get('event_type')!r}; allowed: {sorted(e.value for e in EventType)}"
        return None, _short(f"{where}: {err['msg']}")
    if len(ev.user_id) > 128 or any(ord(c) < 32 or ord(c) == 127 for c in ev.user_id):
        return None, "user_id must be 128 characters or fewer, without control characters"
    for name, limit in (("device_id", 128), ("location", 100)):
        value = getattr(ev, name)
        if value is not None:
            problem = check_text(str(value), name, limit)
            if problem:
                return None, problem
    if ev.ip_address is not None:
        ip_text = str(ev.ip_address).strip()
        try:
            if len(ip_text) > 45 or "%" in ip_text:
                raise ValueError
            ipaddress.ip_address(ip_text)
        except ValueError:
            return None, f"ip_address {_short(ip_text, 50)!r} is not an IP address"
    if ev.timestamp > now + timedelta(days=1):
        return None, "timestamp is in the future"
    if ev.timestamp < EARLIEST:
        return None, "timestamp is before the year 2000"
    rec = {"user_id": ev.user_id, "timestamp": ev.timestamp, "event_type": ev.event_type.value, "outcome": ev.outcome.value,
           "device_id": ev.device_id, "ip_address": str(ev.ip_address).strip() if ev.ip_address else None,
           "location": ev.location, "attributes": ev.attributes}
    rec["event_key"] = _event_key(rec, str(event_id) if event_id is not None else None)
    return rec, None


# --------------------------------------------------------------------------------------------------- storing
def _insert_ignore(db: Session, table):
    """INSERT ... ON CONFLICT DO NOTHING for whichever database is in use."""
    name = db.get_bind().dialect.name
    if name == "postgresql":
        return postgresql.insert(table).on_conflict_do_nothing()
    if name == "sqlite":
        return sqlite.insert(table).on_conflict_do_nothing()
    raise RuntimeError(f"unsupported database: {name}")


def ensure_users(db: Session, org: Organisation, user_ids: Iterable[str]) -> None:
    ids = sorted(set(user_ids))
    if not ids:
        return
    have = set()
    for i in range(0, len(ids), 500):
        have.update(db.scalars(select(MonitoredUser.user_id).where(
            MonitoredUser.org_pk == org.id, MonitoredUser.user_id.in_(ids[i:i + 500]))))
    now = utcnow()
    new = [{"org_pk": org.id, "user_id": u, "created_at": now, "updated_at": now} for u in ids if u not in have]
    if new:
        db.execute(_insert_ignore(db, MonitoredUser.__table__), new)


def store_events(db: Session, org: Organisation, records: List[Dict[str, Any]]) -> Tuple[int, int]:
    """Insert new events. Returns (accepted, duplicates). The caller commits.

    `accepted` counts the rows the database really inserted (INSERT ... ON CONFLICT DO NOTHING RETURNING), so two requests
    carrying the same events at the same moment are not both told "accepted"."""
    first: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        first.setdefault(rec["event_key"], rec)
    in_batch_dups = len(records) - len(first)
    keys = list(first)
    existing = set()
    for i in range(0, len(keys), 500):
        existing.update(db.scalars(select(StoredEvent.event_key).where(
            StoredEvent.org_pk == org.id, StoredEvent.event_key.in_(keys[i:i + 500]))))
    now = utcnow()
    rows = [{**rec, "org_pk": org.id, "received_at": now} for key, rec in first.items() if key not in existing]
    inserted = 0
    if rows:
        stmt = _insert_ignore(db, StoredEvent.__table__).returning(StoredEvent.__table__.c.id)
        inserted = len(db.execute(stmt, rows).all())
        ensure_users(db, org, (r["user_id"] for r in rows))
        org.last_ingest_at = now
    return inserted, in_batch_dups + len(existing) + (len(rows) - inserted)


@dataclass
class _Tally:
    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0
    examples: List[RejectedItem] = field(default_factory=list)

    def reject(self, index: int, reason: str) -> None:
        self.rejected += 1
        if len(self.examples) < MAX_EXAMPLES:
            self.examples.append(RejectedItem(index=index, reason=_short(reason, 300)))

    def out(self, note: Optional[str] = None) -> IngestOut:
        return IngestOut(received=self.received, accepted=self.accepted, duplicates=self.duplicates,
                         rejected=self.rejected, rejected_examples=self.examples, note=note)


def _ingest_raw(db: Session, org: Organisation, raws: List[Tuple[int, Any]], tally: _Tally) -> None:
    now = utcnow()
    good: List[Dict[str, Any]] = []
    for index, raw in raws:
        rec, problem = normalise_event(raw, org.org_id, now)
        if problem:
            tally.reject(index, problem)
        else:
            good.append(rec)
    tally.received += len(raws)
    if good:
        accepted, dups = store_events(db, org, good)
        tally.accepted += accepted
        tally.duplicates += dups


def ingest_json(db: Session, org: Organisation, events: List[Any], settings: Settings) -> IngestOut:
    if len(events) > settings.max_batch_events:
        raise BatchTooLarge(f"at most {settings.max_batch_events} events per request; send more requests")
    tally = _Tally()
    _ingest_raw(db, org, list(enumerate(events)), tally)
    db.commit()
    return tally.out()


def _frame_to_raws(frame: pd.DataFrame) -> List[Tuple[int, Dict[str, Any]]]:
    out = []
    for row in frame.to_dict("records"):
        index = int(row.pop("source_row"))
        clean = {k: (None if v is None or v is pd.NA or (isinstance(v, float) and v != v) else v) for k, v in row.items()}
        clean["timestamp"] = clean["timestamp"].isoformat()
        clean.pop("org_id", None)
        out.append((index, clean))
    return out


def ingest_csv(db: Session, org: Organisation, source, column_map: Optional[dict], event_type_map: Optional[dict],
               outcome_map: Optional[dict], tz: str, settings: Settings, date_format: Optional[str] = None) -> IngestOut:
    adapter = CsvAdapter(org.org_id, source, column_map, event_type_map, outcome_map, tz=tz, keep_row_numbers=True,
                         date_format=date_format)
    tally = _Tally()
    for frame in adapter.iter_events():
        _ingest_raw(db, org, _frame_to_raws(frame), tally)
        db.commit()   # a re-upload of the same file is safe (duplicates are skipped), so a long file is committed in parts
    rep = adapter.report
    for text in rep.dropped_examples:
        if len(tally.examples) < MAX_EXAMPLES:
            tally.examples.append(RejectedItem(index=0, reason="before checking: " + text))
    tally.received = rep.rows_read + rep.lines_skipped
    tally.rejected += rep.rows_dropped + rep.lines_skipped
    notes = []
    if rep.lines_skipped:
        notes.append(f"{rep.lines_skipped} line(s) with the wrong number of fields were skipped")
    if rep.ignored_columns:
        notes.append("ignored columns (not event fields): " + ", ".join(rep.ignored_columns))
    notes += rep.notes
    return tally.out("; ".join(notes) or None)


# --------------------------------------------------------------------------------------------------- users
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def upsert_users(db: Session, org: Organisation, users: List[UserIn]) -> UsersOut:
    """Create or update monitored users. A field that is left out (null) is not changed. Safe when two requests send the
    same new user at the same time (the insert ignores a row that already exists, then the fields are applied)."""
    by_id: Dict[str, UserIn] = {}
    for u in users:
        by_id[u.user_id] = u
    for uid, u in by_id.items():
        if u.email and not EMAIL_RE.match(u.email):
            raise ValueError(f"user {uid!r}: not a valid e-mail address")
    ids = list(by_id)
    created = 0
    now = utcnow()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        have = set(db.scalars(select(MonitoredUser.user_id).where(MonitoredUser.org_pk == org.id,
                                                                  MonitoredUser.user_id.in_(part))))
        new = [{"org_pk": org.id, "user_id": uid, "created_at": now, "updated_at": now} for uid in part if uid not in have]
        if new:
            stmt = _insert_ignore(db, MonitoredUser.__table__).returning(MonitoredUser.__table__.c.id)
            created += len(db.execute(stmt, new).all())
    for i in range(0, len(ids), 500):
        for row in db.scalars(select(MonitoredUser).where(MonitoredUser.org_pk == org.id,
                                                          MonitoredUser.user_id.in_(ids[i:i + 500]))):
            u = by_id[row.user_id]
            for name in ("role", "department", "group"):
                value = getattr(u, name)
                if value is not None:
                    setattr(row, name, value)
            if u.email:
                row.email = u.email.lower()
    db.commit()
    return UsersOut(received=len(users), created=created, updated=len(ids) - created)
