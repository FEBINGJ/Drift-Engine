# Phase 7 runbook: the dashboard (rebuilt)

The admin web app on top of the API from Phases 6a to 6c, in `dashboard/`. React 19, TypeScript, Tailwind 4, recharts. The look and the page
layout come from your Drift-proto prototype; every number on every page comes from the real backend (nothing is mock data).

This rebuild **replaces** the first Phase 7 dashboard. Backend changes are small and listed below: the file check now guesses more of
your column names and action words. `python -m pytest` now prints **277 passed** (276 from Phase 6c, plus one new test).

## What is in it

**Organisation admin** (one organisation, sees only its own data):

| Page | What it is for |
|---|---|
| Overview | Upload data and Score now at the top, what needs attention, the alerts that need a decision ("Review the first"), where users stand, how risk is worked out |
| Alerts | Tabs: Needs a decision, Suspicious, Lock requested, Safe, All. Filter by user, paging |
| One alert | Risk and its two parts, 60-day trace, "What stood out", what has been done, and the decision panel. After a decision: **Next open alert** |
| Users, one user | Search, highest risk first, department and peer group, one person's trace and alerts |
| Data Sources | The CSV upload, the API-key option, upload history (updates by itself while something is processing), the users file, sample files, refused-rows download |
| Upload | Drop a file. The columns, the action words and the date layout are guessed for you. You only correct what is wrong. "What would happen" updates by itself. Upload and score, then **Review N new alerts** |
| Reports | Alerts per day, by decision, by department, where users stand, recent uploads. Download CSV, Print or save as PDF. Real data only |
| Audit Logs | Who did what (never the content of anything) |
| Settings | General, Detection (alert level, the model: on/off, weight, train now), Lock callback, Data access (API key), Privacy, Security (password) |

**Platform owner:** Platform overview, Organisations, a **four-step new-organisation wizard** (details, first administrator, API key shown once,
hand-over checklist), one organisation (administrators: add, set password, disable; replace API key; disable the organisation),
Federated Learning (an honest explainer; the numbers come in Phase 9), Audit Logs, Account. The owner sees counts, never a user's activity.

Lock never locks anything by itself: it asks the organisation's own system, at the address in Settings, with a signed request.

## What changed in the backend

- `backend/app/services/mapping.py`: the file check also recognises `who` as the user column, and reads `view-doc`, `download-doc`,
  `edit-doc` (an action word plus doc/file/document/item) as `drive_view`, `drive_download`, `drive_edit`.
- `backend/tests/test_uploads.py`: one new test for this.

## Extract

Close any running `npm run dev` first. Then:

```powershell
Remove-Item E:\drift-engine\dashboard\src -Recurse -Force -ErrorAction SilentlyContinue
Expand-Archive -Path "$env:USERPROFILE\Downloads\phase-7-rebuild.zip" -DestinationPath E:\drift-engine -Force
```

The first line deletes the old dashboard's source (so no old file is left behind). The zip is an overlay: it adds the new `dashboard/`,
updates two backend files, this runbook, `README.md` and `docs/roadmap.md`. Nothing else is touched. The two small scripts from the first
Phase 7 (`scripts/phase7/`) are unchanged and not in this zip.

## Running order

Node is needed (you have v24.18.0). Use **`npm install`**, not `npm ci`. It installs new packages (Tailwind, recharts), so it takes a minute or two.

| # | Where | Command | Expected |
|---|---|---|---|
| 1 | terminal 1, in `E:\drift-engine` with the venv on | `python -m pytest` | `277 passed` |
| 2 | terminal 1 | `cd dashboard` | |
| 3 | terminal 1 | `npm install` | ends with `found 0 vulnerabilities` |
| 4 | terminal 1 | `npm test` | `# pass 14`, `# fail 0` |
| 5 | terminal 1 | `npm run build` | no TypeScript errors, ends with `built in ...s` (a "chunks are larger than 500 kB" note is normal) |
| 6 | **terminal 2**, in `E:\drift-engine` with the venv on | `python -m uvicorn backend.app.main:app --port 8000` | `Uvicorn running on http://127.0.0.1:8000`. Run only one server |
| 7 | terminal 1, in `dashboard` | `npm run dev` | `Local: http://localhost:5173/` |
| 8 | browser | open http://localhost:5173 | the new sign-in page (dark panel on the left, form on the right) |

The dashboard talks to the server through a proxy at `/api`. If the server is on another port: `$env:DRIFT_API="http://127.0.0.1:9000"` before `npm run dev`.

### Click-through (your Phase 6c demo organisation `ws-model`)

| # | Do this | Expected |
|---|---|---|
| 9 | Sign in with a wrong password | "Wrong e-mail or password." and you stay on the page |
| 10 | Sign in as the **platform owner** (the account from Phase 6a) | Platform overview with counts; `ws-model` in the organisations table |
| 11 | Organisations, open `ws-model`. Administrators, **Set password** for `admin@ws-model.example` (10 or more characters) | A confirmation. Note it down |
| 12 | Sign out (top right, your name). Sign in as `admin@ws-model.example` | Overview: four counts, a "Needs a decision" table with "drift X / model Y" under each risk, a ring chart of where users stand |
| 13 | Alerts. Open the top alert | Risk and its parts, a 60-day chart with the dashed alert level, "What stood out" bars, the Decision panel. **Lock is greyed out** with "Needs the address of your own system first" |
| 14 | Choose Safe, write a short note, **Mark safe** | A green "Decision saved. N alerts still waiting." bar with a **Next open alert** button. "What has been done" lists the decision |
| 15 | Press **Next open alert** | The next alert opens. You go through the queue without going back to the list |
| 16 | Settings, Detection | Alert level cards, then the model panel. Set the weight to 50% and Save model settings |
| 17 | **Lock test.** Terminal 3 (venv on, in `E:\drift-engine`): `python scripts/phase7/lock_receiver.py` | It asks for the secret. Leave it asking |
| 18 | Settings, Lock callback. Address `http://127.0.0.1:9100/lock`, **Save address** | The callback secret is shown once. Copy it, paste it in terminal 3, Enter: `Listening on http://127.0.0.1:9100/lock` |
| 19 | Open another alert. Choose "Lock the account", **Request lock** | "Lock requested" and "Your system received the request". Terminal 3: `Lock request for user ... signature OK.` |
| 20 | Stop terminal 3 (Ctrl+C). Request a lock on one more alert | "Your system did not accept the request", with **Send the request again**. Start the receiver again and press it: delivered |
| 21 | Reports | Counts and charts for the last 30 days. **Download CSV** saves `alerts-last-30-days.csv`. **Print or save as PDF** opens the print dialog without the side bar |
| 22 | Audit Logs | Newest first: Lock requested, Lock request delivered, Marked safe... Never any content |
| 23 | Make the window narrow | A menu button replaces the side bar; no sideways scrolling |

### Upload a file of your own (a new organisation)

| # | Do this | Expected |
|---|---|---|
| 24 | terminal 1: `cd ..` then `python scripts/phase7/make_demo_csv.py` | `Wrote data\synthetic\dashboard_demo_upload.csv: 4658 rows (2 of them broken on purpose).` |
| 25 | Sign out. As the owner: Organisations, **New organisation**. Step 1: id `college-demo`, name "Demo College", Workspace-style, Asia/Kolkata. Step 2: add `registrar@college-demo.example` with **Make one** (copy the password). Step 3: copy the API key, tick the box. Step 4: the hand-over checklist | The organisation page opens with one administrator |
| 26 | Sign out. Sign in as the registrar | Overview with "No activity yet" and **Upload your first file** |
| 27 | Upload your first file, then drop `data\synthetic\dashboard_demo_upload.csv` on the box | Step 2 opens by itself. User = `who`, Time = `when`, Action = `action`, Result = `result`, IP address = `ip` are already chosen. The layout is already "Day/month/year". The action words already have meanings (view-doc = drive_view, and so on) |
| 28 | Look at "What would happen" on the right | Would be saved **4,654**, Repeats **2**, Refused **2**, with the two reasons listed |
| 29 | **Upload and score** | Two ticks ("Saving your activity", "Scoring everyone"), then "**2 new alerts to review**" |
| 30 | **Review 2 new alerts** | The Alerts page with two open alerts (drift only, "no model") |
| 31 | Data Sources | One upload row: Saved 4,654, Repeats 2, Refused 2 with **Download list** (row numbers and reasons, never values) |
| 32 | Overview | 30 users, 4,654 events. Settings, Detection: 150 of 500 user-days, 5 of 21 days, so no model yet |

## Honest limits

- The sign-in token lives in the browser tab (`sessionStorage`) and is sent in a header. No HTTPS in development; put the server behind HTTPS before real use (Phase 10).
- The dev proxy is for `npm run dev` only. A production build (`dashboard/dist`) must be served from the same address as the API.
- All data is simulated. Reports count alerts and decisions; they do not say how often alerts were right. Accuracy is measured offline on CERT in Phase 9.
- The Federated Learning page explains the method and shows no results, on purpose: the comparison is Phase 9.
- There is no "analyst" role in the backend, so the prototype's role switcher is not here. There are two roles: platform owner and organisation admin.
- Light theme only. The side bar stays dark.
- A date layout is only guessed when the file makes it certain (a day above 12 somewhere). `02/03/2026` alone could be either, so you choose.
- There is no browser test in the zip (it would pull in a large download). Every page was walked through in a real browser while building.

Next: Phase 8, more organisations (a simulated college with attendance and gate scans, and the Workspace-style data as extra organisations).
