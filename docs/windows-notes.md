# Windows notes

## What needs the decision, and when

| Phase | Uses | Blocked by Smart App Control? |
|---|---|---|
| 1 Data, 2 Features, 3 Baseline and drift | pandas, NumPy, matplotlib | No. These work on native Windows. |
| 4 Model, 5 Federated learning | PyTorch, scikit-learn (Isolation Forest, metrics), XGBoost, Flower | Were blocked on this laptop. **Decided: Smart App Control was turned off (Windows 11 26H2) and all of them now run natively** (Phase 4 step 0 checks it). |
| 6 Backend, 7 Dashboard | FastAPI, PostgreSQL, React | Usually no. |

## Smart App Control blocks PyTorch

On some Windows 11 laptops, Smart App Control blocks PyTorch's DLL (`DLL load failed ... An Application Control
policy has blocked this file`). Options:

1. **WSL2 (recommended).** Run Python, PyTorch and Flower inside Ubuntu. Smart App Control does not judge Linux programs.
   Keep the project inside the Linux file system (`~/drift-engine`), not under `C:\`.
2. **Turn Smart App Control off.** Windows Security, App & browser control, Smart App Control settings.
   Older Windows builds could not turn it back on without a reset or reinstall. Recent updates (checked December 2026) allow
   turning it back on from the same screen, provided optional diagnostic data is on and the device is not managed or in S mode;
   check on your own machine before relying on it. **This is the option used for this project.** Turn it back on after the project.
3. **Docker** for the ML side.

If frontend build tools (for example esbuild, used by Vite) get blocked the same way, do the frontend in WSL too.

## Flower simulation

Flower's own simulation mode uses Ray, which can be difficult on native Windows. Phase 5 does not use it: it runs Flower's
FedAvg strategy and message types through an in-process stand-in for the network (`engine/federated/simulation.py`), so it
needs only `python -m pip install flwr==1.32.1`. Flower 1.32.1 and all its dependencies have Windows wheels for Python 3.14.

## Backend (Phase 6a)

The backend packages (FastAPI, uvicorn, SQLAlchemy, Alembic, APScheduler 3, PyJWT, python-multipart, psycopg2-binary) all have Windows wheels for Python 3.14
(checked with `pip download --python-version 3.14 --platform win_amd64`); step 0 of Phase 6a confirms it on your machine. By default the database is
a SQLite file, so no server has to be installed. Run uvicorn without `--workers`: the scheduler lives inside the process. If Windows Defender Firewall asks
about Python opening port 8000, allow it for private networks only (or cancel: 127.0.0.1 works without it).

## Ports

The API uses port 8000, the demo's lock receiver 9099. PostgreSQL in `docker-compose.yml` uses port 5433 so it does not clash with a local PostgreSQL on 5432.
