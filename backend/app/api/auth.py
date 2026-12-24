"""auth endpoints (Phase 6): login, JWT, roles (platform owner, org admin)."""
from fastapi import APIRouter

router = APIRouter(prefix="/auth", tags=["auth"])
