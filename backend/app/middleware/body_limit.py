"""Bound request bodies, including requests without a Content-Length header."""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.constants import MAX_REQUEST_BODY_BYTES
from app.core.context import current_request_id
from app.core.errors import AppError, ErrorCode


class BodySizeLimitMiddleware:
    """Buffer at most max_bytes before passing a request to the application."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def reject(code: ErrorCode) -> None:
            error = AppError(code)
            response = JSONResponse(
                status_code=error.http_status, content=error.to_payload(current_request_id.get())
            )
            await response(scope, receive, send)

        for key, value in scope["headers"]:
            if key.lower() == b"content-length":
                try:
                    length = int(value)
                    if length < 0:
                        raise ValueError
                except ValueError:
                    await reject(ErrorCode.VALIDATION_ERROR)
                    return
                if length > self.max_bytes:
                    await reject(ErrorCode.PAYLOAD_TOO_LARGE)
                    return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_bytes:
                await reject(ErrorCode.PAYLOAD_TOO_LARGE)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        sent = False

        async def replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
