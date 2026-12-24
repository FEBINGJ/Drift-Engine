"""
Extract only the SMALL CERT r4.2 files from the big archive (skips the huge http.csv).

Run from the project folder, with your virtual environment active:
    python scripts/extract_cert_small.py

It reads the archive as a stream, so it needs almost no extra disk space and no 7-Zip.
It must decompress the whole archive once, so it takes several minutes (longer while it passes http.csv).
It never writes http.csv. Nothing is deleted.
"""
import argparse
import bz2
import glob
import os
import sys
import tarfile
import time

WANTED = {"logon.csv", "device.csv", "email.csv", "file.csv", "psychometric.csv"}


def find_archive(raw):
    hits = [p for p in glob.glob(os.path.join(raw, "*.tar.bz2")) if "r4.2" in os.path.basename(p).lower()]
    return hits[0] if hits else None


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", default=None, help="path to r4.2.tar.bz2 (default: found in data/raw)")
    ap.add_argument("--dest", default=os.path.join(root, "data", "raw", "r4.2"))
    a = ap.parse_args()

    archive = a.archive or find_archive(os.path.join(root, "data", "raw"))
    if not archive or not os.path.isfile(archive):
        sys.exit("Could not find r4.2.tar.bz2 in data/raw. Pass --archive <path>.")
    dest = os.path.abspath(a.dest)
    os.makedirs(os.path.join(dest, "LDAP"), exist_ok=True)

    print(f"Archive: {archive} ({os.path.getsize(archive) / 1024**3:.2f} GB)")
    print(f"Writing to: {dest}")
    print("Reading the archive. Several minutes; it can look stuck while passing the huge http.csv. That is normal.\n")

    found, ldap_count, scanned, start = set(), 0, 0, time.time()
    # BZ2File reads archives made of several joined bz2 pieces (common with parallel bzip2 tools);
    # tarfile's own "r|bz2" mode stops after the first piece and crashes.
    with bz2.BZ2File(archive, "rb") as raw_stream, tarfile.open(fileobj=raw_stream, mode="r|") as tar:
        for m in tar:
            scanned += 1
            if not m.isfile():
                continue
            name = os.path.basename(m.name)
            parts = [p.lower() for p in m.name.replace("\\", "/").split("/")]
            target = None
            if name.lower() in WANTED:
                target = os.path.join(dest, name.lower())
                found.add(name.lower())
            elif "ldap" in parts and name.lower().endswith(".csv"):
                target = os.path.join(dest, "LDAP", name)
                ldap_count += 1
            if target is None:
                if name.lower() == "http.csv":
                    print(f"  passing http.csv ({m.size / 1024**3:.1f} GB) without saving it ...", flush=True)
                continue
            src = tar.extractfile(m)
            with open(target, "wb") as out:
                while True:
                    chunk = src.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            print(f"  saved {os.path.relpath(target, dest)} ({os.path.getsize(target) / 1024**2:,.1f} MB)", flush=True)

    mins = (time.time() - start) / 60
    print(f"\nDone in {mins:.1f} min. Scanned {scanned} entries.")
    missing = sorted(WANTED - found)
    print(f"CSV files saved: {len(found)} of {len(WANTED)}; LDAP files saved: {ldap_count}")
    if missing:
        print("NOT FOUND in the archive: " + ", ".join(missing))
        print("Paste this output here and we will check the real file names.")
    else:
        print("All small files extracted. Now run: python scripts/phase1_ready.py")


if __name__ == "__main__":
    main()
