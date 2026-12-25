"""In-process MCP gateway with the same validation and audit on fallback."""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any, Protocol

from mcp import Client
from mcp.server import Server
from mcp.types import TextContent
from pydantic import ValidationError

from app.core.context import CallerContext, current_caller
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.mcp.errors import ToolCallError, ToolErrorBody
from app.mcp.registry import ToolRegistry

logger = get_logger(__name__)


class ToolGateway(Protocol):
    async def call(
        self, name: str, args: dict[str, Any], caller: CallerContext
    ) -> dict[str, Any]: ...


class RegistryGateway:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    async def call(self, name: str, args: dict[str, Any], caller: CallerContext) -> dict[str, Any]:
        return await self.registry.invoke(name, args, caller, "genie_inmemory")


class InMemoryMcpGateway:
    def __init__(self, server: Server[Any]) -> None:
        self.server = server

    async def call(self, name: str, args: dict[str, Any], caller: CallerContext) -> dict[str, Any]:
        reset = current_caller.set(caller)
        try:
            async with Client(self.server, cache=None) as client:
                outcome = await client.call_tool(name, args)
        finally:
            current_caller.reset(reset)
        if outcome.is_error:
            for block in outcome.content:
                if isinstance(block, TextContent):
                    try:
                        error = ToolErrorBody.model_validate_json(block.text)
                    except ValidationError:
                        continue
                    raise ToolCallError(error)
            raise ToolCallError(ToolErrorBody.from_error(AppError(ErrorCode.MCP_TRANSPORT_ERROR)))
        if not isinstance(outcome.structured_content, dict):
            raise ToolCallError(ToolErrorBody.from_error(AppError(ErrorCode.MCP_TRANSPORT_ERROR)))
        return outcome.structured_content


@asynccontextmanager
async def open_gateway(server: Server[Any], registry: ToolRegistry) -> AsyncIterator[ToolGateway]:
    async with AsyncExitStack() as stack:
        gateway: ToolGateway
        try:
            client = await stack.enter_async_context(Client(server, cache=None))
            await client.list_tools()
            gateway = InMemoryMcpGateway(server)
        except Exception as error:
            logger.warning("GATEWAY_DEGRADED", exception_type=type(error).__name__)
            gateway = RegistryGateway(registry)
        yield gateway
