"""End-to-end MCP protocol, authentication and gateway contracts."""

import asyncio
import json
import os
from typing import Any
from uuid import UUID, uuid4

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent
from sqlalchemy import delete, select

from app.core.clock import FakeClock
from app.core.config import Settings
from app.db.engine import get_session_factory
from app.main import create_app
from app.mcp.errors import ToolCallError
from app.mcp.gateway import InMemoryMcpGateway, RegistryGateway, open_gateway
from app.mcp.server import build_genie_server
from app.models.agent import ToolAudit
from app.models.identity import User
from app.services.token_service import TokenService

PUBLIC = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


async def test_public_mcp_and_private_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        app_env="test",
        public_base_url="http://localhost:8000",
        render_external_hostname="",
        token_pepper="local-mcp-test-pepper-0000000000000000",
        strict_open_hours=False,
        database_url=os.environ.get(
            "DATABASE_URL", "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy"
        ),
    )
    app = create_app(settings, manage_database=False)
    app.state.commerce_clock = FakeClock()
    base = "http://localhost:8000"
    async with app.router.lifespan_context(app):
        factory = get_session_factory(settings)
        ids: list[UUID] = []
        try:
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url=base
            ) as http:
                challenge = await http.post("/mcp", json={})
                assert (
                    challenge.status_code == 401
                    and "resource_metadata=" in challenge.headers["www-authenticate"]
                )
                metadata = await http.get("/.well-known/oauth-protected-resource/mcp")
                assert metadata.json()["resource"] == base + "/mcp"
                assert (await http.get("/genie-mcp")).status_code == 404
                assert (
                    await http.post("/mcp", headers={"Authorization": "Bearer bad"}, json={})
                ).status_code == 401

                async def issue() -> str:
                    response = await http.post(
                        "/api/eval/token", json={"diet": "veg", "city": "Bengaluru"}
                    )
                    assert response.status_code == 200, response.text
                    return str(response.json()["token"])

                raw, other = await issue(), await issue()
                verifier = TokenService(factory, settings)
                caller, stranger = await verifier.verify(raw), await verifier.verify(other)
                ids.extend([UUID(caller.user_id), UUID(stranger.user_id)])
                headers = {"Authorization": f"Bearer {raw}"}
                initialize: dict[str, Any] = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "contract", "version": "1"},
                    },
                }
                for unsafe, codes in (
                    ({"Host": "invalid.example"}, {421, 403}),
                    ({"Origin": "https://invalid.example"}, {403}),
                ):
                    response = await http.post(
                        "/mcp",
                        headers={
                            **headers,
                            "Accept": "application/json, text/event-stream",
                            **unsafe,
                        },
                        json=initialize,
                    )
                    assert response.status_code in codes, response.text
                http.headers.update(headers)
                async with Client(
                    streamable_http_client(base + "/mcp", http_client=http),
                    mode="legacy",
                    cache=None,
                ) as client:
                    listing = (await client.list_tools()).tools
                    assert {tool.name for tool in listing} == PUBLIC
                    assert all(
                        tool.input_schema["additionalProperties"] is False
                        and tool.output_schema
                        and tool.annotations
                        for tool in listing
                    )
                    gateway = app.state.tool_gateway
                    assert isinstance(gateway, InMemoryMcpGateway)
                    fallback = RegistryGateway(app.state.tool_registry)
                    assert len(app.state.tool_registry.tools(public=False)) == 15

                    async def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
                        result = await client.call_tool(name, args)
                        assert not result.is_error, result.content
                        assert isinstance(result.structured_content, dict)
                        return result.structured_content

                    async def error(name: str, args: dict[str, Any], code: str) -> None:
                        result = await client.call_tool(name, args)
                        assert result.is_error
                        assert isinstance(result.content[0], TextContent)
                        payload = json.loads(result.content[0].text)
                        assert set(payload) == {"code", "message", "details", "retryable"}
                        assert payload["code"] == code

                    checks: list[tuple[str, dict[str, Any]]] = [
                        ("search_restaurants", {"exclude_allergens": ["nuts"], "limit": 2}),
                        ("view_cart", {}),
                        *[("get_menu", {"restaurant_id": f"R{i:03d}"}) for i in range(1, 13)],
                        *[
                            ("search_restaurants", {"city": city, "limit": 1})
                            for city in (
                                "Bengaluru",
                                "Pune",
                                "Mumbai",
                                "Delhi",
                                "Hyderabad",
                                "Chennai",
                            )
                        ],
                    ]
                    assert len(checks) == 20
                    for name, args in checks:
                        assert await call(name, args) == await gateway.call(name, args, caller)
                        assert await call(name, args) == await fallback.call(name, args, caller)
                    await error("place_order", {}, "CONFIRMATION_REQUIRED")
                    await error("add_to_cart", {"dish_id": "D0002"}, "DIET_BLOCKED")
                    await error("view_cart", {"user_id": stranger.user_id}, "VALIDATION_ERROR")
                    assert (
                        await call(
                            "add_to_cart", {"dish_id": "D0001", "mode": "set", "quantity": 2}
                        )
                    )["total"] == 686
                    views = await asyncio.gather(
                        *(
                            gateway.call("view_cart", {}, principal)
                            for principal in [caller, stranger] * 25
                        )
                    )
                    assert [item["total"] for item in views] == [686, 0] * 25
                    assert (await fallback.call("view_cart", {}, stranger))["total"] == 0

                    def failed_client(*args: object, **kwargs: object) -> Client:
                        raise RuntimeError("Simulated SDK startup failure")

                    with monkeypatch.context() as patch:
                        patch.setattr("app.mcp.gateway.Client", failed_client)
                        registry = app.state.tool_registry
                        async with open_gateway(build_genie_server(registry), registry) as degraded:
                            assert isinstance(degraded, RegistryGateway)
                            assert (await degraded.call("view_cart", {}, caller))["total"] == 686
                    with pytest.raises(ToolCallError) as deferred:
                        await gateway.call(
                            "preview_group_order",
                            {
                                "group_id": "00000000-0000-0000-0000-000000000001",
                                "expected_version": 1,
                            },
                            caller,
                        )
                    assert deferred.value.code == "NOT_FOUND"
                    confirmation = (await call("preview_order", {}))["confirmation_id"]
                    order = await call("place_order", {"confirmation_id": confirmation})
                    assert (await call("track_order", {"order_id": order["order_id"]}))[
                        "status"
                    ] == "PLACED"
                    assert (await call("cancel_order", {"order_id": order["order_id"]}))[
                        "status"
                    ] == "CANCELLED"

                assert (await http.post("/api/auth/logout")).status_code == 204
                assert (await http.post("/mcp", json=initialize)).status_code == 401
                signup = await http.post(
                    "/api/auth/signup",
                    json={
                        "email": f"mcp-{uuid4().hex}@example.com",
                        "password": "Unique phrase for MCP 1905",
                        "name": "MCP test",
                    },
                )
                assert signup.status_code == 201, signup.text
                ids.append(UUID(signup.json()["user"]["id"]))
                http.headers["Authorization"] = f"Bearer {signup.json()['token']}"
                personal = await http.post("/api/me/tokens", json={"label": "MCP test"})
                assert personal.status_code == 201, personal.text
                bearer = {"Authorization": f"Bearer {personal.json()['token']}"}
                mcp_headers = {"Accept": "application/json, text/event-stream", **bearer}
                assert (
                    await http.post("/mcp", headers=mcp_headers, json=initialize)
                ).status_code == 200
                path = "/api/me/tokens/" + personal.json()["id"]
                assert (await http.delete(path)).status_code == 204
                assert (
                    await http.post("/mcp", headers=mcp_headers, json=initialize)
                ).status_code == 401
            async with factory() as session:
                audit = list(
                    await session.scalars(select(ToolAudit).where(ToolAudit.user_id.in_(ids)))
                )
                assert {row.source for row in audit} == {"mcp_public", "genie_inmemory"}
                assert any(row.outcome_code == "DIET_BLOCKED" for row in audit)
                assert all(row.args_summary is None for row in audit)
        finally:
            async with factory.begin() as session:
                await session.execute(delete(User).where(User.id.in_(ids)))
