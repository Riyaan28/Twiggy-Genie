"""User-owned profile views and updates."""

from __future__ import annotations

import math
from typing import cast

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.allergens import normalize_allergens
from app.core.clock import Clock, SystemClock
from app.core.constants import CITY_CENTROIDS
from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.db.uow import UnitOfWork
from app.models.identity import UserProfile
from app.repositories.commerce import CommerceRepository
from app.repositories.identity import IdentityRepository
from app.schemas.auth import (
    AddressView,
    City,
    Diet,
    MeResponse,
    ProfilePatch,
    ProfileResponse,
    ProfileView,
    UserView,
)


class ProfileService:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], clock: Clock | None = None
    ) -> None:
        self.factory = factory
        self.clock = clock or SystemClock()

    @staticmethod
    def _profile_view(profile: UserProfile) -> ProfileView:
        canonical, _, _ = normalize_allergens(profile.allergens_raw)
        address = None
        if profile.address_text is not None or profile.lat is not None:
            address = AddressView(
                line1=profile.address_text,
                city=cast(City | None, profile.city),
                lat=profile.lat,
                lng=profile.lng,
            )
        return ProfileView(
            city=cast(City | None, profile.city),
            diet=cast(Diet | None, profile.diet),
            allergens=canonical,
            address=address,
            default_budget=profile.default_budget,
            diet_unset=profile.diet is None,
        )

    async def me(self, caller: CallerContext) -> MeResponse:
        async with UnitOfWork(self.factory) as uow:
            repo = IdentityRepository(uow.session)
            user = await repo.own_user(caller)
            profile = await repo.own_profile(caller)
            if user is None or profile is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            return MeResponse(
                user=UserView(id=user.id, email=user.email, name=user.name),
                profile=self._profile_view(profile),
                flags={"is_eval": user.is_eval},
            )

    async def profile(self, caller: CallerContext) -> ProfileResponse:
        async with UnitOfWork(self.factory) as uow:
            profile = await IdentityRepository(uow.session).own_profile(caller)
            if profile is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            _, _, warnings = normalize_allergens(profile.allergens_raw)
            return ProfileResponse(profile=self._profile_view(profile), warnings=warnings)

    async def update_profile(self, caller: CallerContext, data: ProfilePatch) -> ProfileResponse:
        fields = data.model_fields_set
        if ("lat" in fields) != ("lng" in fields) or ("name" in fields and data.name is None):
            raise AppError(ErrorCode.VALIDATION_ERROR)
        if "allergens" in fields and data.allergens is None:
            raise AppError(ErrorCode.VALIDATION_ERROR)
        async with UnitOfWork(self.factory) as uow:
            repo = IdentityRepository(uow.session)
            await repo.lock_user(caller)
            user, profile = await repo.own_user(caller), await repo.own_profile(caller)
            if user is None or profile is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            if data.name is not None:
                name = data.name.strip()
                if not name:
                    raise AppError(ErrorCode.VALIDATION_ERROR)
                user.name = name
            delivery_changed = any(
                field in fields and getattr(profile, field) != getattr(data, field)
                for field in ("address_text", "lat", "lng", "city")
            )
            for field in ("address_text", "lat", "lng", "city", "diet", "default_budget"):
                if field in fields:
                    setattr(profile, field, getattr(data, field))
            if (profile.lat is None) != (profile.lng is None):
                raise AppError(ErrorCode.VALIDATION_ERROR)
            if profile.lat is not None and profile.lng is not None:
                if profile.city is None:
                    raise AppError(ErrorCode.VALIDATION_ERROR)
                lat, lng = CITY_CENTROIDS[profile.city]
                lat_delta = 60 / 111.32
                lng_delta = 60 / (111.32 * math.cos(math.radians(lat)))
                if abs(profile.lat - lat) > lat_delta or abs(profile.lng - lng) > lng_delta:
                    raise AppError(ErrorCode.VALIDATION_ERROR)
            if data.allergens is not None:
                profile.allergens_raw = data.allergens
                canonical, _, _ = normalize_allergens(data.allergens)
                await repo.replace_allergens(caller, canonical)
            if delivery_changed:
                commerce = CommerceRepository(uow.session, caller)
                cart = await commerce.cart(lock=True)
                if cart:
                    await commerce.invalidate(cart, "STALE")
            profile.updated_at = self.clock.now()
            _, _, warnings = normalize_allergens(profile.allergens_raw)
            return ProfileResponse(profile=self._profile_view(profile), warnings=warnings)
