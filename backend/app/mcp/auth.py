"""SDK bearer verifier backed by Twiggy's shared token service."""

from collections.abc import Callable

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken

from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.services.token_service import TokenService


class StaticTokenVerifier:
    def __init__(self, service: Callable[[], TokenService]) -> None:
        self.service = service

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            caller, expires_at = await self.service().verify_with_expiry(token, scope="mcp")
        except AppError as error:
            if error.code in (ErrorCode.UNAUTHENTICATED, ErrorCode.FORBIDDEN_TOKEN_KIND):
                return None
            raise
        return AccessToken(
            token=token[:8],
            client_id=caller.user_id,
            scopes=sorted(caller.scopes),
            expires_at=int(expires_at.timestamp()),
            claims={"token_id": caller.token_id, "kind": caller.kind},
        )


def public_caller() -> CallerContext:
    token = get_access_token()
    if token is None or "mcp" not in token.scopes:
        raise AppError(ErrorCode.UNAUTHENTICATED)
    claims = token.claims or {}
    kind, token_id = claims.get("kind"), claims.get("token_id")
    if kind not in ("session", "eval", "personal") or not isinstance(token_id, str):
        raise AppError(ErrorCode.UNAUTHENTICATED)
    return CallerContext(token.client_id, token_id, kind, frozenset(token.scopes))
