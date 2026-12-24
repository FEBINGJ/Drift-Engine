"""alerts endpoints (Phase 6): list, detail, mark Safe / Suspicious, Lock (sends the callback)."""
from fastapi import APIRouter

router = APIRouter(prefix="/alerts", tags=["alerts"])
