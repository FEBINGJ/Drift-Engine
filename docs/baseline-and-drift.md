# Baseline and drift (Phase 3, Layer 1)

How the engine decides that a user's day is unusual. Code: `engine/baseline/profile.py`, `engine/drift/scoring.py`,
`engine/drift/rules.py`, `engine/evaluation/metrics.py`. Only pandas and NumPy are used.

## The idea in four steps

1. **Personal baseline.** For each user and each feature, the engine looks at that user's own recent active days.
   "Active" matters: weekends and leave are skipped, otherwise they would drag every baseline towards zero.
2. **Two signals**, both measured in the user's own daily standard deviations:
   - **Spike**: today's value against the last 30 active days (today excluded). Catches a sudden unusual day.
   - **Drift**: the average of the last 14 active days against a 90-day reference that ends 14 days ago. Catches a slow
     change that the 30-day baseline would quietly get used to ("boiling frog").
3. **Peer check.** From each deviation the engine subtracts the **median deviation of the user's peer group on the same day**
   (same organisation, same group; groups with fewer than 5 active members that day use the whole organisation).
   If everybody's web use jumps in exam week, the median jumps with it and the individual deviations cancel. Only the user who
   differs from their peers stays high.
4. **Score and explain.**
   - Only increases count (more USB use is suspicious, less is not). The first logon time counts either way; the last logoff
     and the length of the day only count when they get later or longer.
   - Features are grouped into families (Logon, Devices, Removable media, File copying, E-mail, Web, New websites, Job sites,
     Cloud storage, Leak sites, Overall). Inside a family only the largest deviation counts, so five overlapping e-mail counters
     are not counted five times.
   - Raw score = square root of the sum of squares of the family scores, for spike and for drift, then combined the same way.
   - **Risk 0 to 100 = percentile of the day's raw score among all scored days of that organisation.**
     Risk 99 means "more unusual than 99% of the days seen". The alert budget is therefore explicit: risk >= 99 is the top 1% of days.
   - For days at or above risk 90 the engine writes the **top 3 contributing families**: the feature, today's value (or the recent
     average for drift) and the user's normal for it. That is the explanation the admin will see.

## Rules that keep it honest

- **No look-ahead.** A day's score uses only that day and earlier days. The Phase 3 gate re-scores the data with the future cut off
  and checks that no past score changes.
- **Warm-up.** A user is scored only after 14 active days of history. Drift needs 30 reference days.
- **Variance floor.** A small amount is added to every baseline variance (1 event for counts, 0.5 hour for times). Without it, a
  feature that is always zero would give an enormous score the first time it is 1.
- **Labels are never read** by the scoring. Only the evaluation step uses them, to measure the result.

## What it compares against

| Detector | What it is |
|---|---|
| Fixed rules | One limit per feature for everyone (the organisation-wide 99th percentile). Alerts only when a limit is exceeded. |
| Spike only | Today against the personal baseline, with the peer check |
| Spike + drift, no peer check | Adds the slow-drift signal |
| Spike + drift + peer check | The full engine |

All are compared on the same user-days and the same alert budget. The metrics are the day-level AUC, how many insiders are caught,
how many days after their window starts, and false alert days per normal user per 30 active days.

## Known limits (state them in the report)

- **A drift becomes the new normal.** After roughly the reference window (90 active days) a lasting change is part of the reference.
  The drift signal is meant to alert while the change is happening, not forever.
- **Peer check cannot see coordinated deviation.** If half or more of a peer group deviates on the same day, the median moves and
  the signal cancels. That is exactly what it does for exam week, and it is also how colluding insiders in one small group could hide.
- **Percentile risk is relative.** About 1% of days score 99 or more by construction, in a perfectly quiet organisation too. The
  admin dashboard should show bands (for example under 90 normal, 90 to 98 watch, 99 and above alert). A normal user's risk
  line moves anywhere under about 90 day to day; only the top matters. Phase 7 can use a display scale that makes that clearer.
- **Layer 1 only.** The learned model (federated autoencoder) comes in Phase 4 and is compared against this.
- **Group = department** for CERT. Groups smaller than 5 fall back to the organisation.

## Settings (`DriftConfig`)

`short_window=30`, `min_short=14`, `recent_window=14`, `min_recent=7`, `ref_window=90`, `min_ref=30`, `z_cap=10`,
`peer_min_group=5`, `use_peer=True`, `factors_min_risk=90`. Step 1 takes command-line options for the main ones.
