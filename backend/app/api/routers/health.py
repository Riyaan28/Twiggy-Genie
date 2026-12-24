"""Health endpoints (SRS Chapter 13.8 & 43.8)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from sqlalchemy import text

from app.db.engine import get_session_factory

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    """Liveness probe. Must never query the database or external providers."""
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request) -> dict[str, str]:
    """Readiness probe that checks the database without exposing internals."""
    try:
        factory = get_session_factory(request.app.state.settings)
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception:
        return {"status": "degraded"}
