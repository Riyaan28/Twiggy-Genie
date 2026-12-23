"""Preference updates driven by committed order snapshots."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import UserPreference
from app.models.catalogue import Dish, Restaurant


async def record_preferences(
    session: AsyncSession,
    user_id: UUID,
    restaurant: Restaurant,
    dishes: list[Dish],
    now: datetime,
    *,
    delta: int,
) -> None:
    keys = {("restaurant", restaurant.id), ("cuisine", restaurant.cuisine)}
    keys.update(("base_dish", dish.base_name) for dish in dishes)
    if dishes:
        keys.add(("spice", str(round(sum(d.spice_level for d in dishes) / len(dishes)))))
    for kind, key in sorted(keys):
        row = await session.get(UserPreference, (user_id, kind, key))
        if row is None:
            if delta > 0:
                session.add(
                    UserPreference(
                        user_id=user_id, kind=kind, key=key, score=1, order_count=1, last_seen=now
                    )
                )
            continue
        days = max(0, (now - row.last_seen).total_seconds()) / 86400
        row.score = max(0, row.score * 0.5 ** (days / 30) + delta)
        row.order_count = max(0, row.order_count + delta)
        row.last_seen = now


async def order_dishes(session: AsyncSession, ids: list[str]) -> list[Dish]:
    return list(await session.scalars(select(Dish).where(Dish.id.in_(ids))))
