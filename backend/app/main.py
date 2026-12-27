"""Twiggy Genie Workflow 5 — FastAPI application factory (Phase 0 skeleton)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app.agent.checkpointer import open_checkpointer
from app.agent.deps import Deps
from app.agent.graph import build_graph
from app.agent.llm.router import LlmRouter
from app.api.routers.auth import router as auth_router
from app.api.routers.catalogue import router as catalogue_router
from app.api.routers.commerce import router as commerce_router
from app.api.routers.conversations import router as conversations_router
from app.api.routers.eval import router as eval_router
from app.api.routers.groups import router as groups_router
from app.api.routers.health import router as health_router
from app.api.routers.me import router as me_router
from app.api.routers.public import router as public_router
from app.api.routers.suggestions import router as suggestions_router
from app.api.routers.testhooks import CommerceClock
from app.api.routers.testhooks import router as testhooks_router
from app.core.clock import SystemClock
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.core.ratelimit import RateLimiter
from app.db.engine import dispose_engine, get_session_factory
from app.mcp.auth import StaticTokenVerifier
from app.mcp.gateway import open_gateway
from app.mcp.registry import ToolRegistry
from app.mcp.server import build_genie_server, build_public_server
from app.mcp.tools_core import core_specs
from app.mcp.tools_genie import genie_specs
from app.middleware.body_limit import BodySizeLimitMiddleware
from app.middleware.errors import register_exception_handlers
from app.middleware.request_id import RequestIdMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.services.auth import AuthService
from app.services.cart import CartService
from app.services.catalogue import CatalogService
from app.services.confirmation import ConfirmationService
from app.services.context_loader import ContextLoader
from app.services.conversations import ConversationService
from app.services.groups import GroupService
from app.services.orders import OrderService
from app.services.profile import ProfileService
from app.services.suggestions import SuggestionService
from app.services.token_service import TokenService
from app.services.tool_audit import ToolAuditService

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
        if manage_database:
            cfg.validate_auth_startup()
        factory = get_session_factory(cfg)
        clock = application.state.commerce_clock
        catalogue = CatalogService(factory, cfg, clock)
        registry = ToolRegistry(
            core_specs(
                catalogue,
                CartService(factory, cfg, clock),
                ConfirmationService(factory, cfg, clock),
                OrderService(factory, cfg, clock),
            )
            + genie_specs(
                catalogue,
                GroupService(factory, cfg, clock),
                SuggestionService(factory, clock, strict_open_hours=cfg.enforce_open_hours),
                CartService(factory, cfg, clock),
            ),
            ToolAuditService(factory),
        )
        sdk = build_public_server(
            registry, cfg, StaticTokenVerifier(lambda: TokenService(factory, cfg))
        )
        application.state.mcp_http = sdk
        application.state.tool_registry = registry
        try:
            async with AsyncExitStack() as stack:
                if manage_database:
                    application.state.checkpointer = await stack.enter_async_context(
                        open_checkpointer(cfg.database_url)
                    )
                    await AuthService(factory, cfg).sweep_eval()
                await stack.enter_async_context(sdk.router.lifespan_context(sdk))
                application.state.tool_gateway = await stack.enter_async_context(
                    open_gateway(build_genie_server(registry), registry)
                )
                checkpoint = getattr(application.state, "checkpointer", None)
                graph = build_graph().compile(checkpointer=checkpoint)
                llm_client = httpx.AsyncClient()
                await stack.enter_async_context(llm_client)
                application.state.conversation_service = ConversationService(
                    factory,
                    graph,
                    checkpoint,
                    lambda caller: Deps(
                        caller,
                        ContextLoader(ProfileService(factory), CartService(factory, cfg), factory),
                        application.state.tool_gateway,
                        LlmRouter(cfg, llm_client),
                        SystemClock(),
                        ToolAuditService(factory),
                        catalogue=catalogue,
                    ),
                )
                yield
        finally:
            application.state.mcp_http = None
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
            "MCP-Protocol-Version",
            "MCP-Session-Id",
            "Mcp-Method",
            "Mcp-Name",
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
    application.include_router(conversations_router)
    application.include_router(suggestions_router)
    application.include_router(groups_router)
    if cfg.enable_test_hooks and not cfg.is_production:
        application.include_router(testhooks_router)

    class PublicMcpEndpoint:
        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            sdk = getattr(application.state, "mcp_http", None)
            if sdk is None:
                await Response(status_code=503)(scope, receive, send)
                return
            await sdk(scope, receive, send)

    endpoint = PublicMcpEndpoint()
    application.router.routes.extend(
        [
            Route("/mcp", endpoint=endpoint),
            Route("/.well-known/oauth-protected-resource/mcp", endpoint=endpoint),
        ]
    )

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
