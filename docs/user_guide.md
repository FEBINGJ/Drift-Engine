# User guide

How to use the dashboard, and how to read what it shows. This is a research prototype built on a public demo dataset: **it is not for clinical use**, and the screens say so.

## 1. Signing in

Open http://127.0.0.1:5173 (after starting the backend and `npm run dev`; see the README). Sign in with one of the two demo accounts. The names are `clinician.demo` and `admin.demo` unless you changed them in `.env`; the passwords are the ones you put in `.env` yourself.

| Role | Can do |
|---|---|
| Clinician | Read everything; add patients, record vitals and labs, discharge, write notes, acknowledge alerts |
| Administrator | Everything a clinician can, plus the replay controls (Advance, Play, Pause, Reset) and the audit log |

After 5 wrong passwords a user name is locked for 15 minutes. A login lasts 60 minutes; after that you are sent back to sign-in with "Your session has ended".

## 2. The idea of the replay

The demo patients are recorded ICU stays. So that the dashboard looks like a hospital in progress, a **replay clock** shows each patient only the data up to "now" and moves forward in steps of 6 patient hours. At step 0 every stay has only just started; each step reveals six more hours and a new prediction. When every stay has been discharged, the replay is finished and Reset starts it again.

Only an administrator can move the clock.

## 3. Dashboard

- **Replay bar** (administrators): **Advance** moves one step. **Play** advances by itself, one step at a time, at 6 s, 3 s or 1 s per step; it stops by itself when the replay finishes, on an error, on Pause or Reset. **Reset** puts every stay back to its start (it asks first).
- **Four tiles**: *In ICU now*, *High deterioration risk* (latest prediction in the High band), *Readmission above cut-off* (at ICU discharge) and *Open alerts*. Each tile opens the matching filtered list.
- **Highest-risk patients**: the eight stays with the highest deterioration score now.
- **Open alerts**: the newest unacknowledged alerts.

## 4. Patients

A table of every stay. Search by patient ID; filter by status, band, care unit and open alerts; sort by clicking a column heading. The filters are kept in the web address, so a filtered list can be bookmarked.

## 5. A patient's page

The header shows who the patient is, the status (in ICU or discharged), whether the stay comes from the dataset or was entered on screen, and "as of" which time. Five tabs:

- **Overview**: the deterioration and readmission results, the five biggest factors, four 48-hour charts and this stay's alerts.
- **Vitals** and **Labs**: charts and tables; choose a window (12 h, 24 h, 48 h, whole stay).
- **Risk**: the full explanation (section 6).
- **Notes**: free-text notes with the author and time; a character counter shows the limit.

Dataset stays are read-only, because their readings follow the replay clock. A stay that you add through **Add patient** is "live": it offers **Record vitals**, **Add labs** and **Discharge**. Every save shows the new prediction, any alert it raised and cautions about missing inputs, before the window closes.

## 6. Reading a prediction

Each prediction shows:

| Item | Meaning | Be careful |
|---|---|---|
| **Risk (%)** | The model's calibrated chance of the event: starting ventilation or dying within the next 24 hours (deterioration), or ICU readmission within 30 days (readmission) | The average rate is 4.4% and 16%. Calibrated risks stay close to these averages (3% to 7%, 6% to 26%), so the number carries little information about one patient |
| **Band** | Low, Moderate or High (deterioration only). Shown with how often the event really happened in that band | Observed rates are 3.2%, 3.7% and 5.6%. The gap is not confirmed, and about half of all time points are High |
| **Reference scores** | NEWS2 and MEWS from the same readings, with their standard bands | NEWS2 and MEWS did at least as well as the model, so look at them too |
| **Factors** | The inputs that pushed the score up or down, with the patient's own value, direction and relative size (large, medium, small) | They describe the model, not causes. The ranking of inputs is unstable between refits |
| **Cautions** | Missing or old inputs, an unusual value, a stay still early on | A missing input is never shown as zero |
| **About the model** | Cross-validated AUROC with its range and the verdict "no clear winner" | AUROC 0.5 is chance; the models score about 0.58 and 0.59 |

For a **discharged** stay the page opens the newest stored deterioration prediction (a current one is not made by design) and shows the readmission result. The drop-down on the Risk tab opens any earlier prediction of the stay and its explanation.

## 7. Alerts

Two kinds:

- **Deterioration (High)**: raised when a stay enters the High band. After an alert the rule is switched off for that stay until it has spent at least 6 hours out of High; a second alert then says "entered the High band again". Without this rule one stay raised up to 10 alerts (`docs/alert_rule.md`).
- **Readmission alert**: raised once, at ICU discharge, when the readmission score is **above the screening cut-off** (the API calls this `Flagged`). The screen says "Above cut-off" or "Below cut-off" on purpose: it is not a prediction that the patient will come back. In cross-validation about 16% of stays above the cut-off were readmitted, against 16.4% of all stays, so treat it as a screening signal only. The card shows this note.

On **Alerts**, switch between Open, Acknowledged and All, and press **Acknowledge** to clear one. If a colleague acknowledged it first, you are told and the list refreshes. New alerts also appear as a short toast and in the bell at the top.

## 8. Add patient

Four steps: **Basic info**, **Vital signs**, **Lab results**, **Review**. Each step is checked before you can continue, with the same limits as the server (for example heart rate 20 to 250). Vitals and labs are optional; leave a box empty if it was not measured. If the server refuses something, the wizard jumps back to the step that holds that field. After saving you see the first prediction and can open the patient or add another.

## 9. Settings (and the audit log)

Your account, the limits used by the forms, a short "about" and, for administrators, the **audit log**: who signed in, who looked at which patient, who wrote or acknowledged what, and refused attempts. A successful patient view is recorded once per person and record per 15 minutes. Passwords and tokens are never in the log.

## 10. If something goes wrong

| What you see | Do this |
|---|---|
| "Cannot reach the server" | Start the backend (`uvicorn backend.app.main:app --reload`) and check http://127.0.0.1:8000/health |
| Server will not start: SECRET_KEY | Put a long random `SECRET_KEY` in `.env` (README, step 2) |
| Sign-in says locked | Wait 15 minutes, or try the right password; the lock is per user name |
| Lists look empty | Run `python -m backend.app.seed.run_all`, then `python -m backend.app.seed.verify_all` |
| Replay stuck at the end | An administrator presses Reset |
| A form says a value is out of range | The message names the allowed range; use that unit |
