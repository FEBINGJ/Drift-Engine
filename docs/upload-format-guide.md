# Upload format guide: what to send, and how to send it safely

For the person at an organisation who will export a log and upload it. No programming needed for the dashboard route.

## 1. What the file is

One CSV file (UTF-8, first line = column names) with **one row per thing a user did**. Download a sample from the platform
(`GET /templates/workspace.csv`, `/templates/cert.csv`, `/templates/users.csv`; no login needed).

| Column | Needed? | What it holds |
|---|---|---|
| `user_id` | yes | who did it: an account name, employee/student number, e-mail, or (better) a hashed id |
| `timestamp` | yes | when, ISO 8601: `2026-03-02T09:02:11Z`, `2026-03-02 09:02:11`, or `2026-03-02T14:32:11+05:30` |
| `event_type` | yes | what kind of action; one of the types below (your own words can be mapped to them) |
| `outcome` | no | `success` or `failure` (default success) |
| `device_id` | no | the machine or device name/number |
| `ip_address` | no | a valid IP address |
| `location` | no | a short label such as a country code |
| `attributes` | no | a small JSON object of counts and flags, for example `{"doc_hash":"d17","external":false}` |

**Event types:** `logon, logoff, failed_logon, password_change, device_connect, device_disconnect, file_copy, email_send,
web_visit, attendance_marked, gate_entry, gate_exit, drive_view, drive_download, drive_edit, drive_delete, drive_share,
drive_copy, oauth_grant`. If your export says "Sign in" or "LOGIN", you do not rewrite the file: you map the word once (section 3).

## 2. What must NOT be in the file

The platform stores **what a user did, never what was in it**: no file or document names, no e-mail subjects or bodies, no
chat messages, no page URLs or titles. Columns that are not in the table above are **ignored and never stored** (the file
check lists them so you can see). An `attributes` key that sounds like content (subject, title, body, message, file name, url,
path, note ...) makes that row be refused. Text values may be at most 64 characters and look like labels, not sentences.

Optional extra step: replace user ids with hashed ones before uploading. On your own computer (Python 3.9+, nothing to install):

```
python scripts/tools/hash_ids.py events.csv events_hashed.csv --columns user_id --ip-columns ip_address --lookup who_is_who.csv
```

It creates a secret salt file the first time (`drift_salt.txt`): **keep it, and keep it private**; the same salt gives the same
ids next month. `who_is_who.csv` lets *you* find the person behind an alert; never upload it. IP addresses become made-up
`10.x.y.z` addresses (same address, same replacement); the real network is lost, so "outside the usual network" cannot be seen.

## 3. The steps in the dashboard (or the API)

1. **Check the file** (`POST /uploads/preview`). Nothing is saved. You see the columns found, a suggested match for each of ours,
   your action words with what they would become, a few rows as they would be stored, and how many rows would be accepted, skipped
   as repeats or refused (with reasons).
2. **Fix what it shows.** Wrong match? Pass your own `column_map` (`{"user_id": "Employee"}`). Unknown action word? `event_type_map`
   (`{"Sign in": "logon"}`). Times like `02/03/2026 14:30`? Give `date_format` (`%d/%m/%Y %H:%M`) and `timezone` (`Asia/Kolkata`).
   Check again until `ready` is true.
3. **Save the mapping** (`PUT /mapping`, send the `mapping_used` from the check). Every later upload, and the API-key route
   `/ingest/csv`, reuses it, so next month's export needs no setup.
4. **Upload** (`POST /uploads`). The answer comes immediately with an id. The file is read in the background, the events are saved,
   then the organisation is scored. Follow `GET /uploads/{id}`: `status` (queued, processing, done, failed, interrupted) and
   `scoring_status` (queued, running, done, skipped, error).
5. **Read the result.** `accepted` = new events saved, `duplicates` = events already there (harmless), `rejected` = refused rows
   with grouped reasons; `GET /uploads/{id}/rejected.csv` gives the line numbers (not the values) so you can fix them at the source.

## 4. Good to know

- **Uploading the same file twice is safe**; the platform tells you it is the same file and adds nothing.
- **How much history?** Each user needs some weeks of normal activity before a score appears. Send everything you have for the
  first upload (the last 200 days before the newest event are used), then the newest days regularly.
- **Alerts** are raised for the latest 3 days of data, so a first upload of old history does not flood the list.
- The check reads at most the first 100,000 rows; the upload reads the whole file (limit 50 MB per file; split larger exports).
- One events file is processed at a time per organisation.
- Only simulated data has been tested so far; try your own export with the file check first.
