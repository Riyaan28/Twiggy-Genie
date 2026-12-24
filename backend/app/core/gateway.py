"""Transport-neutral tool gateway protocol for agent dependencies."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol


class ToolGateway(Protocol):
    async def call(self, name: str, args: dict[str, Any], caller: Any) -> dict[str, Any]: ...


ToolGatewayFactory = Callable[[], Awaitable[ToolGateway]]
