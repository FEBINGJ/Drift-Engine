# Alert rule v2 (Phase 9): one alert per High episode

## The rule

| Alert | Raised when | Notes |
|---|---|---|
| `deterioration_high` | a stay's deterioration band goes **into High while the rule is armed** | A stay's first prediction already in High counts. After an alert the rule is **disarmed**. |
| `readmission_flag` | once, at ICU discharge, when the readmission score is above the screening cut-off (API value `Flagged`) | Unchanged from v1. The screen words it "above the screening cut-off", whatever message text is stored. |

**Re-arming.** After an alert the stay must spend at least `REARM_HOURS = 6` hours out of High (Low or Moderate). The time is measured from the stay's first
prediction out of High to its latest one, so two rows 6 hours apart are enough. A single Moderate row between two High rows does **not** re-arm the rule: High,
Moderate, High is one episode and gives one alert. The second and later alerts of a stay say "entered the High band **again**" in their message.

`REARM_HOURS = 0` gives back rule v1 (an alert at every rise into High). Every alert stores the `rule_version` that raised it.

One function (`_stay_alerts` in `backend/app/services/alert_rules.py`) holds the rule. The seed path (`deterioration_alerts`, a whole list) and the live
path (`deterioration_alert_for`, one new prediction plus the stay's earlier ones) both call it. A test tries all 729 band sequences of length 6 and checks
that the two paths agree.

## Why a cool-down at all

In cross-validation 51% of the 1,986 deterioration time points are in the High band (the threshold is the F1-best cut-off, and with a weak model F1 is best when
most rows are flagged). Rule v1 therefore raised **187** alerts on the 137 demo stays that have predictions: 93 stays alerted, one stay 10 times.

## What each re-arm time costs (measured, not guessed)

Reproduce with `python -m ml.evaluation.alert_cooldown_study` (no database needed).

| re-arm after | alerts | per 100 stay-days | events caught* | precision** | stays alerted | most on one stay |
|---|---|---|---|---|---|---|
| 0 h (rule v1) | 187 | 37.7 | 43% | 6.4% | 93 | 10 |
| **6 h (rule v2)** | **150** | **30.2** | **35%** | **5.3%** | 93 | 7 |
| 12 h | 133 | 26.8 | 31% | 5.3% | 93 | 7 |
| 18 h | 121 | 24.4 | 26% | 5.0% | 93 | 5 |
| 24 h | 114 | 23.0 | 26% | 5.3% | 93 | 5 |
| never (one alert per stay) | 93 | 18.7 | 19% | 4.3% | 93 | 1 |

\* of the 88 positive time points (an event within the next 24 h), the share that had an alert in the 24 h before or at them.
\** the share of alerts raised at a positive time point. The base rate is 4.4%.

Also tried and not used: a fixed cool-down after each alert (24 h: 168 alerts; 48 h: 140 alerts, 33% caught), and "alert again if the risk rises
by 1.5x or 2x while still High" (more alerts, no more events caught).

## What to conclude (and to say honestly)

- Every longer re-arm time removes alerts and caught events at about the same rate. **None makes an alert more likely to be right**; precision is
  5 to 6% against a base rate of 4.4%, because the model itself discriminates only a little (AUROC about 0.58).
- v2 is a modest step: it removes the quickest repeats (37 of the 187 alerts, 20%), keeps one alert per episode and costs 8 points of events caught. 6 h
  was chosen because it removes the flip-flops (High, Moderate, High within one step) without dropping clinically separate episodes.
- Most of the load comes from the **High threshold**, not from repeats: 93 of 137 stays alert under every rule. A better-discriminating model, or a
  threshold chosen for an alert budget instead of F1, would be the real fix; that is outside this project.
- This is measured on the same 100 patients the models were evaluated on, so treat it as a description of this demo data, not as a validated clinical rule.

## Moving an existing database to v2

```
python -m backend.app.seed.rebuild_alerts --dry-run     # shows what would change
python -m backend.app.seed.rebuild_alerts               # does it (one transaction; safe to run twice)
```

On the demo data it keeps 150 deterioration alerts (with their status, acknowledgement and notes), deletes the 37 **open** repeats and relabels the 69 readmission
alerts v2. An **acknowledged** alert that v2 would not have raised is left as it was (still labelled v1), because somebody acted on it. Alerts of patients
added through the app are not touched. A fresh `store_predictions` or `run_all` already produces v2 alerts.
