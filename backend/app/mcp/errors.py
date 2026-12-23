"""Structured errors used by both MCP transports and the gateway."""

from typing import Any

from pydantic import BaseModel

from app.core.errors import AppError


class ToolErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any]
    retryable: bool

    @classmethod
    def from_error(cls, error: AppError) -> "ToolErrorBody":
        return cls(
            code=error.code.value,
            message=error.message_en,
            details=error.details,
            retryable=error.retryable,
        )


class ToolCallError(Exception):
    def __init__(self, body: ToolErrorBody) -> None:
        self.code = body.code
        self.message = body.message
        self.details = body.details
        self.retryable = body.retryable
        super().__init__(body.message)
