"""
Drift Mining - laptop readiness check.

Run it from any folder:
    python check_setup.py
    python check_setup.py --data "D:\\drift-engine\\data\\raw\\r4.2"

It only READS things (versions, installed packages, free space, dataset files).
It installs nothing and changes nothing.
"""
import argparse
import ctypes
import importlib.util
import os
import platform
import shutil
import subprocess
import sys

OK, WARN, MISSING, BROKEN = "OK     ", "WARN   ", "MISSING", "BROKEN "
results = []


def add(status, name, detail, hint=""):
    results.append((status, name, detail, hint))


def run(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except Exception:
        return None


def run_resolved(path, args):
    """Run a tool by its resolved path. On Windows, npm is npm.cmd, which needs a shell."""
    try:
        if os.name == "nt" and path.lower().endswith((".cmd", ".bat")):
            out = subprocess.run('"%s" %s' % (path, " ".join(args)), capture_output=True, text=True,
                                 timeout=20, shell=True)
        else:
            out = subprocess.run([path] + list(args), capture_output=True, text=True, timeout=20)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except Exception:
        return None


def ram_gb():
    try:
        if os.name == "nt":
            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("m", ctypes.c_ulong),
                            ("tot", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong),
                            ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                            ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong),
                            ("ae", ctypes.c_ulonglong)]
            s = MS()
            s.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return s.tot / 1024**3
        if sys.platform == "darwin":
            return int(run(["sysctl", "-n", "hw.memsize"])) / 1024**3
        with open("/proc/meminfo") as f:
            return int(f.readline().split()[1]) / 1024**2
    except Exception:
        return None


def check_tools():
    v = sys.version_info
    ver = f"{v.major}.{v.minor}.{v.micro}"
    if (3, 10) <= (v.major, v.minor) <= (3, 12):
        add(OK, "Python", ver)
    elif v >= (3, 13):
        add(WARN, "Python", ver + " (newer than 3.12: some ML packages may lag)",
            "Install Python 3.11 from python.org and use it for this project")
    else:
        add(MISSING, "Python", ver + " (too old)", "Install Python 3.11 from python.org")

    pip = run([sys.executable, "-m", "pip", "--version"])
    add(OK if pip else MISSING, "pip", (pip or "not found").split(" from ")[0],
        "" if pip else "python -m ensurepip --upgrade")

    for name, cmd, hint in [
        ("Git", ["git", "--version"], "Install from git-scm.com"),
        ("Node.js", ["node", "--version"], "Install the LTS version from nodejs.org (needed for the React dashboard)"),
        ("npm", ["npm", "--version"], "Comes with Node.js"),
        ("PostgreSQL (psql)", ["psql", "--version"], "Install PostgreSQL 15 or 16 from postgresql.org and tick 'Command Line Tools'"),
        ("Docker", ["docker", "--version"], "Docker Desktop (only needed from the packaging phase, can wait)"),
    ]:
        path = shutil.which(cmd[0])
        ver = run_resolved(path, cmd[1:]) if path else None
        if ver:
            add(OK, name, ver)
        elif name == "Docker":
            add(WARN, name, "not found", hint)
        else:
            add(MISSING, name, "not found", hint)

    if shutil.which("node"):
        raw = (run(["node", "--version"]) or "v0").lstrip("v").split(".")[0]
        if raw.isdigit() and int(raw) < 18:
            add(WARN, "Node.js version", f"v{raw} is old", "Install the current LTS release")


def check_packages():
    pkgs = [
        ("numpy", "NumPy"), ("pandas", "Pandas"), ("scipy", "SciPy"),
        ("sklearn", "scikit-learn"), ("xgboost", "XGBoost"),
        ("torch", "PyTorch"), ("flwr", "Flower (federated learning)"),
        ("fastapi", "FastAPI"), ("uvicorn", "Uvicorn"),
        ("sqlalchemy", "SQLAlchemy"), ("alembic", "Alembic"),
        ("psycopg2", "psycopg2 (PostgreSQL driver)"),
        ("apscheduler", "APScheduler"), ("matplotlib", "Matplotlib"),
        ("seaborn", "Seaborn"), ("shap", "SHAP (optional)"),
        ("jupyter", "Jupyter (notebooks)"),
    ]
    for mod, label in pkgs:
        found = importlib.util.find_spec(mod) is not None
        optional = "optional" in label
        if found and mod != "jupyter":
            # Really import it (in a separate process): "installed" is not the same as "works".
            try:
                r = subprocess.run([sys.executable, "-I", "-c", "import " + mod],
                                   capture_output=True, text=True, timeout=180)
                err = (r.stderr.strip().splitlines() or ["import failed"])[-1]
                code = r.returncode
            except Exception as e:
                err, code = str(e), 1
            if code == 0:
                add(OK, label, "installed and imports")
            elif "Application Control" in err or "blocked" in err.lower():
                add(BROKEN, label, "installed but BLOCKED by Windows: " + err[:120],
                    "Smart App Control is blocking this package's DLL. See the options for working inside WSL2 or turning it off")
            else:
                add(BROKEN, label, "installed but fails to import: " + err[:120],
                    "Try: pip install --force-reinstall " + mod)
        elif found:
            add(OK, label, "installed")
        else:
            add(WARN if optional else MISSING, label, "not installed",
                "pip install " + {"sklearn": "scikit-learn", "flwr": "flwr", "psycopg2": "psycopg2-binary",
                                  "apscheduler": "apscheduler", "jupyter": "jupyterlab"}.get(mod, mod))
    if importlib.util.find_spec("torch"):
        try:
            r = subprocess.run([sys.executable, "-I", "-c",
                                "import torch;print('GPU' if torch.cuda.is_available() else 'CPU')"],
                               capture_output=True, text=True, timeout=180)
            if r.returncode == 0:
                add(OK, "PyTorch device", "GPU available" if "GPU" in r.stdout else "CPU only (fine for this project)")
        except Exception:
            pass


def check_machine(path):
    r = ram_gb()
    if r is None:
        add(WARN, "RAM", "could not read")
    elif r >= 8:
        add(OK, "RAM", f"{r:.1f} GB")
    else:
        add(WARN, "RAM", f"{r:.1f} GB (tight: work on a slice of CERT, load files in chunks)")
    d = os.path.abspath(path if os.path.exists(path) else os.getcwd())
    free = shutil.disk_usage(d).free / 1024**3
    add(OK if free >= 15 else WARN, "Free disk space", f"{free:.0f} GB on this drive",
        "" if free >= 15 else "Keep at least ~15 GB free for the dataset, extracted files and processed data")
    add(OK, "Operating system", f"{platform.system()} {platform.release()}")
    if os.name == "nt":
        add(WARN, "Flower simulation on Windows",
            "Flower's simulation mode uses Ray, which can be difficult on native Windows",
            "If it fails, use WSL2 (Ubuntu), or run the federated rounds with a plain Python loop")


def check_dataset(path):
    if not os.path.isdir(path):
        add(MISSING, "CERT r4.2 folder", f"{path} not found",
            "Download r4.2 from the CMU SEI 'Insider Threat Test Dataset' page (DOI 10.1184/R1/12841247.v1), extract it, then pass --data <folder>")
        return
    add(OK, "CERT r4.2 folder", path)
    for f in ["logon.csv", "device.csv", "email.csv", "file.csv", "http.csv", "psychometric.csv"]:
        p = os.path.join(path, f)
        if os.path.isfile(p):
            add(OK, f, f"{os.path.getsize(p) / 1024**2:,.0f} MB")
        elif f == "http.csv":
            add(WARN, f, "not extracted (fine: it is huge, so we stream it from the archive in Phase 1)")
        else:
            add(MISSING, f, "not found in the folder", "Check extraction; file names should match r4.2 exactly")
    add(OK if os.path.isdir(os.path.join(path, "LDAP")) else WARN, "LDAP folder (roles)",
        "found" if os.path.isdir(os.path.join(path, "LDAP")) else "not found",
        "" if os.path.isdir(os.path.join(path, "LDAP")) else "Needed for departments and peer groups")
    ans = [n for n in os.listdir(path) + os.listdir(os.path.dirname(os.path.abspath(path)))
           if n.lower().startswith("answers")]
    add(OK if ans else WARN, "answers (malicious users key)", "found" if ans else "not found",
        "" if ans else "Download answers.tar.bz2 from the same CMU page. Without it you cannot measure results")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join("data", "raw", "r4.2"), help="folder with the extracted CERT r4.2 files")
    a = ap.parse_args()

    check_tools()
    check_packages()
    check_machine(a.data)
    check_dataset(a.data)

    w = max(len(r[1]) for r in results) + 2
    print("\nDRIFT MINING - SETUP CHECK\n" + "-" * 72)
    for status, name, detail, hint in results:
        print(f"[{status}] {name.ljust(w)}{detail}")
        if hint and status != OK:
            print(f"          -> {hint}")
    missing = sum(1 for r in results if r[0] in (MISSING, BROKEN))
    warn = sum(1 for r in results if r[0] == WARN)
    print("-" * 72)
    print(f"{len(results) - missing - warn} ok, {warn} warnings, {missing} missing")
    print("Ready to start Phase 0." if missing == 0 else "Fix the MISSING items first, then run this again.")


if __name__ == "__main__":
    main()
