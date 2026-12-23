"""Security headers middleware (SRS Chapter 24 & 43.7)."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

_CSP = "default-src 'self'; connect-src 'self'; img-src 'self' data:"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply baseline security headers to every HTTP response."""

    def __init__(self, app: object, *, is_production: bool = False) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self.is_production = is_production

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", _CSP)
        if self.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response
