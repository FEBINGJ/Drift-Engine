"""Step 0 - can this computer run Phase 5 (Flower + PyTorch), and are the Phase 4 files there?

    python scripts/phase5/step0_check_env.py

If Flower is missing:  python -m pip install flwr==1.32.1
"""
import argparse
import sys

from _common import ROOT, paths

ok = True


def check(name, fn):
    global ok
    try:
        print(f"  OK    {name}: {fn()}")
    except Exception as e:  # noqa: BLE001
        ok = False
        print(f"  FAIL  {name}: {type(e).__name__}: {str(e)[:300]}")


def t_flwr():
    import flwr
    import numpy as np
    from flwr.app import ArrayRecord, Message, MetricRecord, RecordDict
    from flwr.serverapp.strategy import FedAvg  # noqa: F401
    r = ArrayRecord([np.ones(3)]).to_numpy_ndarrays()
    assert float(r[0].sum()) == 3.0
    same = "the version this code was tested with" if flwr.__version__ == "1.32.1" else "tested with 1.32.1; a different version may work but is not verified"
    return f"flwr {flwr.__version__} ({same})"


def t_torch():
    import torch
    return f"torch {torch.__version__}"


def t_grid():
    """A two-organisation federated round through Flower's FedAvg, in memory."""
    import numpy as np
    from engine.federated.simulation import run_federated
    from engine.models.autoencoder import AEConfig
    rng = np.random.default_rng(0)
    d = {o: (rng.normal(size=(64, 6)).astype("float32"), rng.normal(size=(20, 6)).astype("float32")) for o in ("x", "y")}
    r = run_federated(d, AEConfig(hidden=(8,), latent=3, epochs=1), rounds=2, local_epochs=1)
    return f"2 rounds, 2 organisations, {r.n_params} weights exchanged per message"


ap = argparse.ArgumentParser()
ap.add_argument("--root", default=None)
a = ap.parse_args()
print(f"Python {sys.version.split()[0]}\n")
check("Flower", t_flwr)
check("PyTorch", t_torch)
check("federated round (in memory)", t_grid)
p = paths(a.root or ROOT)
for k, what in (("keys", "Phase 4 dataset"), ("matrices", "Phase 4 input matrix"), ("split", "Phase 4 split"),
                ("central_scores", "Phase 4 model scores"), ("central_model", "Phase 4 autoencoder")):
    import os
    good = os.path.isfile(p[k])
    ok &= good
    print(f"  {'OK  ' if good else 'FAIL'}  {what}: {p[k]}")
print("\nREADY FOR PHASE 5" if ok else "\nNOT READY: fix the FAIL lines above, then run this again.")
sys.exit(0 if ok else 1)
