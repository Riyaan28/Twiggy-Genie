"""Load caller-owned data for the graph without exposing delivery addresses."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.context import CallerContext
from app.models.commerce import Order
from app.services.cart import CartService
from app.services.profile import ProfileService


class ContextLoader:
    def __init__(
        self,
        profiles: ProfileService,
        carts: CartService,
        factory: async_sessionmaker[AsyncSession],
    ) -> None:
        self.profiles, self.carts, self.factory = profiles, carts, factory

    async def load(self, caller: CallerContext) -> dict[str, Any]:
        profile = (await self.profiles.profile(caller)).profile
        cart = (await self.carts.view(caller)).cart
        async with self.factory() as session:
            latest = await session.scalar(
                select(Order.id)
                .where(Order.user_id == caller.user_id)
                .order_by(Order.placed_at.desc(), Order.id.desc())
                .limit(1)
            )
        return {
            "profile_view": {
                "diet": profile.diet,
                "allergens": profile.allergens,
                "city": profile.city,
                "default_budget": profile.default_budget,
                "diet_unset": profile.diet_unset,
                "has_coords": bool(profile.address and profile.address.lat is not None),
            },
            "cart_view": cart.model_dump(mode="json"),
            "latest_order_id": str(latest) if latest else None,
        }
