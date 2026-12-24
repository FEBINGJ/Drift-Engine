"""Turns Google Workspace Reports API activity records into common-format events (Phase 3.5).

Input: the JSON items returned by `activities.list` (`GET .../admin/reports/v1/activity/users/all/applications/{app}`)
for the applications `login`, `drive` and `token`. Field names follow Google's published reference:

    item.id.time / uniqueQualifier / applicationName / customerId
    item.actor.profileId / email / callerType
    item.ipAddress, item.ownerDomain
    item.events[].type / name / parameters[]   (each parameter has `name` and one of value, boolValue, intValue,
                                                multiValue, multiIntValue, messageValue)

Event names we use (from Google's login, drive and token event pages, checked 22 December 2026):

    login   login_success*, login_failure, logout, password_edit, suspicious_login (+ _less_secure_app, _programmatic)
    drive   view, download, edit, delete, trash, copy, change_user_access, change_document_visibility,
            change_document_access_scope, shared_drive_membership_change
    token   authorize
    * login_success appears on Google's page only inside an example, not as a section of its own. The adapter accepts
      it; confirm on the real domain that this is the name the live API returns.

Everything else is counted in `stats` and skipped (create, upload, move, rename, preview, print, 2-step changes ...).

PRIVACY: activity metadata only.
  - document title, owner e-mail, share target e-mail: read, never stored
  - document id: replaced by a keyed hash (`doc_hash`), so "a document this user never touched before" can be counted
    without the real id being in the engine's files
  - user id: Google's numeric profileId (pseudonymous). The e-mail goes only into `identity_map`, meant for the backend
    database (the admin must see who to lock), never into events or engine files
  - kept in `attributes`: login_type, suspicious, doc_hash, doc_type, visibility, external, app, sensitive, kind
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from collections import Counter
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional

import pandas as pd

from engine.schema.event import EVENT_COLUMNS, validate_frame

ENV_SECRET = "DRIFT_HASH_SECRET"
DEV_SECRET = "drift-dev-secret-change-me"

# Drive event name -> common event type
DRIVE_EVENTS = {
    "view": "drive_view", "download": "drive_download", "edit": "drive_edit",
    "delete": "drive_delete", "trash": "drive_delete", "copy": "drive_copy",
}
SHARE_EVENTS = {"change_user_access", "change_document_visibility", "change_document_access_scope",
                "shared_drive_membership_change"}
SUSPICIOUS_BLOCKED = {"suspicious_login", "suspicious_login_less_secure_app", "suspicious_programmatic_login"}

# link-sharing values that make a document reachable from outside the organisation
_EXTERNAL_VISIBILITY = {"people_with_link", "public_on_the_web", "shared_externally"}
_INTERNAL_VISIBILITY = {"people_within_domain_with_link", "public_in_the_domain", "shared_internally"}

# OAuth scopes that reach all of a user's Drive or Gmail (a heuristic; narrow scopes such as drive.file do not count)
SENSITIVE_SCOPES = {
    "https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/drive.readonly",
    "https://mail.google.com/", "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/gmail.send",
}
SENSITIVE_SCOPE_PREFIXES = ("https://www.googleapis.com/auth/admin.",)


# ---------------------------------------------------------------- helpers on raw items
def item_key(item: Dict[str, Any]) -> str:
    """A stable id for one raw item, for de-duplication by the connector (Phase 6b)."""
    i = item.get("id") or {}
    return f"{i.get('customerId', '')}:{i.get('applicationName', '')}:{i.get('time', '')}:{i.get('uniqueQualifier', '')}"


def parse_time(value: Any) -> Optional[pd.Timestamp]:
    """`id.time` as a UTC timestamp. Accepts an RFC 3339 string or Unix epoch seconds (Google's page says seconds)."""
    if value is None or value == "":
        return None
    try:
        numeric = isinstance(value, (int, float)) or (isinstance(value, str) and value.replace(".", "", 1).isdigit())
        if numeric:  # epoch seconds; a short number such as "2026" is neither a time nor an epoch
            return pd.Timestamp(float(value), unit="s", tz="UTC") if float(value) > 1e8 else None
        t = pd.Timestamp(value)
        if pd.isna(t):
            return None
        return t.tz_convert("UTC") if t.tzinfo else t.tz_localize("UTC")
    except (ValueError, TypeError, OverflowError):
        return None


def params_of(event: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten an event's parameters list into {name: value}. Multi-valued parameters become lists."""
    out: Dict[str, Any] = {}
    for p in event.get("parameters") or []:
        name = p.get("name")
        if not name:
            continue
        for k in ("value", "boolValue", "intValue", "multiValue", "multiIntValue"):
            if k in p:
                out[name] = p[k]
                break
    return out


def _domain_of(x: Any) -> str:
    s = str(x or "").strip().lower()
    return s.rsplit("@", 1)[-1] if s else ""


def _first(v: Any) -> Any:
    return v[0] if isinstance(v, list) and v else v


def _clean(text: Any, n: int = 60) -> str:
    """Short, quote-free text for an attribute value (names of apps and file types are not secrets)."""
    return "".join(c for c in str(text or "") if c not in '"\\\n\r\t')[:n].strip()


class WorkspaceAdapter:
    def __init__(self, org_id: str, domains: Iterable[str] = (), secret: Optional[str] = None,
                 geo: Optional[Callable[[str], Optional[str]]] = None):
        """
        org_id   the organisation id used in events
        domains  the organisation's own domains; a share to any other domain counts as external
        secret   key for the document hash. Keep it constant for the life of the organisation, or "new document"
                 features reset. Default: environment variable DRIFT_HASH_SECRET, else a development value.
        geo      optional function ip -> ISO country code, stored in `location`. Without it `location` stays empty
                 and the country features are 0. (Phase 6b plugs in a GeoIP database.)
        """
        self.org_id = org_id
        self.domains = {d.strip().lower() for d in domains if d}
        key = secret or os.environ.get(ENV_SECRET)
        self.using_dev_secret = key is None
        self._key = (key or DEV_SECRET).encode()
        self.geo = geo
        self.identity_map: Dict[str, str] = {}   # user_id -> e-mail. For the backend database ONLY.
        self.stats: Counter = Counter()

    # ------------------------------------------------------------ identity and hashing
    def _hash(self, text: str, n: int = 16) -> str:
        return hmac.new(self._key, text.encode(), hashlib.sha256).hexdigest()[:n]

    def _user_id(self, actor: Dict[str, Any]) -> Optional[str]:
        email = str(actor.get("email") or "").strip().lower()
        uid = str(actor.get("profileId") or "").strip() or (("u_" + self._hash(email, 12)) if email else "")
        if not uid:
            return None
        if email:
            self.identity_map.setdefault(uid, email)
        return uid

    # ------------------------------------------------------------ one item
    def convert_item(self, item: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Common-format events (as dicts) for one raw item. Unknown or unusable items give an empty list."""
        app = str((item.get("id") or {}).get("applicationName") or "")
        actor = item.get("actor") or {}
        if actor.get("callerType") not in (None, "USER"):
            self.stats["skipped:non_user_actor"] += 1
            return []
        uid = self._user_id(actor)
        ts = parse_time((item.get("id") or {}).get("time"))
        if uid is None or ts is None:
            self.stats["skipped:no_user_or_time"] += 1
            return []
        ip = (str(item.get("ipAddress") or "").strip() or None)
        loc = self.geo(ip) if (self.geo and ip) else None
        own = self.domains or ({str(item["ownerDomain"]).lower()} if item.get("ownerDomain") else set())
        out = []
        for ev in item.get("events") or []:
            made = self._convert_event(app, ev, own)
            if made is None:
                continue
            etype, outcome, attrs = made
            out.append({"org_id": self.org_id, "user_id": uid, "timestamp": ts, "event_type": etype,
                        "outcome": outcome, "device_id": None, "ip_address": ip, "location": loc,
                        "attributes": json.dumps(attrs, sort_keys=True)})
            self.stats[f"kept:{etype}"] += 1
        return out

    def _convert_event(self, app: str, ev: Dict[str, Any], own: set):
        name = str(ev.get("name") or "")
        p = params_of(ev)
        if app == "login":
            return self._login(name, p)
        if app == "drive":
            return self._drive(name, p, own)
        if app == "token":
            return self._token(name, p)
        self.stats[f"skipped:app:{app or '?'}"] += 1
        return None

    def _login(self, name: str, p: Dict[str, Any]):
        attrs: Dict[str, Any] = {}
        if p.get("login_type"):
            attrs["login_type"] = _clean(p["login_type"], 30)
        if name == "login_success":
            if p.get("is_suspicious") is True:
                attrs["suspicious"] = 1
            return "logon", "success", attrs
        if name == "login_failure":
            return "failed_logon", "failure", attrs
        if name in SUSPICIOUS_BLOCKED:
            attrs["suspicious"] = 1
            return "failed_logon", "failure", attrs
        if name == "logout":
            return "logoff", "success", attrs
        if name == "password_edit":
            return "password_change", "success", attrs
        self.stats[f"skipped:login:{name or '?'}"] += 1
        return None

    def _drive(self, name: str, p: Dict[str, Any], own: set):
        attrs: Dict[str, Any] = {}
        if p.get("doc_id"):
            attrs["doc_hash"] = self._hash(str(p["doc_id"]))
        for src, dst in (("doc_type", "doc_type"), ("visibility", "visibility")):
            if p.get(src):
                attrs[dst] = _clean(p[src], 40)
        if name in DRIVE_EVENTS:
            if name == "trash":
                attrs["kind"] = "trash"
            return DRIVE_EVENTS[name], "success", attrs
        if name in SHARE_EVENTS:
            external = self._share_external(name, p, own)
            if external is None:  # not a share (access removed, or made private)
                self.stats[f"skipped:drive:{name}:not_a_share"] += 1
                return None
            attrs["external"] = int(external)
            return "drive_share", "success", attrs
        self.stats[f"skipped:drive:{name or '?'}"] += 1
        return None

    def _share_external(self, name: str, p: Dict[str, Any], own: set) -> Optional[bool]:
        """True / False = a share, outside / inside the organisation. None = this change is not a share.

        `own` is the organisation's domains. If it is unknown a share to a named user cannot be classified and
        counts as internal (and is counted in stats), which can only hide an external share, never invent one.
        """
        new = str(_first(p.get("new_value")) or "")
        vis = str(p.get("visibility") or "")
        if name == "change_document_visibility":
            if new == "private":
                return None
            return (new if new else vis) in _EXTERNAL_VISIBILITY
        if name in ("change_user_access", "shared_drive_membership_change"):
            if name == "change_user_access" and new == "none":
                return None
            if name == "shared_drive_membership_change" and p.get("membership_change_type") == "remove_from_shared_drive":
                return None
            if p.get("visibility_change") == "external":
                return True
            target = _domain_of(_first(p.get("target_user"))) or _domain_of(_first(p.get("target_domain")))
            if target and not own:
                self.stats["external_unknown:no_own_domain"] += 1
                return False
            return bool(target) and target not in own
        # change_document_access_scope: the exact parameters are not documented in detail, so use the resulting visibility
        return vis in _EXTERNAL_VISIBILITY

    def _token(self, name: str, p: Dict[str, Any]):
        if name != "authorize":
            self.stats[f"skipped:token:{name or '?'}"] += 1
            return None
        scopes = p.get("scope")
        scopes = scopes if isinstance(scopes, list) else ([scopes] if scopes else [])
        sensitive = any(s in SENSITIVE_SCOPES or str(s).startswith(SENSITIVE_SCOPE_PREFIXES) for s in scopes)
        app = _clean(p.get("app_name")) or "unknown"
        return "oauth_grant", "success", {"app": app, "sensitive": int(sensitive)}

    # ------------------------------------------------------------ many items
    def convert_items(self, items: Iterable[Dict[str, Any]]) -> pd.DataFrame:
        """A DataFrame of events in the common format (validated), sorted by time."""
        rows: List[Dict[str, Any]] = []
        for it in items:
            self.stats["items"] += 1
            rows.extend(self.convert_item(it))
        if not rows:
            return validate_frame(pd.DataFrame({c: [] for c in EVENT_COLUMNS}))
        df = pd.DataFrame(rows)
        df = validate_frame(df)
        return df.sort_values("timestamp", kind="stable").reset_index(drop=True)

    def convert_chunks(self, items: Iterable[Dict[str, Any]], size: int = 200_000) -> Iterator[pd.DataFrame]:
        """Like convert_items, but yields frames of about `size` events, for big files."""
        buf: List[Dict[str, Any]] = []
        for it in items:
            self.stats["items"] += 1
            buf.extend(self.convert_item(it))
            if len(buf) >= size:
                yield validate_frame(pd.DataFrame(buf))
                buf = []
        if buf:
            yield validate_frame(pd.DataFrame(buf))


# ---------------------------------------------------------------- files
def read_jsonl(path: str) -> Iterator[Dict[str, Any]]:
    """Raw activity items stored one per line (how the Phase 6b connector will save them)."""
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def users_from_directory(directory: Iterable[Dict[str, Any]], org_id: str) -> pd.DataFrame:
    """User records (role, department, group) from Directory API `users.list` items.

    The peer group is the organisational unit path (for example "/Sales"); the department from the user's
    `organizations` entry is the fallback. E-mail addresses and names are NOT copied.
    The directory `id` is used as user_id: it is the same number as the Reports API `actor.profileId`
    (confirm on the real domain).
    """
    rows = []
    for u in directory:
        orgs = u.get("organizations") or [{}]
        dept = orgs[0].get("department") or ""
        ou = u.get("orgUnitPath") or ""
        rows.append({"org_id": org_id, "user_id": str(u.get("id") or ""), "role": orgs[0].get("title") or "",
                     "department": dept or ou.strip("/"), "group": ou or dept})
    df = pd.DataFrame(rows, columns=["org_id", "user_id", "role", "department", "group"])
    return df[df["user_id"] != ""].reset_index(drop=True)
