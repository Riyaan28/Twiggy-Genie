"""Current-user profile and personal tokens."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Response

from app.api.deps import AuthDep, CallerDep, ProfileDep
from app.schemas.auth import (
    MeResponse,
    PersonalTokenCreated,
    PersonalTokenRequest,
    PersonalTokenView,
    ProfilePatch,
    ProfileResponse,
)

router = APIRouter(prefix="/api/me", tags=["me"])


@router.get("", response_model=MeResponse)
async def me(caller: CallerDep, service: ProfileDep) -> MeResponse:
    return await service.me(caller)


@router.get("/profile", response_model=ProfileResponse)
async def profile(caller: CallerDep, service: ProfileDep) -> ProfileResponse:
    return await service.profile(caller)


@router.patch("/profile", response_model=ProfileResponse)
async def update_profile(
    data: ProfilePatch, caller: CallerDep, service: ProfileDep
) -> ProfileResponse:
    return await service.update_profile(caller, data)


@router.post("/tokens", status_code=201, response_model=PersonalTokenCreated)
async def create_token(
    data: PersonalTokenRequest, caller: CallerDep, service: AuthDep
) -> PersonalTokenCreated:
    return await service.create_personal(caller, data)


@router.get("/tokens", response_model=list[PersonalTokenView])
async def list_tokens(caller: CallerDep, service: AuthDep) -> list[PersonalTokenView]:
    return await service.list_personal(caller)


@router.delete("/tokens/{token_id}", status_code=204)
async def revoke_token(token_id: UUID, caller: CallerDep, service: AuthDep) -> Response:
    await service.revoke_personal(caller, token_id)
    return Response(status_code=204)
