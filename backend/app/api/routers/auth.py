"""Public account entry and bearer logout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import AuthDep, CallerDep, limit_login_email, limit_public
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/signup",
    status_code=201,
    response_model=AuthResponse,
    dependencies=[Depends(limit_public("signup", 5))],
)
async def signup(data: SignupRequest, service: AuthDep) -> AuthResponse:
    return await service.signup(data.email, data.password, data.name)


@router.post(
    "/login", response_model=AuthResponse, dependencies=[Depends(limit_public("login", 10))]
)
async def login(data: LoginRequest, request: Request, service: AuthDep) -> AuthResponse:
    limit_login_email(request, data.email)
    return await service.login(data.email, data.password)


@router.post("/logout", status_code=204)
async def logout(caller: CallerDep, service: AuthDep) -> Response:
    await service.logout(caller)
    return Response(status_code=204)
