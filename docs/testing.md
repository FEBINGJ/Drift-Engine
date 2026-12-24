# Testing evidence (Phase 10)

Last full run: 2026-12-09, on a **clean-room copy** of the project (a new folder without `node_modules`, `.env` or caches, a new PostgreSQL database, `npm ci`, a fresh seed). Everything below passed on that copy.

## One command

```powershell
python scripts/check_all.py            # whole-system check, backend tests, frontend typecheck, frontend unit tests
python scripts/check_all.py --e2e      # and the browser tests (backend on :8000 and `npx vite preview --port 4173` must be running)
```

## What was run and what it showed

| Layer | Command | Result | What it proves |
|---|---|---|---|
| Seed and data | `python -m backend.app.seed.verify` | 20 of 20 checks | 100 patients and 140 stays loaded; every replay position inside its stay; features rebuilt from the database equal the training tables; one stored prediction per time point; alerts equal the High episodes counted a second way |
| Prediction service and reading endpoints | `python -m backend.app.seed.verify_part_e` | 7 of 7 | the live service gives the same score as the stored model for sampled stays and times; the replay never shows data from after the replay clock |
| Writing endpoints and replay | `python -m backend.app.seed.verify_part_f` | 19 of 19 (rolled back) | add patient, measure, discharge with the real model; refusals save nothing; acknowledge once, second time 409; clinician cannot advance; advance / reset restore every clock |
| Whole backend | `python -m backend.app.seed.verify_all` | 6 of 6 steps | the three above plus "alerts are what the current rule gives" and "frontend contract files match the backend" |
| Backend tests | `python -m pytest tests -q` | **615 passed**, 1 module skipped | see the table below. The skipped module is `tests/test_lstm.py`, which needs PyTorch (it runs on a computer where PyTorch loads: about 624 tests there) |
| Frontend typecheck | `npx tsc -b` | no errors | the TypeScript is consistent with the backend-generated types |
| Frontend unit and component tests | `npx vitest run` | **98 passed** (10 files) | formatting, error mapping, form validation, URL filter state, modal behaviour, the auto-play timing rules |
| Browser tests | `npx playwright test` | **28 passed, 0 skipped** | real browser, built app, real backend and database: sign-in, wrong password, dashboard numbers equal the API, filters in the address, patient pages and tabs, an earlier prediction opened and explained, notes, add / measure / discharge, alerts and acknowledgement, role limits, audit log, replay advance, auto-play and reset |

### Backend tests by area

| Area | Tests | Files |
|---|---|---|
| Data, labels, features, leakage | 24 | `test_labels`, `test_features`, `test_readmission_sequences` |
| Models and evaluation | 41 | `test_part_a_models`, `test_part_c`, `test_evaluation`, `test_cv_predictions`, `test_explaines` |
| Database | 34 | `test_db_models` |
| Seeding, alert rule v2, alert rebuild | 31 | `test_seed`, `test_alert_rules`, `test_rebuild_alerts` |
| Login, roles, lockout, audit | 42 | `test_auth` |
| Prediction service | 29 | `test_prediction_service`, `test_part_f_real_model` |
| Reading endpoints | 105 | `test_reading_api` |
| Writing endpoints, alerts, notes, replay | 264 | `test_part_f_api` |
| Contract between backend and frontend | 6 | `test_frontend_contract` |
| Import hygiene (no ML libraries needed) | 34 | `test_seed_imports` |
| Readmission cut-off note | 4 | `test_flag_note` |
| Health | 1 | `test_health` |

(The count per file is the number pytest collects, parametrised cases included.)

## Kinds of defect the tests were written to catch

- **Leakage:** the feature tests change data after the prediction time and require the features not to change; the replay endpoints are tested to never return data after the replay clock.
- **Patient-level splitting:** the cross-validation tests check that no patient appears in two folds.
- **Contract drift:** `openapi.json` and the generated TypeScript types are compared with the running backend (`test_frontend_contract`, `npm run check:api`, `export_frontend_contract --check`).
- **Security rules:** wrong password and lockout, token expiry, role limits (a clinician cannot advance the replay), the audit log writes what it should and never a password.
- **Silent data changes:** every refused request (409, 422) is tested to save nothing except an audit row.
- **Rule agreement:** the alert rule for one new prediction gives the same answer as the rule for the whole list, for all 729 band sequences of length 6.

## What the tests do **not** show (read this before quoting numbers)

- **The models are not clinically validated.** Passing tests means the pipeline does what it is specified to do, not that the predictions are good. Cross-validated AUROC is about 0.58 (deterioration) and 0.59 (readmission), not clearly better than NEWS2 / MEWS, on 100 patients, internally validated only (`docs/model_card.md`).
- **Demo data only.** All tests run on the MIMIC-IV demo (100 patients). Nothing was tested on a second dataset.
- **No load or performance tests.** The app was only run by one or two users at once.
- **No penetration test and no automated accessibility audit.** Security is covered by the rules above and `docs/security.md`; screens use words as well as colour, but this was not checked with a tool.
- **One browser engine.** The browser tests run in Chromium only.
- **The browser tests write to the database.** They add a few test patients, notes and one acknowledged alert, and the auto-play / earlier-prediction tests move the replay clock and put it back. `verify` looks at the 140 dataset stays only, so this does not disturb it. `run_all --reset` rebuilds the dataset stays but keeps patients added through the app; to remove the test patients too, create the database again (`docs/database.md`) and seed it again (`docs/seeding.md`).
- **LSTM tests need PyTorch.** On a computer where PyTorch is blocked (for example by Windows application control) the LSTM test file is skipped and the rest runs.

## Problems found during the final run, and what was done

| Found | Fix |
|---|---|
| `test_demo_settings_default_to_empty_passwords…` failed when the shell had `DEMO_*_PASSWORD` exported (for example after loading `.env` into the shell) | the test now removes those variables itself |
| the browser test "an earlier prediction can be opened and explained" skipped itself at replay step 0 (every stay has one prediction then), so it never ran in a fresh database | it now moves the replay two steps as the administrator when it needs to, and resets it afterwards |
| `npx playwright test` run from the project root instead of `frontend\` tried to download a second Playwright and to run the Vitest files | `frontend/README.md` now says to run it inside `frontend\`, and shows the symptom |
