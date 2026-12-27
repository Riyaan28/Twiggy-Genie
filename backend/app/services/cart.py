"""Cart edits and shared commerce validation."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.allergens import normalize_allergens
from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.constants import CITY_CENTROIDS, MAX_QTY_PER_LINE, MAX_UNITS
from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.db.uow import UnitOfWork
from app.models.catalogue import Dish, Restaurant
from app.models.commerce import Cart, CartItem
from app.models.identity import UserProfile
from app.policies.eligibility import Subject, is_eligible
from app.policies.eta import eta
from app.repositories.commerce import CommerceRepository
from app.repositories.identity import IdentityRepository
from app.schemas.commerce import AddItem, CartLine, CartValidation, CartView, Violation


@dataclass(frozen=True)
class CartState:
    cart: Cart
    restaurant: Restaurant
    profile: UserProfile
    lines: list[tuple[CartItem, Dish]]

    @property
    def coordinates(self) -> tuple[float, float] | None:
        p = self.profile
        if p.city == self.restaurant.city and p.lat is not None and p.lng is not None:
            return p.lat, p.lng
        return None

    @property
    def point(self) -> tuple[float, float]:
        return self.coordinates or CITY_CENTROIDS[self.restaurant.city]

    @property
    def prep(self) -> int:
        return max((dish.prep_minutes for _, dish in self.lines), default=0)


class CartService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        clock: Clock | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.clock = clock or SystemClock()

    async def load(
        self, repo: CommerceRepository, caller: CallerContext, cart: Cart | None
    ) -> CartState | None:
        if cart is None or cart.restaurant_id is None:
            return None
        restaurant = await repo.restaurant(cart.restaurant_id)
        profile = await IdentityRepository(repo.session).own_profile(caller)
        if restaurant is None or profile is None:
            raise AppError(ErrorCode.CART_NOT_FOUND)
        return CartState(cart, restaurant, profile, await repo.lines(cart))

    def inspect(
        self, state: CartState, *, current: bool = False, budget: int | None = None
    ) -> CartValidation:
        cart, restaurant = state.cart, state.restaurant
        allergens, _, _ = normalize_allergens(state.profile.allergens_raw)
        subject = Subject(state.profile.diet, frozenset(allergens), frozenset(cart.extra_allergens))
        now = self.clock.now()
        items: list[CartLine] = []
        violations: list[Violation] = []
        warnings = [] if subject.diet else ["DIET_UNSET_ASSUMED_VEG"]
        for item, dish in state.lines:
            price = dish.price if current else item.unit_price
            items.append(
                CartLine(
                    dish_id=dish.id,
                    name=dish.name,
                    quantity=item.quantity,
                    unit_price=price,
                    line_total=price * item.quantity,
                    veg_type=dish.veg_type,
                    spice_level=dish.spice_level,
                )
            )
            if dish.price != item.unit_price:
                warnings.append(f"PRICE_CHANGED:{dish.id}")
            if dish.restaurant_id != restaurant.id:
                violations.append(
                    Violation(code=ErrorCode.CART_RESTAURANT_MISMATCH, dish_id=dish.id)
                )
            result = is_eligible(
                dish, restaurant, subject, now, strict_open_hours=self.settings.enforce_open_hours
            )
            violations.extend(
                Violation(code=block.code, dish_id=dish.id, detail=block.allergen or block.detail)
                for block in result.blocked_by
            )
            if not 1 <= item.quantity <= min(MAX_QTY_PER_LINE, self.settings.max_qty_per_line):
                violations.append(Violation(code=ErrorCode.QUANTITY_INVALID, dish_id=dish.id))
        if sum(item.quantity for item in items) > MAX_UNITS:
            violations.append(Violation(code=ErrorCode.QUANTITY_INVALID))
        cap = budget if budget is not None else cart.budget_cap or state.profile.default_budget
        total = sum(item.line_total for item in items)
        if cap is not None and sum(i.quantity * d.price for i, d in state.lines) > cap:
            violations.append(Violation(code=ErrorCode.BUDGET_EXCEEDED))
        if any(v.code == ErrorCode.RESTAURANT_CLOSED for v in violations):
            warnings.append("RESTAURANT_NOW_CLOSED")
        warnings.extend(v.code for v in violations if v.code != ErrorCode.RESTAURANT_CLOSED)
        _, _, minutes, basis = eta(
            (restaurant.lat, restaurant.lng), restaurant.city, state.coordinates, state.prep
        )
        view = CartView(
            cart_id=cart.id,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            items=items,
            total=total,
            eta_minutes=minutes,
            eta_basis=basis,
            version=cart.version,
            budget_cap=cap,
            extra_allergens=cart.extra_allergens,
            warnings=list(dict.fromkeys(warnings)),
        )
        return CartValidation(valid=not violations, violations=violations, cart=view)

    @staticmethod
    def require_valid(result: CartValidation) -> None:
        if result.violations:
            first = result.violations[0]
            details = first.model_dump(exclude_none=True)
            details["violations"] = [
                item.model_dump(exclude_none=True) for item in result.violations
            ]
            if first.code == ErrorCode.BUDGET_EXCEEDED:
                details.update(total=result.cart.total, cap=result.cart.budget_cap)
            raise AppError(ErrorCode(first.code), details=details)

    async def view(self, caller: CallerContext) -> CartValidation:
        async with UnitOfWork(self.factory) as uow:
            repo = CommerceRepository(uow.session, caller)
            state = await self.load(repo, caller, await repo.cart())
            return (
                self.inspect(state)
                if state
                else CartValidation(valid=True, violations=[], cart=CartView())
            )

    async def apply(
        self,
        caller: CallerContext,
        data: AddItem,
        *,
        replacement: tuple[str, int] | None = None,
    ) -> CartView:
        if not 0 <= data.quantity <= MAX_QTY_PER_LINE or (data.mode == "add" and not data.quantity):
            raise AppError(ErrorCode.QUANTITY_INVALID)
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            await IdentityRepository(session).lock_user(caller)
            repo = CommerceRepository(session, caller)
            cart = await repo.cart(lock=True)
            now = self.clock.now()
            if replacement:
                old_id, expected_version = replacement
                if (
                    cart is None
                    or cart.version != expected_version
                    or cart.updated_at <= now - timedelta(hours=24)
                    or old_id == data.dish_id
                    or not data.quantity
                    or data.start_new_cart
                ):
                    raise AppError(ErrorCode.CONFIRMATION_STALE)
                old_line = await session.get(CartItem, (cart.id, old_id))
                if old_line is None:
                    raise AppError(ErrorCode.DISH_NOT_FOUND)
                await session.delete(old_line)
            if (
                cart
                and data.quantity
                and (data.start_new_cart or cart.updated_at <= now - timedelta(hours=24))
            ):
                await repo.invalidate(cart, "STALE")
                cart.status = "ABANDONED"
                await session.flush()
                cart = None
            dish = await session.get(Dish, data.dish_id)
            if dish is None:
                raise AppError(ErrorCode.DISH_NOT_FOUND)
            if cart is None:
                if not data.quantity:
                    raise AppError(ErrorCode.DISH_NOT_FOUND)
                cart = Cart(
                    user_id=repo.user_id,
                    restaurant_id=dish.restaurant_id,
                    budget_cap=data.budget_cap,
                    extra_allergens=[],
                    version=0,
                )
                session.add(cart)
                await session.flush()
            line = await session.get(CartItem, (cart.id, dish.id))
            if not data.quantity:
                if line is None:
                    raise AppError(ErrorCode.DISH_NOT_FOUND)
                await session.delete(line)
            else:
                if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
                    raise AppError(ErrorCode.CART_RESTAURANT_MISMATCH)
                cart.restaurant_id = dish.restaurant_id
                quantity = data.quantity + (line.quantity if line and data.mode == "add" else 0)
                if quantity > min(MAX_QTY_PER_LINE, self.settings.max_qty_per_line):
                    raise AppError(ErrorCode.QUANTITY_INVALID)
                if line:
                    line.quantity, line.unit_price = quantity, dish.price
                else:
                    session.add(
                        CartItem(
                            cart_id=cart.id,
                            dish_id=dish.id,
                            quantity=quantity,
                            unit_price=dish.price,
                        )
                    )
                extra, _, _ = normalize_allergens(data.exclude_allergens)
                cart.extra_allergens = sorted(set(cart.extra_allergens).union(extra))
                if data.budget_cap is not None:
                    cart.budget_cap = data.budget_cap
            cart.version += 1
            cart.updated_at = now
            await repo.invalidate(cart, "STALE")
            await session.flush()
            state = await self.load(repo, caller, cart)
            if state is None or not state.lines:
                cart.restaurant_id = None
                return CartView(
                    cart_id=cart.id,
                    version=cart.version,
                    budget_cap=cart.budget_cap,
                    extra_allergens=cart.extra_allergens,
                )
            if data.quantity:
                self.require_valid(self.inspect(state, current=True))
            return self.inspect(state).cart

    async def clear(self, caller: CallerContext) -> None:
        async with UnitOfWork(self.factory) as uow:
            await IdentityRepository(uow.session).lock_user(caller)
            repo = CommerceRepository(uow.session, caller)
            cart = await repo.cart(lock=True)
            if cart:
                await repo.invalidate(cart, "SUPERSEDED")
                cart.status = "ABANDONED"
