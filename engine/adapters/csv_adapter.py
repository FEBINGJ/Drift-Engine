"""Generic CSV adapter: maps a client's own columns and words to the common event format (Phase 6a).

A client's export rarely uses our names. This adapter needs no code change for a new client, only a small mapping:

    column_map      our name -> their column, e.g. {"user_id": "employee", "timestamp": "time", "event_type": "action"}
    event_type_map  their word -> our event type, e.g. {"LOGIN": "logon", "USB": "device_connect"}
    outcome_map     their word -> "success" or "failure"
    tz              the time zone of timestamps that carry no offset (for example "Asia/Kolkata"); they are stored as UTC

Only the columns named in the common format are read: user_id, timestamp, event_type, outcome, device_id, ip_address,
location and attributes (a JSON object). Every other column in the file is ignored and listed in the report, so a column
holding file names, e-mail subjects or message text never reaches the engine.

This module does the mapping only. Checking each row (known event type, valid IP address, no content keys in attributes)
is done by whoever stores the events (the backend), because that is where the privacy rule is enforced.
It does not import the backend.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterator, List, Optional

import pandas as pd

from engine.adapters.base import BaseAdapter
from engine.schema import EVENT_COLUMNS

REQUIRED = ["user_id", "timestamp", "event_type"]
OPTIONAL = ["outcome", "device_id", "ip_address", "location", "attributes"]
KNOWN = REQUIRED + OPTIONAL
MAX_COLUMNS = 200
MAX_HEADER_CHARS = 20_000
USER_COLUMNS = ["org_id", "user_id", "role", "department", "group"]


class CsvMappingError(ValueError):
    """The file cannot be read with this mapping (a required column is missing, a mapping names a column that is not there)."""


@dataclass
class CsvReport:
    rows_read: int = 0
    rows_dropped: int = 0
    lines_skipped: int = 0          # lines with the wrong number of fields, skipped by the reader
    dropped_examples: List[str] = field(default_factory=list)
    ignored_columns: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def drop(self, count: int, reason: str) -> None:
        self.rows_dropped += count
        if count and len(self.dropped_examples) < 10:
            self.dropped_examples.append(f"{count} row(s): {reason}")


# a trailing "Z" or "+05:30" / "-0500" offset
_OFFSET = r"(?:[Zz]|[+-]\d{2}:?\d{2})\s*$"


def _text(series: pd.Series) -> pd.Series:
    out = series.astype("string").str.strip()
    return out.mask(out == "")


class CsvAdapter(BaseAdapter):
    def __init__(self, org_id: str, source, column_map: Optional[Dict[str, str]] = None,
                 event_type_map: Optional[Dict[str, str]] = None, outcome_map: Optional[Dict[str, str]] = None,
                 tz: str = "UTC", chunksize: int = 20_000, keep_row_numbers: bool = False,
                 date_format: Optional[str] = None):
        super().__init__(org_id)
        self.source = source
        self.column_map = dict(column_map or {})
        self.event_type_map = {str(k).strip().lower(): str(v).strip() for k, v in (event_type_map or {}).items()}
        self.outcome_map = {str(k).strip().lower(): str(v).strip().lower() for k, v in (outcome_map or {}).items()}
        self.tz = tz
        self.date_format = date_format   # a strftime layout such as "%d/%m/%Y %H:%M"; None means ISO 8601 (never guessed)
        self.chunksize = chunksize
        self.keep_row_numbers = keep_row_numbers   # add a `source_row` column (the line in the file) for error messages
        self.report = CsvReport()
        bad = [k for k in self.column_map if k not in KNOWN]
        if bad:
            raise CsvMappingError(f"column_map names {bad}, which are not event fields; the fields are {KNOWN}")
        try:
            pd.Timestamp("2026-01-01", tz="UTC").tz_convert(tz)  # a bad zone name fails now, not at the first chunk
        except Exception:
            raise CsvMappingError(f"unknown time zone '{tz}'. Use a name like 'UTC' or 'Asia/Kolkata'.") from None

    # ------------------------------------------------------------------ reading
    def iter_events(self) -> Iterator[pd.DataFrame]:
        """Event frames in the common format (EVENT_COLUMNS), one per chunk of the file. The report fills in as it goes."""
        self.report = CsvReport()
        self._check_header_size()

        def skip(_line):    # a line with too many fields: count it and move on
            self.report.lines_skipped += 1
            return None

        try:
            reader = pd.read_csv(self.source, dtype=str, keep_default_na=False, chunksize=self.chunksize,
                                 on_bad_lines=skip, engine="python", encoding="utf-8-sig")
        except pd.errors.EmptyDataError:
            raise CsvMappingError("the file has no header row or no data") from None
        first = True
        try:
            for chunk in reader:
                if first:
                    self._check_columns(chunk)
                    first = False
                self.report.rows_read += len(chunk)
                out = self._convert(chunk)
                if len(out):
                    yield out
        finally:
            reader.close()    # also when the caller stops early: an abandoned reader would close the caller's file
        if first:
            raise CsvMappingError("the file has no header row or no data")

    def read_header(self) -> List[str]:
        """The column names in the first line (blanks trimmed), without reading the file. The file is left at its start."""
        self._check_header_size()
        try:
            header = pd.read_csv(self.source, dtype=str, nrows=0, encoding="utf-8-sig", engine="python")
        except pd.errors.EmptyDataError:
            raise CsvMappingError("the file has no header row or no data") from None
        finally:
            if hasattr(self.source, "seek"):
                self.source.seek(0)
        return [str(c).strip() for c in header.columns]

    def _check_header_size(self) -> None:
        """A header with millions of columns would exhaust memory; real event files have a handful."""
        if not hasattr(self.source, "readline"):
            return
        pos = self.source.tell()
        line = self.source.readline(MAX_HEADER_CHARS + 1)
        self.source.seek(pos)
        comma = b"," if isinstance(line, bytes) else ","
        if len(line) > MAX_HEADER_CHARS or line.count(comma) > MAX_COLUMNS:
            raise CsvMappingError(f"the first line has more than {MAX_COLUMNS} columns or {MAX_HEADER_CHARS} characters: "
                                  f"this does not look like an event file")

    def load_events(self) -> pd.DataFrame:
        frames = list(self.iter_events())
        if not frames:
            return pd.DataFrame(columns=EVENT_COLUMNS)
        return pd.concat(frames, ignore_index=True)

    def load_users(self) -> pd.DataFrame:
        """A plain event file says nothing about who the users are (send a users file for roles and groups)."""
        return pd.DataFrame(columns=USER_COLUMNS)

    # ------------------------------------------------------------------ internals
    def _source_column(self, name: str) -> str:
        return self.column_map.get(name, name)

    def _check_columns(self, chunk: pd.DataFrame) -> None:
        present = {c.strip() for c in chunk.columns}
        missing = [f"{n} (looked for a column called '{self._source_column(n)}')" for n in REQUIRED
                   if self._source_column(n) not in present]
        if missing:
            raise CsvMappingError("required column(s) not found: " + "; ".join(missing)
                                  + f". The file has: {sorted(present)}. Use column_map to say which column is which.")
        wrong = [f"{n} -> '{self._source_column(n)}'" for n in OPTIONAL
                 if n in self.column_map and self._source_column(n) not in present]
        if wrong:
            raise CsvMappingError("column_map points to columns that are not in the file: " + ", ".join(wrong))
        used = {self._source_column(n) for n in KNOWN}
        self.report.ignored_columns = sorted(c for c in present if c not in used)

    def _convert(self, chunk: pd.DataFrame) -> pd.DataFrame:
        chunk = chunk.rename(columns=lambda c: c.strip())
        get = lambda name: chunk[self._source_column(name)] if self._source_column(name) in chunk.columns else None  # noqa: E731
        out = pd.DataFrame(index=chunk.index)
        out["org_id"] = self.org_id
        out["source_row"] = chunk.index + 2    # line number in the file: +1 for the header, +1 because lines start at 1
        out["user_id"] = _text(get("user_id"))
        out["event_type"] = self._event_types(_text(get("event_type")))
        out["timestamp"] = self._timestamps(_text(get("timestamp")))
        outcome = get("outcome")
        out["outcome"] = self._outcomes(_text(outcome)) if outcome is not None else "success"
        for name in ("device_id", "ip_address", "location", "attributes"):
            col = get(name)
            out[name] = _text(col) if col is not None else pd.NA

        ok = out["user_id"].notna() & out["event_type"].notna() & out["timestamp"].notna()
        self.report.drop(int((out["user_id"].isna()).sum()), "empty user_id")
        self.report.drop(int((out["user_id"].notna() & out["event_type"].isna()).sum()), "empty event_type")
        self.report.drop(int((out["user_id"].notna() & out["event_type"].notna() & out["timestamp"].isna()).sum()),
                         "timestamp missing or not readable as a date and time")
        out = out[ok]
        return out[EVENT_COLUMNS + (["source_row"] if self.keep_row_numbers else [])].reset_index(drop=True)

    def _event_types(self, s: pd.Series) -> pd.Series:
        low = s.str.lower()
        mapped = low.map(self.event_type_map) if self.event_type_map else None
        if mapped is not None:
            return mapped.fillna(low)          # words not in the map are kept as they are (the backend rejects unknown ones)
        return low

    def _outcomes(self, s: pd.Series) -> pd.Series:
        low = s.str.lower()
        mapped = low.map(self.outcome_map).fillna(low) if self.outcome_map else low
        return mapped.fillna("success")

    def _timestamps(self, s: pd.Series) -> pd.Series:
        """UTC timestamps. ISO 8601 text (or the layout in `date_format`); text with an offset or Z is converted, text
        without one is read in `self.tz`. A layout is never guessed: 02/03/2026 would be read the wrong way for half the world."""
        if self.date_format:
            parsed = pd.to_datetime(s, format=self.date_format, errors="coerce")
            if isinstance(parsed.dtype, pd.DatetimeTZDtype):
                return parsed.dt.tz_convert("UTC").astype("datetime64[ns, UTC]")
            return self._localise(parsed, s)
        has_offset = s.str.contains(_OFFSET, regex=True, na=False)
        out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns, UTC]")
        if has_offset.any():
            aware = pd.to_datetime(s[has_offset], errors="coerce", utc=True, format="ISO8601")
            out.loc[has_offset] = aware.astype("datetime64[ns, UTC]")
        naive_rows = s.notna() & ~has_offset
        if naive_rows.any():
            naive = pd.to_datetime(s[naive_rows], errors="coerce", format="ISO8601")
            out.loc[naive_rows] = self._localise(naive, s[naive_rows])
        return out

    def _localise(self, naive: pd.Series, original: pd.Series) -> pd.Series:
        local = naive.dt.tz_localize(self.tz, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        lost = int((naive.notna() & local.isna()).sum())
        if lost:
            note = (f"{lost} timestamp(s) fell in a daylight-saving gap or overlap in {self.tz} (the clock time does not exist "
                    f"or happened twice) and were dropped; send times with an offset (+05:30) or in UTC to keep them")
            self.report.notes.append(note)
        return local.astype("datetime64[ns, UTC]")
