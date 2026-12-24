# Interview questions and answers

How to use this: read the answer, then say it in your own words. Each answer ends with **Show:** where in the project you can point, so you can back it up. Where the honest answer is "I don't know" or "it didn't work", the answer says so; interviewers trust that more than a polished claim.

Numbers to know cold: 100 patients; 140 ICU stays; deterioration 1,986 time points, 88 positive (4.4%), 20 patients; readmission 128 stays, 21 positive (16.4%), 15 patients; AUROC 0.58 (0.47 to 0.70) and 0.59 (0.43 to 0.74); NEWS2 0.65, MEWS 0.66; 6-hour cool-down, 187 to 150 alerts; 615 + 95 + 28 tests.

---

## A. The project in general

**1. Explain your project in one minute.**
It predicts two risks for ICU patients from their charted data: whether they will start ventilation or die in the next 24 hours (checked every 6 hours), and whether they will return to the ICU within 30 days of discharge. I built the labels, features, models, calibration and explanations, then a FastAPI and PostgreSQL backend and a React dashboard with a replay of the ICU. The honest result is that the models are near chance on 100 patients and not better than NEWS2.
**Show:** `README.md` "The honest summary".

**2. Why this topic?**
ICU deterioration and readmission are well-studied but the literature has recurring gaps: little external validation, ignored alert burden, and baselines taken from other papers instead of computed on the same data. I wanted to test trend features against snapshot features and against NEWS2/MEWS on the same rows, and measure alert burden.
**Show:** `docs/scope.md` research question, report chapter 2.

**3. What was your research question and did you answer it?**
"Do trend features improve prediction over snapshot features and over NEWS2/MEWS, and at what alert burden?" On this cohort: trends showed no reliable benefit (deterioration +0.05 AUROC but the range includes zero), the models did not beat NEWS2/MEWS, and the alert burden at matched sensitivity was the same. So the answer is "not shown with this much data", which is a real answer.
**Show:** `docs/results_part_a.md` paired table.

**4. What is the most important thing you learned?**
That evaluation is harder than modelling. With 20 patients with events, a row-level split would have given impressive, wrong numbers. Patient-level folds, ranges on every number and shuffled-label checks are what make the result believable.

**5. What would you do with more time or data?**
Use the full MIMIC-IV (needs credentialed access) and a second hospital for external validation; get ward data so deterioration can be defined as in the literature; clinician review of the alert design; then a silent prospective evaluation.
**Show:** `docs/limitations.md` "What would be needed next".

---

## B. Data and labels

**6. Which dataset and why?**
MIMIC-IV Clinical Database Demo 2.2: public, 100 adult patients, 140 ICU stays, same schema as full MIMIC-IV. The full dataset needs credentialed PhysioNet access I did not have.
**Show:** `docs/cohort_and_labels.md`.

**7. How did you define deterioration?**
Starting invasive mechanical ventilation or dying within 24 hours of a six-hourly prediction time. I originally wanted "ICU transfer" as in the literature, but the demo has no ward vital signs, so I adapted the definition and said so.
**Show:** `docs/scope.md` decisions table.

**8. How did you define readmission and who did you exclude?**
Another ICU stay of the same patient within 30 days (720 hours) of ICU discharge, predicted at discharge. I excluded the 12 stays that ended in death because those patients cannot be readmitted (as the iREAD study did). 7-day has 14 events and 48-hour only 8, so 30 days stays primary.

**9. Why is the small number of positives such a problem?**
Deterioration has 88 positive rows but they come from only 20 patients, about four consecutive time points per event. So the effective sample is closer to 20 than 88. Each training fold has about 16 patients with events. Any flexible model can memorise those patients.
**Show:** `reports/figures/deterioration_positives_per_patient.png`.

**10. What did you do about missing data?**
Tree models handle missing values directly; I add "was measured" flags and "hours since last measurement" so missingness is information, and the LSTM gets a measured mask. Imputation and scaling happen inside each training fold, never on the whole table. On screen, missing inputs produce cautions, never a quiet zero.

**11. Which data problems did you find?**
Implausible values (temperature 99 degrees C, arterial pressure 801 mmHg), mixed units (Fahrenheit), blood pressure charted in two ways, duplicates at the same time, and sparse labs (albumin, troponin and bilirubin dropped; lactate 48% complete used only in an ablation).
**Show:** `docs/features.md` cleaning section.

---

## C. Features and leakage

**12. What is data leakage and how did you prevent it?**
Using information that would not be available at prediction time. Every measurement has an availability time (when it was stored, median delay about 23 minutes for vitals and 66 for labs), and a feature only uses results available at or before the prediction time. Unit tests check that data after the time is ignored; on the real data I deleted everything after the time for 200 random time points and rebuilt: 0 of 200 differed.
**Show:** `tests/test_features.py`, `docs/features.md` "Leakage checks".

**13. Which features did you build?**
Context (age, sex, unit, hours since admission, on ventilator); snapshots (last value, hours since measured, measured flag); trends over 6, 12, 24 hours (mean, min, max, standard deviation, slope, last minus first); 12 core labs; for readmission, whole-stay summaries.

**14. What are NEWS2 and MEWS and why did you compute them?**
Bedside early-warning scores that add points for abnormal vitals. I computed them myself on exactly the same rows and folds, because literature values vary widely with the population and outcome. They are comparators and never model inputs.

**15. Which features mattered?**
The honest answer is that it is unstable. Only one input was stable across refits: the variability of breathing rate over 24 hours (top 10 in 87% of deterioration refits). Rank correlation of importances between refits was about 0.5.
**Show:** `docs/explainability.md`.

---

## D. Modelling and validation

**16. Which models did you compare and why?**
XGBoost and Random Forest (tabular data, small samples, explainable with SHAP) and an LSTM (to use the raw time series). NEWS2, MEWS and an "average rate" model as references.

**17. Why did you not tune the hyperparameters?**
With about 16 patients with events per training fold, tuning mostly fits noise, and tuned results would be optimistic. I fixed conservative settings in advance (shallow trees, strong regularisation, class weights).

**18. Explain your cross-validation.**
Repeated 5-fold, 10 repeats, grouped by patient (all rows of one patient in one fold) and stratified by label. The same folds, seeds and threshold rule for every model; the runner stops if the fold fingerprint differs.
**Show:** `ml/evaluation/folds.py`, fingerprints in `docs/results_part_a.md`.

**19. Why group by patient?**
Rows of one patient are strongly correlated. If some rows are in training and others in test, the model recognises the patient and the score is inflated. A row-level split would have given much higher but meaningless numbers.

**20. How did you choose the decision threshold without cheating?**
The F1-best threshold is found inside the training fold with an inner 3-fold patient-grouped split. The test fold is never used to pick it, and a test checks that the inner step never sees test rows.

**21. How did you get confidence intervals?**
Metrics are computed on pooled out-of-fold predictions per repeat, averaged over 10 repeats; the 95% range comes from a patient-level bootstrap (resampling patients, recomputing everything). Differences between two models use a paired bootstrap on the same patients.

**22. How did you pick the winner?**
A rule fixed before looking at Part C: highest mean AUROC; "clearly worse" means the paired range excludes zero or separate ranges do not overlap. Nothing was clearly worse, so the verdict was "no clear winner" and I chose the highest-AUROC tree model, XGBoost, for explainability. I say that the winner's score is slightly optimistic.
**Show:** `docs/scope.md` "Modeling decisions", `ml/evaluation/part_c.py`.

**23. Why didn't the LSTM do better?**
Too little data: training loss kept falling while loss on held-out patients was lowest after 1 to 2 epochs and then rose steeply. Early stopping then keeps an almost untrained network. With 15 to 20 positive patients that is expected. It stayed an offline experiment.
**Show:** `docs/results_part_b.md`.

**24. How do you know your pipeline is not broken?**
Shuffled labels give AUROC about 0.5 (readmission LSTM, 50 shuffles: average 0.50, range 0.37 to 0.76), while NEWS2 and MEWS, which need no training, score above chance on the same rows. So the pipeline does not create skill from nothing.
**Show:** `ml/evaluation/permutation_check.py`.

---

## E. Results and honesty

**25. Your AUROC is 0.58. Is that good?**
No. It is barely above chance and the range (0.47 to 0.70) includes 0.5. I do not claim the model works. I claim the pipeline and evaluation are correct and that the data are too small to show a gain over NEWS2.

**26. Does your model beat NEWS2?**
Not shown. NEWS2 scored 0.65 against 0.58, but the paired difference range (-0.21 to +0.07) includes zero. So no evidence either way. Alert burden at matched sensitivity was the same (about 2.6 and 2.7 alerts per patient-day at 80% sensitivity).

**27. Why did you report a negative result instead of tuning until it looked better?**
Because a result obtained by trying many settings on 20 patients would be noise presented as skill. A clinical tool built on that would be unsafe. The project's value is the correct method and the honest conclusion.

**28. The literature reports AUROC around 0.76 to 0.82. Why are you so much lower?**
Those studies used thousands of patients and often different outcome definitions and populations; my deterioration label is ventilation or death in the ICU and my cohort is 100 patients. External results also drop (iREAD: 0.820 internal, 0.725 to 0.768 external). My numbers are not comparable, and I do not claim they are.

**29. What is the effective sample size?**
Closer to the number of patients with events than the number of rows: 20 for deterioration and 15 for readmission.

**30. Could the result be luck?**
Yes, that is exactly what the ranges say. For readmission 50 shuffled runs ranged from 0.37 to 0.76, so differences below about 0.1 AUROC cannot be trusted there.

---

## F. Calibration, bands and explanations

**31. What is calibration and why did you do it?**
Class weights make raw probabilities far too high (42% predicted against 5.3% observed in the top bin). Platt scaling, learned inside the folds, makes predicted and observed risk agree on average. The dashboard shows only the calibrated number.

**32. After calibration your risks are all near 4%. Isn't that useless?**
For discrimination, yes: calibration cannot add information. Calibrated risks run 3% to 7% and the Brier score (0.043) is no better than always predicting the average (0.042). That is the honest face of a near-chance model, and the app says the number carries little individual information.
**Show:** `reports/figures/part_c_calibration.png`.

**33. How do the risk bands work and do they work?**
High at or above the alert threshold; Moderate between that and the cut-off catching 80% of events; Low below. Observed rates are 3.2%, 3.7%, 5.6%, the right order, but the High-minus-Low gap's range (-3.3 to +6.4) includes zero. For readmission the bands do not rise, so they are not shown. NEWS2's own bands separate risk better (1.5%, 4.2%, 6.0%), so I show them as the reference.

**34. How do SHAP explanations work in your system?**
SHAP values of the saved XGBoost model, shown as the five largest factors with plain-language names, the patient's own value, direction and relative size (large, medium, small), never as percentage points. A test checks they add up to the model's score.

**35. Can you trust the explanations?**
They are faithful to the model, not to the patient's biology. They show what the model used, not causes, and the ranking changes between refits. The UI says so.

---

## G. Alerts

**36. What is alert fatigue and how did you address it?**
Too many alerts and clinicians ignore them. With 51% of time points in the High band, my first rule raised 187 alerts on 137 stays and one stay got 10. I tested re-arm times from 0 to 24 hours and chose 6: 150 alerts, 30 per 100 stay-days, events caught 43% to 35%, precision 6.4% to 5.3%. The table is the result; six hours is a compromise.
**Show:** `docs/alert_rule.md`.

**37. Why one function for the alert rule?**
Two copies of a rule drift apart. `_stay_alerts` is used by both the seeded path and the live path, and a test checks all 729 band sequences of length 6 (3^6) agree.

**38. Is a precision of 5% acceptable?**
No, for a real alarm. The base rate is 4.4%, so alerts are barely more informative than random. That is why I describe the system as a prototype and the alert analysis as the main practical finding.

---

## H. Backend, database and security

**39. Why FastAPI, PostgreSQL, SQLAlchemy and Alembic?**
FastAPI: typed request and response models and an automatic OpenAPI description that I use to generate the frontend types. PostgreSQL: relational data with constraints. SQLAlchemy 2: models in Python. Alembic: versioned migrations.
**Show:** `docs/database.md` design choices.

**40. How does authentication work?**
Login checks a bcrypt hash and returns a JWT valid for 60 minutes (algorithm pinned, required claims). Every request re-reads the user and role from the database. After 5 failed logins a user name is locked for 15 minutes, and answers for unknown and wrong-password users are identical.
**Show:** `docs/security.md`.

**41. What are the security weaknesses?**
No token revocation (sign-out only deletes it from the browser); the lockout can be used to lock a real user out; no per-IP limiting; tokens in `sessionStorage`; plain HTTP, so any real deployment needs HTTPS. I list them rather than hide them.

**42. How do you handle secrets?**
Only in `.env`, which git ignores. The server refuses to start with a missing or placeholder `SECRET_KEY`. Demo passwords are typed by me into `.env`; they are never in code, docs or tests.

**43. Why did you reduce the audit log's patient-view rows?**
One page calls five endpoints, so one view wrote about five nearly identical rows (in a test session 308 of 560 rows were `patient.view`). Now a successful view is written once per user and record per 15 minutes. Failed views, writes, denials and logins are never merged, because the lockout counts login rows.

**44. What is the replay and why use it?**
A global clock moves recorded stays forward six patient hours per step, so the dashboard behaves like a live ward without a hospital connection. It shows cross-validated predictions, because the saved models were fitted on these patients and would look perfect.

---

## I. Frontend and testing

**45. How do the frontend and backend stay in sync?**
The frontend's API types are generated from the backend's OpenAPI description. A drift test fails if the backend changes and the types are not refreshed, and a contract test fails if the app calls an endpoint that does not exist. I checked both by breaking something on purpose.

**46. How did you test the system?**
615 backend tests, 98 Vitest unit and component tests, 28 Playwright tests in a real browser against the real backend, six whole-system checks in `verify_all`, and `python scripts/check_all.py` runs the set. I also did a clean-room run in a fresh copy with a new database.
**Show:** `docs/testing.md`.

**47. What did testing actually find?**
Real bugs: the 401 handler erasing the "session ended" message; forms losing typed values when reopened quickly (a reset timer); an acknowledged alert's confirmation message being lost because the component had unmounted; a browser test that was always skipped; a unit test that failed when the shell exported the demo passwords; and I once ran Playwright from the wrong folder and fixed the instructions.

**48. What do your tests not show?**
That the predictions are clinically right, that the explanations are causal, or that the application is safe under real load. Nothing here replaces external validation.

---

## J. Curveballs

**49. "Would you deploy this?"**
No. It has not been validated, it needs HTTPS and real security review, and it needs clinician input. It is a demonstration of method.

**50. "Did you use AI to build this?"**
Be straightforward: say how you worked (for example, you worked through the phases with an AI assistant, ran and verified every command yourself, and can explain each component). Then prove it by explaining any file they pick. If you cannot explain a part, say so and describe how you would learn it.

**51. "What would you do differently?"**
Define success criteria for the alert analysis earlier, and get ward data. I would also write the evaluation tests before the first model.

**52. "Which part are you least sure about?"**
Calibration from so few events, and the explanations' stability. Both are documented in the limitations.

**53. "Why are so many readmissions flagged?"**
About half of the discharged stays are above the cut-off (69 of 128 in the stored run). The cut-off is the one with the best F1 on training data, and with a rare outcome (16%) and a weak model that cut-off sits low: flagging every stay would score F1 0.28, higher than the model's 0.25. Only about 16% of flagged stays were readmitted (range 7% to 26%), the same as the 16.4% base rate. So I do not call it a prediction. The app says "Above cut-off", prints this precision on the card, and the report lists a higher cut-off, readmission bands and the full MIMIC-IV as next steps.
