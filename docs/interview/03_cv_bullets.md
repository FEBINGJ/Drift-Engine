# CV bullets and project description (honest versions)

Rule: every number below is in a file in this project. Do not write "improved accuracy by X%" or "predicts ICU deterioration with high accuracy"; the project did not show that, and an interviewer who reads the report will see it.

## Project entry (use 3 to 4 bullets)

**AI-Based Clinical Risk Prediction System (final-year project)** | Python, scikit-learn, XGBoost, SHAP, FastAPI, PostgreSQL, React, TypeScript

- Built an end-to-end ICU decision-support prototype predicting 24-hour clinical deterioration and 30-day readmission from MIMIC-IV demo data (100 patients, 140 ICU stays), from label definition to a working dashboard.
- Engineered leakage-controlled snapshot and trend features and benchmarked XGBoost, Random Forest and LSTM against NEWS2/MEWS using repeated patient-grouped cross-validation with bootstrap confidence intervals; reported that no model clearly beat the bedside scores (AUROC about 0.58 against 0.65).
- Measured alert burden and designed an alert rule with a 6-hour cool-down, cutting alerts from 187 to 150 on the demo stays while quantifying the loss in events caught (43% to 35%).
- Developed a FastAPI and PostgreSQL backend (JWT, role-based access, login lockout, audit log) and a React and TypeScript dashboard with SHAP explanations, calibrated risk and a replay simulation; verified with 615 backend, 98 unit and 28 browser tests.

## One-line versions

| Where | Text |
|---|---|
| Short CV line | "End-to-end ICU risk-prediction prototype (XGBoost, SHAP, FastAPI, PostgreSQL, React/TypeScript) with honest, patient-level evaluation against NEWS2/MEWS." |
| LinkedIn headline of the project | "Clinical risk prediction: from raw EHR tables to a tested, secured dashboard" |
| GitHub description | "Research prototype: ICU deterioration and readmission prediction with SHAP explanations, calibrated risk, alert-burden analysis, FastAPI + React. Not for clinical use." |

## Skills you can honestly claim from this project

| Skill | Evidence in the project |
|---|---|
| Python, pandas, scikit-learn, XGBoost | `ml/` |
| Model validation | grouped repeated cross-validation, paired bootstrap, shuffled labels (`ml/evaluation/`) |
| Calibration and explainability | `ml/evaluation/calibrated.py`, `ml/explain/` |
| REST API design | `docs/api_contract.md`, `backend/app/api/` |
| PostgreSQL, SQLAlchemy 2, Alembic | `backend/app/db/`, `alembic/`, `docs/database.md` |
| Authentication and security basics | bcrypt, JWT, lockout, audit log, `docs/security.md` |
| React, TypeScript, TanStack Query | `frontend/src/` |
| Testing | pytest, Vitest, Playwright, `scripts/check_all.py`, `docs/testing.md` |
| Technical writing | `docs/`, the final report |

## What not to claim

- "Accurate", "high-performing" or "clinically validated". The models are near chance.
- "Better than NEWS2". The data show no difference either way.
- "Real-time". The replay is a simulation from recorded data.
- "Deployed". It runs on a laptop and is not hardened for real patient data.
- "Used an LSTM in the system". The LSTM was an offline experiment and did not win.
