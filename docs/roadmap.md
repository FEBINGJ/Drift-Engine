# Roadmap v3 (about 17 weeks, CSV upload only)

Live Google Workspace monitoring was dropped on 29 Dec 2026 (it needs a domain, a paid plan and an institution that trusts us). An organisation exports its activity log as a CSV file and uploads it; the engine scores the users.

| Phase | Weeks | What | Output |
|---|---|---|---|
| 0. Foundation | 1 | Repo, structure, event format | Skeleton, schema doc (**done**) |
| 1. Data | 1-2 | CERT r4.2 slice, adapter, EDA | Clean events (**done**, `phase-1-runbook.md`) |
| 2. Features | 3 | Per-user daily features | Feature table (**done**, `phase-2-runbook.md`) |
| 3. Baseline and drift | 4-5 | Rolling baselines, deviation scores, peer comparison | Drift scores (**done**, `phase-3-runbook.md`) |
| 4. Centralised model | 6 | Autoencoder, plus Isolation Forest and XGBoost baselines | Reference results (**done**, `phase-4-runbook.md`) |
| 5. Federated learning | 7-8 | 3 CERT orgs, Flower FedAvg, local fine-tuning | Federated model (**done**, `phase-5-runbook.md`) |
| 3.5 Workspace-style profile | 9 | Feature profiles, new event types, simulator (**done**, `phase-3-5-runbook.md`; kept as another log format to upload) | Engine runs on Workspace-style data |
| 6a. Backend core | 10-11 | API, upload, database, auth, scoring, lock callback (**done**, `phase-6a-runbook.md`) | Working API |
| 6b. Upload workflow | 12 | Preview before saving, saved column mapping, upload history, templates, optional hashed ids, score right after upload (**done**, `phase-6b-runbook.md`) | Any CSV can be uploaded safely |
| 6c. Model in the loop | 13 | Per-organisation autoencoder in the app, trained by itself from enough history, blended with the drift score, switch / weight / train-now endpoints (**done**, `phase-6c-runbook.md`) | Model score beside drift score |
| 7. Dashboard | 14-15 | Login, overview, upload page, alerts, alert detail, user page, settings, audit | Admin web app, rebuilt on the Drift-proto design (**done**, `phase-7-runbook.md`) |
| 8. More organisations | 15 | Simulated college (attendance, gate scans, new college profile) and the Workspace-style data as extra organisations | Proves platform independence |
| 9. Evaluation | 16 | Local vs federated vs centralised on CERT; injected scenarios; upload-to-alert time | Results chapter |
| 10. Packaging | 17 | Docker, user guide, privacy notice, report, demo | Final deliverable |

Removed from v2: the Workspace connector (old 6b), Google Cloud and domain setup, the Connect Workspace screen, sync status and live feed, the Directory API lock, the real Workspace test domain as second organisation.

The centralised model comes first on purpose: it is the safe, working baseline the federated version is compared against.
