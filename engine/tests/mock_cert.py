"""Builds a small fake CERT r4.2 folder for tests and for trying the Phase 1 scripts without the real data.

Layout produced under `raw_dir` (same as data/raw on the real project):
    r4.2/logon.csv device.csv file.csv email.csv psychometric.csv LDAP/2009-12.csv LDAP/2010-01.csv
    r4.2.tar.bz2          multi-stream bz2 that also holds http.csv (like the real archive)
    answers/insiders.csv  (or answers.tar.bz2 when answers_as_archive=True)

Every raw file carries a `content` column filled with the sentinel word SECRETWORD, so tests can prove
that content never reaches the processed events.
"""
from __future__ import annotations

import bz2
import io
import os
import tarfile
from datetime import datetime, timedelta

import numpy as np

SENTINEL = "SECRETWORD"


def _fmt(dt: datetime) -> str:
    return dt.strftime("%m/%d/%Y %H:%M:%S")


def _write(path: str, header: str, rows: list) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        f.write(header + "\n")
        for r in rows:
            f.write(",".join(r) + "\n")


def _multistream_bz2(path: str, members: dict) -> None:
    """Write a tar.bz2 made of several joined bz2 streams (what parallel bzip2 tools produce)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    raw = buf.getvalue()
    cut = len(raw) // 3
    cuts = [0, cut, 2 * cut, len(raw)]
    with open(path, "wb") as f:
        for a, b in zip(cuts, cuts[1:]):
            f.write(bz2.compress(raw[a:b]))


def build_mock_cert(raw_dir: str, n_users: int = 30, days: int = 20, insiders=("USR0003", "USR0017"),
                    seed: int = 1, answers_as_archive: bool = False, http_rows_per_user: int = 15) -> dict:
    """Create the mock folder and return {"users": [...], "insiders": [...], "start": datetime}."""
    rng = np.random.default_rng(seed)
    cert = os.path.join(raw_dir, "r4.2")
    os.makedirs(cert, exist_ok=True)
    users = [f"USR{i:04d}" for i in range(n_users)]
    depts = ["Engineering", "Sales", "HR"]
    start = datetime(2010, 1, 4, 0, 0, 0)

    logon, device, files, emails, http = [], [], [], [], []
    n = 0
    for u in users:
        pc = f"PC-{u[-4:]}"
        for d in range(days):
            day = start + timedelta(days=d)
            if day.weekday() >= 5:
                continue
            on = day + timedelta(hours=int(rng.integers(7, 10)), minutes=int(rng.integers(0, 59)))
            off = on + timedelta(hours=8)
            n += 1
            logon.append([f"{{L{n}}}", _fmt(on), u, pc, "Logon"])
            n += 1
            logon.append([f"{{L{n}}}", _fmt(off), u, pc, "Logoff"])
            if rng.random() < 0.2:
                n += 1
                device.append([f"{{D{n}}}", _fmt(on + timedelta(hours=1)), u, pc, "Connect"])
                n += 1
                device.append([f"{{D{n}}}", _fmt(on + timedelta(hours=1, minutes=20)), u, pc, "Disconnect"])
            if rng.random() < 0.4:
                n += 1
                ext = str(rng.choice(["doc", "pdf", "zip", "jpg"]))
                files.append([f"{{F{n}}}", _fmt(on + timedelta(hours=2)), u, pc, f"C:\\docs\\f{n}.{ext}", SENTINEL])
            if rng.random() < 0.6:
                n += 1
                to = "boss@dtaa.com;peer@dtaa.com"
                cc = "friend@gmail.com" if rng.random() < 0.3 else ""
                emails.append([f"{{E{n}}}", _fmt(on + timedelta(hours=3)), u, pc, to, cc, "", f"{u}@dtaa.com",
                               str(int(rng.integers(500, 90000))), "a.doc(100);b.pdf(200)" if rng.random() < 0.3 else "",
                               SENTINEL])
        if u in insiders:  # clearly unusual late-night activity inside the insider window (a different day each)
            burst_day = days - 3 + (list(insiders).index(u) % 3)
            for k in range(5):
                n += 1
                t = start + timedelta(days=burst_day, hours=23, minutes=k)
                device.append([f"{{D{n}}}", _fmt(t), u, pc, "Connect"])
                n += 1
                files.append([f"{{F{n}}}", _fmt(t), u, pc, f"C:\\secret\\x{n}.zip", SENTINEL])
        for k in range(http_rows_per_user):
            n += 1
            t = start + timedelta(days=int(rng.integers(0, days)), hours=int(rng.integers(8, 18)))
            http.append([f"{{H{n}}}", _fmt(t), u, pc, f"http://www.site{k % 4}.com/a/b?x=1", SENTINEL])

    _write(os.path.join(cert, "logon.csv"), "id,date,user,pc,activity", logon)
    _write(os.path.join(cert, "device.csv"), "id,date,user,pc,activity", device)
    _write(os.path.join(cert, "file.csv"), "id,date,user,pc,filename,content", files)
    _write(os.path.join(cert, "email.csv"), "id,date,user,pc,to,cc,bcc,from,size,attachments,content", emails)
    _write(os.path.join(cert, "psychometric.csv"), "employee_name,user_id,O,C,E,A,N",
           [[f"Person {u}", u, "30", "30", "30", "30", "30"] for u in users])

    ldap_head = "employee_name,user_id,email,role,projects,business_unit,functional_unit,department,team,supervisor"
    for snap, change in (("2009-12.csv", False), ("2010-01.csv", True)):
        rows = []
        for i, u in enumerate(users):
            role = "Salesman" if i % 3 == 1 else "ITAdmin" if i % 3 == 0 else "Technician"
            if change and u == users[1]:
                role = "Director"  # a promotion: the latest snapshot must win
            rows.append([f"Person {u}", u, f"{u}@dtaa.com", role, "", "1", "1 - Electronics",
                         depts[i % 3], f"Team{i % 4}", "Boss"])
        _write(os.path.join(cert, "LDAP", snap), ldap_head, rows)

    members = {"r4.2/logon.csv": b"x", "r4.2/http.csv": None, "r4.2/LDAP/2009-12.csv": b"y"}
    http_csv = ("id,date,user,pc,url,content\n" +
                "\n".join(",".join(r) for r in http) + "\n").encode()
    members["r4.2/http.csv"] = http_csv
    # a file after http.csv, to prove the reader can stop at http.csv
    members["r4.2/zzz_last.csv"] = b"z"
    _multistream_bz2(os.path.join(raw_dir, "r4.2.tar.bz2"), members)

    ins_rows = []
    s_ins = start + timedelta(days=days - 4)
    e_ins = start + timedelta(days=days - 1)
    for u in insiders:
        ins_rows.append(["4.2", "1", "mock scenario", u, _fmt(s_ins), _fmt(e_ins)])
    ins_rows.append(["5.2", "2", "other dataset", "ZZZ9999", _fmt(s_ins), _fmt(e_ins)])
    head = "dataset,scenario,details,user,start,end"
    if answers_as_archive:
        csv_bytes = (head + "\n" + "\n".join(",".join(r) for r in ins_rows) + "\n").encode()
        _multistream_bz2(os.path.join(raw_dir, "answers.tar.bz2"), {"answers/insiders.csv": csv_bytes})
    else:
        _write(os.path.join(raw_dir, "answers", "insiders.csv"), head, ins_rows)
    return {"users": users, "insiders": list(insiders), "start": start, "days": days}
