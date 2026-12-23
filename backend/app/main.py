"""Twiggy Genie Workflow 5 — FastAPI application factory (Phase 0 skeleton)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agent.checkpointer import open_checkpointer
from app.api.routers.auth import router as auth_router
from app.api.routers.catalogue import router as catalogue_router
from app.api.routers.commerce import router as commerce_router
from app.api.routers.eval import router as eval_router
from app.api.routers.health import router as health_router
from app.api.routers.me import router as me_router
from app.api.routers.public import router as public_router
from app.api.routers.testhooks import CommerceClock
from app.api.routers.testhooks import router as testhooks_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.core.ratelimit import RateLimiter
from app.db.engine import dispose_engine, get_session_factory
from app.middleware.body_limit import BodySizeLimitMiddleware
from app.middleware.errors import register_exception_handlers
from app.middleware.request_id import RequestIdMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.services.auth import AuthService

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(settings: Settings | None = None, *, manage_database: bool = True) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    cfg = settings if settings is not None else get_settings()
    cfg.validate_runtime()
    configure_logging(cfg.log_level)

    docs_url = "/docs" if cfg.docs_enabled else None
    redoc_url = "/redoc" if cfg.docs_enabled else None
    openapi_url = "/openapi.json" if cfg.docs_enabled else None

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if not manage_database:
            yield
            return
        cfg.validate_auth_startup()
        try:
            async with open_checkpointer(cfg.database_url) as saver:
                application.state.checkpointer = saver
                await AuthService(get_session_factory(cfg), cfg).sweep_eval()
                yield
        finally:
            await dispose_engine()

    application = FastAPI(
        title="Twiggy Genie API",
        version="0.1.0",
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        lifespan=lifespan,
    )

    application.state.settings = cfg
    application.state.order_streams = {}
    application.state.commerce_clock = CommerceClock()
    application.state.rate_limiter = RateLimiter()

    # Middleware order: outer-most executes first on request.
    application.add_middleware(BodySizeLimitMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Participant-Secret",
            "Last-Event-ID",
            "X-Test-Hook-Key",
        ],
        expose_headers=["X-Request-ID", "X-Twiggy-Unrecognized-Allergens", "Retry-After"],
    )
    application.add_middleware(SecurityHeadersMiddleware, is_production=cfg.is_production)
    application.add_middleware(RequestIdMiddleware)

    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(me_router)
    application.include_router(eval_router)
    application.include_router(public_router)
    application.include_router(catalogue_router)
    application.include_router(commerce_router)
    if cfg.enable_test_hooks and not cfg.is_production:
        application.include_router(testhooks_router)

    if (STATIC_DIR / "index.html").is_file():

        @application.get("/restaurants", include_in_schema=False)
        async def browse_spa() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

        @application.get("/restaurants/{restaurant_id}", include_in_schema=False)
        async def menu_spa(restaurant_id: str) -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

        application.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="spa")

    get_logger("app.main").info("app_initialized", env=cfg.app_env)
    return application


app = create_app()
