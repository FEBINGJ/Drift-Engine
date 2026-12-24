# Phase 3.5 runbook: Google Workspace profile, adapter and simulator

Goal: make the engine understand Google Workspace activity (sign-ins, Drive, third-party apps) **before** we connect to a real
domain. Nothing here talks to Google. It builds three things and proves they work together:

1. **Feature profiles.** The feature list is now chosen by profile (`cert` for the CERT data, `workspace` for Google Workspace).
   The Phase 3 scoring takes the profile as a parameter and defaults to `cert`, so Phases 1 to 3 behave exactly as before.
2. **A Workspace adapter.** Turns Google Reports API records into the common event format, keeping metadata only.
3. **A Workspace simulator.** Produces a made-up domain with normal staff and injected attacks, in the same JSON shape the
   Reports API returns. A real domain has no labelled insiders and you do not have one yet; this is how the pipeline is tested.

Details of the mapping, the privacy rules and the feature list: `docs/workspace-events.md`.

**You need to set up nothing for this phase.** No Google account, no domain, no downloads. It uses only pandas, NumPy and
matplotlib (nothing Smart App Control blocks). Phase 3 should already be complete.

## 1. Install the Phase 3.5 files

The zip holds only new and changed files. It does not touch your `venv`, `data/`, `outputs/` or `.git`.

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-3-5.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pytest
```

Expected: `95 passed` (57 from Phases 0 to 3, 38 new) and the same one yellow `httpx` warning.

Four existing files were changed so that scoring can take a profile: `engine/schema/event.py` (7 new event types),
`engine/baseline/profile.py`, `engine/drift/scoring.py` and `engine/drift/rules.py`. The Phase 3 tests prove the default
behaviour is the same; your Phase 3 outputs stay valid and do not need to be re-run.

## 2. Running order

Run from `E:\drift-engine` with the venv active. Everything goes into new folders (`data/raw/workspace_sim`,
`data/processed/workspace_sim`, `outputs/phase3_5`), separate from your CERT data.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| 1 | `python scripts/phase3_5/step1_simulate.py` | Simulates 60 users for 120 days: normal work plus 8 attacked accounts (5 attack types) and a harmless "audit week" in one department | A few seconds. About 11,000 login, 113,000 Drive and 40 token items, `Attackers: 8`, the scenario counts, and the audit week dates. Writes `data/raw/workspace_sim/`. |
| 2 | `python scripts/phase3_5/step2_adapt.py` | Runs the Workspace adapter on the raw items and writes common-format events | About 124,000 events, 4 peer groups (`/Engineering`, `/Finance`, `/HR`, `/Sales`), the event types kept, `Skipped: none`, and `Privacy scan: clean`. |
| 3 | `python scripts/phase3_5/step3_build_features.py` | Builds the daily feature table with the workspace profile, in the Asia/Kolkata time zone | `7,190 user-days for 60 users (5,153 active), 27 behaviour features`, then a table of the busiest features. |
| 4 | `python scripts/phase3_5/step4_score_and_evaluate.py` | Scores every user-day with the Phase 3 engine and compares it with fixed rules; per attack type results; the audit-week check; a chart | Three detector rows at a 2% alert budget (all catch 8 of 8: these simulated attacks are blatant; the fixed rules raise about 0.9 false alert days per normal user per 30 days, the full engine about 0.26), a per-attack table where `right_family_in_top3` equals `accounts` for every row, and the audit week: a few percent alerted without the peer check, 0% with it. Writes `outputs/phase3_5/`. |
| 5 | `python scripts/phase3_5/step5_phase3_5_check.py` | The gate | Every line `[PASS]`, three `[INFO]` lines, then `PHASE 3.5 COMPLETE`. |

The simulation uses a fixed seed, so your numbers should match these or be very close (the counts may differ slightly with other
NumPy versions).

## 3. How to read the results

- **These are simulated attacks of a known size.** They prove the pipeline (adapter, time zone, features, scoring, explanations)
  works on Workspace-shaped data. They are **not** a measure of real accuracy: that comes from CERT in Phase 9, and from the
  injected scenarios on a real test domain in Phase 9 too.
- **To see how it behaves on harder attacks**, run step 1 with `--severity 0.3` (attacks at 30% of the size), then steps 2 to 4
  again. On the reference run the engine without the peer check caught 6 of 8, while the fixed rules and the full engine caught
  8 of 8, but the fixed rules needed about twice the false alerts (0.79 against 0.36 false alert days per normal user per 30
  days). With 8 attackers that is a hint, not a result.
- **`scenario_detection.csv` and `example_top3`.** For each attack type: how many accounts were caught, and which three factor
  families the engine named on the worst day. For `night_mass_download` expect `Drive downloads` first; for
  `external_share_burst`, `Drive sharing`; for `rogue_oauth_app`, `Third-party apps` among the three.
- **`workspace_examples.png`.** One attacked account per attack type (red dots = real attack days, dashed line = risk 99) and, in
  the last panel, the percentage of the audit-week department alerted per day with and without the peer check.
- **Audit week.** Everyone in `/Finance` downloads and views much more for one week. That is normal for them (an audit), not an
  attack. The peer check should absorb it. It is the same idea as the exam-week experiment in Phase 3.

## 4. Things learned while building it (worth a line in the report)

- **Rare security counters needed a smaller variance floor.** A count that is always zero (a Google-flagged suspicious sign-in,
  a first-ever country, a broad-scope app grant) scored too low on its first occurrence, because Phase 3 treats a jump from 0 to
  1 like an ordinary count. A new feature kind `rare` (floor 0.1 instead of 1.0) fixes it. Only the workspace profile uses it, so
  CERT results are unchanged. Before the change the `rogue_oauth_app` explanation did not mention third-party apps; after it, it does.
- **Time zone matters.** A 23:00 download in India is 17:30 in UTC. The Workspace builder reads days and hours in the
  organisation's time zone; a test proves it.
- **The percentile risk and the peer check behave as in Phase 3**, including the known limit: if half or more of a peer group
  deviates the same day, the peer check cancels it.

## 5. Known limits

- GeoIP is not bundled. The simulator passes its own stand-in; on real data `n_countries` and `n_new_countries` are 0 until a GeoIP
  lookup is plugged in in Phase 6b. "New IP" still works.
- Only `login`, `drive` and `token` are read. Gmail, Meet, Calendar and admin events are out of scope for the MVP.
- Several details of Google's live data are not verified until Phase 6b (list in `docs/workspace-events.md`, section 6).
- The "college" feature profile (attendance, gate scans) is added in Phase 8 in the same way.

## 6. If something fails

Copy the whole output, including the line that starts with `STOP:` or the traceback, and send it to Claude. The most likely
problem is a missing earlier step: each step says which one to run first.

## 7. What is next

Phase 4 (centralised model) needs your decision about Smart App Control first. Phase 6a (backend core) can start without it.
I will lay out the options and ask before starting Phase 4.
