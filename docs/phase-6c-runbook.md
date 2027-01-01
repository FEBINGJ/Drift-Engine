# Phase 6c runbook: the model in the loop

Goal: each organisation gets **its own learned model** (the autoencoder from Phase 4) inside the scoring loop. It trains by itself
once the uploaded history is long enough, is blended with the Phase 3 drift score, and can be switched off, re-weighted or retrained
by the organisation's admin. Design and limits: `docs/backend.md` ("The model in the loop").

How it behaves, in short:
- Drift score always works from day one (no training). That is the safety net.
- With enough scored history (500 user-days, 10 users, 21 days) the next scoring run trains a model on **that organisation's own data**.
  Until then the run's note says how much is missing.
- Final risk = percentile of `0.3 x drift_risk + 0.7 x model_risk` (weight 0.7 is adjustable per organisation). Both parts are stored
  and shown next to the final risk on every day and alert.
- If anything is wrong with the model, scoring still finishes with the drift score alone and says why.

Nothing new to install: PyTorch is already in your venv from Phase 4. The server adds one table and a few columns to `data/drift.db`
by itself when it starts (migration `0003`); your data stays. Organisations you already have (for example `ws-demo`, `ws-upload`)
get a model at their next scoring run if they have enough history; that run takes a few seconds longer.

## 1. Install the Phase 6c files

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-6c.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pytest
```

Expected from `pytest`: **`276 passed`** (255 before, 21 new: 4 engine, 17 backend) and one or two yellow `httpx` warnings (harmless), about 2 minutes.
The zip adds `engine/models/org_model.py`, `backend/app/services/orgmodel.py`, `backend/app/api/model.py`, migration `0003`,
`backend/tests/test_model_loop.py`, `scripts/phase6c/` and this runbook. It changes `scoring.py`, `main.py`, `config.py`, the models,
the API schemas, `alerts.py`, `users.py`, two test files, `README.md`, `docs/backend.md`, `docs/roadmap.md`, `.env.example`.
It does not touch your `venv`, `data/` or `outputs/`.

## 2. Running order

Two terminals. **Stop the Phase 6b server (Ctrl+C) and start it again**, otherwise it is still running the old code.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| (server) | terminal 2: `cd E:\drift-engine`, `venv\Scripts\Activate.ps1`, `python -m uvicorn backend.app.main:app --port 8000` | Starts the API; adds the model table to your database | `Application startup complete.` |
| 1 | terminal 1: `python scripts/phase6c/step1_model_demo.py` | New organisation `ws-model`: uploads the simulated history in three slices, the model trains by itself, then measures (asks for the platform owner e-mail and password from Phase 6a) | see below |
| 2 | `python scripts/phase6c/step2_phase6c_check.py` | The gate: checks the database the demo left behind and your Phase 5 federated file | Every line `OK`, then `PHASE 6C COMPLETE` |

### What step 1 should print (simulated data; small differences are normal, the training time depends on your computer)

```
0. Organisation 'ws-model' created.
   124,363 simulated events, 60 users, 2026-01-05 to 2026-05-04 (120 days).
   Model settings: enabled True, weight 0.7 ..., needs 500 scored user-days, 10 users, 21 days.  PyTorch available: True
1. Users file: 60 created, 0 updated.
2. Slice A (first 25 days, 26,823 events): saved 26,818 ..., scoring done.
   Model: none yet. Scored history so far: 290 user-days (need 500), 60 users (need 10), 9 days (need 21).
   Run 1 note: model not trained: not enough history yet: 290 scored user-days (need 500); 9 days with scores (need 21)
3. Slice B (days 25 to 62, 36,869 events): saved 36,860 ...
   The scoring run trained the model by itself: v2, scratch start, 1,552 training days + 307 validation days, 60 users,
   data 2026-01-21 to 2026-03-08, 100 epochs, about 2 s, validation error 0.003876.
4. Slice C (the remaining 57 days, 60,671 events): saved 60,658 ...; scored with model v2.
5. Answer key, read only now. Days the model never saw (after 2026-03-08): 2,456 scored user-days, 46 of them attacked.
      model weight 0.0: AUC 0.899  (drift score alone)
      model weight 0.3: AUC 0.921
      model weight 0.5: AUC 0.939
      model weight 0.7: AUC 0.953  (the default)
      model weight 1.0: AUC 0.972  (model alone)
6. Weight set to 0 and scored again: the final risk equals the drift score for every scored day of a user: True; run used model None.
   Weight back to 0.7 and scored again (run 5, model v2).
```

"v2" is correct: version 1 was the attempt after slice A that stopped for lack of history (it is kept in the list, status failed).
Run step 1 again if you like: it finds the model and only repeats the measurement.
The last lines print an admin e-mail and password for `ws-model`: use them at `/docs` (Authorize).

### Things to try in `/docs` (http://127.0.0.1:8000/docs), as the ws-model admin

1. `GET /model`: the model in use, how much history there is against what is needed, the last attempts.
2. `PATCH /model` with `{"weight": 0.5}` then `POST /scoring/run`: the final `risk` changes, `drift_risk` and `model_risk` do not.
3. `PATCH /model` with `{"enabled": false}` then score: no model score at all (the drift score alone); switch it on again.
4. `POST /model/train` (returns at once), then `GET /model` until `training` is false: a new version is in use and the organisation was scored again.
5. `GET /alerts`: each alert has `drift_risk` and `model_risk`; `top_factors` items from the model carry `"source": "model"`.
6. `GET /users/{id}`: the risk series has both parts for every day.
7. Log in as the platform owner and try `GET /model`: refused (403), like alerts and uploads.

## 3. Reading the results honestly

- **These numbers are from simulated data** made by this project: 60 users, 8 attackers, 46 attacked days after the model's
  training period. They show that the model trains, is used and helps *on this simulation*. They are not the accuracy results of the
  project; those come from CERT in Phase 9.
- On this simulation the **model alone (0.972) ranked attacked days better than the blend (0.953), and the blend better than the
  drift score alone (0.899).** The 0.7 default is a compromise: it keeps the explainable drift score in the decision (and as
  the only score until a model exists), at a small cost on this data. It may change after Phase 9; it is one setting per organisation.
- The simulation had the model help from about 10 users and 300 to 500 training user-days upward, and a smaller organisation did worse
  than a larger one. The 500 / 10 / 21 thresholds are deliberately cautious and come from that one dataset.
- The attacked days were never shown to the system (the answer key is read at the end only to measure).
- Day-by-day alerts are still **percentiles inside the organisation**: a quiet organisation still gets its top 2% (see `docs/backend.md`).
- Training runs inside the server process. On this demo it takes about two seconds; a much larger organisation will take longer and
  slow the server a little meanwhile. One server process only.
- For organisations on the `cert` profile the Phase 5 federated model (62 inputs) is used as the starting point when
  `data/processed/federated/federated_global.pt` exists. The gate checks that your file loads and fits. This path is covered by tests
  with a small made-up file; the full federated-versus-local comparison on CERT is Phase 9.

## 4. If something goes wrong

| Message | Meaning | What to do |
|---|---|---|
| `model not trained: PyTorch is not installed ...` | the server's Python has no torch | `python -m pip install torch` in the venv, restart the server |
| `model v1 not used: it was trained for a different feature set` | the organisation's profile changed | wait for the next retraining or `POST /model/train` |
| `model not used (...)` | the stored model could not be read | scoring continued with the drift score; `POST /model/train` makes a new one |
| `The organisation was being scored at that moment` (a failed attempt) | `POST /model/train` raced a scoring run | try again in a minute |
| the demo stops with `no model was trained after slice B` | thresholds were changed in `.env`, or the data differs | read the printed run note and model attempts |

Next: Phase 7, the dashboard (React + TypeScript: login, overview, upload page, alerts, alert detail, user page, settings).
