"""Builds the per-user daily feature table for Google Workspace events (Phase 3.5).

Same contract as the CERT builder in builder.py: feed event chunks with `add_events`, call `finalize` once; the result
does not depend on the chunk size; every user gets a dense calendar (one row per day between their first and last
event); labels are never part of the table.

What differs from CERT
- Time zone. Events are stored in UTC (the event contract). A day, an hour and "off hours" are read in the
  organisation's own time zone, `tz` (for example "Asia/Kolkata"), otherwise a 23:00 download in India would be
  counted on the wrong day and as working time.
- Features. See engine/features/workspace_catalog.py: sign-ins, IPs and countries, Drive, third-party apps.
- It reads only the small attributes the adapter wrote (doc_hash, external, suspicious, sensitive, app). Never content.
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from engine.features.builder import DailyFeatureBuilder, _cat, _day, _num
from engine.features.catalog import ID_COLUMNS, WORK_END_HOUR, WORK_START_HOUR
from engine.features.profiles import WORKSPACE

FEATURE_NAMES = WORKSPACE.names
REQUIRED = ["user_id", "timestamp", "event_type"]
READ_COLUMNS = ["org_id", "user_id", "timestamp", "event_type", "ip_address", "location", "attributes"]

# event type -> (count feature, off-hours feature or None)
_TYPE_FEATURES = {
    "logon": ("logon_count", "offhours_logon_count"),
    "failed_logon": ("failed_logon_count", None),
    "drive_view": ("drive_view_count", None),
    "drive_download": ("drive_download_count", "offhours_drive_download"),
    "drive_edit": ("drive_edit_count", None),
    "drive_delete": ("drive_delete_count", None),
    "drive_copy": ("drive_copy_count", None),
    "drive_share": ("drive_share_count", None),
    "oauth_grant": ("oauth_grant_count", None),
}
_DRIVE_TYPES = ("drive_view", "drive_download", "drive_edit", "drive_delete", "drive_copy", "drive_share")


def _text(attrs: pd.Series, key: str) -> pd.Series:
    return attrs.str.extract(rf'"{key}":\s*"([^"]*)"', expand=False).fillna("")


class WorkspaceFeatureBuilder:
    profile = WORKSPACE

    # ALWAYS pass the organisation's own time zone: with the default (UTC) days and off hours are shifted for any other zone.
    def __init__(self, tz: str = "UTC", work_start: int = WORK_START_HOUR, work_end: int = WORK_END_HOUR):
        pd.Timestamp("2026-01-01", tz="UTC").tz_convert(tz)  # fail now, not at the first chunk, on a bad zone name
        self.tz, self.work_start, self.work_end = tz, work_start, work_end
        self._cnt, self._hrs, self._logon = [], [], []
        self._ips, self._countries, self._docs, self._apps = [], [], [], []
        self._dl_hour, self._sums = [], []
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
        ts = pd.to_datetime(df["timestamp"], utc=True, format="ISO8601").dt.tz_convert(self.tz)
        hour = ts.dt.hour
        off = (hour < self.work_start) | (hour >= self.work_end) | (ts.dt.day_of_week >= 5)
        b = pd.DataFrame({
            "user_id": df["user_id"].astype(str).to_numpy(),
            "day": ts.dt.tz_localize(None).dt.floor("D").astype("datetime64[ns]").to_numpy(),
            "etype": df["event_type"].astype(str).to_numpy(),
            "off": off.to_numpy(),
            "hour": hour.to_numpy(),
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
        dl = b[b["etype"] == "drive_download"]
        if len(dl):
            self._dl_hour.append(dl.groupby(key + ["hour"]).size().rename("n").reset_index())

        b = b.reset_index(drop=True)
        attrs = (df["attributes"].astype("string") if "attributes" in df.columns
                 else pd.Series(pd.NA, index=df.index, dtype="string")).reset_index(drop=True)

        for col, parts in (("ip_address", self._ips), ("location", self._countries)):
            if col in df.columns:
                v = df[col].astype("string").reset_index(drop=True).fillna("").str.strip()
                m = (v != "").to_numpy()
                if m.any():
                    parts.append(b.loc[m, key].assign(v=v[m].to_numpy()).drop_duplicates())

        m = b["etype"].isin(_DRIVE_TYPES).to_numpy()
        if m.any():
            h = _text(attrs[m], "doc_hash")
            ok = (h != "").to_numpy()
            if ok.any():
                self._docs.append(b.loc[m, key].reset_index(drop=True)[ok].assign(v=h[ok].to_numpy()).drop_duplicates())

        m = (b["etype"] == "oauth_grant").to_numpy()
        if m.any():
            a = attrs[m]
            app = _text(a, "app")
            ok = (app != "").to_numpy()
            gb = b.loc[m, key].reset_index(drop=True)
            if ok.any():
                self._apps.append(gb[ok].assign(v=app[ok].to_numpy()).drop_duplicates())
            self._sums.append(gb.assign(oauth_sensitive_grant_count=(_num(a, "sensitive") > 0).to_numpy())
                              .groupby(key).agg(oauth_sensitive_grant_count=("oauth_sensitive_grant_count", "sum")).reset_index())

        m = (b["etype"] == "drive_share").to_numpy()
        if m.any():
            gb = b.loc[m, key].reset_index(drop=True)
            self._sums.append(gb.assign(drive_external_share_count=(_num(attrs[m], "external") > 0).to_numpy())
                              .groupby(key).agg(drive_external_share_count=("drive_external_share_count", "sum")).reset_index())

        m = b["etype"].isin(("logon", "failed_logon")).to_numpy()
        if m.any():
            gb = b.loc[m, key].reset_index(drop=True)
            self._sums.append(gb.assign(suspicious_login_count=(_num(attrs[m], "suspicious") > 0).to_numpy())
                              .groupby(key).agg(suspicious_login_count=("suspicious_login_count", "sum")).reset_index())

    # ------------------------------------------------------------------ result
    def finalize(self, users: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """Return the feature table: ID_COLUMNS + the workspace feature names, one row per user per calendar day."""
        key = ["user_id", "day"]
        cnt = _cat(self._cnt, key + ["etype", "n", "off"])
        if cnt.empty:
            return pd.DataFrame(columns=ID_COLUMNS + FEATURE_NAMES)
        cnt = cnt.groupby(key + ["etype"], as_index=False)[["n", "off"]].sum()

        span = cnt.groupby("user_id")["day"].agg(["min", "max"])
        users_l, days_l = [], []
        for u, (d0, d1) in span.iterrows():
            rng = pd.date_range(d0, d1, freq="D").astype("datetime64[ns]")
            users_l.append(np.repeat(u, len(rng)))
            days_l.append(rng.to_numpy())
        grid = pd.DataFrame({"user_id": np.concatenate(users_l), "day": np.concatenate(days_l)})
        grid["day"] = _day(grid["day"])
        out = grid.copy()

        for etype, (cf, of) in _TYPE_FEATURES.items():
            sub = cnt[cnt["etype"] == etype]
            cols = {"n": cf, "off": of} if of else {"n": cf}
            out = out.merge(sub[key + list(cols)].rename(columns=cols), on=key, how="left")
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
        hrs = hrs.rename(columns={"hmax": "last_activity_hour"})
        out = out.merge(hrs[key + ["active_span_hours", "last_activity_hour"]], on=key, how="left")
        fl = _cat(self._logon, key + ["first_logon_hour"])
        if len(fl):
            out = out.merge(fl.groupby(key, as_index=False)["first_logon_hour"].min(), on=key, how="left")
        else:
            out["first_logon_hour"] = np.nan
        busy = out["total_events"] > 0
        out["active_span_hours"] = out["active_span_hours"].where(busy)
        out["last_activity_hour"] = out["last_activity_hour"].where(busy)

        # distinct counts and "first time ever" features
        out = DailyFeatureBuilder._pairs(out, key, [p.rename(columns={"v": "ip"}) for p in self._ips], "ip",
                                         "n_ips", "n_new_ips")
        out = DailyFeatureBuilder._pairs(out, key, [p.rename(columns={"v": "country"}) for p in self._countries],
                                         "country", "n_countries", "n_new_countries")
        out = DailyFeatureBuilder._pairs(out, key, [p.rename(columns={"v": "doc"}) for p in self._docs], "doc",
                                         "drive_unique_docs", "drive_new_docs")
        out = DailyFeatureBuilder._pairs(out, key, [p.rename(columns={"v": "app"}) for p in self._apps], "app",
                                         "_apps_used", "oauth_new_apps").drop(columns="_apps_used")

        # most downloads inside one clock hour
        dh = _cat(self._dl_hour, key + ["hour", "n"])
        if len(dh):
            peak = dh.groupby(key + ["hour"], as_index=False)["n"].sum().groupby(key, as_index=False)["n"].max()
            out = out.merge(peak.rename(columns={"n": "drive_peak_hour_downloads"}), on=key, how="left")
        else:
            out["drive_peak_hour_downloads"] = 0

        # per-type sums
        for col in ("drive_external_share_count", "oauth_sensitive_grant_count", "suspicious_login_count"):
            parts = [p for p in self._sums if col in p.columns]
            df = _cat(parts, key + [col])
            if len(df):
                out = out.merge(df.groupby(key, as_index=False)[col].sum(), on=key, how="left")
            else:
                out[col] = 0.0

        # calendar and bookkeeping
        out["date"] = out["day"].dt.strftime("%Y-%m-%d")
        out["dow"] = out["day"].dt.day_of_week
        out["is_weekend"] = (out["dow"] >= 5).astype(int)
        first = span["min"].astype("datetime64[ns]")
        out["user_day_index"] = (out["day"] - out["user_id"].map(first)).dt.days
        out["active"] = (out["total_events"] > 0).astype(int)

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
        float_cols = ("first_logon_hour", "last_activity_hour", "active_span_hours", "offhours_event_share")
        count_like = [f for f in FEATURE_NAMES if f not in float_cols]
        out[count_like] = out[count_like].fillna(0).astype("int64")
        out = out.sort_values(["org_id", "user_id", "date"], kind="stable").reset_index(drop=True)
        return out[ID_COLUMNS + FEATURE_NAMES]


def build_workspace_features_from_files(paths, users: Optional[pd.DataFrame] = None, tz: str = "UTC",
                                        chunksize: int = 500_000, builder: Optional[WorkspaceFeatureBuilder] = None
                                        ) -> pd.DataFrame:
    """Read processed Workspace event files (csv.gz) in chunks and build the feature table."""
    fb = builder or WorkspaceFeatureBuilder(tz=tz)
    for path in paths:
        for chunk in pd.read_csv(path, usecols=lambda c: c in READ_COLUMNS, dtype=str, chunksize=chunksize,
                                keep_default_na=False, na_values=[""]):
            fb.add_events(chunk)
    return fb.finalize(users)


def get_builder(profile="cert", **kwargs):
    """The builder that goes with a feature profile name: "cert" or "workspace"."""
    name = getattr(profile, "name", profile)
    if name == "workspace":
        return WorkspaceFeatureBuilder(**kwargs)
    if name == "cert":
        return DailyFeatureBuilder(**{k: v for k, v in kwargs.items() if k in ("work_start", "work_end")})
    raise ValueError(f"no feature builder for profile {name!r}")
