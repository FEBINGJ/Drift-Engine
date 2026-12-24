"""CERT r4.2 adapter: logon, device, file, email and LDAP files -> common events and user records.

Privacy rule: activity only, never content. The `content` columns (e-mail text, file text, page text)
are never even read from disk, and names/e-mail addresses from LDAP are dropped. Only pseudonymous
user ids (e.g. ACM2278) and activity facts (counts, extensions, domains) are kept.

The adapter is tolerant about column names (case, spaces) but strict about what it needs:
if a required column is missing it raises CertFormatError and prints the columns it actually found,
so a wrong guess about the file format is obvious and quick to fix.

CERT timestamps have no time zone; they are treated as UTC (documented in docs/event-schema.md).
"""
from __future__ import annotations

import bz2
import glob
import io
import json
import os
import re
import tarfile
from typing import Dict, Iterator, Optional

import pandas as pd

from engine.adapters.base import BaseAdapter
from engine.schema.event import EVENT_COLUMNS, validate_frame

INTERNAL_DOMAIN = "dtaa.com"
DATE_FORMAT = "%m/%d/%Y %H:%M:%S"

# Columns each source must have, and extra columns we use when they are there.
# Everything else in the file (above all `content`) is ignored and never loaded.
COLUMNS: Dict[str, Dict[str, set]] = {
    "logon": {"required": {"date", "user", "pc", "activity"}, "optional": set()},
    "device": {"required": {"date", "user", "pc", "activity"}, "optional": set()},
    "file": {"required": {"date", "user", "pc", "filename"}, "optional": set()},
    "email": {
        "required": {"date", "user", "pc"},
        "optional": {"to", "cc", "bcc", "size", "attachments", "activity"},
    },
    "http": {"required": {"date", "user", "pc", "url"}, "optional": set()},
}

LOGON_MAP = {"logon": "logon", "logoff": "logoff"}
DEVICE_MAP = {"connect": "device_connect", "disconnect": "device_disconnect"}


class CertFormatError(ValueError):
    """The CERT file does not look like we expected."""


# ------------------------------------------------------------------ reading helpers
def _norm(name: str) -> str:
    return str(name).strip().strip('"').lower()


def read_header(path: str) -> list:
    """Return the column names of a csv file, as they are written."""
    return list(pd.read_csv(path, nrows=0).columns)


def check_columns(found: list, source: str, where: str = "") -> None:
    spec = COLUMNS[source]
    have = {_norm(c) for c in found}
    missing = sorted(spec["required"] - have)
    if missing:
        raise CertFormatError(
            f"{source}{' (' + where + ')' if where else ''}: missing columns {missing}. "
            f"Columns found: {list(found)}"
        )


def _iter_csv(source_obj, source: str, chunksize: int, where: str = "") -> Iterator[pd.DataFrame]:
    """Yield lower-cased, string-typed chunks that hold ONLY the columns we need."""
    spec = COLUMNS[source]
    wanted = spec["required"] | spec["optional"]
    header = list(pd.read_csv(source_obj, nrows=0).columns)
    if hasattr(source_obj, "seek"):
        source_obj.seek(0)
    check_columns(header, source, where)
    reader = pd.read_csv(
        source_obj,
        usecols=lambda c: _norm(c) in wanted,
        dtype=str,
        chunksize=chunksize,
        on_bad_lines="warn",
        encoding_errors="replace",
    )
    for chunk in reader:
        chunk.columns = [_norm(c) for c in chunk.columns]
        yield chunk


def _to_utc(series: pd.Series) -> pd.Series:
    """Parse CERT's MM/DD/YYYY HH:MM:SS as UTC; fall back to guessing for odd rows."""
    s = series.astype("string").str.strip()
    ts = pd.to_datetime(s, format=DATE_FORMAT, errors="coerce", utc=True)
    bad = ts.isna() & s.notna()
    if bad.any():
        ts[bad] = pd.to_datetime(s[bad], errors="coerce", utc=True)
    return ts


_EMPTY_ATTR = "{}"


def _frame(org, user, ts, etype, pc, attributes) -> pd.DataFrame:
    df = pd.DataFrame(
        {
            "org_id": org,
            "user_id": user,
            "timestamp": ts,
            "event_type": etype,
            "outcome": "success",
            "device_id": pc,
            "ip_address": None,
            "location": None,
            "attributes": attributes,
        }
    )
    df = df[df["timestamp"].notna() & df["event_type"].notna()]
    return df[EVENT_COLUMNS].reset_index(drop=True)


# ------------------------------------------------------------------ per-source conversion
def _split_addrs(value) -> list:
    if value is None or (isinstance(value, float) and pd.isna(value)) or pd.isna(value):
        return []
    return [a.strip().lower() for a in re.split(r"[;,]", str(value)) if a.strip()]


def _count_attachments(value) -> int:
    if value is None or pd.isna(value):
        return 0
    text = str(value).strip()
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    return len([p for p in text.split(";") if p.strip()])


def _to_int(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def convert_chunk(chunk: pd.DataFrame, source: str, user_org: Optional[Dict[str, str]],
                  internal_domain: str = INTERNAL_DOMAIN, default_org: str = "cert") -> pd.DataFrame:
    """Convert one chunk of a raw CERT file into common events.

    With user_org (user id -> org id) only those users are kept. With None every user is kept
    and gets default_org.
    """
    if user_org is not None:
        chunk = chunk[chunk["user"].isin(list(user_org))]
    if source == "email" and "activity" in chunk.columns:
        act = chunk["activity"].astype("string").str.lower().fillna("")
        chunk = chunk[act.str.contains("send") | (act == "")]
    if chunk.empty:
        return pd.DataFrame(columns=EVENT_COLUMNS)
    org = chunk["user"].map(user_org) if user_org is not None else default_org
    ts = _to_utc(chunk["date"])
    pc = chunk["pc"]
    user = chunk["user"]

    if source in ("logon", "device"):
        mapping = LOGON_MAP if source == "logon" else DEVICE_MAP
        etype = chunk["activity"].astype("string").str.strip().str.lower().map(mapping)
        return _frame(org, user, ts, etype, pc, _EMPTY_ATTR)

    if source == "file":
        ext = (
            chunk["filename"].astype("string").str.strip().str.extract(r"\.([A-Za-z0-9]{1,8})$", expand=False)
            .str.lower().fillna("")
        )
        attrs = [json.dumps({"ext": e}) for e in ext]
        return _frame(org, user, ts, "file_copy", pc, attrs)

    if source == "http":
        url = chunk["url"].astype("string").str.strip().str.lower()
        dom = url.str.extract(r"^(?:[a-z]+://)?(?:www\d*\.)?([^/:?#]+)", expand=False).fillna("")
        attrs = [json.dumps({"domain": d}) for d in dom]
        return _frame(org, user, ts, "web_visit", pc, attrs)

    if source == "email":
        n = len(chunk)
        blank = pd.Series([""] * n, index=chunk.index)
        to = chunk["to"] if "to" in chunk.columns else blank
        cc = chunk["cc"] if "cc" in chunk.columns else blank
        bcc = chunk["bcc"] if "bcc" in chunk.columns else blank
        size = chunk["size"] if "size" in chunk.columns else blank
        att = chunk["attachments"] if "attachments" in chunk.columns else blank
        attrs = []
        suffix = "@" + internal_domain.lower()
        for t, c, b, s, a in zip(to, cc, bcc, size, att):
            addrs = _split_addrs(t) + _split_addrs(c) + _split_addrs(b)
            external = sum(1 for x in addrs if not x.endswith(suffix))
            attrs.append(json.dumps({
                "recipients": len(addrs), "external": external,
                "size": _to_int(s), "attachments": _count_attachments(a),
            }))
        return _frame(org, user, ts, "email_send", pc, attrs)
    raise ValueError(f"unknown source {source!r}")


# ------------------------------------------------------------------ users (LDAP)
def _find_dir(root: str, name: str) -> Optional[str]:
    for entry in os.listdir(root):
        if entry.lower() == name.lower() and os.path.isdir(os.path.join(root, entry)):
            return os.path.join(root, entry)
    return None


def read_ldap(cert_dir: str) -> pd.DataFrame:
    """Latest LDAP snapshot per user. Keeps user_id, role, department, functional_unit, team.

    Names and e-mail addresses are dropped on purpose.
    """
    ldap_dir = _find_dir(cert_dir, "LDAP")
    files = sorted(glob.glob(os.path.join(ldap_dir, "*.csv"))) if ldap_dir else []
    if not files:
        raise CertFormatError(f"no LDAP csv files found under {cert_dir}")
    frames = []
    for path in files:  # file names are YYYY-MM.csv, so sorted() is oldest -> newest
        df = pd.read_csv(path, dtype=str, encoding_errors="replace")
        df.columns = [_norm(c) for c in df.columns]
        if "user_id" not in df.columns:
            raise CertFormatError(f"{os.path.basename(path)}: no user_id column. Columns found: {list(df.columns)}")
        keep = [c for c in ("user_id", "role", "department", "functional_unit", "team") if c in df.columns]
        df = df[keep].copy()
        df["_snapshot"] = os.path.basename(path)
        frames.append(df)
    all_ = pd.concat(frames, ignore_index=True)
    latest = all_.sort_values("_snapshot").drop_duplicates("user_id", keep="last").drop(columns="_snapshot")
    for col in ("role", "department", "functional_unit", "team"):
        if col not in latest.columns:
            latest[col] = None
    return latest.reset_index(drop=True)


# ------------------------------------------------------------------ answers (who is the insider)
def find_answers(raw_dir: str) -> Optional[str]:
    """Return the path of insiders.csv (extracted folder) or answers*.tar.bz2, or None."""
    for base, _dirs, files in os.walk(raw_dir):
        for f in files:
            if f.lower() == "insiders.csv":
                return os.path.join(base, f)
    hits = sorted(glob.glob(os.path.join(raw_dir, "answers*.tar.bz2")))
    return hits[0] if hits else None


def _pick(cols: list, *candidates: str) -> Optional[str]:
    for c in candidates:
        if c in cols:
            return c
    return None


def read_answers(path: str, dataset: str = "4.2") -> pd.DataFrame:
    """Read the list of malicious insiders: columns user_id, scenario, start, end (UTC).

    Works on the extracted insiders.csv or straight from answers.tar.bz2. Keeps only dataset 4.2.
    """
    if path.lower().endswith((".tar.bz2", ".tbz2", ".tbz")):
        raw = None
        with bz2.BZ2File(path, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
            for m in tar:
                if m.isfile() and os.path.basename(m.name).lower() == "insiders.csv":
                    raw = tar.extractfile(m).read()
                    break
        if raw is None:
            raise CertFormatError(f"insiders.csv not found inside {path}")
        df = pd.read_csv(io.BytesIO(raw), dtype=str)
    else:
        df = pd.read_csv(path, dtype=str)
    df.columns = [_norm(c) for c in df.columns]
    cols = list(df.columns)
    ucol = _pick(cols, "user", "user_id", "userid")
    scol = _pick(cols, "start", "start_date", "begin")
    ecol = _pick(cols, "end", "end_date", "stop")
    if ucol is None:
        raise CertFormatError(f"answers: no user column. Columns found: {cols}")
    if "dataset" in cols:
        ds = df["dataset"].astype(str).str.strip()
        sel = df[ds == dataset]
        if sel.empty:
            raise CertFormatError(
                f"answers: no rows for dataset {dataset!r}. Values in 'dataset': {sorted(ds.unique())[:10]}"
            )
        df = sel
    out = pd.DataFrame({
        "user_id": df[ucol].astype(str).str.strip(),
        "scenario": df["scenario"].astype(str).str.strip() if "scenario" in cols else "",
        "start": _to_utc(df[scol]) if scol else pd.NaT,
        "end": _to_utc(df[ecol]) if ecol else pd.NaT,
    })
    return out.drop_duplicates("user_id").reset_index(drop=True)


# ------------------------------------------------------------------ the adapter
class CertAdapter(BaseAdapter):
    """Turns the small CERT files (logon, device, file, email) into common events for chosen users.

    user_org maps CERT user id -> org id (see cert_slice.select_users). Users not in it are ignored.
    http.csv is huge and is handled by engine.adapters.cert_http instead.
    """

    SOURCES = ("logon", "device", "file", "email")

    def __init__(self, cert_dir: str, org_id: str = "cert", user_org: Optional[Dict[str, str]] = None,
                 internal_domain: str = INTERNAL_DOMAIN, chunksize: int = 500_000):
        super().__init__(org_id)
        self.cert_dir = cert_dir
        self.user_org = user_org
        self.internal_domain = internal_domain
        self.chunksize = chunksize
        self.stats: Dict[str, dict] = {}

    def _path(self, source: str) -> str:
        path = os.path.join(self.cert_dir, f"{source}.csv")
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        return path

    def iter_events(self, source: str) -> Iterator[pd.DataFrame]:
        """Yield converted event chunks for one source."""
        if source not in self.SOURCES:
            raise ValueError(f"source must be one of {self.SOURCES}")
        st = self.stats.setdefault(source, {"rows_read": 0, "events": 0})
        for chunk in _iter_csv(self._path(source), source, self.chunksize, os.path.basename(self._path(source))):
            st["rows_read"] += len(chunk)
            out = convert_chunk(chunk, source, self.user_org, self.internal_domain, self.org_id)
            st["events"] += len(out)
            if len(out):
                yield out

    def load_events(self, sources: Optional[tuple] = None) -> pd.DataFrame:
        parts = [c for s in (sources or self.SOURCES) for c in self.iter_events(s)]
        if not parts:
            return validate_frame(pd.DataFrame(columns=EVENT_COLUMNS))
        df = pd.concat(parts, ignore_index=True).sort_values("timestamp", kind="stable").reset_index(drop=True)
        return validate_frame(df)

    def load_users(self) -> pd.DataFrame:
        ldap = read_ldap(self.cert_dir)
        mapping = self.user_org
        if mapping is not None:
            ldap = ldap[ldap["user_id"].isin(mapping)].copy()
            org = ldap["user_id"].map(mapping)
        else:
            org = self.org_id
        return pd.DataFrame({
            "org_id": org,
            "user_id": ldap["user_id"],
            "role": ldap["role"],
            "department": ldap["department"],
            "group": ldap["department"],
        }).reset_index(drop=True)
