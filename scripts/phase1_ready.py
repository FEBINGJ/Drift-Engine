"""
Drift Mining - "Am I ready to start Phase 1?" check.

Run from the project folder, with your virtual environment active:
    python scripts/phase1_ready.py

Phase 1 (data) only needs pandas, NumPy, pydantic, plotting, Python's built-in tar/bz2 and the CERT files.
Things that Smart App Control may block on Windows (scikit-learn parts, PyTorch, SHAP) are listed separately,
because they are not needed until Phase 3 and 4. It only READS things and changes nothing.
"""
import argparse
import glob
import importlib.util
import os
import shutil
import subprocess
import sys

REQUIRED, LATER = [], []


def run_code(code, cwd=None, timeout=240):
    try:
        r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                           timeout=timeout, cwd=cwd)
        err = (r.stderr.strip().splitlines() or ["failed"])[-1]
        return r.returncode == 0, err
    except Exception as e:  # timeout etc.
        return False, str(e)


def req(name, ok, detail="", fix=""):
    REQUIRED.append((name, ok, detail, fix))


def later(name, status, detail=""):
    LATER.append((name, status, detail))


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(here), help="project folder (default: parent of scripts/)")
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    raw = os.path.join(root, "data", "raw")
    cert = os.path.join(raw, "r4.2")

    # ---------------------------------------------------------------- required
    v = sys.version_info
    req("Python 3.10 or newer", v >= (3, 10), f"{v.major}.{v.minor}.{v.micro}", "Install a newer Python")
    req("Inside a virtual environment", sys.prefix != getattr(sys, "base_prefix", sys.prefix), sys.prefix,
        "Activate it first: venv\\Scripts\\Activate.ps1")

    ok, err = run_code("import numpy as np; assert abs(np.random.default_rng(0).normal(size=1000).mean()) < 1")
    req("NumPy works", ok, err if not ok else "", "python -m pip install -r requirements.txt")

    ok, err = run_code(
        "import io, pandas as pd\n"
        "df = pd.read_csv(io.StringIO('user,date\\nu1,01/02/2010 07:12:32\\nu1,01/03/2010 08:00:00\\nu2,01/02/2010 09:00:00'))\n"
        "df['date'] = pd.to_datetime(df['date'], format='%m/%d/%Y %H:%M:%S')\n"
        "g = df.groupby(['user', df['date'].dt.date]).size()\n"
        "assert len(g) == 3")
    req("pandas: read CSV, parse dates, group-by", ok, err if not ok else "", "python -m pip install -r requirements.txt")

    ok, err = run_code(
        "import sys\nsys.path.insert(0, %r)\n"
        "from engine.schema import Event\n"
        "Event(org_id='o', user_id='u', timestamp='2026-01-01T00:00:00Z', event_type='logon')" % root)
    req("Event schema (engine.schema) loads", ok, err if not ok else "", "Run from the project folder; install pydantic")

    ok, err = run_code(
        "import io, tarfile\n"
        "buf = io.BytesIO()\n"
        "with tarfile.open(fileobj=buf, mode='w:bz2') as t:\n"
        "    data = b'a,b\\n1,2\\n'\n"
        "    info = tarfile.TarInfo('r4.2/http.csv'); info.size = len(data); t.addfile(info, io.BytesIO(data))\n"
        "buf.seek(0)\n"
        "with tarfile.open(fileobj=buf, mode='r|bz2') as t:\n"
        "    for m in t:\n"
        "        f = t.extractfile(m); assert f.read().startswith(b'a,b')")
    req("Stream a .tar.bz2 without extracting it", ok, err if not ok else "", "Needed for the huge http.csv")

    ok, err = run_code(
        "import io, matplotlib\nmatplotlib.use('Agg')\nimport matplotlib.pyplot as plt\nimport seaborn as sns\n"
        "plt.plot([1, 2, 3]); plt.savefig(io.BytesIO())")
    req("Plotting (matplotlib + seaborn) renders", ok, err if not ok else "", "python -m pip install -r requirements.txt")

    if os.path.isdir(os.path.join(root, "engine", "tests")):
        ok, err = run_code("import pytest, sys; sys.exit(pytest.main(['-q', '-p', 'no:cacheprovider', 'engine/tests']))",
                           cwd=root)
        req("Project tests pass (engine/tests)", ok, "" if ok else "run: python -m pytest -p no:cacheprovider", "")

    # ---------------------------------------------------------------- dataset
    req("data/raw/r4.2 folder exists", os.path.isdir(cert), cert if not os.path.isdir(cert) else "",
        "Extract the small CERT files there (see the earlier steps)")
    for f in ["logon.csv", "device.csv", "email.csv", "file.csv", "psychometric.csv"]:
        p = os.path.join(cert, f)
        good = os.path.isfile(p) and os.path.getsize(p) > 0
        req(f"  {f}", good, f"{os.path.getsize(p) / 1024**2:,.0f} MB" if good else "missing or empty",
            "Extract it from r4.2.tar.bz2")
    req("  LDAP folder (roles, departments)", os.path.isdir(os.path.join(cert, "LDAP")), "", "Extract *LDAP* from the archive")
    archives = glob.glob(os.path.join(raw, "*.tar.bz2")) + glob.glob(os.path.join(raw, "*", "*.tar.bz2"))
    r42 = [p for p in archives if "r4.2" in os.path.basename(p).lower()]
    have_http = os.path.isfile(os.path.join(cert, "http.csv"))
    req("  http.csv source (archive kept, or file extracted)", bool(r42) or have_http,
        (os.path.basename(r42[0]) + f" ({os.path.getsize(r42[0]) / 1024**3:.2f} GB)") if r42 else
        ("http.csv present" if have_http else "neither found"),
        "Keep r4.2.tar.bz2 inside data/raw (do not delete it)")
    ans = os.path.isdir(os.path.join(raw, "answers")) or any("answers" in os.path.basename(p).lower() for p in archives) \
        or glob.glob(os.path.join(raw, "answers*"))
    req("  answers (which users are malicious)", bool(ans), "", "Download answers.tar.bz2 and extract it to data/raw/answers")
    free = shutil.disk_usage(root).free / 1024**3
    req("At least 5 GB free disk", free >= 5, f"{free:.0f} GB free", "Free some space")

    # ---------------------------------------------------------------- later (informational)
    for pkg, label, code in [
        ("scipy", "SciPy KS test (Phase 3 drift tests)", "from scipy.stats import ks_2samp"),
        ("sklearn", "scikit-learn: StandardScaler", "from sklearn.preprocessing import StandardScaler"),
        ("sklearn", "scikit-learn: IsolationForest", "from sklearn.ensemble import IsolationForest"),
        ("sklearn", "scikit-learn: metrics (precision, recall)", "from sklearn.metrics import precision_recall_fscore_support"),
        ("xgboost", "XGBoost", "from xgboost import XGBClassifier"),
        ("torch", "PyTorch", "import torch; torch.zeros(2) + 1"),
        ("shap", "SHAP (optional)", "import shap"),
        ("zmq", "Jupyter kernel pieces (pyzmq)", "import zmq"),
    ]:
        if importlib.util.find_spec(pkg) is None:
            later(label, "NOT INSTALLED", "")
            continue
        ok, err = run_code(code)
        if ok:
            later(label, "works", "")
        elif "Application Control" in err:
            later(label, "BLOCKED", "Smart App Control")
        else:
            later(label, "FAILS", err[:80])

    # ---------------------------------------------------------------- report
    print("\nDRIFT MINING - PHASE 1 READINESS\n" + "=" * 72)
    print("REQUIRED NOW")
    for name, ok, detail, fix in REQUIRED:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
        if not ok and fix:
            print(f"         -> {fix}")
    print("\nNEEDED LATER (Phase 3 and 4). Not a problem for Phase 1:")
    for name, status, detail in LATER:
        print(f"  [{status:13}] {name}" + (f"  ({detail})" if detail else ""))
    failed = [r[0].strip() for r in REQUIRED if not r[1]]
    print("=" * 72)
    if failed:
        print(f"NOT READY: {len(failed)} required item(s) failing:")
        for f in failed:
            print("  - " + f)
    else:
        print("READY FOR PHASE 1")
    blocked = [l[0] for l in LATER if l[1] in ("BLOCKED", "FAILS")]
    if blocked:
        print(f"\nHeads-up: {len(blocked)} later item(s) are blocked or failing. We must solve that before Phase 3/4.")


if __name__ == "__main__":
    main()  