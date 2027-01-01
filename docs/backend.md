# Backend (Phases 6a, 6b and 6c): design, API and limits

The backend is a FastAPI service that sits around the engine. It takes events in, stores them, scores each organisation on a
schedule with the Phase 3 engine, turns high scores into alerts, and lets an admin decide: Safe, Suspicious or Lock. Lock
sends a signed request to the organisation's own system; **neither the engine nor the platform ever locks an account itself.**

```
client system / script ──X-API-Key──▶  /ingest/events, /ingest/csv, /ingest/users
                                          │ checks, de-duplicates, stores (activity only)
                                          ▼
                                  database (SQLite file, or PostgreSQL)
                                          │ scheduler (every hour) or POST /scoring/run
                                          ▼
                     events ─▶ daily features ─▶ drift score + organisation model (blend) ─▶ daily_scores, alerts
                                          │
admin (login, JWT) ──▶ /uploads/preview, /uploads, /mapping   (file check, upload in the background, scored right after)
admin (login, JWT) ──▶ /alerts, /users, /overview ──▶ decision ──Lock──▶ signed POST to the organisation's callback URL
platform owner (login) ──▶ /orgs, /admins          (creates organisations; cannot read their data)
```

## Two roles, and what each can reach

| | Platform owner | Organisation admin | Client system |
|---|---|---|---|
| Login | e-mail + password | e-mail + password | X-API-Key header |
| Create organisations, admins, disable them | yes | no | no |
| Organisation settings (alert level, time zone, callback), rotate API key | yes | own organisation | no |
| Send events and users | no | no | yes, own organisation |
| Read users, events, scores, alerts; decide alerts; run scoring | **no** | own organisation | no |
| Audit log | management actions only | own organisation | no |

Another organisation's id or alert number always answers `404`, exactly as if it did not exist.

## What is stored (activity, never content)

`events`: user id, time, event type, outcome, device id, IP, location, and a small `attributes` object (counts, flags, hashed
ids). The API refuses any field it does not know, and refuses attribute keys that **contain** a content-like word (subject,
body, title, text, message, content, file name, document name, note, memo, path, url, password, token ...). Values must also look
like labels, not writing: at most 64 characters, no control characters, at most 2 spaces (the same rule for `location` and
`device_id`). This is a guard rail, not a content scanner: it stops the obvious mistakes, so do not send content in the first place. `monitored_users`: id, role, department, peer group and an
**optional** e-mail (only so the admin can see whom to lock; leave it out if you prefer). `daily_scores`, `alerts`,
`score_runs`, `uploads`, `org_mappings`, `audit_log`, `admins` (password hashes only), `organisations` (API key as a hash only).

## Endpoints (interactive version at `/docs` while the server runs)

| Group | Endpoint | Who | Purpose |
|---|---|---|---|
| auth | `POST /auth/login` (form) | anyone | get a token (8 hours). 5 wrong passwords lock the account for 15 minutes |
| | `GET /auth/me`, `POST /auth/change-password` | admin | change password ends every older login |
| organisations | `POST /orgs`, `GET /orgs` | owner | create (API key shown once), list |
| | `GET/PATCH /orgs/{org_id}` | owner, own admin | settings: `sensitivity` low/medium/high, `timezone`, `lock_callback_url` (owner only: name, profile, is_active) |
| | `POST /orgs/{org_id}/api-key`, `/callback-secret` | owner, own admin | rotate; the new value is shown once |
| | `POST /orgs/{org_id}/admins`, `GET .../admins`, `PATCH /admins/{id}` | owner | create, list, disable, set password |
| ingest | `POST /ingest/events` | API key | up to 5,000 events per request, valid ones stored, bad ones listed with a reason |
| | `POST /ingest/csv` | API key | CSV upload with optional `column_map`, `event_type_map`, `outcome_map`, `timezone` |
| | `POST /ingest/users`, `/ingest/users/csv` | API key | create or update users (role, department, group, e-mail) |
| uploads (6b) | `POST /uploads/preview` | admin | check a file, **save nothing**: columns, suggested mapping, action words, sample rows, would-accept / repeat / reject counts |
| | `POST /uploads` | admin | upload an events file (202 at once, processed in the background, then scored); `score_after=false` to skip scoring |
| | `POST /uploads/users` | admin | users file (user_id, role, department, group, e-mail) |
| | `GET /uploads`, `GET /uploads/{id}`, `GET /uploads/{id}/rejected.csv` | admin | history (dashboard and API-key uploads), one upload's state and counts, refused line numbers with reasons |
| | `GET/PUT/DELETE /mapping` | admin | the organisation's saved column and word mapping, reused by every later upload |
| | `GET /templates`, `GET /templates/{workspace,cert,users}.csv` | anyone | field list, event types, sample files (invented data) |
| scoring | `POST /scoring/run?alert_days=N`, `GET /scoring/runs` | admin | score now; history of runs (each run records the model version it used) |
| model (6c) | `GET /model` | admin | model in use, history needed vs. held, last training attempts, switch and weight |
| | `PATCH /model` `{enabled, weight}` | admin | switch the model on or off; weight 0 to 1 (0 = drift score only); used from the next scoring run |
| | `POST /model/train` | admin | train a new model now from the stored events, then score again (202; 409 if one is running; 503 without PyTorch) |
| alerts | `GET /alerts` (filters: status, min_risk, user_id, since), `GET /alerts/{id}` | admin | the daily list, highest risk first; detail with history and 30-day risk |
| | `POST /alerts/{id}/decision` `{action: safe/suspicious/lock, note}` | admin | decide; Lock calls the callback |
| | `POST /alerts/{id}/retry-lock` | admin | resend a Lock that was not delivered |
| users | `GET /users`, `GET /users/{id}` | admin | riskiest first; 90-day risk series and alert history |
| other | `GET /overview`, `GET /audit`, `GET /health`, `GET /health/ready` | admin / anyone | dashboard counts and sync status; audit log; liveness |

## The upload workflow (Phase 6b)

The admin does not hold the API key, so the dashboard uses its own endpoints; `/ingest/*` stays for the client's own scripts.
One pipeline (`services/uploads.py: run_events_file`) serves the file check and the real upload, so the check cannot promise
what the upload then does differently: it reads the file with the same adapter, applies the same row rules as the API and the
same duplicate key, and the check simply does not write. A saved mapping (`org_mappings`) fills in whatever an upload does not
give itself, part by part (columns, action words, result words, time zone, date layout). The file check also suggests a column
match and action/result words from small synonym lists; suggestions are never saved without the admin saving them.

`POST /uploads` copies the file to `data/uploads_tmp/`, records an `uploads` row, answers 202 and processes the file in a
background task: events are committed in parts of 20,000, the temporary file is deleted at the end, and if the file breaks half way
the upload is marked `failed` with how many events were already saved (sending it again duplicates nothing). When new events were
saved, the organisation is scored with the same scoring service as the hourly job (`trigger = "upload"`); if a scoring run is
already going the upload waits (6 tries, 10 s apart) and then leaves the events to the hourly job (`scoring_status = skipped`).
At start-up any upload left `queued` or `processing` by a previous server is marked `interrupted` and its temporary file removed.
One events upload per organisation at a time (a second one gets 409).

**What the upload history keeps:** file name (cleaned), size, SHA-256, counts, time range, number of users, reasons **grouped
without values**, line numbers of refused rows (at most 1,000) and the mapping used. It never keeps rows or the values that were
refused. API-key uploads (`/ingest/csv`, `/ingest/users/csv`) appear in the same history with `source = api`.

## Events: de-duplication and checks

Sending an event twice is harmless. The key is the client's `event_id` if given, otherwise a hash of user, time (to the
microsecond), type, outcome, device, IP, location and attributes (so two genuinely identical events at the same microsecond
count as one). The same `event_id` with different content also counts as a duplicate (the first one wins). Each event is
checked on its own and never breaks the batch: known `event_type`, valid IP, time after 2000 and not more than a day ahead
(clock drift), field lengths, attribute rules. A CSV is committed in parts of 20,000 rows, so re-uploading after a failure is safe.
Times without an offset are read as UTC in JSON and in the organisation's time zone in CSV (`timezone` field).
CSV times must be ISO 8601 (`2026-03-02 09:00:00`, or with `Z` / `+05:30`); for another layout give `date_format`, for example
`%d/%m/%Y %H:%M`. The layout is never guessed (02/03/2026 means different days in different countries). Lines with the wrong
number of fields and times that fall in a daylight-saving gap are counted and reported in `note`, never silently lost.
A CSV header with more than 200 columns is refused.

## Scoring and alerts

Each run reads the last 200 days of events (counted back from the newest one), rebuilds the features with the organisation's
profile (`cert` or `workspace`), runs the Phase 3 drift scorer, then (Phase 6c) the organisation's own model, and replaces the
stored daily scores (last 120 days kept). The drift scorer is called in one place (`services/scoring.py: score_frame`), the model
in another (`services/orgmodel.py`).

### The model in the loop (Phase 6c)

- **Drift score always runs.** It needs no training and is the safe fallback. `drift_risk` is its percentile inside the organisation.
- **The model** is a PyTorch autoencoder trained on the organisation's **own** scored history (the same personal-deviation
  input as Phase 4). `model_risk` is the percentile of its reconstruction error inside the organisation.
- **The final `risk`** is the percentile of `(1 - w) * drift_risk + w * model_risk`, `w` = `model_weight` (default 0.7).
  Taking the percentile again keeps the meaning of the alert levels. Both parts are stored on every daily score and alert.
- **Training starts by itself** inside a scoring run when the organisation has at least 500 scored user-days, 10 users and 21
  scored days (`MODEL_MIN_USER_DAYS`, `MODEL_MIN_USERS`, `MODEL_MIN_DAYS`). Below that, the run's note says how much is missing.
  The last 15% of days (at least 3) are held back to stop training at the right moment.
- **Retraining:** when the model is at least 7 days old (`MODEL_RETRAIN_DAYS`) and the data reaches 3 or more days past what it was
  trained on, or when the organisation's feature set changed. A failed attempt for lack of history is tried again as soon as newer
  data arrives; any other failure waits a day.
- **Cert profile:** if `data/processed/federated/federated_global.pt` (Phase 5) exists and fits (62 inputs), training starts from
  it and is fine-tuned locally; the global model is kept if fine-tuning does not improve the validation error. Other profiles
  start from scratch.
- **Where the explanation comes from:** on high-risk days where the model's score is the higher part, the contributing factors come
  from the model (`source: "model"`, the families whose values were higher than the model expected); otherwise from the drift score.
- **The model can never break scoring.** PyTorch missing, a damaged or non-matching model: the run finishes with the drift score
  alone and says why in its note.
- **Stored model:** weights as a plain numeric archive (no pickle) in the `org_models` table with the feature signature, sizes,
  dates and validation error. The newest two versions keep their weights. Training runs inside the server process.

- `risk` is a percentile **inside the organisation**. The alert level (`sensitivity`) therefore decides how many days alert:
  roughly the top 5% / 2% / 0.5% of user-days at high / medium / low (thresholds 95 / 98 / 99.5). It ranks days for the admin;
  it is not a probability of an attack, and a quiet organisation still gets its top 2%.
- Alerts are raised only for the last 3 days of data (`ALERT_LOOKBACK_DAYS`), or `alert_days` on a manual run, so uploading
  months of history does not create a flood. At most 500 new alerts per run.
- One alert per user per day. While open, its risk can rise as the day fills up; once an admin decided it, it is left alone.
- A partly finished day can delay an alert but not invent one (the scores only count increases).
- The scheduled job (APScheduler, every hour, `SCORING_INTERVAL_MINUTES`) scores only organisations that received events
  since their last run started (with a 30 s margin, so an upload that was still being saved is not missed). Run **one** server
  process: the scheduler lives inside it.
- For the `cert` profile in a non-UTC organisation, timestamps are shifted to local wall-clock time before the features are
  built, so working hours mean local hours. The `workspace` profile reads the time zone itself.

## The Lock callback

Set `lock_callback_url` (the first time, a secret is returned once; keep it in the receiving system). On Lock the decision is
saved first, then `POST <url>` with a JSON body (`event`, `delivery_id`, `alert_id`, `org_id`, `user_id`, `user_email`, `date`,
`risk`, `requested_by`, `requested_at`: no factors, no note) and headers `X-Drift-Event`, `X-Drift-Delivery` (`lock-<alert id>`, the
same on every retry, so the receiver can ignore repeats), `X-Drift-Timestamp`, and `X-Drift-Signature: sha256=<HMAC-SHA256 of
"<timestamp>.<body>" with the secret>`. A 2xx counts as delivered; a network error or 5xx is retried twice; a 4xx is final.
Redirects are not followed and the receiver's answer body is never read (only the status). A failed delivery keeps the decision and shows `lock_delivery: failed`; use `retry-lock`.
`scripts/phase6a/_receiver.py` is a small example receiver that verifies the signature.

The receiver should also reject old timestamps (for example older than 5 minutes) to stop replays; the example does not.
The callback address is checked when saved and when used: only http(s), at most 500 characters with no spaces or control
characters, no embedded password, never a link-local, cloud-metadata (169.254.x.x, also written as `::ffff:169.254...`),
carrier-grade NAT (100.64.0.0/10), multicast or unspecified address, and, if you set `ALLOW_PRIVATE_CALLBACKS=false`
(do this on a public server), nothing that is not a public address.

## Database

SQLite by default (`data/drift.db`, nothing to install); PostgreSQL by setting `DATABASE_URL`. The same code and the same
migration (Alembic, `backend/migrations`) run on both; the tests were run on both (SQLite and PostgreSQL 16). The server applies
pending migrations when it starts. `python -m backend.app.cli migrate` does it by hand.

## Honest limits (read before the report)

- **The model is evaluated on simulated data only.** On the 60-user simulation the model alone ranked attacked days better than the blend, and the blend better than the drift score alone (AUC 0.972, 0.953 and 0.899 on days after the model's training data). The default weight of 0.7 and the minimum history come from that one simulation and are to be re-checked on CERT in Phase 9. A model of 500 user-days is small; the drift score stays in the blend as a safety net.
- **Training runs inside the server process** (a few seconds for the demo, longer for a large organisation) while uploads and API calls keep being served; a stopped server marks a training that was in progress as failed, and it is tried again.
- **Uploads are processed in a background thread of the server process.** If the server stops in the middle, the upload is
  marked `interrupted` and must be sent again (nothing is duplicated). There is no job queue yet.
- **The file check reads at most 100,000 rows** and says so; the suggestions come from short word lists (English words commonly
  found in exports) and are hints, not a promise. A column or word that is not in the lists is simply not suggested.
- **The upload history stores no rows,** so a refused row can only be located by its line number in the admin's own file.
- Only simulated data has been through this workflow so far (real exports will have surprises; the file check is there for them).

- **One server process.** The scheduler and the per-organisation "already running" lock are in the process. Several workers
  would score twice (the one-alert-per-day rule still prevents duplicate alerts).
- **Scoring reads up to 200 days of events into memory** (in chunks, but the feature table is built in memory). Fine for the
  simulated 60-user domain and for thousands of users; a very large organisation needs a different design.
- **The callback secret is stored as plain text** (it has to be, to sign). Protect the database. API keys, passwords are hashes.
- **No HTTPS in this repo.** Put it behind a TLS proxy for anything but local use. Tokens are bearer tokens in a header.
- Login lock-out answers `429` only after repeated failures, so it reveals that an account exists to someone who tried 5 times.
- No e-mail, no password reset by e-mail (the platform owner resets an admin's password; the CLI resets the owner's).
- Callback addresses are checked by name at save and at use; a determined attacker controlling DNS could still redirect
  between the two checks (a "rebinding" attack). On a public server also keep private addresses off.
- Alert decisions are stored but not yet used to tune anything (no learning from Safe/Suspicious yet).
- The platform owner cannot read organisation data through the API, but anyone with the database can. The owner does see
  each organisation's name, user and event **counts** and the time of its last upload (metadata only, to run the platform).
- Slow-drip clients (headers or bodies sent very slowly) are not cut off by this code; a reverse proxy in front does that.
- Two admins deciding the same alert at the same moment: the first wins, the other gets `409`.
