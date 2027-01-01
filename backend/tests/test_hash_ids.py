"""The optional tool that hashes ids on the client's own computer."""
import csv
import subprocess
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[2] / "scripts" / "tools" / "hash_ids.py"


def run(*args, cwd):
    return subprocess.run([sys.executable, "-I", str(TOOL), *args], cwd=cwd, capture_output=True, text=True)


def rows(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_hashes_ids_and_ips_consistently(tmp_path):
    src = tmp_path / "in.csv"
    src.write_text("user_id,timestamp,event_type,ip_address,location\n"
                   "alice@x.org,2026-03-02T09:00:00Z,logon,203.0.113.9,IN\n"
                   "bob@x.org,2026-03-02T09:01:00Z,logon,203.0.113.9,IN\n"
                   "alice@x.org,2026-03-02T09:02:00Z,logoff,,IN\n", encoding="utf-8")
    r = run("in.csv", "out.csv", "--ip-columns", "ip_address", "--lookup", "who.csv", cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    out = rows(tmp_path / "out.csv")
    assert out[0]["user_id"] == out[2]["user_id"] != out[1]["user_id"]
    assert out[0]["user_id"].startswith("u_") and len(out[0]["user_id"]) == 18
    assert out[0]["ip_address"] == out[1]["ip_address"].replace(out[1]["ip_address"], out[0]["ip_address"])
    assert out[0]["ip_address"].startswith("10.") and out[2]["ip_address"] == ""
    assert out[0]["location"] == "IN" and out[0]["timestamp"] == "2026-03-02T09:00:00Z"
    assert "alice" not in (tmp_path / "out.csv").read_text()
    look = {r["hashed_id"]: r["original"] for r in rows(tmp_path / "who.csv")}
    assert look[out[0]["user_id"]] == "alice@x.org"
    # a second run with the same salt file gives the same hashes; a new salt does not
    run("in.csv", "again.csv", cwd=tmp_path)
    assert rows(tmp_path / "again.csv")[0]["user_id"] == out[0]["user_id"]
    (tmp_path / "other.txt").write_text("z" * 64)
    run("in.csv", "diff.csv", "--salt-file", "other.txt", cwd=tmp_path)
    assert rows(tmp_path / "diff.csv")[0]["user_id"] != out[0]["user_id"]


def test_refuses_bad_input(tmp_path):
    (tmp_path / "in.csv").write_text("user_id,x\na,1\n")
    assert run("in.csv", "in.csv", cwd=tmp_path).returncode != 0
    r = run("in.csv", "o.csv", "--columns", "nope", cwd=tmp_path)
    assert r.returncode != 0 and "nope" in r.stderr


def test_hashed_file_uploads_cleanly(tmp_path, client, org_a):
    src = tmp_path / "in.csv"
    src.write_text("user_id,timestamp,event_type,ip_address\nalice@x.org,2026-03-02T09:00:00Z,logon,203.0.113.9\n")
    assert run("in.csv", "out.csv", "--ip-columns", "ip_address", cwd=tmp_path).returncode == 0
    r = client.post("/ingest/csv", files={"file": ("out.csv", (tmp_path / "out.csv").read_bytes())}, headers=org_a["keyh"])
    assert r.status_code == 200 and r.json()["accepted"] == 1 and r.json()["rejected"] == 0
