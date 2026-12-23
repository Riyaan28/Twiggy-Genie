"""Build public and private SDK servers from the same registry."""

import json
from typing import Any
from urllib.parse import urlsplit

from mcp.server import Server
from mcp.server.auth.settings import AuthSettings
from mcp.server.context import ServerRequestContext
from mcp.server.transport_security import TransportSecurityMiddleware, TransportSecuritySettings
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
)
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.constants import MAX_REQUEST_BODY_BYTES
from app.core.context import current_caller
from app.core.errors import AppError, ErrorCode
from app.mcp.auth import StaticTokenVerifier, public_caller
from app.mcp.errors import ToolCallError, ToolErrorBody
from app.mcp.registry import ToolRegistry

VERSION = "2026.12.1"


class CheckTransportHeaders:
    """Validate the SDK allowlist before bearer authentication accesses storage."""

    def __init__(self, app: ASGIApp, settings: TransportSecuritySettings) -> None:
        self.app = app
        self.security = TransportSecurityMiddleware(settings)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            rejection = await self.security.validate_request(Request(scope))
            if rejection is not None:
                await rejection(scope, receive, send)
                return
        await self.app(scope, receive, send)


def build_server(registry: ToolRegistry, *, public: bool) -> Server[Any]:
    async def list_tools(
        ctx: ServerRequestContext[Any, Any], params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(tools=registry.tools(public=public))

    async def call_tool(
        ctx: ServerRequestContext[Any, Any], params: CallToolRequestParams
    ) -> CallToolResult:
        try:
            caller = public_caller() if public else current_caller.get()
            if caller is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            payload = await registry.invoke(
                params.name,
                params.arguments or {},
                caller,
                "mcp_public" if public else "genie_inmemory",
            )
        except (AppError, ToolCallError) as error:
            body = (
                ToolErrorBody.from_error(error)
                if isinstance(error, AppError)
                else ToolErrorBody(
                    code=error.code,
                    message=error.message,
                    details=error.details,
                    retryable=error.retryable,
                )
            )
            return CallToolResult(
                is_error=True, content=[TextContent(type="text", text=body.model_dump_json())]
            )
        return CallToolResult(
            structured_content=payload,
            content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        )

    return Server(
        "Twiggy Genie" if public else "Twiggy Genie Internal",
        version=VERSION,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


def build_public_server(
    registry: ToolRegistry, settings: Settings, verifier: StaticTokenVerifier
) -> Starlette:
    origin = settings.public_base_url.rstrip("/")
    deployed = settings.render_external_hostname
    if deployed:
        origin = f"https://{deployed}"
    authority = urlsplit(origin).netloc
    transport = TransportSecuritySettings(
        allowed_hosts=[
            authority,
            "localhost",
            "localhost:*",
            "127.0.0.1",
            "127.0.0.1:*",
            "[::1]",
            "[::1]:*",
        ],
        allowed_origins=[origin, *settings.allowed_origins_list],
    )
    app = build_server(registry, public=True).streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        max_request_body_size=MAX_REQUEST_BODY_BYTES,
        transport_security=transport,
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(origin + "/"),
            resource_server_url=AnyHttpUrl(origin + "/mcp"),
            required_scopes=["mcp"],
            validate_token_resource=False,
        ),
        token_verifier=verifier,
    )
    app.add_middleware(CheckTransportHeaders, settings=transport)
    return app


def build_genie_server(registry: ToolRegistry) -> Server[Any]:
    return build_server(registry, public=False)
