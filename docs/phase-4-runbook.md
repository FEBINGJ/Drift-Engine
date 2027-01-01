# Phase 4 runbook: the centralised models (autoencoder, Isolation Forest, XGBoost)

Goal: train the learned risk model and its two comparison models on the CERT data, **on the past only**, and measure how they
do on the **future**. This is the "centralised" reference: all organisations' data in one place. Phase 5 turns the same
autoencoder into a federated one and Phase 9 compares local-only, federated and centralised.

| Model | Learns from | Role |
|---|---|---|
| Autoencoder (PyTorch) | ordinary days only (no labels) | **main model**: the score is how badly it rebuilds a day; the error per behaviour gives the contributing factors |
| Isolation Forest | ordinary days only (no labels) | unsupervised comparison |
| XGBoost | training-period days that are labelled malicious | supervised reference (real deployments rarely have labels); it never sees validation or test days |
| Phase 3 engine, fixed rules | nothing learned | what we must beat |

Each learned model is trained on two inputs: **raw** (the day's behaviour numbers) and **personal** (the Phase 3 deviation from
the user's own baseline, after the peer check). Details and reasons: `docs/models.md`.

**Prerequisite (done on your laptop):** PyTorch, scikit-learn and XGBoost import. Step 0 re-checks it.

## 1. Install the Phase 4 files

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-4.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pytest
```

Expected: `117 passed` (95 before, 22 new) and the same one yellow `httpx` warning. The zip adds `engine/models/`,
`engine/tests/test_models.py`, `scripts/phase4/` and two docs, and changes `README.md`, `docs/roadmap.md` and
`docs/windows-notes.md`. It does not touch your `venv`, `data/` or `outputs/`.

## 2. Running order

Run from `E:\drift-engine` with the venv active.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| 0 | `python scripts/phase4/step0_check_env.py` | Checks PyTorch, scikit-learn, XGBoost and your Phase 2 files | Five `OK` lines, then `READY FOR PHASE 4`. |
| 1 | `python scripts/phase4/step1_prepare.py` | Builds both inputs for every scored user-day, adds the Phase 3 and fixed-rule scores, and splits the calendar: the first 60% of the distinct dates is the past (train, then a validation slice of its last 15%), the last 40% is the future (test) | Scored user-days; `raw 31 columns, personal 62 columns`; a table with three rows (train, val, test) in calendar order showing the dates, user-days, and malicious days per part; how many insiders reach the test period. Takes under a minute. |
| 2 | `python scripts/phase4/step2_train.py` | Trains the autoencoder and Isolation Forest on both inputs, and XGBoost where the training period has labelled days | For each input: an epoch log for the autoencoder (error falling; it either stops early or runs to the 100-epoch limit, both are fine), isolation forest and xgboost lines. XGBoost may say `SKIPPED` if no insider's window starts before the test period: that is expected, not an error. A few minutes on a laptop CPU. |
| 3 | `python scripts/phase4/step3_evaluate.py` | Judges every detector on the test days only: day AUC, insiders caught, delay, false alerts at 2% and 0.5% alert budgets; three charts; the autoencoder's explanation for each insider's most unusual day | A line `Personal-deviation input shown to the models: sqrt` (it says `none` only after the comparison run: never mix the two in one report), two tables (one row per detector), the "why was it flagged" lines, and files in `outputs/phase4/`. |
| 4 | `python scripts/phase4/step4_phase4_check.py` | The gate | Every line `PASS`, some `day AUC` information lines, then `PHASE 4 COMPLETE`. |

Options: `--epochs 100`, `--seed 7`, `--test-frac 0.4`, `--val-frac 0.15`, `--personal-transform sqrt|none` (step 1),
`--no-xgboost` (step 2), `--budget 0.02` (step 3). To try the models on the simulated Google Workspace data from Phase 3.5, add
`--profile workspace` to every step (about a minute in total).

### What the numbers should look like

**I cannot predict your CERT numbers**: this sandbox has no copy of the real data. Please run steps 1 to 4 and paste the
tables from steps 1 and 3 back to me. On the simulated Workspace data (`--profile workspace`, 200 users, 20 attacked accounts, attacks at half size) the same code gave
this at a 2% alert budget on the test days. These show the pipeline works, not real accuracy:

| Detector | Day AUC | Insiders caught | Malicious days alerted | False alert days / normal user / 30 days |
|---|---|---|---|---|
| Fixed rules | 0.80 | 20 / 20 | 61% | 0.71 |
| Phase 3 engine | 0.89 | 19 / 20 | 58% | 0.27 |
| Autoencoder, personal input | 0.98 | 20 / 20 | 71% | 0.10 |
| Autoencoder, raw input | 0.80 | 20 / 20 | 62% | 0.47 |
| Isolation Forest, personal input | 0.97 | 20 / 20 | 74% | 0.16 |
| Isolation Forest, raw input | 0.79 | 20 / 20 | 56% | 0.49 |

(Day AUC is very high for both personal models, but the autoencoder's average precision was lower than the Isolation Forest's,
0.34 against 0.58: it ranks the whole set well but puts fewer malicious days at the very top. That is the kind of detail the
CERT table will show too.)

The pattern worth checking on your CERT run: **do the "personal" rows beat the "raw" rows?** On the simulated data they do,
because the personal input knows each user's own normal. If on CERT a model does better on raw, that is a finding too (it
usually means the insiders' behaviour is extreme in absolute terms), and goes in the report either way.

## 3. How to read the results

- **The test period is the future.** Nothing in it is used to fit a model, a scaler or a rule limit. Only insiders whose
  malicious window reaches the test period count. For them, "delay" is counted from the first malicious day **inside** the test
  period.
- **XGBoost is not a fair opponent.** It is told which training days were malicious (at least 10 are needed, otherwise it is
  skipped, which is realistic: you do not get labels in advance). An insider whose window began in the training period is one it
  has already seen, so its test numbers do not show how it would do on a NEW insider.
- **Alert budget.** 2% means the 2% most unusual test days alert. The budget is a share of the test period's own days, so it is a
  way to compare detectors at equal alert volume, not a threshold you could set in advance (a deployed system would fix the
  threshold from the past). The last column, `real alert rate`, shows how many days really alerted; a `*` means a detector
  gave many days the same score and so alerted more than the budget, which flatters its catch rate.
- **"Caught" is generous.** An insider counts as caught if any day of the window alerts. Look also at `malicious days alerted`.
  Delay is counted from the first malicious day inside the test period, not from the true start of the attack, so an insider
  already active before the cutoff shows a small delay.
- **Autoencoder explanations.** `outputs/phase4/autoencoder_explanations.csv` has, for each insider, the families that
  contributed most to the autoencoder's score on their most unusual day, with each family's share of the error. Only behaviour that was higher than the model expected counts as a contributing factor. Compare them with
  the Phase 3 explanations: the two should usually name the same behaviours.
- **Small numbers.** With a handful of insiders, one more or one fewer caught is within noise. Look at day AUC, average precision
  and the operating curve (`2_operating_curve.png`) rather than one number.

## 4. Choices made (and why they are worth a line in the report)

- **Time split, not random.** A random split lets the model see days after the ones it is tested on.
- **The `sqrt` on the personal input.** Most personal deviations are near 0. On a plain 0-to-1 scale the autoencoder's error was
  already tiny after two epochs and it stopped learning (it stopped at epoch 2). A square root spreads the small values out; the
  network then trains for many epochs. This was chosen on the **simulated** data, with the labels visible, so it is a mild
  form of tuning on the test. Step 1 has `--personal-transform none` so you can run both on CERT and report the difference
  honestly.
- **Fixed-rule limits are fitted on the training period only**, like every learned model.
- **The raw input is standardised with training-period numbers only.** The gate re-computes them to prove it.
- **XGBoost uses fixed 300 trees.** Early stopping on the few validation labels stopped it after one tree.
- **Training includes whoever was a malicious insider during the training period** (unsupervised models cannot know). That is
  how a real deployment looks, too.

## 5. Known limits

- **A sustained change becomes the new normal** for the personal input after about 90 active days (as in Phase 3). Insiders who
  change slowly and for a long time can slip under the personal models; the raw input does not forget. The gate does not
  test this; the CERT table will show it if it matters.
- **The autoencoder's score is relative**, not a probability. Phase 7 converts it to 0 to 100 the same way Phase 3 does
  (percentile within the organisation).
- **Federated training uses the personal input**, which is on one scale for every organisation. The raw input needs a scaler fitted
  on each organisation's own data, which would not be consistent across organisations. (`docs/models.md`)
- **Flower on Python 3.14 is not confirmed.** It is checked at the start of Phase 5.

## 6. If something fails

Copy the whole output, including the line that starts with `STOP:` or the traceback, and send it to Claude. Likely causes: an
earlier step not run (each step names the one before it), or PyTorch not importing (run step 0).

## 7. What is next

Phase 5: federated learning with Flower. Each organisation (`cert-a`, `cert-b`, `cert-c`) trains the same autoencoder on its own
data and shares only weights; then local-only vs federated vs centralised are compared on the same test days.
