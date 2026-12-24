# Phase 1 runbook: Data

Goal: turn the raw CERT r4.2 files into clean, privacy-safe events in the common format, for a chosen set of
users split into 3 simulated organisations, and look at the data once before building features.

Phase 1 needs only pandas, NumPy, pydantic and matplotlib. Nothing that Smart App Control blocks.

## 1. Install the Phase 1 files

This zip only holds new and changed files, laid out relative to the project folder. It overwrites those files and
touches nothing else (your `venv`, `data/` and `.git` are safe).

PowerShell, from anywhere (change the first path to where you saved the zip):

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-1.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest
```

Expected: pytest ends with `26 passed` (8 from Phase 0, 18 new for Phase 1). One yellow deprecation warning about `httpx` from the Phase 0 health test is normal.

## 2. Running order

Run from `E:\drift-engine` with the venv active. Use `python`, not a bare script name.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| 1 | `python scripts/phase1/step1_inspect_raw.py` | Prints the real column names and sample rows (content masked) and checks them against what the adapter expects | Ends with `RESULT: the real files match what the adapter expects.` Seconds. |
| 1b (optional) | `python scripts/phase1/step1_inspect_raw.py --http` | Also reads the header of `http.csv` from the archive | Adds `[http.csv] columns: [...]`, `needed columns missing: none`. A few minutes. |
| 2 | `python scripts/phase1/step2_select_users.py` | Picks every insider plus 100 normal users per org, deals them into `cert-a/b/c` | A table with 3 orgs, about 120 to 125 users each, and roughly 70 insiders in total spread about evenly. Writes `data/processed/users.csv` and `selection.json`. Seconds. |
| 3 | `python scripts/phase1/step3_build_events.py` | Converts logon, device, file, email for the chosen users | A table of rows read vs events kept per source. Kept is a fraction of read (the chosen users are about a third of all users). Email is the slowest, a few minutes. Writes `data/processed/cert/events_*.csv.gz`. |
| 4a | `python scripts/phase1/step4_stream_http.py --limit-chunks 3` | Trial of the http stream on the first 1.5 million rows | Progress lines, then `Trial finished.` About a minute or two. Writes `events_http_trial.csv.gz` (ignored later). |
| 4b | `python scripts/phase1/step4_stream_http.py` | The full http stream: reads the whole archive through bz2, keeps only chosen users' web visits, never saves `http.csv` | Progress after every chunk, then `web visits kept: ...`. Long: expect tens of minutes, possibly an hour. Leave it running; if you stop it nothing half-written is left. |
| 5 | `python scripts/phase1/step5_eda.py` | Reads the event files, makes 4 charts, a summary and a report | Prints the report. Writes `outputs/phase1/` (4 PNGs, `eda_summary.json`, `eda_report.md`, `user_day_counts.csv.gz`). |
| 6 | `python scripts/phase1/step6_phase1_check.py` | The gate: validates every file | Every line `[PASS]`, then `PHASE 1 COMPLETE`. |

Use `step6_phase1_check.py --allow-no-http` only if you decide to skip step 4b for now.

### What to look at in the charts (step 5)

- `1_events_per_day.png`: five lines, one per source. http is the highest. Weekends show as dips. Nothing should be flat zero.
- `2_logon_hours.png`: most logons in working hours, a small tail at night. Insiders can look similar, which is the point: simple rules will not find them.
- `3_insider_window.png`: how many insiders are more active (device connects and file copies) inside their malicious window than outside it. Bars to the right of the dashed line at 1 are insiders who changed. If many sit near or below 1, those insiders are hard to catch by activity volume alone. That is a real finding for the report, not an error.
- `4_users_per_org.png`: three similar groups of bars.

## 3. If something does not match

Steps 1 to 4 stop with a `STOP:` message when a file has different columns than expected. It prints the columns
the file really has. Copy the whole message to Claude: the fix is one line in `engine/adapters/cert_adapter.py`.
This is why step 1 comes first. The column names in the adapter were written from the documented CERT format and
have been tested only on a mock copy of the files; step 1 is the first contact with your real ones.

## 4. Privacy rules the code enforces

- The `content` columns (e-mail text, file text, page text) are never read from disk.
- Names and e-mail addresses in LDAP are dropped. Only pseudonymous user ids (for example `ACM2278`) remain.
- `attributes` holds only these keys: `ext`, `recipients`, `external`, `size`, `attachments`, `domain`. Step 6 fails if anything else appears.
- `is_insider` and the insider window are ground truth for evaluation. They are never a model input.

## 5. Files added or changed in Phase 1

| Path | What |
|---|---|
| `engine/adapters/cert_adapter.py` | CERT adapter: raw files to events, LDAP to users, answers reader |
| `engine/adapters/cert_http.py` | Streams `http.csv` from the archive |
| `engine/adapters/cert_slice.py` | Chooses users and splits them into orgs (random or by department) |
| `engine/adapters/cert_io.py` | Writes and reads processed event files |
| `engine/tests/mock_cert.py`, `test_cert_adapter.py` | Mock CERT data and 18 tests |
| `scripts/phase1/` | `_common.py` and the six steps |
| `docs/phase-1-runbook.md`, `event-schema.md`, `roadmap.md`, `README.md` | Documentation |
| `requirements.txt`, `pyproject.toml`, `.gitignore` | SHAP and PyTorch moved out of the default install; `venv/` ignored |

## 6. Git

Commit the code and docs. `data/` and `outputs/` are git-ignored, so the dataset never goes to GitHub.

```
git add .
git commit -m "Phase 1: CERT adapter, user selection, event files, EDA"
```

## 7. Done means

`step6_phase1_check.py` prints `PHASE 1 COMPLETE`. Then say **Start Phase 2** and the feature table comes next
(per-user daily features built from `data/processed/cert/` and `user_day_counts.csv.gz`).
