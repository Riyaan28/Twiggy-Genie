"""REST adapters for the shared token verifier and request limits."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import Depends, Request

from app.core.context import CallerContext, current_caller
from app.core.errors import AppError, ErrorCode
from app.core.ratelimit import RateLimiter
from app.db.engine import get_session_factory
from app.services.auth import AuthService
from app.services.profile import ProfileService
from app.services.token_service import TokenService


def auth_service(request: Request) -> AuthService:
    settings = request.app.state.settings
    return AuthService(get_session_factory(settings), settings)


AuthDep = Annotated[AuthService, Depends(auth_service)]


def profile_service(request: Request) -> ProfileService:
    return ProfileService(get_session_factory(request.app.state.settings))


ProfileDep = Annotated[ProfileService, Depends(profile_service)]


def token_service(request: Request) -> TokenService:
    settings = request.app.state.settings
    return TokenService(get_session_factory(settings), settings)


TokenDep = Annotated[TokenService, Depends(token_service)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limit_public(name: str, maximum: int) -> Callable[[Request], None]:
    def check(request: Request) -> None:
        limiter: RateLimiter = request.app.state.rate_limiter
        limiter.check([(f"{name}:ip:{client_ip(request)}", maximum)])

    return check


def limit_login_email(request: Request, email: str) -> None:
    digest = hashlib.sha256(email.encode()).hexdigest()
    request.app.state.rate_limiter.check([(f"login:email:{digest}", 10)])


def limit_eval(request: Request) -> None:
    if not request.app.state.settings.eval_token_enabled:
        raise AppError(ErrorCode.NOT_FOUND)
    request.app.state.rate_limiter.check([(f"eval:ip:{client_ip(request)}", 20)])


def bearer_token(request: Request) -> str:
    parts = request.headers.get("authorization", "").split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise AppError(ErrorCode.UNAUTHENTICATED)
    return parts[1]


async def optional_caller(request: Request, service: TokenDep) -> CallerContext | None:
    if "authorization" not in request.headers:
        return None
    caller = await service.verify(bearer_token(request))
    request.app.state.rate_limiter.check([(f"api:user:{caller.user_id}", 300)])
    return caller


async def verified_caller(request: Request, service: TokenDep) -> AsyncIterator[CallerContext]:
    caller = await optional_caller(request, service)
    if caller is None:
        raise AppError(ErrorCode.UNAUTHENTICATED)
    context_token = current_caller.set(caller)
    try:
        yield caller
    finally:
        current_caller.reset(context_token)


CallerDep = Annotated[CallerContext, Depends(verified_caller)]
OptionalCallerDep = Annotated[CallerContext | None, Depends(optional_caller)]
