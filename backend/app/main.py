"""FastAPI entry point. Run with: uvicorn backend.app.main:app --reload"""
from fastapi import FastAPI

from backend.app.api import alerts, auth, ingest, orgs, users

app = FastAPI(title="Drift Mining API", version="0.1.0")

for module in (auth, ingest, alerts, users, orgs):
    app.include_router(module.router)


@app.get("/health", tags=["system"])
def health() -> dict:
    return {"status": "ok"}
