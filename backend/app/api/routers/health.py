"""Health endpoints (SRS Chapter 13.8 & 43.8)."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    """Liveness probe. Must never query the database or external providers."""
    return {"status": "ok"}
