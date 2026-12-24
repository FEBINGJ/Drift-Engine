# 2-minute pitch

## The pitch (about 280 words, speak it, don't read it)

"My final-year project is a clinical risk prediction system for the ICU. It predicts two things: whether a patient will deteriorate in the next 24 hours, meaning they start ventilation or die, and whether a patient will be readmitted to the ICU within 30 days of discharge.

I built the whole chain. Starting from the public MIMIC-IV demo, 100 patients, I defined the labels, built leakage-controlled features including trends over 6, 12 and 24 hours, and compared XGBoost, Random Forest and an LSTM against the hospital's own scores, NEWS2 and MEWS, using cross-validation where each patient is only ever in one fold. Then I calibrated the winner, explained it with SHAP, and put it behind a FastAPI and PostgreSQL backend with logins, roles and an audit log, and a React and TypeScript dashboard with a replay of the ICU in six-hour steps.

The honest result is that the models score about 0.58 AUROC and can't be told apart from NEWS2 or from each other. With 20 patients who had an event, that's what the data allows, and I report it with confidence ranges instead of hiding it. What I'm most proud of is what I did with that: I measured alert fatigue. My first alert rule fired up to ten times on one patient, so I tested re-arm times from zero to 24 hours and chose six, trading 187 alerts down to 150 against the share of events caught. I also check the pipeline with shuffled labels and leakage tests, and the system has 615 backend, 98 unit and 28 browser tests.

It's a research prototype, not for clinical use. What it shows is that I can take a messy clinical dataset to a tested, secured application and evaluate it honestly. With more data and external validation, the same pipeline would answer the question properly."

## Three sentences if you only get 20 seconds

"I built an end-to-end ICU risk prediction system: leakage-controlled ML, a secured API and a React dashboard. On 100 patients the models couldn't beat the hospital's NEWS2 score and I reported that honestly with confidence ranges. The part I'm proudest of is the measured alert rule that cut one patient's ten alerts down while showing exactly what it costs."

## Opening lines for different audiences

| Audience | First sentence |
|---|---|
| ML / data role | "My project is mostly about evaluating a weak signal honestly: patient-level cross-validation, paired bootstrap ranges, shuffled-label controls." |
| Python / backend role | "I built a FastAPI and PostgreSQL service with JWT roles, an audit log and 615 tests around two ML models." |
| Frontend / full-stack role | "The dashboard is React and TypeScript with API types generated from the backend, so the two cannot drift apart without a failing build." |
