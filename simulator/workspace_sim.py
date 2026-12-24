"""A simulated Google Workspace domain: normal staff plus injected attacks (Phase 3.5).

Why it exists: a real domain has no labelled insiders, and Phase 6b needs a domain you do not have yet. This module
produces the SAME JSON shape the Reports API returns (login, drive and token activity items, plus a Directory-style user
list), so the adapter, the features and the scoring are tested on realistic input before any connection to Google.

Normal behaviour: every user has an office IP (shared by the department), a home IP, sometimes a mobile IP; works
roughly 08:30 to 18:00 in the organisation's time zone; views, edits, downloads and now and then shares or deletes
documents from a personal working set; very rarely authorises an app. Departments differ in how much they download.
One department has an "audit week" in which everybody downloads much more (a population-wide shift the peer check
should treat as harmless).

Injected attacks (ground truth in `truth` and `truth_days`), each on 3 days inside the insider's window:
  night_mass_download   a flood of downloads and views late in the evening
  new_country_takeover  sign-ins from a new country at night, then browsing many unfamiliar documents
  external_share_burst  many documents shared outside the organisation during normal hours
  rogue_oauth_app       a few unfamiliar apps with broad scopes authorised, plus extra downloads
  failed_logon_burst    a burst of failed sign-ins from abroad, then a successful one

`severity` scales every attack volume (1.0 = default, 0.3 = subtle). All IPs and country codes are made up
(first octet decides the country, see `SimGeo`); nothing here is a real address, e-mail or document.
"""
from __future__ import annotations

import json
import os
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

TZ_NAME = "Asia/Kolkata"
TZ_OFFSET = timedelta(hours=5, minutes=30)
DOMAIN = "demo-college.example"
EXTERNAL_DOMAIN = "outside-mail.example"
CUSTOMER_ID = "C0demo000"

DEPARTMENTS = {  # OU path -> (views/day, downloads/day, edits/day)
    "/Sales": (8.0, 3.0, 5.0),
    "/Engineering": (14.0, 2.0, 12.0),
    "/Finance": (10.0, 5.0, 8.0),
    "/HR": (5.0, 1.0, 4.0),
}
SCENARIOS = ["night_mass_download", "new_country_takeover", "external_share_burst", "rogue_oauth_app", "failed_logon_burst"]
COMMON_APPS = ["Calendar Sync", "Meeting Notes", "PDF Tools", "Team Chat", "Mail Merge", "Form Builder",
               "Time Tracker", "Slide Helper", "Contacts Backup", "Sign Docs"]
BROAD_SCOPES = ["https://www.googleapis.com/auth/drive", "https://mail.google.com/"]
NARROW_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
DOC_TYPES = ["document", "spreadsheet", "presentation", "pdf", "form"]

# made-up GeoIP: the first octet decides the country
_COUNTRY_OCTETS = {"IN": [49, 106, 117], "RO": [85, 188], "VN": [14, 113], "US": [24, 73], "BR": [177, 189]}
_OCTET_COUNTRY = {o: c for c, octs in _COUNTRY_OCTETS.items() for o in octs}


class SimGeo:
    """Stand-in for a GeoIP database that understands the simulator's made-up addresses."""

    def __call__(self, ip: str) -> Optional[str]:
        try:
            return _OCTET_COUNTRY.get(int(str(ip).split(".")[0]))
        except ValueError:
            return None


@dataclass
class SimResult:
    items: Dict[str, List[dict]]      # application name -> raw Reports-style items, sorted by time
    directory: List[dict]             # Directory-style user list (has e-mail addresses: backend only)
    truth: pd.DataFrame               # user_id, is_insider, scenario, insider_start, insider_end
    truth_days: pd.DataFrame          # user_id, date (local), scenario: the days the attack really happened
    meta: Dict[str, Any]


def _ip(rng, country: str) -> str:
    return f"{rng.choice(_COUNTRY_OCTETS[country])}.{rng.integers(0, 256)}.{rng.integers(0, 256)}.{rng.integers(1, 255)}"


class _Sim:
    def __init__(self, n_users, days, start, seed, severity, n_insiders, audit_week):
        self.rng = np.random.default_rng(seed)
        self.n_users, self.days, self.severity = n_users, days, severity
        self.start = date.fromisoformat(start)
        self.audit_week = audit_week
        self.items: Dict[str, List[dict]] = {"login": [], "drive": [], "token": []}
        self.seq = 0
        alphabet = np.array(list("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"))
        self.universe = ["1" + "".join(self.rng.choice(alphabet, 43)) for _ in range(4000)]
        self._make_users(n_insiders)

    # -------------------------------------------------------------- people
    def _make_users(self, n_insiders: int) -> None:
        rng = self.rng
        depts = list(DEPARTMENTS)
        self.office_ip = {d: _ip(rng, "IN") for d in depts}
        self.users = []
        for i in range(self.n_users):
            dept = depts[i % len(depts)]
            v, d, e = DEPARTMENTS[dept]
            scale = float(rng.uniform(0.6, 1.5))
            pool = rng.choice(len(self.universe), size=int(rng.integers(50, 110)), replace=False)
            w = 1.0 / np.arange(1, len(pool) + 1) ** 0.8
            self.users.append({
                "i": i, "uid": f"{1000000000 + 7919 * i + int(rng.integers(0, 7000))}",
                "email": f"user{i:03d}@{DOMAIN}", "dept": dept,
                "views": v * scale, "downloads": d * scale, "edits": e * scale,
                "start_h": float(rng.uniform(8.0, 10.0)), "end_h": float(rng.uniform(17.0, 19.0)),
                "office": self.office_ip[dept], "home": _ip(rng, "IN"),
                "pool": pool, "pool_w": w / w.sum(), "apps": list(rng.choice(COMMON_APPS, size=3, replace=False)),
                "insider": None,
            })
        # insiders: spread over departments and scenarios, never the same scenario twice in a row
        order = rng.permutation(self.n_users)
        by_dept = {d: [u for u in order if self.users[u]["dept"] == d] for d in depts}
        picked = []
        while len(picked) < n_insiders:
            for d in depts:
                if by_dept[d] and len(picked) < n_insiders:
                    picked.append(by_dept[d].pop())
        lo, hi = int(self.days * 0.68), int(self.days * 0.85)
        self.truth_rows, self.truth_days = [], []
        for k, ui in enumerate(picked):
            u = self.users[ui]
            u["insider"] = SCENARIOS[k % len(SCENARIOS)]
            first = int(rng.integers(lo, hi))
            cand = [d for d in range(first, min(first + 9, self.days)) if self._is_weekday(d)]
            mal = sorted(rng.choice(cand, size=min(3, len(cand)), replace=False).tolist())
            u["mal_days"] = mal
            self.truth_rows.append({"user_id": u["uid"], "is_insider": True, "scenario": u["insider"],
                                    "insider_start": self._day(mal[0]).isoformat() + "T00:00:00+00:00",
                                    "insider_end": self._day(mal[-1]).isoformat() + "T00:00:00+00:00"})
            for d in mal:
                self.truth_days.append({"user_id": u["uid"], "date": self._day(d).isoformat(), "scenario": u["insider"]})
        for u in self.users:
            if u["insider"] is None:
                self.truth_rows.append({"user_id": u["uid"], "is_insider": False, "scenario": "",
                                        "insider_start": "", "insider_end": ""})
        self.audit_days = set()
        if self.audit_week:
            d0 = int(self.days * 0.55)
            while not self._is_weekday(d0):
                d0 += 1
            self.audit_days = {d for d in range(d0, d0 + 7) if self._is_weekday(d)}

    def _day(self, k: int) -> date:
        return self.start + timedelta(days=k)

    def _is_weekday(self, k: int) -> bool:
        return self._day(k).weekday() < 5

    # -------------------------------------------------------------- emitting items
    def _emit(self, app: str, u: dict, day: int, hour: float, ip: str, events: List[dict]) -> None:
        local = datetime.combine(self._day(day), datetime.min.time()) + timedelta(hours=float(hour))
        utc = (local - TZ_OFFSET).replace(tzinfo=timezone.utc)
        self.seq += 1
        self.items[app].append({
            "kind": "audit#activity",
            "id": {"time": utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z",
                   "uniqueQualifier": str(7_000_000_000_000 + self.seq), "applicationName": app, "customerId": CUSTOMER_ID},
            "actor": {"callerType": "USER", "email": u["email"], "profileId": u["uid"]},
            "ipAddress": ip, "ownerDomain": DOMAIN, "events": events,
        })

    @staticmethod
    def _p(name, value):
        if isinstance(value, bool):
            return {"name": name, "boolValue": value}
        if isinstance(value, int):
            return {"name": name, "intValue": str(value)}
        if isinstance(value, list):
            return {"name": name, "multiValue": value}
        return {"name": name, "value": value}

    def _doc(self, u, novel: bool) -> int:
        if novel or self.rng.random() < 0.03:
            return int(self.rng.integers(0, len(self.universe)))
        return int(self.rng.choice(u["pool"], p=u["pool_w"]))

    def _drive(self, u, day, hour, ip, name, novel=False, extra=None, vis="private"):
        k = self._doc(u, novel)
        owner = f"user{int(self.rng.integers(0, self.n_users)):03d}@{DOMAIN}"
        params = [self._p("doc_id", self.universe[k]), self._p("doc_title", f"Confidential plan {k}"),
                  self._p("doc_type", DOC_TYPES[k % len(DOC_TYPES)]), self._p("owner", owner),
                  self._p("visibility", vis), self._p("primary_event", True)] + (extra or [])
        self._emit("drive", u, day, hour, ip, [{"type": "access", "name": name, "parameters": params}])

    def _login(self, u, day, hour, ip, name="login_success", suspicious=False):
        params = [self._p("login_type", "google_password")]
        if name == "login_success":
            params.append(self._p("is_suspicious", bool(suspicious)))
        self._emit("login", u, day, hour, ip, [{"type": "login", "name": name, "parameters": params}])

    def _share(self, u, day, hour, ip, external: bool):
        k = self._doc(u, False)
        target = f"person{int(self.rng.integers(0, 999))}@" + (EXTERNAL_DOMAIN if external else DOMAIN)
        params = [self._p("doc_id", self.universe[k]), self._p("doc_title", f"Confidential plan {k}"),
                  self._p("doc_type", DOC_TYPES[k % len(DOC_TYPES)]), self._p("target_user", target),
                  self._p("old_value", ["none"]), self._p("new_value", ["can_view"]),
                  self._p("visibility_change", "external" if external else "internal"),
                  self._p("visibility", "shared_externally" if external else "shared_internally")]
        self._emit("drive", u, day, hour, ip, [{"type": "acl_change", "name": "change_user_access", "parameters": params}])

    def _grant(self, u, day, hour, ip, app, broad: bool):
        scopes = BROAD_SCOPES[:1 + int(self.rng.integers(0, 2))] if broad else [NARROW_SCOPE]
        self._emit("token", u, day, hour, ip, [{"type": "auth", "name": "authorize", "parameters": [
            self._p("app_name", app), self._p("client_id", f"{zlib.crc32(app.encode()) % 10**9}.apps.example"),
            self._p("scope", scopes)]}])

    # -------------------------------------------------------------- a normal day
    def normal_day(self, u: dict, day: int) -> None:
        rng = self.rng
        weekday = self._is_weekday(day)
        if rng.random() > (0.97 if weekday else 0.06):
            return
        mult = 1.0
        if day in self.audit_days and u["dept"] == "/Finance":
            mult = 3.0
        t0 = float(np.clip(rng.normal(u["start_h"], 0.5), 6.5, 12.0))
        t1 = float(np.clip(rng.normal(u["end_h"], 0.6), t0 + 2.0, 21.5))
        r = rng.random()
        ip = u["office"] if r < 0.70 else (u["home"] if r < 0.96 else _ip(rng, "IN"))
        for _ in range(int(rng.poisson(0.08))):
            self._login(u, day, max(t0 - 0.05, 0.1), ip, "login_failure")
        self._login(u, day, t0, ip)
        for _ in range(int(rng.poisson(0.5))):  # a second session, maybe from the phone
            h = float(rng.uniform(t0 + 1, t1))
            self._login(u, day, h, _ip(rng, "IN") if rng.random() < 0.5 else ip)
        if rng.random() < 0.55:
            self._login(u, day, t1, ip, "logout")
        scale = 1.0 if weekday else 0.3
        for name, rate, m in (("view", u["views"], 2.0 if mult > 1 else 1.0), ("download", u["downloads"], mult),
                              ("edit", u["edits"], 1.0), ("delete", 0.15, 1.0), ("copy", 0.25, 1.0)):
            for _ in range(int(rng.poisson(rate * m * scale))):
                self._drive(u, day, float(rng.uniform(t0, t1)), ip, name)
        for _ in range(int(rng.poisson(0.12 * scale))):
            self._share(u, day, float(rng.uniform(t0, t1)), ip, external=False)
        if rng.random() < 0.015 * scale:
            self._share(u, day, float(rng.uniform(t0, t1)), ip, external=True)
        if rng.random() < 0.006:
            self._grant(u, day, float(rng.uniform(t0, t1)), ip, str(rng.choice(u["apps"])), broad=False)
        if rng.random() < 0.002:
            self._emit("login", u, day, t0, ip, [{"type": "password_change", "name": "password_edit", "parameters": []}])

    # -------------------------------------------------------------- an attack day
    def attack_day(self, u: dict, day: int, nth: int) -> None:
        rng, sev = self.rng, self.severity
        n = lambda lo, hi: max(1, int(round(sev * rng.uniform(lo, hi))))  # noqa: E731
        sc = u["insider"]
        if sc == "night_mass_download":
            ip = u["home"]
            self._login(u, day, 21.0, ip)
            for _ in range(n(60, 140)):
                self._drive(u, day, float(rng.uniform(21.2, 23.9)), ip, "download", novel=rng.random() < 0.7)
            for _ in range(n(40, 90)):
                self._drive(u, day, float(rng.uniform(21.2, 23.9)), ip, "view", novel=rng.random() < 0.7)
        elif sc == "new_country_takeover":
            if nth == 0 or "foreign_ip" not in u:
                u["foreign_ip"] = _ip(rng, "RO")
            ip = u["foreign_ip"]
            self._login(u, day, 2.5, ip)
            for _ in range(n(35, 80)):
                self._drive(u, day, float(rng.uniform(2.6, 5.0)), ip, "view", novel=True)
            if nth == 0:
                self._grant(u, day, 3.0, ip, "Inbox Assistant Pro", broad=True)
        elif sc == "external_share_burst":
            ip = u["office"]
            for _ in range(n(15, 40)):
                self._share(u, day, float(rng.uniform(u["start_h"] + 1, u["end_h"] - 1)), ip, external=True)
        elif sc == "rogue_oauth_app":
            ip = u["office"]
            for j in range(max(1, int(round(sev * rng.uniform(1, 3))))):
                self._grant(u, day, float(rng.uniform(u["start_h"] + 1, u["end_h"] - 1)), ip,
                            f"Sync Helper {int(rng.integers(100, 999))}", broad=True)
            for _ in range(n(10, 25)):
                self._drive(u, day, float(rng.uniform(u["start_h"] + 1, u["end_h"] - 1)), ip, "download")
        elif sc == "failed_logon_burst":
            ip = _ip(rng, "VN")
            for _ in range(n(25, 60)):
                self._login(u, day, float(rng.uniform(1.0, 3.0)), ip, "login_failure")
            self._login(u, day, 3.2, ip, suspicious=True)
            for _ in range(n(5, 15)):
                self._drive(u, day, float(rng.uniform(3.3, 4.5)), ip, "view", novel=True)

    def run(self) -> None:
        for u in self.users:
            mal = u.get("mal_days", [])
            for day in range(self.days):
                self.normal_day(u, day)
                if day in mal:
                    self.attack_day(u, day, mal.index(day))
        for app in self.items:
            self.items[app].sort(key=lambda it: it["id"]["time"])


def simulate(n_users: int = 60, days: int = 120, start: str = "2026-01-05", seed: int = 7, severity: float = 1.0,
             n_insiders: int = 8, audit_week: bool = True) -> SimResult:
    """Run the simulation. Deterministic for a given seed."""
    if n_users < len(DEPARTMENTS) or n_insiders > n_users // 2:
        raise ValueError("need at least 4 users and no more than half of them as insiders")
    s = _Sim(n_users, days, start, seed, severity, n_insiders, audit_week)
    s.run()
    directory = [{"kind": "admin#directory#user", "id": u["uid"], "primaryEmail": u["email"],
                  "name": {"fullName": f"Demo User {u['i']}"}, "orgUnitPath": u["dept"],
                  "organizations": [{"department": u["dept"].strip("/"), "title": "staff"}]} for u in s.users]
    truth = pd.DataFrame(s.truth_rows)
    truth_days = pd.DataFrame(s.truth_days, columns=["user_id", "date", "scenario"])
    meta = {"n_users": n_users, "days": days, "start": start, "seed": seed, "severity": severity, "tz": TZ_NAME,
            "domain": DOMAIN, "audit_week_days": sorted(s._day(d).isoformat() for d in s.audit_days),
            "audit_week_department": "/Finance" if audit_week else None,
            "items": {k: len(v) for k, v in s.items.items()}}
    return SimResult(s.items, directory, truth, truth_days, meta)


def write_sim(res: SimResult, out_dir: str) -> Dict[str, str]:
    """Write what a connector would have stored: one JSON-lines file per application, the directory, and the truth."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for app, items in res.items.items():
        p = os.path.join(out_dir, f"{app}.jsonl")
        with open(p, "w", encoding="utf-8") as f:
            for it in items:
                f.write(json.dumps(it) + "\n")
        paths[app] = p
    for name, obj in (("directory.json", res.directory), ("meta.json", res.meta)):
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=1)
    res.truth.to_csv(os.path.join(out_dir, "truth.csv"), index=False)
    res.truth_days.to_csv(os.path.join(out_dir, "truth_days.csv"), index=False)
    return paths
