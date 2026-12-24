# Phase 2 runbook: Features

Goal: turn the Phase 1 events into one row per user per day, a "behaviour fingerprint" of about 30 numbers
(logons, after-hours activity, USB connects, file copies, e-mails, web visits, first-time PCs and websites,
risky-site categories). Phase 3 learns each user's normal from this table and measures drift against it.

Phase 2 needs only pandas, NumPy and matplotlib. Nothing that Smart App Control blocks, and no new downloads.
You do not need to do anything except run the steps below. Phase 1 must be complete first.

## 1. Install the Phase 2 files

The zip holds only new and changed files. It does not touch your `venv`, `data/`, `outputs/` or `.git`.

```
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-2.zip" -DestinationPath E:\drift-engine -Force
cd E:\drift-engine
venv\Scripts\Activate.ps1
python -m pytest
```

Expected: `40 passed` (26 from Phases 0 and 1, 14 new for Phase 2). The same one yellow `httpx` warning as before is normal.

## 2. Running order

Run from `E:\drift-engine` with the venv active.

| Step | Command | What it does | Expected result |
|---|---|---|---|
| 1 | `python scripts/phase2/step1_build_features.py` | Reads the Phase 1 event files in chunks and builds the daily feature table, plus a separate labels file | Progress per file, then a summary. Roughly 150,000 to 190,000 feature rows (about 370 users times about 500 days), about 120,000 to 140,000 of them active days, 31 behaviour features, about 70 insiders. Event count equals the sum of your Phase 1 event rows. Takes a few minutes (my estimate; I could only time it on synthetic data). Writes `data/processed/features/`. |
| 2 | `python scripts/phase2/step2_feature_eda.py` | Compares features of normal users and insiders (after a 30-day warm-up), makes 4 charts and a table | Prints the report. Writes `outputs/phase2/` (4 PNGs, `feature_stats.csv`, `feature_report.md`). Seconds. |
| 3 | `python scripts/phase2/step3_phase2_check.py` | The gate: validates the table | Every line `[PASS]`, then `PHASE 2 COMPLETE`. Add `--skip-count` to skip re-counting the Phase 1 rows (saves about a minute). |

## 3. How to read the results

- `1_feature_sparsity.png`: how often each feature is not zero. Rare features (leak sites, job sites) fire on only a few
  days. That is expected and is why Phase 3 uses each user's own history instead of a fixed threshold.
- `2_insider_vs_normal.png`: the most useful chart. Red bars are features that rise when an insider is inside their
  malicious window, compared with normal users. Expect off-hours device connects, file copies and job-site or
  cloud-storage visits near the top. Features near zero cannot help detect insiders on this dataset, and that is a
  finding for the report, not an error.
- `3_week_profile.png`: busy weekdays, quiet weekends.
- `4_correlation.png`: dark blocks are features that say nearly the same thing. The report lists pairs above 0.95
  (for example `logon_count` and `logoff_count`). We keep both for explanations, and Phase 4 can drop duplicates for the model.
- `feature_stats.csv`: the numbers behind the charts, one row per feature.

## 4. Things to know

- **Labels are separate.** `user_day_labels.csv.gz` holds `is_insider` and `in_window`. They are for evaluation only and are
  never inside the feature table, so a model cannot cheat.
- **Dense calendar.** Every day from a user's first to last event has a row. Quiet days are zeros with `active = 0`.
- **Warm-up.** `n_new_pcs` and `web_new_domains` are large in a user's first weeks because everything is new. Phase 3 skips the first
  days (`user_day_index`).
- **Working day.** Off hours means before 07:00, from 19:00, or weekends. If the Phase 1 logon-hour chart suggests a
  different day, rebuild with `python scripts/phase2/step1_build_features.py --work-start 8 --work-end 18`.
- **Failed logons** are always 0 on CERT. The simulated college in Phase 8 supplies them.
- **Site categories** are a keyword list in `engine/features/catalog.py`. You can add domains there and rebuild.
- Full definitions: `docs/feature-dictionary.md`.

## 5. Files added or changed in Phase 2

| Path | What |
|---|---|
| `engine/features/catalog.py` | Feature names, groups, working hours, site-category lists |
| `engine/features/builder.py` | Incremental daily feature builder, labels helper, file reader |
| `engine/tests/test_features.py` | 14 tests with hand-checked numbers |
| `scripts/phase2/` | `_common.py` and the three steps |
| `docs/feature-dictionary.md`, `phase-2-runbook.md`, `roadmap.md`, `README.md` | Documentation |

## 6. Git

```
git add .
git commit -m "Phase 2: daily per-user feature table"
```

## 7. Done means

`step3_phase2_check.py` prints `PHASE 2 COMPLETE`. Then say **Start Phase 3**: per-user rolling baselines, drift scores
and peer-group comparison. Phase 3 uses only pandas and NumPy, so the Smart App Control decision (PyTorch, scikit-learn)
is not needed until Phase 4 (see `docs/windows-notes.md`).
