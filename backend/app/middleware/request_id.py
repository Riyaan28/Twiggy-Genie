"""Request correlation ID middleware (SRS Chapter 44.1)."""

from __future__ import annotations

import re

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.context import current_request_id
from app.core.ids import new_request_id

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{8,64}$")


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Accept well-formed X-Request-ID or generate a UUID; bind to logs and echo header."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _SAFE_REQUEST_ID_RE.match(incoming) else new_request_id()

        request.state.request_id = request_id
        token = current_request_id.set(request_id)
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            structlog.contextvars.clear_contextvars()
            current_request_id.reset(token)
