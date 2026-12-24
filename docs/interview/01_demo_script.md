# 5-minute demo script

Goal: show a working, honest system, not a miracle model. Say the weak result yourself before anyone asks; it is your strongest point.

## Before you start (2 minutes, off camera)

1. Backend running (`uvicorn backend.app.main:app --reload`), frontend running (`npm run dev` in `frontend\`).
2. Sign in once as the administrator and press **Reset** on the dashboard so the replay is at step 0. Sign out.
3. Have the passwords from your `.env` ready to type (never show `.env` on screen).
4. Have `docs/architecture.png` and `reports/figures/part_c_comparison.png` open in another tab.
5. Close notifications. Browser zoom 100%.

## The script

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the architecture picture | "This is an end-to-end clinical risk prediction prototype built on the public MIMIC-IV demo: 100 ICU patients. Offline machine learning, a FastAPI and PostgreSQL backend, and a React dashboard. It predicts two things: deterioration in the next 24 hours, and ICU readmission within 30 days." |
| 0:30 | Show `part_c_comparison.png` | "Before the demo, the honest result. I compared XGBoost, Random Forest and an LSTM against the hospital scores NEWS2 and MEWS with patient-level cross-validation. Every model is around 0.58 AUROC, and none can be separated from NEWS2 or from each other. With 20 patients with events, that is what the data allows. So I built the product to be honest about it." |
| 1:00 | Sign in as the **administrator**; dashboard | "Admin account. The dashboard shows who is in the ICU, how many are in the High band, open alerts. This is a replay: recorded stays moving forward in six-hour steps so it behaves like a live ward." |
| 1:20 | Press **Advance** twice, then **Play** at 3 s; point at toasts and tiles | "Each step is an ordinary audited API call. New predictions arrive, and alerts are raised by one rule: one alert per High episode, re-armed after six hours out of High." Press **Pause**. |
| 2:00 | Open the top patient from "Highest-risk patients"; Overview tab | "Risk, band, and next to it NEWS2 and MEWS, because they did at least as well. Charts of the last 48 hours." |
| 2:30 | **Risk** tab | "Calibrated risk, and under it the band with how often the event really happened in that band: 5.6% in High against 3.2% in Low. The gap is small and I say so. The factors are SHAP: direction and relative size, never percentage points. At the bottom, the model's cross-validated AUROC with its range." |
| 3:15 | Open the earlier-prediction drop-down | "Every earlier prediction can be opened and explained." |
| 3:30 | **Alerts** page; acknowledge one | "Acknowledged by me, written to the audit log. Without the cool-down, one patient got 10 alerts; I measured the trade-off: 187 alerts down to 150, at the cost of catching 35% of events instead of 43%." |
| 4:00 | Sign out; sign in as the **clinician**; **Add patient** (fill 4 steps quickly with a prepared set of values) | "A clinician can add a patient and record vitals; the same model scores them and the same alert rule applies. Forms use the server's own limits, so a value the form accepts is a value the server accepts." |
| 4:40 | Sign in as admin again; **Settings, Audit log** | "Who looked at what and when. A successful patient view is recorded once per 15 minutes per user and record, otherwise one page produced five rows. Failed logins and writes are never merged." |
| 5:00 | Stop | "615 backend, 98 unit and 28 browser tests, and one command, `check_all.py`, runs them. It is a research prototype, not for clinical use, and the report lists exactly what it cannot claim." |

## If something goes wrong

| Problem | Do this |
|---|---|
| Backend not reachable | Say "the backend isn't running" and start it; do not improvise around it. Fallback: show `docs/user_guide.md` and the architecture picture |
| Login fails | Wait; after 5 wrong passwords the name is locked for 15 minutes. Use the other account |
| Replay stuck at the end | Admin presses **Reset** |
| Asked "can I see the code?" | `backend/app/services/alert_rules.py`, `ml/evaluation/part_c.py`, `frontend/src/api/client.ts` |
