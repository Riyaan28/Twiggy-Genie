"""Read-only catalogue queries."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import CallerContext
from app.models.catalogue import Dish, Restaurant
from app.models.identity import UserProfile


class CatalogueRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def profile(self, caller: CallerContext) -> UserProfile | None:
        return await self.session.get(UserProfile, UUID(caller.user_id))

    async def restaurants(self, city: str, cuisine: str | None = None) -> list[Restaurant]:
        query = select(Restaurant).where(Restaurant.city == city)
        if cuisine:
            query = query.where(Restaurant.cuisine.ilike(cuisine))
        return list((await self.session.scalars(query)).all())

    async def restaurant(self, rid: str) -> Restaurant | None:
        return await self.session.get(Restaurant, rid)

    async def dishes(
        self, restaurant_ids: list[str], filters: dict[str, Any] | None = None
    ) -> list[Dish]:
        f = filters or {}
        query = select(Dish).where(Dish.restaurant_id.in_(restaurant_ids))
        if f.get("veg_type"):
            query = query.where(Dish.veg_type == f["veg_type"])
        if f.get("veg_only"):
            query = query.where(Dish.veg_type == "veg")
        if f.get("max_price"):
            query = query.where(Dish.price <= f["max_price"])
        if f.get("spice_min") is not None:
            query = query.where(Dish.spice_level >= f["spice_min"])
        if f.get("spice_max") is not None:
            query = query.where(Dish.spice_level <= f["spice_max"])
        if f.get("dish_query"):
            query = query.where(Dish.name.icontains(f["dish_query"], autoescape=True))
        return list((await self.session.scalars(query)).all())
