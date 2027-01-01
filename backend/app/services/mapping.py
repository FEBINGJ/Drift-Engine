"""Matching an organisation's own file layout to ours: suggestions, saved mappings and the checks on them.

Suggestions are only suggestions: the admin sees them in the file check and confirms (or changes) them before anything is
saved. Nothing here reads file contents beyond column names and the few distinct action words.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import pandas as pd

from backend.app.models import OrgMapping, Organisation
from engine.adapters.csv_adapter import KNOWN
from engine.schema import EventType, Outcome

EVENT_TYPES = sorted(e.value for e in EventType)
OUTCOMES = sorted(o.value for o in Outcome)
MAX_MAP_ENTRIES = 200
MAX_WORD = 80

# our field -> words an export is likely to use for it (compared after lower-casing and turning separators into _)
COLUMN_SYNONYMS: Dict[str, List[str]] = {
    "user_id": ["user_id", "userid", "user", "username", "user_name", "email", "user_email", "account", "account_id", "actor",
                "actor_email", "employee", "employee_id", "emp_id", "student", "student_id", "roll_no", "rollno", "login_name",
                "principal", "identity", "who"],
    "timestamp": ["timestamp", "time", "datetime", "date_time", "event_time", "eventtime", "date", "when", "created_at",
                  "occurred_at", "logged_at", "time_stamp", "activity_time"],
    "event_type": ["event_type", "eventtype", "event", "event_name", "action", "activity", "activity_type", "type",
                   "operation", "event_action", "what"],
    "outcome": ["outcome", "result", "status", "success", "event_result", "login_result", "state"],
    "device_id": ["device_id", "device", "deviceid", "machine", "pc", "pc_id", "host", "hostname", "computer", "workstation"],
    "ip_address": ["ip_address", "ip", "ipaddress", "source_ip", "src_ip", "client_ip", "remote_ip", "ip_addr"],
    "location": ["location", "country", "region", "geo", "site", "city", "geo_location"],
    "attributes": ["attributes", "attrs", "extra", "metadata", "properties"],
}

EVENT_TYPE_SYNONYMS: Dict[str, str] = {}
for _target, _words in {
    "logon": ["login", "log_in", "logon", "sign_in", "signin", "signed_in", "logged_in", "user_login", "successful_login",
              "login_success", "logon_success", "authentication_success", "auth_success", "session_start"],
    "logoff": ["logout", "log_out", "logoff", "sign_out", "signout", "signed_out", "logged_out", "user_logout", "session_end"],
    "failed_logon": ["failed_login", "login_failed", "login_failure", "failed_logon", "logon_failed", "logon_failure",
                     "failed_sign_in", "sign_in_failed", "authentication_failure", "auth_failure", "bad_password",
                     "invalid_login", "invalid_password", "login_fail"],
    "password_change": ["password_change", "change_password", "password_changed", "password_reset", "reset_password"],
    "device_connect": ["usb_connect", "usb_connected", "usb_insert", "usb_inserted", "device_connect", "device_connected",
                       "connect", "connected", "usb_in"],
    "device_disconnect": ["usb_disconnect", "usb_disconnected", "usb_remove", "usb_removed", "device_disconnect",
                          "device_disconnected", "disconnect", "disconnected", "usb_out"],
    "file_copy": ["file_copy", "copy_file", "file_copied", "copy_to_usb", "file_transfer"],
    "email_send": ["email_send", "send_email", "email_sent", "mail_sent", "send_mail", "email", "mail"],
    "web_visit": ["web_visit", "web", "browse", "browsing", "page_view", "url_visit", "website_visit", "http", "visit"],
    "attendance_marked": ["attendance_marked", "attendance", "present", "mark_attendance", "attendance_mark", "marked_present",
                          "checkin", "check_in"],
    "gate_entry": ["gate_entry", "entry", "enter", "entered", "door_in", "badge_in", "swipe_in", "gate_in", "campus_entry",
                   "entrance"],
    "gate_exit": ["gate_exit", "exit", "leave", "left", "door_out", "badge_out", "swipe_out", "gate_out", "campus_exit"],
    "drive_view": ["drive_view", "view", "viewed", "open", "opened", "file_view", "file_open", "read", "access"],
    "drive_download": ["drive_download", "download", "downloaded", "file_download", "export", "exported"],
    "drive_edit": ["drive_edit", "edit", "edited", "update", "updated", "modify", "modified", "file_edit", "write", "save"],
    "drive_delete": ["drive_delete", "delete", "deleted", "remove", "removed", "trash", "trashed", "file_delete"],
    "drive_share": ["drive_share", "share", "shared", "file_share", "permission_change", "change_acl", "change_user_access"],
    "drive_copy": ["drive_copy", "copy", "copied", "duplicate", "file_duplicate"],
    "oauth_grant": ["oauth_grant", "oauth", "grant", "authorize", "authorise", "app_authorized", "app_authorised",
                    "app_access_granted", "third_party_app", "consent"],
}.items():
    for _w in _words:
        EVENT_TYPE_SYNONYMS.setdefault(_w, _target)
for _e in EVENT_TYPES:
    EVENT_TYPE_SYNONYMS[_e] = _e


OUTCOME_SYNONYMS: Dict[str, str] = {}
for _target, _words in {
    "success": ["success", "succeeded", "successful", "ok", "okay", "pass", "passed", "allowed", "granted", "true", "yes", "1",
                "complete", "completed", "approved"],
    "failure": ["failure", "failed", "fail", "error", "denied", "blocked", "rejected", "refused", "false", "no", "0",
                "unsuccessful", "invalid"],
}.items():
    for _w in _words:
        OUTCOME_SYNONYMS[_w] = _target


def _norm(word: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(word).strip().lower())).strip("_")


def suggest_columns(header: List[str]) -> Dict[str, str]:
    """our field -> the column in `header` that looks like it. A column is used for one field only."""
    flat = {_norm(c): c for c in header if _norm(c)}
    out: Dict[str, str] = {}
    taken = set()
    for field_name in KNOWN:
        for word in COLUMN_SYNONYMS[field_name]:
            col = flat.get(word)
            if col is not None and col not in taken:
                out[field_name] = col
                taken.add(col)
                break
    return out


# words that only say what the action was done to, so "view-doc" is read as "view"
_OBJECT_WORDS = {"doc", "docs", "document", "documents", "file", "files", "item", "items"}


def suggest_event_type(word: str) -> Optional[str]:
    w = _norm(word)
    found = EVENT_TYPE_SYNONYMS.get(w)
    if found is not None:
        return found
    parts = [t for t in w.split("_") if t]
    kept = [t for t in parts if t not in _OBJECT_WORDS]
    if kept and len(kept) < len(parts):
        return EVENT_TYPE_SYNONYMS.get("_".join(kept))
    return None


def suggest_outcome(word: str) -> Optional[str]:
    return OUTCOME_SYNONYMS.get(_norm(word))


# ------------------------------------------------------------------------------------------------ the mapping in use
@dataclass
class Mapping:
    """What an upload is read with. `source` says where each part came from: request, saved, suggested or default."""
    column_map: Dict[str, str] = field(default_factory=dict)
    event_type_map: Dict[str, str] = field(default_factory=dict)
    outcome_map: Dict[str, str] = field(default_factory=dict)
    tz: str = "UTC"
    date_format: Optional[str] = None
    source: Dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"column_map": self.column_map, "event_type_map": self.event_type_map, "outcome_map": self.outcome_map,
                "timezone": self.tz, "date_format": self.date_format}

    @classmethod
    def from_dict(cls, d: dict, source: Optional[dict] = None) -> "Mapping":
        return cls(column_map=dict(d.get("column_map") or {}), event_type_map=dict(d.get("event_type_map") or {}),
                   outcome_map=dict(d.get("outcome_map") or {}), tz=d.get("timezone") or "UTC",
                   date_format=d.get("date_format") or None, source=source or {})


def resolve(org: Organisation, saved: Optional[OrgMapping], column_map=None, event_type_map=None, outcome_map=None,
            tz: Optional[str] = None, date_format: Optional[str] = None,
            suggested_columns: Optional[Dict[str, str]] = None,
            suggested_types: Optional[Dict[str, str]] = None,
            suggested_outcomes: Optional[Dict[str, str]] = None) -> Mapping:
    """Per part: what the request said, else what is saved, else (file check only) the suggestion, else nothing/default."""
    def pick(name, given, stored, suggested=None, default=None):
        if given:
            return given, "request"
        if stored:
            return stored, "saved"
        if suggested:
            return suggested, "suggested"
        return (default if default is not None else {}), "default"

    cm, s1 = pick("column_map", column_map, saved.column_map if saved else None, suggested_columns)
    et, s2 = pick("event_type_map", event_type_map, saved.event_type_map if saved else None, suggested_types)
    om, s3 = pick("outcome_map", outcome_map, saved.outcome_map if saved else None, suggested_outcomes)
    if tz:
        zone, s4 = tz, "request"
    elif saved and saved.timezone:
        zone, s4 = saved.timezone, "saved"
    else:
        zone, s4 = org.timezone, "organisation"
    if date_format:
        fmt, s5 = date_format, "request"
    elif saved and saved.date_format:
        fmt, s5 = saved.date_format, "saved"
    else:
        fmt, s5 = None, "default"
    return Mapping(dict(cm), dict(et), dict(om), zone, fmt,
                   {"column_map": s1, "event_type_map": s2, "outcome_map": s3, "timezone": s4, "date_format": s5})


# ------------------------------------------------------------------------------------------------ checks
def check_map_shapes(column_map: dict, event_type_map: dict, outcome_map: dict) -> None:
    """ValueError with a plain message when a mapping is not usable. Values are text and short; targets are ones we know."""
    for name, m in (("column_map", column_map), ("event_type_map", event_type_map), ("outcome_map", outcome_map)):
        if len(m) > MAX_MAP_ENTRIES:
            raise ValueError(f"{name} has more than {MAX_MAP_ENTRIES} entries")
        for k, v in m.items():
            if not isinstance(k, str) or not isinstance(v, str) or not k.strip() or not v.strip():
                raise ValueError(f"{name}: every key and value must be non-empty text")
            if len(k) > MAX_WORD or len(v) > MAX_WORD * 2 or any(ord(c) < 32 for c in k + v):
                raise ValueError(f"{name}: '{k[:20]}...' is too long or has a control character")
    bad = [k for k in column_map if k not in KNOWN]
    if bad:
        raise ValueError(f"column_map: {bad} are not event fields. The fields are {KNOWN}. "
                         f"Write it as our field -> your column, for example {{\"user_id\": \"Employee\"}}.")
    bad = sorted({v for v in event_type_map.values() if v.strip().lower() not in EVENT_TYPES})
    if bad:
        raise ValueError(f"event_type_map: {bad} are not event types we know. The types are {EVENT_TYPES}. "
                         f"Write it as your word -> our type, for example {{\"LOGIN\": \"logon\"}}.")
    bad = sorted({v for v in outcome_map.values() if v.strip().lower() not in OUTCOMES})
    if bad:
        raise ValueError(f"outcome_map: {bad} must be one of {OUTCOMES}")


def check_timezone(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_+\-/]{1,64}", name or ""):
        raise ValueError("unknown time zone. Use a name like 'UTC' or 'Asia/Kolkata'.")
    try:
        pd.Timestamp("2026-01-01", tz="UTC").tz_convert(name)
    except Exception:
        raise ValueError(f"unknown time zone '{name}'. Use a name like 'UTC' or 'Asia/Kolkata'.") from None
    return name


def check_date_format(fmt: str) -> str:
    if len(fmt) > 60 or "%" not in fmt or any(ord(c) < 32 for c in fmt):
        raise ValueError("date_format must be a strftime layout of at most 60 characters, for example %d/%m/%Y %H:%M")
    try:
        from datetime import datetime
        datetime(2026, 3, 2, 9, 5).strftime(fmt)
    except Exception:
        raise ValueError(f"date_format '{fmt}' is not a valid strftime layout") from None
    return fmt
