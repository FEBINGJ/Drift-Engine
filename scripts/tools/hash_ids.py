"""Replace user ids (and optionally IP addresses) in a CSV with hashed ones, on YOUR computer, before you upload it.

    python scripts/tools/hash_ids.py events.csv events_hashed.csv
    python scripts/tools/hash_ids.py events.csv events_hashed.csv --columns user_id,device_id --ip-columns ip_address \
        --lookup who_is_who.csv

Needs only Python 3.9+ (nothing to install). What it does:
  - Every value in the chosen columns becomes  <prefix>_<16 hex characters>  = HMAC-SHA256(secret salt, value).
    The same value always gives the same hash (while you keep the salt), so the engine still sees "the same user".
  - IP columns become a made-up private address (10.x.y.z) derived the same way: the same address stays the same address,
    but its real number and network are gone (the engine then cannot tell inside from outside networks).
  - The salt is a random secret saved in the salt file (created on the first run). KEEP IT PRIVATE AND KEEP IT:
    with a different salt, tomorrow's file would hash to different ids and every user would look new.
  - --lookup writes a hash -> original table so that, when an alert names u_3f9a..., YOU can find the person.
    Never upload that file; keep it on your side.
Everything else in the file is copied unchanged. The file is read line by line, so large files are fine.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import secrets
import sys
from pathlib import Path


def load_salt(path: Path) -> bytes:
    if path.exists():
        text = path.read_text(encoding="utf-8").strip()
        if len(text) < 32:
            raise SystemExit(f"{path} does not hold a salt (expected at least 32 characters). Delete it to create a new one "
                             f"(old and new hashes will not match).")
        return text.encode("utf-8")
    salt = secrets.token_hex(32)
    path.write_text(salt + "\n", encoding="utf-8")
    print(f"Created a new salt file: {path}  (keep it private and do not lose it)")
    return salt.encode("utf-8")


def hash_value(salt: bytes, value: str, prefix: str = "u") -> str:
    digest = hmac.new(salt, value.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{prefix}_{digest[:16]}"


def pseudo_ip(salt: bytes, value: str) -> str:
    d = hmac.new(salt, b"ip:" + value.encode("utf-8"), hashlib.sha256).digest()
    return f"10.{d[0]}.{d[1]}.{d[2]}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Hash user ids (and optionally IP addresses) in a CSV before upload.")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--columns", default="user_id", help="comma-separated columns to hash (default: user_id)")
    ap.add_argument("--ip-columns", default="", help="comma-separated columns holding IP addresses to replace with 10.x.y.z")
    ap.add_argument("--salt-file", default="drift_salt.txt", help="secret salt (created if missing; keep it)")
    ap.add_argument("--lookup", default="", help="write a private hash,original table to this file")
    ap.add_argument("--prefix", default="u", help="start of every hashed id (default: u)")
    ap.add_argument("--lowercase", action="store_true", help="treat A@x.com and a@x.com as the same user")
    args = ap.parse_args(argv)

    if Path(args.input).resolve() == Path(args.output).resolve():
        raise SystemExit("The output file must be a different file from the input.")
    salt = load_salt(Path(args.salt_file))
    cols = [c.strip() for c in args.columns.split(",") if c.strip()]
    ip_cols = [c.strip() for c in args.ip_columns.split(",") if c.strip()]
    lookup: dict = {}
    rows = 0
    with open(args.input, newline="", encoding="utf-8-sig") as src, open(args.output, "w", newline="", encoding="utf-8") as dst:
        reader = csv.DictReader(src)
        if reader.fieldnames is None:
            raise SystemExit("The input file has no header row.")
        header = [h.strip() for h in reader.fieldnames]
        missing = [c for c in cols + ip_cols if c not in header]
        if missing:
            raise SystemExit(f"Column(s) {missing} are not in the file. The file has: {header}")
        reader.fieldnames = header
        writer = csv.DictWriter(dst, fieldnames=header, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in reader:
            for c in cols:
                v = (row.get(c) or "").strip()
                if v:
                    key = v.lower() if args.lowercase else v
                    h = hash_value(salt, key, args.prefix)
                    lookup[h] = v
                    row[c] = h
            for c in ip_cols:
                v = (row.get(c) or "").strip()
                if v:
                    row[c] = pseudo_ip(salt, v)
            writer.writerow(row)
            rows += 1
    if args.lookup:
        with open(args.lookup, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["hashed_id", "original"])
            w.writerows(sorted(lookup.items()))
        print(f"Private lookup table written: {args.lookup}  ({len(lookup)} ids). Do NOT upload it.")
    print(f"Done: {rows} rows written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
