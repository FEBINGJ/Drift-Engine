"""Builds the per-user daily feature table from common-format events (Phase 2).

Design points
- Incremental: feed event chunks with `add_events`, call `finalize` once. Memory stays small even for the
  millions of web visits, because every chunk is reduced to per-(user, day) numbers straight away.
- Chunk-size invariant: the result does not depend on how the events were split into chunks
  (distinct counts and "first seen" features are computed from de-duplicated pairs at the end).
- Dense calendar: each user gets one row for EVERY day between their first and last event, with zeros on days
  without activity (weekends, leave). `active` says whether anything happened. Phase 3 decides which days to learn from.
- Labels are never part of the feature table (see `make_labels`), so a model cannot see who the insiders are.
- Activity only: it reads the JSON `attributes` written by the adapters (extension, counts, domain), never content.
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional

import numpy as np
import pandas as pd

from engine.features.catalog import (
    CLOUD_STORAGE, FEATURE_NAMES, ID_COLUMNS, JOB_SITES, LEAK_SITES, RISKY_EXTENSIONS,
    WORK_END_HOUR, WORK_START_HOUR, domain_regex,
)

REQUIRED = ["user_id", "timestamp", "event_type"]
READ_COLUMNS = ["org_id", "user_id", "timestamp", "event_type", "device_id", "attributes"]

# event type -> (count feature, off-hours feature or None)
_TYPE_FEATURES = {
    "logon": ("logon_count", "offhours_logon_count"),
    "logoff": ("logoff_count", None),
    "failed_logon": ("failed_logon_count", None),
    "device_connect": ("device_connect_count", "offhours_device_connect"),
    "file_copy": ("file_copy_count", "offhours_file_copy"),
    "email_send": ("email_count", "offhours_email"),
    "web_visit": ("web_count", "offhours_web"),
}

_RE_JOB = domain_regex(JOB_SITES)
_RE_CLOUD = domain_regex(CLOUD_STORAGE)
_RE_LEAK = domain_regex(LEAK_SITES)
_RISKY = set(RISKY_EXTENSIONS)


def _day(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series).astype("datetime64[ns]")


def _num(attrs: pd.Series, key: str) -> pd.Series:
    found = attrs.str.extract(rf'"{key}":\s*(-?\d+(?:\.\d+)?)', expand=False)
    return pd.to_numeric(found, errors="coerce").fillna(0.0)


def _cat(parts: list, cols: list) -> pd.DataFrame:
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=cols)


class DailyFeatureBuilder:
    def __init__(self, work_start: int = WORK_START_HOUR, work_end: int = WORK_END_HOUR):
        self.work_start, self.work_end = work_start, work_end
        self._cnt, self._hrs, self._logon, self._logoff = [], [], [], []
        self._pcs, self._exts, self._file, self._email, self._doms, self._webcat = [], [], [], [], [], []
        self._org: Dict[str, str] = {}
        self.events_seen = 0

    # ------------------------------------------------------------------ feeding
    def add_events(self, df: pd.DataFrame) -> None:
        missing = [c for c in REQUIRED if c not in df.columns]
        if missing:
            raise ValueError(f"events are missing columns: {missing}")
        if df.empty:
            return
        self.events_seen += len(df)
        ts = pd.to_datetime(df["timestamp"], utc=True)
        hour = ts.dt.hour
        off = (hour < self.work_start) | (hour >= self.work_end) | (ts.dt.day_of_week >= 5)
        b = pd.DataFrame({
            "user_id": df["user_id"].astype(str).to_numpy(),
            "day": ts.dt.tz_localize(None).dt.floor("D").astype("datetime64[ns]").to_numpy(),
            "etype": df["event_type"].astype(str).to_numpy(),
            "off": off.to_numpy(),
            "hf": (hour + ts.dt.minute / 60 + ts.dt.second / 3600).to_numpy(),
        })
        if "org_id" in df.columns:
            for u, o in df[["user_id", "org_id"]].drop_duplicates().itertuples(index=False):
                self._org.setdefault(str(u), str(o))
        key = ["user_id", "day"]

        self._cnt.append(b.groupby(key + ["etype"]).agg(n=("off", "size"), off=("off", "sum")).reset_index())
        self._hrs.append(b.groupby(key).agg(hmin=("hf", "min"), hmax=("hf", "max")).reset_index())
        lg = b[b["etype"] == "logon"]
        if len(lg):
            self._logon.append(lg.groupby(key).agg(first_logon_hour=("hf", "min")).reset_index())
        lo = b[b["etype"] == "logoff"]
        if len(lo):
            self._logoff.append(lo.groupby(key).agg(last_logoff_hour=("hf", "max")).reset_index())

        if "device_id" in df.columns:
            pc = b[key].assign(pc=df["device_id"].astype("string").to_numpy())
            pc = pc[pc["pc"].notna()].drop_duplicates()
            if len(pc):
                self._pcs.append(pc)

        attrs = df["attributes"].astype("string") if "attributes" in df.columns else pd.Series(
            pd.NA, index=df.index, dtype="string")
        attrs = attrs.reset_index(drop=True)
        b = b.reset_index(drop=True)

        m = (b["etype"] == "file_copy").to_numpy()
        if m.any():
            ext = attrs[m].str.extract(r'"ext":\s*"([^"]*)"', expand=False).fillna("").str.lower()
            fb = b.loc[m, key].reset_index(drop=True)
            self._exts.append(fb.assign(ext=ext.to_numpy()).drop_duplicates())
            self._file.append(fb.assign(risky=ext.isin(_RISKY).to_numpy()).groupby(key).agg(
                file_risky_ext_count=("risky", "sum")).reset_index())

        m = (b["etype"] == "email_send").to_numpy()
        if m.any():
            a = attrs[m]
            eb = b.loc[m, key].reset_index(drop=True).assign(
                recipients=_num(a, "recipients").to_numpy(),
                external=_num(a, "external").to_numpy(),
                size=_num(a, "size").to_numpy(),
                attachments=_num(a, "attachments").to_numpy(),
            )
            eb["ext_mail"] = eb["external"] > 0
            self._email.append(eb.groupby(key).agg(
                email_recipients_total=("recipients", "sum"), email_external_recipients=("external", "sum"),
                email_size_bytes=("size", "sum"), email_attachment_count=("attachments", "sum"),
                email_external_count=("ext_mail", "sum")).reset_index())

        m = (b["etype"] == "web_visit").to_numpy()
        if m.any():
            dom = attrs[m].str.extract(r'"domain":\s*"([^"]*)"', expand=False).fillna("").str.lower()
            wb = b.loc[m, key].reset_index(drop=True)
            self._doms.append(wb.assign(domain=dom.to_numpy()).drop_duplicates())
            self._webcat.append(wb.assign(
                job=dom.str.contains(_RE_JOB, regex=True).to_numpy(),
                cloud=dom.str.contains(_RE_CLOUD, regex=True).to_numpy(),
                leak=dom.str.contains(_RE_LEAK, regex=True).to_numpy(),
            ).groupby(key).agg(web_job_site_count=("job", "sum"), web_cloud_storage_count=("cloud", "sum"),
                               web_leak_site_count=("leak", "sum")).reset_index())

    # ------------------------------------------------------------------ result
    def finalize(self, users: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """Return the feature table: ID_COLUMNS + FEATURE_NAMES, one row per user per calendar day."""
        key = ["user_id", "day"]
        cnt = _cat(self._cnt, key + ["etype", "n", "off"])
        if cnt.empty:
            return pd.DataFrame(columns=ID_COLUMNS + FEATURE_NAMES)
        cnt = cnt.groupby(key + ["etype"], as_index=False)[["n", "off"]].sum()

        # dense grid: every day from the user's first to last event
        span = cnt.groupby("user_id")["day"].agg(["min", "max"])
        users_l, days_l = [], []
        for u, (d0, d1) in span.iterrows():
            rng = pd.date_range(d0, d1, freq="D").astype("datetime64[ns]")
            users_l.append(np.repeat(u, len(rng)))
            days_l.append(rng.to_numpy())
        grid = pd.DataFrame({"user_id": np.concatenate(users_l), "day": np.concatenate(days_l)})
        grid["day"] = _day(grid["day"])
        out = grid.copy()

        # counts per event type
        for etype, (cf, of) in _TYPE_FEATURES.items():
            sub = cnt[cnt["etype"] == etype]
            cols = {"n": cf, "off": of} if of else {"n": cf}
            part = sub[key + list(cols)].rename(columns=cols)
            out = out.merge(part, on=key, how="left")
            out[cf] = out[cf].fillna(0)
            if of:
                out[of] = out[of].fillna(0)
        tot = cnt.groupby(key, as_index=False).agg(total_events=("n", "sum"), _off=("off", "sum"))
        out = out.merge(tot, on=key, how="left")
        out["total_events"] = out["total_events"].fillna(0)
        out["_off"] = out["_off"].fillna(0)
        out["offhours_event_share"] = np.where(out["total_events"] > 0, out["_off"] / out["total_events"].where(
            out["total_events"] > 0, 1), 0.0)
        out = out.drop(columns="_off")

        # hours
        hrs = _cat(self._hrs, key + ["hmin", "hmax"]).groupby(key, as_index=False).agg(hmin=("hmin", "min"), hmax=("hmax", "max"))
        hrs["active_span_hours"] = hrs["hmax"] - hrs["hmin"]
        out = out.merge(hrs[key + ["active_span_hours"]], on=key, how="left")
        for parts, col, how in ((self._logon, "first_logon_hour", "min"), (self._logoff, "last_logoff_hour", "max")):
            df = _cat(parts, key + [col])
            df = df.groupby(key, as_index=False)[col].agg(how) if len(df) else df
            out = out.merge(df, on=key, how="left") if len(df) else out.assign(**{col: np.nan})
        out["active_span_hours"] = out["active_span_hours"].where(out["total_events"] > 0)

        # distinct counts and "first time ever" features
        out = self._pairs(out, key, self._pcs, "pc", "n_pcs", "n_new_pcs")
        out = self._pairs(out, key, self._doms, "domain", "web_unique_domains", "web_new_domains")
        ex = _cat(self._exts, key + ["ext"]).drop_duplicates()
        exc = ex.groupby(key).size().rename("file_unique_ext").reset_index() if len(ex) else pd.DataFrame(columns=key + ["file_unique_ext"])
        out = out.merge(exc, on=key, how="left")

        # per-type sums
        for parts, cols in (
            (self._file, ["file_risky_ext_count"]),
            (self._email, ["email_recipients_total", "email_external_recipients", "email_size_bytes",
                           "email_attachment_count", "email_external_count"]),
            (self._webcat, ["web_job_site_count", "web_cloud_storage_count", "web_leak_site_count"]),
        ):
            df = _cat(parts, key + cols)
            if len(df):
                df = df.groupby(key, as_index=False)[cols].sum()
                out = out.merge(df, on=key, how="left")
            else:
                for c in cols:
                    out[c] = 0.0
        out["email_size_mb"] = out["email_size_bytes"].fillna(0) / (1024 * 1024)

        # calendar and bookkeeping
        out["date"] = out["day"].dt.strftime("%Y-%m-%d")
        out["dow"] = out["day"].dt.day_of_week
        out["is_weekend"] = (out["dow"] >= 5).astype(int)
        first = span["min"].astype("datetime64[ns]")
        out["user_day_index"] = (out["day"] - out["user_id"].map(first)).dt.days
        out["active"] = (out["total_events"] > 0).astype(int)

        # who they are
        out["org_id"] = out["user_id"].map(self._org)
        out["group"] = ""
        if users is not None and len(users):
            u = users.drop_duplicates("user_id").set_index("user_id")
            if "org_id" in u.columns:
                out["org_id"] = out["user_id"].map(u["org_id"]).fillna(out["org_id"])
            if "group" in u.columns:
                out["group"] = out["user_id"].map(u["group"]).fillna("")
        out["org_id"] = out["org_id"].fillna("")

        for f in FEATURE_NAMES:
            if f not in out.columns:
                out[f] = 0.0
        count_like = [f for f in FEATURE_NAMES if f not in
                      ("first_logon_hour", "last_logoff_hour", "active_span_hours", "email_size_mb", "offhours_event_share")]
        out[count_like] = out[count_like].fillna(0).astype("int64")
        out = out.sort_values(["org_id", "user_id", "date"], kind="stable").reset_index(drop=True)
        return out[ID_COLUMNS + FEATURE_NAMES]

    @staticmethod
    def _pairs(out, key, parts, value_col, count_name, new_name):
        pairs = _cat(parts, key + [value_col]).drop_duplicates()
        if pairs.empty:
            out[count_name] = 0
            out[new_name] = 0
            return out
        first_day = pairs.groupby(["user_id", value_col])["day"].transform("min")
        pairs = pairs.assign(_new=(pairs["day"] == first_day))
        agg = pairs.groupby(key).agg(**{count_name: (value_col, "size"), new_name: ("_new", "sum")}).reset_index()
        return out.merge(agg, on=key, how="left")


# ---------------------------------------------------------------------- helpers
def make_labels(features: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    """Ground truth per user-day: is_insider, and in_window (the day is inside the insider's malicious window).

    Kept OUT of the feature table on purpose. Used only to evaluate, never to train an unsupervised model.
    """
    u = users.drop_duplicates("user_id").set_index("user_id")
    # works for real booleans, "True"/"False" strings (pandas 2 object or pandas 3 str dtype) and 0/1
    flag = u["is_insider"].astype(str).str.strip().str.lower().isin(["true", "1", "1.0"])
    start = pd.to_datetime(u["insider_start"], utc=True, errors="coerce").dt.tz_localize(None).dt.floor("D")
    end = pd.to_datetime(u["insider_end"], utc=True, errors="coerce").dt.tz_localize(None).dt.floor("D")
    lab = features[["org_id", "user_id", "date"]].copy()
    day = pd.to_datetime(lab["date"]).astype("datetime64[ns]")
    lab["is_insider"] = lab["user_id"].map(flag).fillna(False).astype(int)
    s = lab["user_id"].map(start).astype("datetime64[ns]")
    e = lab["user_id"].map(end).astype("datetime64[ns]")
    lab["in_window"] = ((day >= s) & (day <= e) & (lab["is_insider"] == 1)).astype(int)
    return lab


def build_features_from_files(paths: Iterable[str], users: Optional[pd.DataFrame] = None,
                              chunksize: int = 1_000_000, progress: bool = False,
                              builder: Optional[DailyFeatureBuilder] = None) -> pd.DataFrame:
    """Read processed event files (csv.gz from Phase 1) in chunks and build the feature table."""
    fb = builder or DailyFeatureBuilder()
    for path in paths:
        n = 0
        for chunk in pd.read_csv(path, usecols=lambda c: c in READ_COLUMNS, dtype=str, chunksize=chunksize):
            fb.add_events(chunk)
            n += len(chunk)
            if progress:
                print(f"  {path.split('/')[-1].split(chr(92))[-1]}: {n:,} events", flush=True)
    return fb.finalize(users)
