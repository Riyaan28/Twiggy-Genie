"""Single catalogue of tools and common validation and auditing."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import monotonic
from typing import Any, Literal

from mcp.types import Tool, ToolAnnotations
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.core.ratelimit import RateLimiter
from app.mcp.errors import ToolCallError, ToolErrorBody
from app.schemas.mcp import PlaceInput
from app.services.tool_audit import ToolAuditService

Source = Literal["mcp_public", "genie_inmemory"]
logger = get_logger(__name__)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: Callable[[CallerContext, Any], Awaitable[BaseModel]]
    public: bool = True
    readonly: bool = False
    destructive: bool = False
    idempotent: bool = False

    def describe(self) -> Tool:
        return Tool(
            name=self.name,
            description=self.description,
            input_schema=self.input_model.model_json_schema(),
            output_schema=self.output_model.model_json_schema(),
            annotations=ToolAnnotations(
                read_only_hint=self.readonly,
                destructive_hint=self.destructive,
                idempotent_hint=self.idempotent,
                open_world_hint=False,
            ),
        )


class ToolRegistry:
    def __init__(self, specs: list[ToolSpec], audit: ToolAuditService) -> None:
        self._specs = {spec.name: spec for spec in specs}
        if len(self._specs) != len(specs):
            raise ValueError("Duplicate tool name")
        self._audit = audit
        self._limiter = RateLimiter()

    def tools(self, *, public: bool) -> list[Tool]:
        return [spec.describe() for spec in self._specs.values() if spec.public or not public]

    async def invoke(
        self, name: str, args: dict[str, Any], caller: CallerContext, source: Source
    ) -> dict[str, Any]:
        started = monotonic()
        outcome = "OK"
        spec = self._specs.get(name)
        visible = spec is not None and (spec.public or source != "mcp_public")
        try:
            if source == "mcp_public":
                if "mcp" not in caller.scopes:
                    raise AppError(ErrorCode.UNAUTHENTICATED)
                self._limiter.check([(caller.user_id, 120)])
            if spec is None or not visible:
                raise AppError(ErrorCode.NOT_FOUND)
            try:
                arguments = spec.input_model.model_validate(args)
            except ValidationError as error:
                missing_confirmation = spec.input_model is PlaceInput and any(
                    item["type"] == "missing" and item["loc"] == ("confirmation_id",)
                    for item in error.errors(include_input=False)
                )
                raise AppError(
                    ErrorCode.CONFIRMATION_REQUIRED
                    if missing_confirmation
                    else ErrorCode.VALIDATION_ERROR
                ) from None
            result = await spec.handler(caller, arguments)
            return spec.output_model.model_validate(result).model_dump(mode="json")
        except AppError as error:
            outcome = error.code.value
            raise ToolCallError(ToolErrorBody.from_error(error)) from None
        except Exception as error:
            code = (
                ErrorCode.DB_UNAVAILABLE
                if isinstance(error, SQLAlchemyError)
                else ErrorCode.INTERNAL_ERROR
            )
            outcome = code.value
            logger.error(
                "mcp_tool_failed",
                tool=spec.name if visible and spec else "unknown",
                exception_type=type(error).__name__,
            )
            raise ToolCallError(ToolErrorBody.from_error(AppError(code))) from None
        finally:
            try:
                await self._audit.record(
                    caller,
                    source,
                    spec.name if visible and spec else "unknown",
                    outcome,
                    round((monotonic() - started) * 1000),
                )
            except SQLAlchemyError:
                logger.error("mcp_audit_write_failed", outcome=outcome)
