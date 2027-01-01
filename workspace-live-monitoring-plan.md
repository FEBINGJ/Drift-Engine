# Plan: live monitoring with Google Workspace (scope change, Dec 2026)

**SUPERSEDED on 29 Dec 2026.** Febin dropped live Workspace monitoring (needs a domain, a paid plan after a 14-day trial, and an institution that trusts us). The project is back to CSV upload only. See `claude/roadmap-v3.md`. Phase 3.5 (profiles, adapter, simulator) and Phase 6a stay; the connector phase 6b, Google Cloud setup and the real test domain are cancelled. Kept below for reference only.

Decision: the final-year project will also monitor a Google Workspace domain near-live, not only score uploaded files.
CERT stays as the labelled data set for training and for the accuracy numbers.

## What Workspace can give us (checked on Google's pages, 22 Dec 2026)
- Reports API lag: login, admin, drive, gmail and meet events appear within a couple of minutes; token (OAuth) in a couple of hours; groups and calendar in tens of minutes up to a couple of hours. Retention 6 months.
- Gmail message-level logs and a few others come through the BigQuery export (Education Standard/Plus, Enterprise, Frontline Standard/Plus, Enterprise Essentials Plus; needs billing on the Google Cloud project). Not needed for the MVP.
- Not verified: exactly which applications the plain Reports API returns, and which editions it needs. Check on the real domain in week 1 of the Workspace work.
- No USB, no web history, no file copy. Different signals than CERT.

## MVP scope (keep it small)
Sources: login, drive, token. Poll every 5 to 10 minutes. Re-score hourly and at end of day. No Gmail, no Meet, no Calendar.

## Event mapping into the common format
| Workspace | Common event |
|---|---|
| login success / logout | logon / logoff |
| login failure | failed_logon |
| drive view, download, edit, delete, share, copy | new types: drive_view, drive_download, drive_edit, drive_delete, drive_share, drive_copy |
| OAuth token grant | new type: oauth_grant |
Attributes only, never titles or content: external flag, visibility, doc type, hashed doc id, app name. ip_address and location (GeoIP) fill the existing fields.

## Phase changes
| Phase | Change |
|---|---|
| 0 to 3 (done) | Untouched, except the small refactor done in the new Phase 3.5 below. |
| 3.5 Workspace profile and adapter (new, offline, no domain needed) | Feature catalogue becomes a "feature profile" (cert, college, workspace). Schema gets the new event types. A Workspace adapter turns Reports API JSON into common events. A simulator produces Workspace-like normal and malicious activity for tests and baselines. |
| 4 Centralised model | Unchanged (CERT). Needs the Smart App Control decision. |
| 5 Federated learning | Unchanged. Workspace org joins as a client later. |
| 6 Backend | Split: 6a core (upload, DB, scheduler) and 6b connector worker: Google credentials, polling with a saved cursor, de-duplication by event id, retries, rate limits, backfill of the last 6 months so baselines exist on day 1. |
| 7 Dashboard | Add Connect Google Workspace step, sync status and last sync time, live alert feed, Safe / Suspicious / Lock. Lock goes to a connector that suspends or signs out the user through the Directory API, only after admin confirmation. |
| 8 Second org | Simulated college stays small. A Workspace test domain becomes the real org. |
| 9 Evaluation | CERT gives accuracy. Workspace gives pipeline numbers (event to alert delay, sync lag) and injected-scenario tests, because there are no labelled insiders. |
| 10 Packaging | Worker in docker compose, Google Cloud setup guide, privacy notice. |
New phases: 3.5 (about 1 week, includes the profile refactor) and 6b (about 2 weeks). Roadmap grows from about 14 to 16 or 17 weeks.
Only 6b onward needs the real Workspace domain.

## Live scoring caveat
Our scores only count increases, so a partly finished day can delay an alert but not invent one. Hour-based features need care.

## What Febin must arrange before Phase 6
- A Workspace domain where he is super admin (own domain with a trial or paid plan, or an institution that allows it).
- 5 to 10 test accounts and a short script of normal and malicious actions for the demo.
- A Google Cloud project (free), a service account with domain-wide delegation, and the reports read-only scope authorised by the admin.
- A consent and notice line for the demo users.