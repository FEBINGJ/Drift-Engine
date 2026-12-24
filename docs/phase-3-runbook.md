# Phase 3 runbook: Baseline and drift

Goal: learn each user's personal normal, measure how far each day deviates from it (suddenly and slowly), compare the user with
their peers, and produce a 0 to 100 risk score with the contributing factors. Then measure how well that catches the CERT
insiders compared with fixed rules, and show why the peer check matters.

The method is explained in `docs/baseline-and-drift.md`.

Phase 3 needs only pandas, NumPy and matplotlib. Nothing that Smart App Control blocks, and no downloads. The scikit-learn and
PyTorch decision is not needed until Phase 4. Phase 2 must be complete first.

## 1. Install the Phase 3 files

The zip holds only new and changed files. It does not touch your `venv`, `data/`, `outputs/` or `.git`.

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-3.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pytest
```

Expected: `57 passed` (40 from Phases 0 to 2, 17 new for Phase 3) and the same one yellow `httpx` warning.

## 2. Running order

Run from `E:\drift-engine` with the venv active.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| 1 | `python scripts/phase3/step1_score_users.py` | Scores every active user-day from the Phase 2 feature table. Labels are not read. | Under a minute. Prints about 120,000 to 140,000 active user-days of which about 90% to 95% are scored (the rest is the 14-day warm-up), the number of days at risk 99 or more (about 1% of scored days, by construction), and a table of the 8 highest-risk days with the main factor, for example `offhours_device_connect 5.0 vs 0.1`. Writes `data/processed/scores/`. |
| 2 | `python scripts/phase3/step2_evaluate.py` | Compares four detectors at the same 2% alert budget and writes charts | A table with one row per detector: day AUC, insiders caught, median delay in days, false alert days per normal user per 30 days. Writes `outputs/phase3/` (4 charts, `detector_comparison.csv`, `insider_detail.csv`, `eval_report.md`). |
| 3 | `python scripts/phase3/step3_peer_experiment.py` | The exam-week experiment: shifts a whole peer group's behaviour for 7 days and scores it with and without the peer check | Two rows. Without the peer check the shifted days alert at a rate far above 5% (often most of them). With the peer check the rate stays near or below 5%. Users outside the group stay near 5%. Writes `5_peer_experiment.png`. |
| 4 | `python scripts/phase3/step4_phase3_check.py` | The gate, including a re-score with the future removed to prove there is no look-ahead | Every line `[PASS]`, then `[INFO]` lines with the headline results, then `PHASE 3 COMPLETE`. A minute or less. |

## 3. How to read the results

I could only test on mock data, so I cannot tell you in advance what your real numbers are. Whatever they are, they are a valid
finding for the report. What to look at:

- **Step 2 table.** The point of the project is the comparison. Look for the full engine catching as many or more insiders than
  the fixed rules at a similar or lower false-alert rate. If it does not on some scenario, that is useful: Phase 4 adds the learned
  model, and `insider_detail.csv` shows which insiders were missed and what they did.
- **`1_roc.png`.** Curves above the dashed diagonal are better than guessing. The higher and further left, the better.
- **`2_operating_curve.png`.** Catch rate against alert fatigue. A curve that is higher at the same x is better.
- **`3_detection_delay.png`.** How quickly insiders are alerted after their malicious window starts. Steeper is better.
- **`4_example_insiders.png`.** The risk line of the four insiders with the highest peak. The red band is their window.
  Risk is a percentile: ordinary days wander anywhere below about 90, and only the days near 99 and above are alerts.
- **`insider_detail.csv`.** One row per insider: peak risk in the window, whether and when they were alerted, which signal
  (spike or drift) and the factors on the peak day. This is the file to read to see whether the explanations make sense.
- **`5_peer_experiment.png`.** Grey bars: the group's alert rate on untouched data. Red bars: after the group-wide shift.
  The red bar without the peer check should be far above the dashed 5% line, and the one with it close to the line.

## 4. Things to know

- **Percentile risk.** Risk 99 means more unusual than 99% of the days. About 1% of days always score 99 or more. The dashboard
  will show bands, not just the number.
- **Warm-up.** Users are scored only after 14 active days. Insiders whose window starts earlier cannot be scored there.
  Step 2 says how many insiders could be evaluated.
- **Drift fades.** A change that lasts longer than the 90-day reference becomes the new normal by design.
- **Peer groups** are departments. A group smaller than 5 active members that day falls back to the whole organisation.
- **Settings** can be changed with options on step 1, for example `--short-window 21 --min-short 10`. Rerun steps 2 to 4 afterwards.
- Do not read the mock-data results in `docs/` or in my messages as evidence of real performance. The mock insiders are blatant.

## 5. Files added or changed in Phase 3

| Path | What |
|---|---|
| `engine/baseline/profile.py` | Rolling baselines, spike and drift deviations (fast cumulative-sum windows, no look-ahead) |
| `engine/drift/scoring.py` | Peer check, direction rules, family grouping, 0 to 100 risk, contributing factors |
| `engine/drift/rules.py` | The fixed-rules comparison detector |
| `engine/evaluation/metrics.py` | AUC, average precision, ROC curve, alert-budget evaluation (NumPy only) |
| `engine/tests/test_drift.py` | 17 tests |
| `engine/tests/mock_cert.py` | Mock insiders now spread over different days |
| `scripts/phase3/` | `_common.py` and the four steps |
| `docs/baseline-and-drift.md`, `phase-3-runbook.md`, `phase-2-runbook.md`, `windows-notes.md`, `roadmap.md`, `README.md` | Documentation |

## 6. Git

```
git add .
git commit -m "Phase 3: personal baselines, drift scoring, peer check, evaluation"
```

## 7. Done means

`step4_phase3_check.py` prints `PHASE 3 COMPLETE`. Then say **Start Phase 4**: the learned risk model (PyTorch autoencoder)
with Isolation Forest and XGBoost as comparison baselines, trained centrally first.

**Phase 4 needs a decision from you** because PyTorch and parts of scikit-learn are blocked by Smart App Control on your laptop.
I will lay out the options (WSL2 again, turning Smart App Control off, or running the model code in a Docker container or in a
free cloud notebook) with their trade-offs before starting, so you can pick.
