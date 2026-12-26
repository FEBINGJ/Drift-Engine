"""Step 0 - can this computer run the Phase 4 models?

    python scripts/phase4/step0_check_env.py

Checks PyTorch, scikit-learn and XGBoost import and do a tiny piece of work, and that the earlier phases left their files.
"""
import os
import sys

from _common import ROOT, paths

ok = True


def check(name, fn):
    global ok
    try:
        print(f"  OK    {name}: {fn()}")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"  FAIL  {name}: {type(e).__name__}: {str(e)[:200]}")


def t_torch():
    import torch
    x = torch.randn(64, 8)
    net = torch.nn.Sequential(torch.nn.Linear(8, 4), torch.nn.ReLU(), torch.nn.Linear(4, 8))
    torch.nn.functional.mse_loss(net(x), x).backward()
    return f"torch {torch.__version__}, one training step works"


def t_sklearn():
    import numpy as np
    import sklearn
    from sklearn.ensemble import IsolationForest
    IsolationForest(n_estimators=10, random_state=0).fit(np.random.default_rng(0).normal(size=(200, 4)))
    return f"scikit-learn {sklearn.__version__}, IsolationForest works"


def t_xgb():
    import numpy as np
    import xgboost
    from xgboost import XGBClassifier
    rng = np.random.default_rng(0)
    X = rng.normal(size=(200, 4))
    XGBClassifier(n_estimators=5, n_jobs=1).fit(X, (X[:, 0] > 0).astype(int))
    return f"xgboost {xgboost.__version__}, training works"


print(f"Python {sys.version.split()[0]}\n")
check("PyTorch", t_torch)
check("scikit-learn", t_sklearn)
check("XGBoost", t_xgb)
_ap = __import__("argparse").ArgumentParser()
_ap.add_argument("--root", default=None)
p = paths(_ap.parse_args().root or ROOT, "cert")
for k, what in (("features", "Phase 2 features"), ("labels", "Phase 2 labels")):
    good = os.path.isfile(p[k])
    ok &= good
    print(f"  {'OK  ' if good else 'FAIL'}  {what}: {p[k]}")
print("\nREADY FOR PHASE 4" if ok else "\nNOT READY: fix the FAIL lines above, then run this again.")
sys.exit(0 if ok else 1)
