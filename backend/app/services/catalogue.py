"""Personalised read-only catalogue operations."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.allergens import normalize_allergens
from app.core.catalogue_text import catalogue_name
from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.db.uow import UnitOfWork
from app.models.catalogue import Dish, Restaurant
from app.policies.eligibility import Subject, is_eligible
from app.policies.eta import eta, hours_status, within_hours
from app.repositories.catalogue import CatalogueRepository
from app.schemas.catalogue import (
    DishSearchView,
    DishView,
    MenuView,
    RestaurantAvailability,
    RestaurantView,
    SearchView,
)


@dataclass(frozen=True)
class OpenForMatching:
    open_hours: str
    is_open: bool = True


class CatalogService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        clock: Clock | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.clock = clock or SystemClock()

    async def explain_dish_block(
        self,
        caller: CallerContext,
        *,
        city: str,
        term: str,
        cuisine: str | None = None,
        restaurant: str | None = None,
        exclusions: tuple[str, ...] = (),
    ) -> str | None:
        """Diagnose an explicit no-match without returning blocked dishes as options."""
        async with UnitOfWork(self.factory) as uow:
            repo = CatalogueRepository(uow.session)
            profile = await repo.profile(caller)
            if profile is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            saved, _, _ = normalize_allergens(profile.allergens_raw)
            extra, _, _ = normalize_allergens(list(exclusions))
            subject = Subject(profile.diet, frozenset(saved), frozenset(extra))
            venues = {
                row.id: row
                for row in await repo.restaurants(city, cuisine)
                if not restaurant or row.name.casefold() == restaurant.strip().casefold()
            }
            dishes = await repo.dishes(list(venues), {"dish_query": term})
            now = self.clock.now()
            blocks = [
                {
                    block.code
                    for block in is_eligible(
                        dish,
                        venues[dish.restaurant_id],
                        subject,
                        now,
                        strict_open_hours=self.settings.enforce_open_hours,
                    ).blocked_by
                }
                for dish in dishes
            ]
            if not blocks or any(not codes for codes in blocks):
                return None
            if all("RESTAURANT_CLOSED" in codes for codes in blocks):
                return "closed"
            if {"DIET_BLOCKED"} in blocks:
                return "diet"
            if any(codes & {"ALLERGEN_BLOCKED", "ALLERGEN_DATA_UNKNOWN"} for codes in blocks):
                return "allergy"
            return None

    def _availability(self, restaurant: Restaurant, now: datetime) -> RestaurantAvailability:
        in_hours, boundary = hours_status(restaurant.open_hours, now)
        return RestaurantAvailability(
            is_open=restaurant.is_open and (in_hours or not self.settings.enforce_open_hours),
            open_hours=restaurant.open_hours,
            next_opening_at=boundary if restaurant.is_open and not in_hours else None,
            availability_changes_at=boundary if restaurant.is_open else None,
            availability_checked_at=now,
        )

    def _dish(
        self,
        d: Dish,
        r: Restaurant,
        subject: Subject,
        coords: tuple[float, float] | None,
        now: datetime,
    ) -> DishView:
        result = is_eligible(d, r, subject, now, strict_open_hours=self.settings.enforce_open_hours)
        _, _, minutes, _ = eta((r.lat, r.lng), r.city, coords, d.prep_minutes)
        return DishView(
            id=d.id,
            restaurant_id=r.id,
            name=catalogue_name(d.name),
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
            spice_level=d.spice_level,
            allergens=d.allergens_raw,
            price=d.price,
            prep_minutes=d.prep_minutes,
            rating=float(d.rating),
            eta_minutes=minutes,
            eligible=result.eligible,
            blocked_by=list(result.blocked_by),
            restaurant_name=catalogue_name(r.name),
            availability=self._availability(r, now),
        )

    def _restaurant(
        self,
        r: Restaurant,
        coords: tuple[float, float] | None,
        matches: list[DishView],
        diet_unset: bool,
        now: datetime,
    ) -> RestaurantView:
        distance, travel, _, basis = eta((r.lat, r.lng), r.city, coords, 0)
        return RestaurantView(
            id=r.id,
            name=catalogue_name(r.name),
            city=r.city,
            cuisine=r.cuisine,
            rating=float(r.rating),
            price_band=r.price_band,
            **self._availability(r, now).model_dump(),
            outside_listed_hours=not within_hours(r.open_hours, now),
            distance_km=distance,
            travel_minutes=travel,
            eta_basis=basis,
            description=f"{r.cuisine} favourites in {r.city}, cooked fresh.",
            matching_dishes=matches,
            warnings=["DIET_UNSET_ASSUMED_VEG"] if diet_unset else [],
        )

    async def search(
        self, caller: CallerContext, filters: dict[str, Any], *, match_limit: int = 5
    ) -> SearchView:
        async with UnitOfWork(self.factory) as uow:
            repo = CatalogueRepository(uow.session)
            profile = await repo.profile(caller)
            if profile is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            city = filters.get("city") or profile.city
            if not city:
                raise AppError(ErrorCode.VALIDATION_ERROR, details={"fields": ["city"]})
            coords = (
                (profile.lat, profile.lng)
                if profile.lat is not None and profile.lng is not None and city == profile.city
                else None
            )
            extra, _, _ = normalize_allergens(filters.get("exclude_allergens", []))
            allergens, _, _ = normalize_allergens(profile.allergens_raw)
            subject = Subject(profile.diet, frozenset(allergens), frozenset(extra))
            restaurants = await repo.restaurants(city, filters.get("cuisine"))
            dishes = await repo.dishes([r.id for r in restaurants], filters)
            grouped: dict[str, list[DishView]] = {r.id: [] for r in restaurants}
            closed_matches: set[str] = set()
            lookup = {r.id: r for r in restaurants}
            now = self.clock.now()
            availability = {r.id: self._availability(r, now) for r in restaurants}
            query = (filters.get("dish_query") or "").casefold()
            for d in dishes:
                if query not in d.name.casefold() or (
                    filters.get("veg_only") and d.veg_type != "veg"
                ):
                    continue
                if not matches_dish(d, filters):
                    continue
                view = self._dish(d, lookup[d.restaurant_id], subject, coords, now)
                r = lookup[d.restaurant_id]
                if not availability[r.id].is_open and not filters.get("open_only", True):
                    potential = is_eligible(d, OpenForMatching(r.open_hours), subject, now)
                    if potential.eligible:
                        closed_matches.add(r.id)
                if view.eligible and (
                    not filters.get("max_eta_minutes")
                    or view.eta_minutes <= filters["max_eta_minutes"]
                ):
                    grouped[d.restaurant_id].append(view)
            results = []
            for r in restaurants:
                if filters.get("open_only", True) and not availability[r.id].is_open:
                    continue
                if float(r.rating) < (filters.get("min_rating") or 0):
                    continue
                matches = sorted(
                    grouped[r.id],
                    key=lambda d: (not d.name.casefold().startswith(query), -d.rating, d.id),
                )
                if not matches and r.id not in closed_matches:
                    continue
                results.append(
                    self._restaurant(r, coords, matches[:match_limit], not profile.diet, now)
                )
            results.sort(
                key=lambda r: (
                    not r.is_open,
                    not any(d.name.casefold().startswith(query) for d in r.matching_dishes),
                    -r.rating,
                    r.id,
                )
            )
            return SearchView(
                restaurants=results[: filters.get("limit", 10)],
                applied_filters=filters,
                delivery_basis="exact_address" if coords else "city_centroid_fallback",
                warnings=["DIET_UNSET_ASSUMED_VEG"] if not profile.diet else [],
            )

    async def detail(
        self, caller: CallerContext, rid: str, filters: dict[str, Any] | None = None
    ) -> MenuView:
        async with UnitOfWork(self.factory) as uow:
            repo = CatalogueRepository(uow.session)
            profile = await repo.profile(caller)
            if profile is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            r = await repo.restaurant(rid)
            if r is None:
                raise AppError(ErrorCode.RESTAURANT_NOT_FOUND)
            allergens, _, _ = normalize_allergens(profile.allergens_raw)
            subject = Subject(profile.diet, frozenset(allergens))
            coords = (
                (profile.lat, profile.lng)
                if profile.lat is not None and profile.lng is not None and profile.city == r.city
                else None
            )
            dishes = await repo.dishes([rid])
            now = self.clock.now()
            views = [self._dish(d, r, subject, coords, now) for d in dishes]
            filters = filters or {}
            selected = [
                v
                for v in views
                if matches_dish(v, filters)
                and (filters.get("q") or "").casefold() in v.name.casefold()
                and (not filters.get("eligible_only") or v.eligible)
            ]
            selected.sort(key=lambda d: (not d.eligible, -d.rating, d.id))
            return MenuView(
                restaurant=self._restaurant(r, coords, [], not profile.diet, now),
                dishes=selected,
                counts={"total": len(views), "eligible": sum(v.eligible for v in views)},
                warnings=["DIET_UNSET_ASSUMED_VEG"] if not profile.diet else [],
            )

    async def dishes(self, caller: CallerContext, filters: dict[str, Any]) -> DishSearchView:
        async with UnitOfWork(self.factory) as uow:
            repo = CatalogueRepository(uow.session)
            profile = await repo.profile(caller)
            if profile is None:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            city = filters.get("city") or profile.city
            if not city:
                raise AppError(ErrorCode.VALIDATION_ERROR, details={"fields": ["city"]})
            coords = (
                (profile.lat, profile.lng)
                if profile.lat is not None and profile.lng is not None and city == profile.city
                else None
            )
            allergens, _, _ = normalize_allergens(profile.allergens_raw)
            extra, _, _ = normalize_allergens(filters.get("exclude_allergens", []))
            subject = Subject(profile.diet, frozenset(allergens), frozenset(extra))
            restaurants = {r.id: r for r in await repo.restaurants(city)}
            dishes = await repo.dishes(
                list(restaurants), {**filters, "dish_query": filters.get("q")}
            )
            now = self.clock.now()
            results = [
                self._dish(d, restaurants[d.restaurant_id], subject, coords, now) for d in dishes
            ]
            results = [
                d
                for d in results
                if d.eligible
                and (
                    not filters.get("max_eta_minutes")
                    or d.eta_minutes <= filters["max_eta_minutes"]
                )
            ]
            results.sort(key=lambda d: (-d.rating, d.id))
            return DishSearchView(
                dishes=results[: filters.get("limit", 10)],
                warnings=["DIET_UNSET_ASSUMED_VEG"] if not profile.diet else [],
            )


def matches_dish(d: Dish | DishView, f: dict[str, Any]) -> bool:
    return (
        (not f.get("veg_type") or d.veg_type == f["veg_type"])
        and (not f.get("max_price") or d.price <= f["max_price"])
        and (f.get("spice_min") is None or d.spice_level >= f["spice_min"])
        and (f.get("spice_max") is None or d.spice_level <= f["spice_max"])
    )
