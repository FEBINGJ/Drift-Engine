# Phase 6b runbook: the upload workflow (check a file, save a mapping, upload, score)

Goal: an organisation's admin can take **its own CSV export** (its own column names and words), check it before anything is
saved, tell the platform once how its file maps to ours, upload it, and see what happened, with scoring started right after.
This replaces the live Google connector, which was dropped from the plan. What to send and what never to send:
`docs/upload-format-guide.md`. Design and limits: `docs/backend.md` ("The upload workflow").

Nothing new to install: no new packages, no new accounts. Your Phase 6a database and owner login are reused (the server adds two
tables to `data/drift.db` by itself when it starts; your 6a data stays).

## 1. Install the Phase 6b files

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-6b.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pytest
```

Expected from `pytest`: **`255 passed`** (236 before, 19 new) and one or two yellow `httpx` warnings (harmless), about 1.5 minutes.
The zip adds `backend/app/api/{uploads,templates,_files}.py`, `backend/app/services/{uploads,mapping}.py`, `backend/app/schemas/uploads.py`,
migration `0002`, `backend/tests/test_uploads.py` and `test_hash_ids.py`, `scripts/phase6b/`, `scripts/tools/hash_ids.py`,
`docs/upload-format-guide.md` and this runbook. It changes `ingest.py`, `main.py`, `config.py`, the models, `csv_adapter.py`
(+ its test), `README.md`, `docs/backend.md`, `docs/roadmap.md`, `docs/phase-6a-runbook.md`. It does not touch your `venv`, `data/` or `outputs/`.

## 2. Running order

Two terminals again. **If the Phase 6a server is still running, stop it (Ctrl+C) and start it again**, otherwise it is still running the old code.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| (server) | terminal 2: `cd E:\drift-engine`, `venv\Scripts\Activate.ps1`, `python -m uvicorn backend.app.main:app --port 8000` | Starts the API; adds the two new tables to your database | `Application startup complete.` |
| 1 | terminal 1: `python scripts/phase6b/step1_upload_demo.py` | The whole workflow over HTTP (asks for the platform owner e-mail and password from Phase 6a) | see below |
| 2 | `python scripts/phase6b/step2_phase6b_check.py` | The gate: checks the database the demo left behind, and the hashing tool | Every line `OK`, then `PHASE 6B COMPLETE` |

### What step 1 should print (same simulated data; small differences are normal)

```
0. Organisation 'ws-upload' created.
   Export built: 122,906 history rows, 1,457 recent rows + 3 bad ones. Columns: Employee, When, Action, Result, Machine, Source IP, Country, Metadata, Doc Name
1. The sample files and format guide are public: workspace, cert, users.
   File check (nothing is saved). Suggested column map:   (user_id <- Employee, timestamp <- When, event_type <- Action,
      outcome <- Result, device_id <- Machine, ip_address <- Source IP, location <- Country, attributes <- Metadata)
   Ignored (never stored): ['Doc Name']
   Rows that would be accepted: 0  rejected: 122,906  ready: False
      122,906 x before checking: timestamp missing or not readable as a date and time
   -> the times are day/month/year, which is never guessed. Telling it the layout:
2. Check with the layout: ready True; of the first 100,000 rows it would accept 99,973 and reject 0; 60 users, 2026-01-05 to 2026-05-01 ...
   Action words found -> ours:  view -> drive_view, edit -> drive_edit, download -> drive_download, sign in -> logon, sign out -> logoff,
      copy, share, delete, sign in failed -> failed_logon, app authorised -> oauth_grant, password changed -> password_change
   Mapping saved (8 columns, 11 action words, 2 result words).
3. Upload 1 accepted at once (HTTP 202, id 1, status 'queued'); processing in the background ...
   Done in about 10-20 s: done; saved 122,879, repeats 27, rejected 0; scoring done (run 3).
4. Upload 2 (the last two days + 3 bad rows): saved 1,456, rejected 3, scoring done. Upload to scored: about 3 s.
      the 3 refused rows: a bad IP address, an unknown action word, an attribute that sounds like content
   rejected.csv (line numbers and reasons, never the values)
5. The same file again: saved 0, repeats 1,457, rejected 3; flagged as the same file as upload 2; scoring skipped.
6. Users file: 0 created, 60 updated.      (the users already exist: events create them)
   Upload history (4 entries) ...
   Alerts open: 87. Answer key (read only now): 8 of 8 attacked accounts are among the alerts.
```

Run it again if you like: the history upload then says "this is a repeat of an earlier run" and nothing is doubled.
The last lines print an **admin e-mail and password** for `ws-upload`: use them at `/docs` (Authorize) to explore.

### Things to try in `/docs` (http://127.0.0.1:8000/docs), as the ws-upload admin

1. `GET /templates` and `GET /templates/workspace.csv` need no login: these are the sample files you would give a client.
2. `POST /uploads/preview` with your own small CSV (try a file with the wrong time layout, an unknown action word, a column
   called `Subject`): the answer says what would happen. Nothing is saved: `GET /uploads` does not list it.
3. `GET /mapping`, then `PUT /mapping` with the `mapping_used` from a check. `POST /uploads` with the same file needs no mapping now.
4. `GET /uploads/{id}` (counts, `scoring_status`) and `GET /uploads/{id}/rejected.csv`.
5. Log in as the platform owner and try `GET /uploads`: refused (403), as for alerts.

## 3. Reading the results honestly

- **The simulated export is made by this project from its own simulated data.** It shows the workflow (check, map, upload,
  score, history) works end to end. It does not show that every real export will map as easily: the suggestion lists are short
  English word lists, and the file check exists so that surprises show up *before* saving. Try a real export of a real system
  (your college's, with permission) with the file check first.
- "8 of 8" is the same simulated attack data as Phase 6a, not an accuracy claim (accuracy chapter: Phase 9 on CERT).
- The 3 bad rows and the `Doc Name` column are placed in the demo on purpose: the gate proves their values never reach the
  database or the upload history. That is the "activity, never content" rule at work.
- **Upload to scored: about 3 s** for two days of new events here; scoring re-reads up to 200 days of events each time, so it grows
  with the organisation. This number is one of the Phase 9 measurements, on a bigger simulation.

## 4. Optional: hashing user ids before upload (for the report's privacy chapter)

`python scripts/tools/hash_ids.py events.csv events_hashed.csv --columns user_id --ip-columns ip_address --lookup who_is_who.csv`
needs only Python. It keeps a secret salt in `drift_salt.txt` (keep it; the same salt gives the same ids next time) and writes a
private lookup table so the organisation can find the person behind an alert. Details in `docs/upload-format-guide.md`.
It is optional: the platform works with real ids too (the admin sees whom to lock).

## 5. If something fails

| You see | Likely cause | Fix |
|---|---|---|
| step 1 "cannot reach the server" | server terminal not running | start it (table above) |
| step 1 `404`/`405` on `/uploads...` | the old 6a server is still running | stop it and start it again |
| step 1 owner login refused | wrong e-mail or password (5 wrong tries lock the account for 15 minutes) | `python -m backend.app.cli reset-password you@example.com` |
| step 1 "Phase 3.5 data not found" | `data/processed/workspace_sim` missing | run Phase 3.5 steps 1 and 2 |
| step 1 "expected the check to find the ... times unreadable" | a mapping saved earlier changed the first check | run step 1 again (it forgets saved mappings first) |
| step 2 "the demo has not run" or a failed check | step 1 did not finish | run step 1, then step 2 |
| an upload stays `queued` | the server was stopped while it ran | it is marked `interrupted` at the next start; send the file again |
| an upload returns 409 | another file of the organisation is still being processed | wait for it (`GET /uploads`) |

## 6. What this phase does NOT do

No dashboard page yet (the endpoints are the contract for Phase 7's upload screen). The model in the loop (a per-organisation
autoencoder beside the drift score) is Phase 6c. No live connection to any system: data arrives only as an uploaded file or through
the API. Only simulated data has been through it. One server process, no HTTPS, no job queue (an upload runs in a thread of the
server and is marked `interrupted` if the server stops). Details: `docs/backend.md`.
