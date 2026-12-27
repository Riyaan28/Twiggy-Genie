"""Contextual suggestions that rerank only already eligible catalogue dishes."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, SystemClock
from app.core.constants import CITY_CENTROIDS
from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.db.uow import UnitOfWork
from app.models.agent import UserPreference
from app.models.catalogue import Dish, Restaurant
from app.models.identity import UserProfile
from app.models.meta import WeatherCache
from app.policies.eligibility import Subject, is_eligible
from app.policies.suggestions import (
    SuggestionCandidate,
    rank_candidates,
    time_bucket,
    weather_class,
)


class WeatherClient:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], clock: Clock | None = None
    ) -> None:
        self.factory = factory
        self.clock = clock or SystemClock()

    async def current(self, city: str) -> dict[str, Any] | None:
        now = self.clock.now()
        async with self.factory() as session:
            cached = await session.get(WeatherCache, city)
            if cached and cached.fetched_at >= now - timedelta(minutes=30):
                return {
                    "temperature_c": cached.temperature_c,
                    "is_raining": cached.is_raining,
                    "weather_code": (cached.payload or {}).get("weather_code"),
                }
        lat, lng = CITY_CENTROIDS[city]
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=3.0) as client:
                    response = await client.get(
                        "https://api.open-meteo.com/v1/forecast",
                        params={
                            "latitude": lat,
                            "longitude": lng,
                            "current": "temperature_2m,weather_code",
                            "timezone": "Asia/Kolkata",
                        },
                    )
                    response.raise_for_status()
                    current = response.json()["current"]
                value = {
                    "temperature_c": current.get("temperature_2m"),
                    "is_raining": False,
                    "weather_code": current.get("weather_code"),
                }
                async with UnitOfWork(self.factory) as uow:
                    statement = insert(WeatherCache).values(
                        city=city,
                        fetched_at=now,
                        temperature_c=value["temperature_c"],
                        is_raining=False,
                        condition=None,
                        payload=value,
                    )
                    await uow.session.execute(
                        statement.on_conflict_do_update(
                            index_elements=[WeatherCache.city],
                            set_={
                                "fetched_at": now,
                                "temperature_c": value["temperature_c"],
                                "is_raining": False,
                                "payload": value,
                            },
                        )
                    )
                return value
            except (httpx.HTTPError, KeyError, ValueError):
                if attempt:
                    return None
        return None


class SuggestionService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        clock: Clock | None = None,
        *,
        strict_open_hours: bool = True,
    ) -> None:
        self.factory = factory
        self.clock = clock or SystemClock()
        self.strict_open_hours = strict_open_hours
        self.weather = WeatherClient(factory, self.clock)

    async def suggest(self, caller: CallerContext, limit: int = 3) -> dict[str, Any]:
        async with self.factory() as session:
            profile = await session.get(UserProfile, caller.user_id)
            if profile is None or not profile.city:
                raise AppError(ErrorCode.VALIDATION_ERROR, details={"fields": ["city"]})
            restaurants = list(
                (
                    await session.scalars(
                        select(Restaurant).where(
                            Restaurant.city == profile.city, Restaurant.is_open.is_(True)
                        )
                    )
                ).all()
            )
            dishes = list(
                (
                    await session.scalars(
                        select(Dish).where(Dish.restaurant_id.in_([r.id for r in restaurants]))
                    )
                ).all()
            )
            lookup = {r.id: r for r in restaurants}
            subject = Subject(profile.diet, frozenset(profile.allergens_raw or []))
            now = self.clock.now()
            eligible = [
                d
                for d in dishes
                if is_eligible(
                    d,
                    lookup[d.restaurant_id],
                    subject,
                    now,
                    strict_open_hours=self.strict_open_hours,
                ).eligible
            ]
            menu_prices: dict[str, tuple[int, ...]] = {}
            for dish in dishes:
                menu_prices[dish.restaurant_id] = menu_prices.get(dish.restaurant_id, ()) + (
                    dish.price,
                )
            candidates = [
                SuggestionCandidate(
                    d,
                    lookup[d.restaurant_id],
                    lookup[d.restaurant_id].cuisine,
                    d.spice_level,
                    d.price,
                    menu_prices[d.restaurant_id],
                )
                for d in eligible
            ]
            preference_rows = list(
                (
                    await session.scalars(
                        select(UserPreference)
                        .where(
                            UserPreference.user_id == caller.user_id,
                            UserPreference.kind == "cuisine",
                            UserPreference.score >= 0.05,
                        )
                        .order_by(UserPreference.score.desc())
                        .limit(2)
                    )
                ).all()
            )
            top_cuisines = {row.key for row in preference_rows}
        weather_data = await self.weather.current(profile.city)
        weather = (
            weather_class(
                temperature_c=weather_data.get("temperature_c"),
                is_raining=bool(weather_data.get("is_raining")),
                weather_code=weather_data.get("weather_code"),
            )
            if weather_data
            else None
        )
        bucket = time_bucket(self.clock.now())
        ranked = rank_candidates(
            candidates,
            bucket=bucket,
            weather=weather,
            preference_cuisines=top_cuisines,
            limit=limit,
        )
        return {
            "items": [
                {
                    "dish": {"id": item.dish.id, "name": item.dish.name, "price": item.dish.price},
                    "restaurant": {"id": item.restaurant.id, "name": item.restaurant.name},
                    "reason_codes": reasons,
                }
                for item, _, reasons in ranked
            ],
            "context": {
                "time_bucket": bucket,
                "weather_used": weather is not None,
                "weather_class": weather,
                "temperature_c": weather_data.get("temperature_c") if weather_data else None,
                "weather_age_min": 0 if weather_data else None,
                "notice": None
                if weather_data
                else "Weather unavailable; suggestions use time and preferences.",
            },
        }
