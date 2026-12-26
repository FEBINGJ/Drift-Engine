# Roadmap (about 17 weeks, with live Google Workspace monitoring)

| Phase | Weeks | What | Output |
|---|---|---|---|
| 0. Foundation | 1 | Repo, structure, event format | Skeleton, schema doc (**done**) |
| 1. Data | 1-2 | CERT r4.2 slice, adapter, EDA | Clean events (**delivered**, see `phase-1-runbook.md`) |
| 2. Features | 3 | Per-user daily features | Feature table (**delivered**, see `phase-2-runbook.md`) |
| 3. Baseline and drift | 4-5 | Rolling baselines, deviation scores, peer comparison | Drift scores (**done**, see `phase-3-runbook.md`) |
| 4. Centralised model | 6 | Autoencoder, plus Isolation Forest and XGBoost baselines | Reference results (**delivered**, see `phase-4-runbook.md`) |
| 5. Federated learning | 7-8 | 3 to 5 simulated orgs, Flower FedAvg, local fine-tuning | Federated model |
| 3.5 Workspace profile and adapter | 9 | Feature profiles, 7 new event types, Reports API adapter, Workspace simulator (**delivered**, see `phase-3-5-runbook.md`) | Engine runs on simulated Workspace data |
| 6a. Backend core | 10-11 | API, upload, database, auth, scheduler, lock callback | Working API |
| 6b. Workspace connector | 12-13 | Google credentials, polling with saved cursor, de-duplication, backfill, retries. **Needs a real domain** | Live events in the database |
| 7. Dashboard | 14-15 | Login, overview, alerts, alert detail, user page, settings, Connect Workspace, sync status, live feed | Admin web app |
| 8. Second organisation | 15 | A Workspace test domain as the real second org; small simulated college. Its 2 weeks of scripted activity run in the background from week 12 | Proves independence |
| 9. Evaluation | 16 | Local vs federated vs centralised; injected live scenarios on the test domain | Results chapter |
| 10. Packaging | 17 | Docker (worker too), Google Cloud setup guide, privacy notice, report, demo | Final deliverable |

The centralised model comes first on purpose: it is the safe, working baseline the federated version is compared against.
