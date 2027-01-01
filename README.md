# Drift Mining: behaviour drift detection engine

A platform-independent engine that learns each user's normal behaviour, detects abnormal drift early,
and gives an admin explainable alerts. The risk model is trained with **federated learning**, so
organisations never share their logs.

**Status:** Phases 0 to 3 done (foundation, data, features, baseline and drift). Phase 3.5 delivered: a Google Workspace feature
profile, the Reports API adapter and a Workspace simulator, so the engine can score Workspace activity before any live connection.
Follow `docs/phase-3-5-runbook.md` (earlier phases: `phase-1-runbook.md` to `phase-3-runbook.md`; method: `docs/baseline-and-drift.md`;
Workspace mapping and privacy: `docs/workspace-events.md`).
Phase 4 delivered: the centralised models (PyTorch autoencoder, Isolation Forest, XGBoost) on a time-based split; follow `docs/phase-4-runbook.md` (design: `docs/models.md`).
Phase 5 delivered: federated learning (Flower FedAvg over `cert-a/b/c`, local fine-tuning, local-only vs federated vs centralised); follow `docs/phase-5-runbook.md` (design: `docs/federated.md`).
Phase 6a delivered: the backend core (FastAPI, database, two logins, API keys, event and CSV upload, hourly scoring, alerts, Safe/Suspicious/Lock with a signed callback); follow `docs/phase-6a-runbook.md` (design and limits: `docs/backend.md`).
Phase 6b delivered: the upload workflow (file check before saving, saved column mapping, upload history, sample files, optional hashed ids, scoring right after an upload); follow `docs/phase-6b-runbook.md` (what to send: `docs/upload-format-guide.md`).
Phase 6c delivered: each organisation's own autoencoder trains by itself once there is enough history, is blended with the drift score, and can be switched, weighted or retrained from the API; follow `docs/phase-6c-runbook.md` (design: `docs/backend.md`).
Phase 7 delivered (rebuilt on the Drift-proto design): the admin dashboard (React + TypeScript + Tailwind, in `dashboard/`): sign in, overview, alerts and the Safe / Suspicious / Lock decision, users, data sources with a guided upload, reports, settings, audit logs, and a console for the platform owner; follow `docs/phase-7-runbook.md`.
**Next:** Phase 8 (more organisations).

## What it is

Not a mobile app and not just a web app. It is a backend service (the engine) with an admin dashboard on top.
Any client app connects by sending events in one standard format (see `docs/event-schema.md`).

## Layout

```
drift-engine/
├── docs/            problem statement, architecture, event schema, roadmap, Windows notes
├── data/            raw / processed / synthetic  (contents are git-ignored)
├── notebooks/       EDA, feature and drift experiments, evaluation
├── scripts/         check_setup.py, phase1_ready.py, extract_cert_small.py, phase1/, phase2/ and phase3/ (the run orders)
├── simulator/       generates the simulated college dataset (Org 2)
├── engine/          core Python package, NO web code
│   ├── schema/      the common event format (the contract)
│   ├── adapters/    cert, college, csv: turn any source into the common format
│   ├── features/    per-user daily feature builder
│   ├── baseline/    rolling per-user normal
│   ├── drift/       deviation scores, peer-group comparison
│   ├── models/      autoencoder (PyTorch) and baseline models
│   ├── risk/        0 to 100 risk score and contributing factors
│   ├── federated/   Flower client, strategy, simulation, local fine-tuning
│   └── evaluation/  precision, recall, false-alarm rate, detection delay
├── federation/      aggregator (server) and per-organisation configs
├── backend/         FastAPI app: auth, ingest, alerts, users, organisations, scheduler
├── dashboard/       React + TypeScript + Tailwind admin dashboard (Phase 7)
└── frontend/        empty Phase 0 placeholder, no longer used (safe to delete)
```

## The one rule

`engine/` never imports anything from `backend/`. That separation is what keeps the engine independent
of any one app, and it lets us test the engine alone in notebooks.

## Quick start

```
python -m venv venv
venv\Scripts\Activate.ps1          (Mac/Linux/WSL: source venv/bin/activate)
python -m pip install -r requirements.txt
python -m pytest

python scripts/check_setup.py --data data/raw/r4.2
python scripts/phase1/step1_inspect_raw.py        (Phase 1: see docs/phase-1-runbook.md)

docker compose up -d db           (PostgreSQL on port 5433, or use your own PostgreSQL)
python -m uvicorn backend.app.main:app --reload

cd frontend
npm install
npm run dev
```

No `pip install -e .` is needed: the `conftest.py` at the project root makes `engine` and `backend` importable
when you run pytest or the scripts from the project folder. Use `python -m pip`, `python -m pytest` and
`python -m uvicorn` on Windows, because the `.exe` launchers can be blocked by Smart App Control.
PyTorch and SHAP are not in `requirements.txt`; install them with `python -m pip install torch shap` (see `docs/windows-notes.md`).

If Windows blocks PyTorch (Smart App Control), read `docs/windows-notes.md`.

## Data

`data/` is git-ignored. Never commit raw CERT files. Commit code and small outputs only.
Dataset: CMU SEI Insider Threat Test Dataset, release r4.2 (https://doi.org/10.1184/R1/12841247.v1).
