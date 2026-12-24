"""ingest endpoints (Phase 6): POST events (JSON) and CSV upload, API key per organisation."""
from fastapi import APIRouter

router = APIRouter(prefix="/ingest", tags=["ingest"])
