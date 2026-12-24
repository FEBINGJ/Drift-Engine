# ICU Risk Prediction: frontend (Phase 8)

A React + TypeScript web app for the ICU readmission and patient-deterioration prediction system. It shows the dashboard, the patient list, one page per patient (vital signs, labs, risk explanation, notes), alerts and settings, and lets a user add a patient, record vital signs and labs, and discharge. It talks to the FastAPI backend in `../backend` and to nothing else.

> Research prototype on public demo data (MIMIC-IV demo). Not for clinical use. The models are only slightly better than chance and are not clearly better than the NEWS2 / MEWS bedside scores; the screens say so.

## What you need

| Tool | Version | Check |
|---|---|---|
| Node.js | **22.12 or newer** (needed by the test runner; the app itself needs 20.19+) | `node -v` |
| The backend | running on `http://127.0.0.1:8000` with the demo data loaded (Phase 7) | open `http://127.0.0.1:8000/docs` |

## First run (PowerShell, from the project root)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Sign in with the demo users created by the seed step (`DEMO_CLINICIAN_PASSWORD` and `DEMO_ADMIN_PASSWORD` in your `.env`; you type them, they are never in the code).

`npm run dev` forwards every request that starts with `/api` to the backend on port 8000 (see `vite.config.ts`). That is why the browser never makes a cross-origin call and no CORS setting is needed.

## Commands

| Command | What it does |
|---|---|
| `npm run dev` | development server with live reload (port 5173) |
| `npm run typecheck` | the TypeScript compiler, no output files |
| `npm test` | unit and component tests (Vitest), 98 tests, about 10 seconds |
| `npm run build` | typecheck, then the production build in `dist/` |
| `npm run preview` | serves `dist/` on port 4173 (what the end-to-end tests use) |
| `npm run check:api` | fails if `src/api/schema.d.ts` is not what `openapi.json` produces |
| `npm run gen:api` | rewrites `src/api/schema.d.ts` from `openapi.json` |
| `npm run e2e` | browser tests against the real backend (see below) |

## How the frontend and the backend are kept from disagreeing

This was the main design goal. Nothing about the API is typed in twice.

1. The backend writes two files from its own code: `openapi.json` (every path, request and response shape) and `src/api/limits.generated.ts` (allowed ranges, names and units of the measurements, and the care units, read from the same code that validates requests).
   `python -m backend.app.export_frontend_contract`
2. `npm run gen:api` turns `openapi.json` into TypeScript types (`src/api/schema.d.ts`).
3. `src/api/client.ts` builds the API client from those types, so a wrong path, a missing parameter or a wrong field in a request body **does not compile**.
4. Fixed vocabularies (statuses, bands, roles, directions) are `Literal` types in the backend, so TypeScript sees exact unions, and a `switch` that forgets a value is a compile error.
5. Tests catch the rest: `tests/test_frontend_contract.py` (Python) fails while the two generated files are stale; `src/api/contract.test.ts` checks every endpoint the app calls exists in `openapi.json` and that the form limits match the request schemas.

**When you change the backend API**, run, in this order:

```powershell
# from the project root
python -m backend.app.export_frontend_contract
cd frontend
npm run gen:api
npm run typecheck      # shows every screen that needs a change
npm test
```

## End-to-end tests (optional, needs the running backend)

They drive the built app in a real browser against the real backend and database: sign-in, dashboard numbers against the API, filters and paging, every patient tab, adding a patient, recording vitals and labs, discharge, notes, acknowledging alerts (including the "somebody else got there first" case), and the administrator's replay controls. Each run changes the database: it adds live patients and notes, acknowledges a few open alerts, and moves then resets the replay clock. Run them on a database you can reload (`docs/seeding.md` shows how to re-seed), not on one you are demonstrating from.

```powershell
# terminal 1 (project root): the backend
uvicorn backend.app.main:app --port 8000
# terminal 2 (frontend/): build and serve the app
npm run build
npm run preview
# terminal 3 (frontend/): the tests. Type the two passwords yourself; they are the same values as in .env
$env:E2E_CLINICIAN_PASSWORD = Read-Host "clinician password"
$env:E2E_ADMIN_PASSWORD = Read-Host "admin password"
npx playwright install chromium     # once; downloads a test browser
npm run e2e
```

**Run these commands inside `frontend\`.** From the project root `npx playwright test` finds no `node_modules`, offers to download a second copy of Playwright and then fails with "Playwright Test did not expect test() to be called here" and with Vitest errors from the unit-test files (the settings file `playwright.config.ts` is in `frontend\`). If you see that, answer `n` to the download, `cd frontend` and run it again. If your own Chrome or Edge should be used instead of the downloaded test browser, set `$env:E2E_CHROMIUM_PATH` to its `chrome.exe` / `msedge.exe` first.

The first live prediction after the backend starts loads the models and can take 10 to 20 seconds on a slow laptop; the tests wait up to 60 seconds for it, so a first run is slower than the next ones. If you see `ECONNREFUSED 127.0.0.1:4173`, the preview is not running (or was started before this setting existed): stop it and run `npm run preview` again.

If the usernames in your seed are not `clinician.demo` / `admin.demo`, also set `E2E_CLINICIAN_USERNAME` / `E2E_ADMIN_USERNAME`. Windows Smart App Control can block the downloaded test browser; the unit tests (`npm test`) do not need a browser and are the part that matters most.

## Folder map

```
frontend/
  openapi.json                 written by the backend (do not edit)
  src/api/        schema.d.ts, limits.generated.ts (generated) + client, endpoints, hooks, types
  src/auth/       sign-in state
  src/components/ shared building blocks: ui, charts, forms, layout, toasts
  src/lib/        pure helpers (formatting, errors, risk wording, measurement checks), all unit-tested
  src/pages/      one file per screen; src/pages/patient/ holds the patient page's parts
  src/test/       test setup
  e2e/            browser tests
```

## Decisions worth knowing (and defending)

- **Login token in `sessionStorage`.** It disappears when the tab closes and is not sent anywhere except the API. The trade-off: script running on the page could read it, so the app avoids `dangerouslySetInnerHTML` and loads no third-party scripts. A production system would use an HttpOnly cookie plus CSRF protection; that is listed as future work.
- **Patient times are shown as the text the API sends.** Patient times in the demo data are shifted by decades and have no time zone, so they are never run through `Date`. Screens lead with hours since ICU admission, which is what the model uses.
- **Risk is drawn on a fixed 0 to 25 % scale** with the average marked and "×N the average" beside it. The bands (Low / Moderate / High) are set by the backend, not the screen; in this data about half of all time points fall in the High band, and the screen does not hide that.
- **Patient pages are never refreshed on a timer.** Opening one is written to the audit log, so polling would fill the log. Lists, the dashboard and alerts refresh every 30 seconds because the backend does not audit them.
- **Filters live in the address bar** (`/patients?status=in_icu&band=High`), so a reload or a shared link shows the same list, and a hand-edited address with nonsense values is ignored.
