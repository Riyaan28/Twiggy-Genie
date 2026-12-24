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
