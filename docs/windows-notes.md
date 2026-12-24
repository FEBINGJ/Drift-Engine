# Windows notes

## What needs the decision, and when

| Phase | Uses | Blocked by Smart App Control? |
|---|---|---|
| 1 Data, 2 Features, 3 Baseline and drift | pandas, NumPy, matplotlib | No. These work on native Windows. |
| 4 Model, 5 Federated learning | PyTorch, scikit-learn (Isolation Forest, metrics), XGBoost, Flower | PyTorch and parts of scikit-learn were blocked on this laptop. Decide before Phase 4. |
| 6 Backend, 7 Dashboard | FastAPI, PostgreSQL, React | Usually no. |

## Smart App Control blocks PyTorch

On some Windows 11 laptops, Smart App Control blocks PyTorch's DLL (`DLL load failed ... An Application Control
policy has blocked this file`). Options:

1. **WSL2 (recommended).** Run Python, PyTorch and Flower inside Ubuntu. Smart App Control does not judge Linux programs.
   Keep the project inside the Linux file system (`~/drift-engine`), not under `C:\`.
2. **Turn Smart App Control off.** Windows Security, App & browser control, Smart App Control settings.
   Once off, it cannot be turned back on without resetting or reinstalling Windows.
3. **Docker** for the ML side.

If frontend build tools (for example esbuild, used by Vite) get blocked the same way, do the frontend in WSL too.

## Flower simulation

Flower's simulation mode uses Ray, which can be difficult on native Windows. Use WSL2, or run the federated rounds
with a plain Python loop.

## Ports

PostgreSQL in `docker-compose.yml` uses port 5433 so it does not clash with a local PostgreSQL on 5432.
