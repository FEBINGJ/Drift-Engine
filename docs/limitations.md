# Limitations: what this project can and cannot claim

Read this before quoting any number from the project.

## What the results do and do not show

| Claim | Supported? | Evidence |
|---|---|---|
| The pipeline is correct and leak-free | Yes, as far as tests can show | A test changes data after the prediction time and checks the features do not move; 0 of 200 real time points differed (`docs/features.md`); 615 backend tests (`docs/testing.md`) |
| The models predict deterioration or readmission better than chance | Barely | Cross-validated AUROC 0.58 (range 0.47 to 0.70) and 0.59 (range 0.43 to 0.74); both ranges include 0.5 |
| The models beat NEWS2 or MEWS | **No** | NEWS2 0.65 (deterioration) and MEWS 0.66 (readmission) on the same rows; the paired difference includes zero |
| Trend features help | **No reliable benefit** | Paired ranges include zero (`docs/results_part_a.md`) |
| Risk numbers are meaningful for one patient | **No** | Calibrated risks stay near the average rate (deterioration 3% to 7% against 4.4%); the Brier score is no better than predicting the average |
| The High band flags real danger | Weakly | Observed rate 5.6% in High against 3.2% in Low; the gap's range includes zero; 51% of all time points are High |
| The explanations show causes | **No** | They show what the model used. The ranking of inputs changes between refits (rank correlation about 0.5) |
| The system could be used on patients | **No** | No external validation, no prospective study, no regulatory approval |

## Data

- 100 patients from one hospital system; deterioration events come from only 20 patients and readmission events from 15. The effective sample size is closer to the number of patients than the number of rows, because each event shows up in about four consecutive time points.
- The demo dataset has no ward vital signs, so "deterioration" had to be defined inside the ICU (starting invasive ventilation or dying within 24 hours). The literature's definitions (ICU transfer, cardiac arrest, composite outcomes) are different, so published AUROC values are not comparable with ours.
- 12 patients who died in the ICU are excluded from readmission. Patients who die on the ward after the ICU remain as negatives.
- Albumin, troponin and bilirubin were dropped for sparse data; lactate and INR are used only in an ablation.
- Missing values are common (GCS about every 4 hours); tree models handle them, but the cautions on screen exist because missing inputs change the score.

## Methods

- **Selection optimism.** The winner was chosen from the same cross-validation that is reported, so its score is slightly optimistic. The final XGBoost refit's threshold and calibration come from models trained on 80% of the rows.
- **No tuning.** Deliberate, but a tuned model might do slightly better or worse.
- **Calibration is learned from few events**, so the calibration curve itself is uncertain; the readmission curve is not monotone.
- **XGBoost is not bit-for-bit repeatable across computers**; a re-run can move an AUROC by about 0.01.
- **The LSTM** had too little data to learn from and was not better than the tree models.

## Alerts

- Even after rule v2, the alert burden is high: 150 alerts over about 500 stay-days (30 per 100 stay-days) with precision about 5% against a base rate of 4.4%. Catching 80% of events would need alerts on about two thirds of all time points, the same for NEWS2.
- The 6-hour cool-down was chosen from the measured trade-off (fewer alerts, fewer events caught: 43% to 35%), not proved best. A different hospital would choose differently.
- The readmission flag is raised once at discharge; 71% of stays are flagged when the model is set to catch 80% of events. With the F1-best cut-off the app uses, about half of the stored stays (69 of 128 in the stored run) are above it, and only about 16% of them (95% range 7% to 26%) were readmitted, which is the same as the 16.4% of all stays. Flagging every stay would even score a higher F1 (0.28) than the model (0.25). So the app words the flag as "Above cut-off" / "Below cut-off", states the precision on the card, and presents it as a screening signal, not a prediction. Making it more selective (a higher cut-off, or Low/Moderate/High bands for readmission) would flag fewer stays but also miss more real readmissions; only more data would make the flag meaningful.

## Application and security

- **Replay is a simulation.** The "live" feel comes from a clock that moves recorded data forward; nothing is connected to a hospital system.
- **No logout or revocation.** A login token works until it expires (60 minutes); "Sign out" only deletes it from the browser. The token is kept in `sessionStorage` (not an HttpOnly cookie).
- **The login lockout can be abused** to lock a real user out for 15 minutes; there is no per-IP limit.
- **Plain HTTP only.** Any real deployment needs HTTPS in front of the API.
- **Audit log retention.** No rows are deleted and no retention rule exists.
- **Accessibility.** Colour is never the only signal and fields have labels, but the app has not been tested with a screen reader.
- **Bundle size.** The production bundle is one 820 kB file; fine for a prototype.
- **Tests are not proof.** About 615 backend, 98 unit and 28 browser tests pass, but they show the code does what its authors expected, not that the predictions are clinically right (`docs/testing.md`, "what tests do not show").

## What would be needed next

1. A larger dataset (full MIMIC-IV needs credentialed PhysioNet access) with external validation on a second hospital.
2. Ward data, so that deterioration can be defined as in the literature and compared properly.
3. Clinician review of the wording and of which factors to show.
4. Real alert-burden work with clinicians (what rate of alerts is tolerable).
5. HTTPS, token revocation, retention rules and a security review before any use with real patients.
6. A prospective silent trial, then regulatory steps, before any clinical use.
