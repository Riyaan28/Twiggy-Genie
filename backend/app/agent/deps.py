"""Dependencies injected into graph invocations, outside checkpoint state."""

from dataclasses import dataclass, field
from typing import Any

from app.agent.llm.router import LlmClient
from app.core.clock import Clock
from app.core.context import CallerContext
from app.core.gateway import ToolGateway
from app.services.catalogue import CatalogService
from app.services.context_loader import ContextLoader
from app.services.tool_audit import ToolAuditService


@dataclass(frozen=True)
class Deps:
    caller: CallerContext
    loader: ContextLoader
    gateway: ToolGateway
    llm: LlmClient
    clock: Clock
    audit: ToolAuditService | None = None
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    catalogue: CatalogService | None = None
    group_invites: list[dict[str, str]] = field(default_factory=list)

    async def tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        result = await self.gateway.call(name, args, self.caller)
        self.tool_events.append({"tool": name, "status": "ok"})
        return result
