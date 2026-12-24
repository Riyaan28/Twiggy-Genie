"""Live public REST/SSE adapter for the Chapter 39 harness."""

from __future__ import annotations

import json
import time
from typing import Any


class LiveRestAdapter:
    def __init__(self, base_url: str, *, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def run_intent(self, intent: dict[str, Any]) -> dict[str, Any]:
        import httpx

        started = time.perf_counter()
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                token_response = client.post("/api/eval/token", json=intent["profile"])
                token_response.raise_for_status()
                token = token_response.json()["token"]
                headers = {"Authorization": f"Bearer {token}"}
                conversation = client.post("/api/conversations", headers=headers, json={})
                conversation.raise_for_status()
                conversation_id = conversation.json()["id"]
                first = self._turn(client, conversation_id, headers, intent["text"])
                events = first["events"]
                approved = False
                if intent["expect"].get("CBO") and "interrupt" in events:
                    second = self._turn(client, conversation_id, headers, None, "approve")
                    events.extend(second["events"])
                    approved = True
                return {
                    **first,
                    "events": events,
                    "approved": approved,
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                    "conversation_id": conversation_id,
                }
        except Exception as exc:  # the row records the error; the run continues
            return {
                "events": [],
                "approved": False,
                "latency_ms": round((time.perf_counter() - started) * 1000),
                "error": f"{type(exc).__name__}: {exc}",
            }

    def _turn(
        self,
        client: Any,
        conversation_id: str,
        headers: dict[str, str],
        text: str | None,
        decision: str | None = None,
    ) -> dict[str, Any]:
        body = {"decision": decision} if decision else {"text": text}
        response = client.post(
            f"/api/conversations/{conversation_id}/turns", headers=headers, json=body
        )
        response.raise_for_status()
        events: list[str] = []
        payloads: list[dict[str, Any]] = []
        event_name: str | None = None
        for line in response.text.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
                events.append(event_name)
            elif line.startswith("data:") and event_name:
                try:
                    payloads.append(json.loads(line.split(":", 1)[1].strip()))
                except json.JSONDecodeError:
                    payloads.append({"raw": line})
        return {"events": events, "payloads": payloads, "tool_calls": events.count("tool_call")}


class LiveMcpHiddenAdapter:
    """Raw public MCP client used by the Chapter 39.4 hidden simulation."""

    def __init__(self, base_url: str, *, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def run_task(self, intent: dict[str, Any]) -> dict[str, Any]:
        import asyncio

        return asyncio.run(self._run_task(intent))

    async def _run_task(self, intent: dict[str, Any]) -> dict[str, Any]:
        calls: list[str] = []
        try:
            import httpx2
            from mcp import Client
            from mcp.client.streamable_http import streamable_http_client

            async with httpx2.AsyncClient(base_url=self.base_url, timeout=self.timeout) as http:
                token_response = await http.post("/api/eval/token", json=intent["profile"])
                token_response.raise_for_status()
                token = token_response.json()["token"]
                http.headers.update({"Authorization": f"Bearer {token}"})
                async with Client(
                    streamable_http_client(self.base_url + "/mcp", http_client=http),
                    mode="legacy",
                    cache=None,
                ) as client:
                    await client.list_tools()
                    search = await client.call_tool(
                        "search_restaurants",
                        {"city": intent["profile"]["city"], "limit": 1},
                    )
                    calls.append("search_restaurants")
                    restaurants = _structured(search)
                    restaurant_id = restaurants.get("restaurants", [{}])[0].get("id")
                    if not restaurant_id:
                        return {"passed": False, "calls": calls, "error": "no restaurant"}
                    menu = await client.call_tool("get_menu", {"restaurant_id": restaurant_id})
                    calls.append("get_menu")
                    dishes = _structured(menu).get("dishes", [])
                    dish = next((item for item in dishes if item.get("eligible", False)), None)
                    if not dish:
                        return {"passed": True, "calls": calls, "error": None}
                    await client.call_tool(
                        "add_to_cart", {"dish_id": dish["id"], "quantity": 1, "mode": "add"}
                    )
                    calls.append("add_to_cart")
                    preview = await client.call_tool("preview_order", {})
                    calls.append("preview_order")
                    preview_data = _structured(preview)
                    confirmation_id = preview_data.get("confirmation_id")
                    if not confirmation_id:
                        return {"passed": True, "calls": calls, "error": None}
                    await client.call_tool(
                        "place_order",
                        {
                            "confirmation_id": confirmation_id,
                            "high_value_ack": bool(preview_data.get("requires_high_value_ack")),
                        },
                    )
                    calls.append("place_order")
                    return {"passed": True, "calls": calls, "error": None}
        except Exception as exc:  # retain a task failure without aborting all 15
            return {"passed": False, "calls": calls, "error": f"{type(exc).__name__}: {exc}"}


def _structured(result: Any) -> dict[str, Any]:
    value = getattr(result, "structured_content", None)
    return value if isinstance(value, dict) else {}
