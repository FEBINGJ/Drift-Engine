# Phase 5 runbook: federated learning (Flower)

Goal: train the Phase 4 autoencoder **without pooling the organisations' data**. Each organisation (`cert-a`, `cert-b`,
`cert-c`) trains on its own days; only model weights travel; a server averages them (FedAvg, Flower's own strategy); each
organisation may then fine-tune the result. We then compare four ways of training the same model on the same test days:

| Regime | Where the weights were trained | Role |
|---|---|---|
| Local-only | each organisation alone | what you get without federation |
| Federated | all organisations, by FedAvg, no data shared | the proposed method |
| Federated + local fine-tuning | federated, then a few epochs on the organisation's own days | personalised version |
| Centralised | everybody's data pooled (Phase 4's autoencoder) | the reference: privacy given up |

All use the Phase 4 "personal deviation" input and the Phase 4 time split, so the numbers are comparable with Phase 4.
Design and honest limits: `docs/federated.md`.

**Prerequisites (on your laptop):** Phase 4 finished (steps 1 and 2 at least) and Flower installed:

```
python -m pip install flwr==1.32.1
```

pip can resolve Flower 1.32.1 and every package it needs to Windows wheels for Python 3.14 (checked from the sandbox with `pip download --python-version 3.14 --platform win_amd64`; step 0 confirms it on your machine). Please install **this version**: the
newest Flower needs newer FastAPI / cryptography versions than this project uses and has a different API.

## 1. Install the Phase 5 files

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-5.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pip install flwr==1.32.1
python -m pytest
```

Expected: `134 passed` (117 before, 17 new) and the same one yellow `httpx` warning. The zip adds `engine/federated/`,
`scripts/phase5/`, `engine/tests/test_federated.py` and two docs, and changes `requirements.txt`, `pyproject.toml`, `README.md`,
`docs/roadmap.md`, `docs/windows-notes.md` and `engine/evaluation/metrics.py` (one new optional argument, `threshold`; Phase 3
and 4 results are unchanged). It does not touch your `venv`, `data/` or `outputs/`.

## 2. Running order

Run from `E:\drift-engine` with the venv active.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| 0 | `python scripts/phase5/step0_check_env.py` | Checks Flower, PyTorch, a tiny two-organisation federated round, and the Phase 4 files | Six `OK` lines, then `READY FOR PHASE 5`. |
| 1 | `python scripts/phase5/step1_federated_train.py` | Trains local-only models, then 30 federated rounds (2 local epochs each) with Flower FedAvg, then local fine-tuning. Sets each organisation's alert threshold from its own validation days | A line `Phase 4 input: personal deviations, transform 'sqrt'` and **no WARNING line** (a warning means Phase 4 is in the `none` comparison state or the federated model did not learn: fix it before reading any table); a size line per organisation; local-only epoch counts; a round table where the **validation error falls** and the kept round is marked; `exchanged: ... MB down ... MB up`; "Every model message is 34,766 weights (139 KB)" (with the default model); a fine-tuning verdict per organisation; a line comparing the training budgets of the regimes. About 1 to 5 minutes. |
| 2 | `python scripts/phase5/step2_compare.py` | Compares the four regimes on the same test days; per-organisation results; three charts | Three tables (2% budget, 0.5% budget, deployable thresholds), a per-organisation AUC table, MB exchanged per organisation, files in `outputs/phase5/`. |
| 3 | `python scripts/phase5/step3_phase5_check.py` | The gate | Every line `PASS`, then `PHASE 5 COMPLETE`. The gate also fails if the federated validation error fell by less than 5%, or if Phase 4 is not in its default (`sqrt`) state. |

Options for step 1: `--rounds 30`, `--local-epochs 2`, `--finetune-epochs 10`, `--alert-rate 0.02`, `--seed 7`.

### What the numbers should look like

**I cannot predict your CERT numbers**: this sandbox has no copy of the real data. Please run steps 1 to 3 and paste the tables
from steps 1 and 2 back to me. On synthetic data with three organisations of 50 users each (9 insiders in total, attacks that
last 100+ days, so not a realistic test of accuracy) the pipeline gave day AUCs of 0.62 (local-only), 0.61 (federated), 0.62
(federated + fine-tuned) and 0.63 (centralised), all catching 8 or 9 of the 9 insiders at a 2% budget. That is the expected
shape on organisations drawn from the same company: **federated is close to centralised and no worse than local-only**, and
the differences are within noise when there are only a handful of insiders. A clear federated advantage appears when
organisations are small or behave differently (see "non-IID" in `docs/federated.md`).

The numbers that **must** look the same on your machine, regardless of accuracy:

- the validation error in the round table falls (round 1 to the kept round);
- every training message is one set of 34,766 weights (139,064 bytes), once up and once down per organisation per round (with the default model);
- total upload = rounds × organisations × 139,064 bytes (30 × 3 = 12.5 MB with the defaults) whatever the number of days;
- the gate says `PHASE 5 COMPLETE`.

## 3. How to read the results

- **Same test days, same model, same input.** Only where the weights were trained differs.
- **Equal budget view.** Scores of different models are not on the same scale, so each organisation's test days are turned into a
  percentile within that organisation, pooled, and the top 2% (or 0.5%) alert. This is the same "risk within my organisation"
  idea as Phase 3.
- **Deployable view.** Each organisation sets its threshold from its **own validation days** (the score 2% of them exceeded) before
  the test period and uses it unchanged. The alert rate that comes out is whatever it is, often not exactly 2%; look at the
  `alert rate` column. This is the number closest to a real deployment. (Its day AUC and AP are computed on score divided by
  threshold, so they can differ slightly from the equal-budget rows.)
- **"Caught" is generous** (one alert anywhere in the insider's window counts) and delay is counted from the first malicious day
  inside the test period. Look at day AUC, average precision and the false-alert column too.
- **Per-organisation table.** An organisation with no malicious day in the test period has no AUC (blank).
- **What the guard checks.** Every message between server and organisation is checked in code: only float32 weight arrays of the
  model's exact shapes (no extra bytes in their encoding) and the finite numbers `num-examples`, `train_loss`, `eval_loss` may
  travel, and the server's config may only hold `server-round` and `local-epochs`. Anything else stops the run with
  `PrivacyViolation`. It is a check of the code path, not a proof that weights cannot leak information. `data/processed/federated/communication_log.csv` records every message.

## 4. Choices made

- **Flower's real FedAvg, an in-process network.** Flower's strategy, message and record types do the training rounds. Flower's own
  simulator needs Ray, so the network is replaced by a small `LocalGrid`. It cannot show network failures. The organisations'
  code (`OrgClient`) is written as Flower message handlers, so it can later run behind a real Flower SuperNode.
- **The personal input is federated, the raw input is not.** The personal deviations are on one scale (0 to 1) in every organisation;
  the raw input needs a scaler fitted on each organisation's own data, which would differ between organisations.
- **All organisations take part in every round** (3 to 5 organisations; no sampling).
- **Best round by validation error.** The kept global model is the round with the lowest validation error, averaged over
  organisations (weighted by days). Validation days come before the test period.
- **Fine-tuning is used only if it lowers the organisation's own validation error**, otherwise the global model is kept. (The same
  validation days also stop the fine-tuning early, so this check is mildly optimistic; on test days fine-tuning sometimes helps and
  sometimes does not.)
- **Training budgets differ.** Each regime stops on its own validation days (local-only and centralised: early stopping; federated: a fixed
  number of rounds, best round kept; fine-tuning: up to 10 extra epochs). Step 1 prints the budgets side by side.
- **Every organisation needs validation days** (at least 20): they pick the best round, stop training early and set the
  threshold. Step 1 stops with a message if one has fewer.

## 5. Known limits

- The three organisations are slices of one company. Real federations differ more. Phase 1 can deal users into organisations by
  department instead of at random (`cert_slice.select_users(..., split="department")`), a harder, non-IID case; ask if you want
  that rerun through Phases 1 to 5 for the report.
- No privacy attack is evaluated. Weights alone can still leak a little about the data; differential privacy or secure aggregation
  would address that and are listed as future work.
- A federated run is slower than a centralised one on one machine (30 rounds of three trainings).
- Flower 1.32.1 is pinned. A different version may need code changes.

## 6. If something fails

Copy the whole output, including the line that starts with `STOP:` or the traceback, and send it to Claude. Likely causes: Phase 4
step 2 not run (the error names the missing file), Flower missing (`python -m pip install flwr==1.32.1`), or Phase 4
results changed after Phase 5 step 1 ran (the check says so; run Phase 5 step 1 again).

## 7. What is next

Phase 6a: the backend (API, upload, database, authentication, scheduler, lock callback), using the models and the federated
model trained here. Phase 6b then connects a real Google Workspace domain.


## Troubleshooting: all four regimes give the same numbers

If step 2 prints identical day AUC for local-only, federated, fine-tuned and centralised, and step 1 showed a validation error that never moved, the autoencoder did not learn. On the CERT data this happened when Phase 4 had been left in the `--personal-transform none` comparison state (on that input the autoencoder stops at epoch 2, so every regime scores about the same as the raw deviations). Restore Phase 4 (`python scripts/phase4/step1_prepare.py`, then `step2_train.py`, then `step3_evaluate.py`), then run Phase 5 steps 1 to 3 again. Phase 5 now prints the transform and warns about this.
