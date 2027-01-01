# Phase 6a runbook: backend core (API, database, logins, scheduler, Lock callback)

Goal: a working API around the engine. A client system (or a script) sends events; the platform stores them, scores them
every hour, raises alerts; an admin logs in, looks at the alerts and marks them Safe, Suspicious or Lock; Lock sends a signed
request to the organisation's own system. Two roles: **platform owner** (creates organisations and admins) and
**organisation admin** (works with that organisation's alerts). Design, endpoints and limits: `docs/backend.md`.

You do not need to install a database: it uses a SQLite file (`data/drift.db`). PostgreSQL works with one setting (section 4).
You do not need a Google Workspace domain yet: this phase uses the simulated Workspace data from Phase 3.5. (The live Workspace
connector was dropped from the plan: organisations upload a CSV export instead, see Phase 6b.)

## 1. Install the Phase 6a files

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-6a.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest
```

`pip install -r requirements.txt` adds two small packages (`PyJWT`, `python-multipart`) and keeps the others as they are.
Expected from `pytest`: `236 passed` (134 before, 102 new) and one or two yellow warnings about `httpx` (harmless). It takes about a
minute. The zip adds `backend/app/` (API, services, scheduler), `backend/migrations/`, `backend/tests/`,
`engine/adapters/csv_adapter.py`, `engine/tests/test_csv_adapter.py`, `scripts/phase6a/`, two docs and `.env.example`; it changes
`requirements.txt`, `pyproject.toml`, `.gitignore`, `README.md`, `docs/roadmap.md`, `docs/windows-notes.md`. It does not touch your
`venv`, `data/` or `outputs/`.

## 2. Running order

Run from `E:\drift-engine` with the venv active. Steps 2 needs **two terminals** (the server stays running in one).

| Step | Command | What it does | Expected result |
|---|---|---|---|
| 0 | `python scripts/phase6a/step0_check_env.py` | Checks the packages, then builds the whole API in a temporary folder: migration, owner, login, one event | `OK` lines (packages, migration, login, upload, settings), then `READY FOR PHASE 6A` |
| 1 | `python scripts/phase6a/step1_setup.py` | Creates the tables in `data/drift.db` and your **platform owner** account. It asks for an e-mail and a password (10+ characters) | `OK tables are up to date`, `OK Platform owner ... created.` |
| (server) | second terminal: `cd E:\drift-engine`, `venv\Scripts\Activate.ps1`, `python -m uvicorn backend.app.main:app --port 8000` | Starts the API. Leave it running. Open http://127.0.0.1:8000/docs to see and try every endpoint | `Application startup complete.` |
| 2 | `python scripts/phase6a/step2_demo.py` | The whole flow over HTTP with the simulated Workspace data (asks for the owner e-mail and password) | see below |
| 3 | `python scripts/phase6a/step3_phase6a_check.py` | The gate: checks the database the demo left behind | Every line `OK`, then `PHASE 6A COMPLETE` |

### What step 2 should print (numbers from the same simulated data)

```
1. Logged in as platform owner.
   Organisation 'ws-demo' created.
2. Uploaded 60 users ...
   CSV upload of 122,906 events: accepted 122,880, duplicates 26, rejected 0 (about 5-20 s).
   JSON API upload of the last 2 days, 1,457 events: accepted 1,456, duplicates 1, rejected 0.
   Sending one batch a second time: accepted 0, duplicates 1,457 ...
3. Lock callback set to http://127.0.0.1:9099/lock ...
4. Scoring ran in about 2-5 s: 124,336 events read, 4,3xx user-days scored, about 87 new alerts.
   (a table of alerts, highest risk first; mostly "Drive downloads" / "Drive viewing" / "New documents")
5. Decisions: ... Safe, ... Suspicious, ... Lock.
   Lock delivery: delivered - the receiver answered HTTP 200. The receiver got 1 request(s); signature VALID.
Answer key (read only now): 8 of 8 attacked accounts appear among the alerts.
```

Small differences (a few alerts more or less, a different second count) are normal. Run step 2 again if you like: events
already stored are skipped, so nothing is doubled; it only adds fresh decisions. The last lines print an **admin e-mail and
password** for the demo organisation: use them at `/docs` (Authorize button) to explore as an organisation admin.

### Things to try in `/docs` (http://127.0.0.1:8000/docs)

1. `POST /auth/login` with the demo admin, then **Authorize** with the token. `GET /alerts`, then `GET /alerts/{id}`.
2. As the demo admin, `GET /orgs/ws-demo` works; `GET /orgs` (all organisations) is refused: that is the platform owner's.
3. Log in as the **platform owner** and try `GET /alerts`: refused (403). The owner manages organisations but cannot read their data.
4. Try to send content: `POST /ingest/events` (API key from `POST /orgs/ws-demo/api-key`) with an attribute `"file_name": "x"`; it is refused.

## 3. Reading the results honestly

- **8 of 8 attacked accounts in the alerts is simulated data**, with attacks written by the same project as the detector
  (Phase 3.5). It shows the pipeline works from upload to alert. It is not an accuracy claim; CERT (Phase 4/5) and the
  Phase 9 evaluation carry the accuracy numbers.
- The alert list is about 87 alerts over 120 days of 60 users because the demo asks for alerts over all the history
  (`alert_days=200`). In normal running only the latest 3 days alert.
- `risk` is a rank inside the organisation (see `docs/backend.md`), not a probability.

## 4. Optional: PostgreSQL instead of the SQLite file

Not needed now (PostgreSQL arrives with Docker in Phase 10). If you want to see it: install PostgreSQL for Windows (or start
`docker compose up -d db` if Docker works for you; the compose file uses port 5433), create a database, then before steps 1 to 3
in each terminal set:

```
$env:DATABASE_URL = "postgresql+psycopg2://drift:drift@localhost:5433/drift"
```

Everything else is identical. (Tested here against PostgreSQL 16: all 76 new tests and the whole demo pass.)

## 5. If something fails

| You see | Likely cause | Fix |
|---|---|---|
| step 0 `MISSING ...` | packages not installed | `python -m pip install -r requirements.txt` |
| step 1 cannot open the database | wrong `DATABASE_URL`, or PostgreSQL not running | remove the variable to use the SQLite file |
| step 2 "cannot reach the server" | the server terminal is not running | start it (table above) |
| step 2 "port 9099 is busy" | an earlier demo still running | close it, run again |
| step 2 owner login refused | wrong e-mail/password (5 wrong tries lock the account for 15 minutes) | `python -m backend.app.cli reset-password you@example.com` |
| step 2 "Phase 3.5 data not found" | `data/processed/workspace_sim` missing | run Phase 3.5 steps 1 and 2 |
| step 3 "the demo has not run" | step 2 did not finish | run step 2 |
| server warns about the scheduler | harmless; the job runs hourly and only for organisations with new events | |

## 6. What this phase does NOT do

No dashboard (Phase 7). No live Google connection (dropped from the plan: data comes in as a CSV upload, Phase 6b). The backend scores with the Phase 3 engine; the federated
autoencoder is not wired into it yet. No HTTPS, e-mail or password reset by e-mail. One server process only. Details: `docs/backend.md`.
