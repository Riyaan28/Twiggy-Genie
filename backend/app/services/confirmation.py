"""Single-use confirmation issuance and canonical snapshots."""

import hashlib
import json
from datetime import timedelta

from app.core.allergens import normalize_allergens
from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_opaque_token
from app.db.uow import UnitOfWork
from app.models.commerce import OrderConfirmation
from app.repositories.commerce import CommerceRepository
from app.repositories.identity import IdentityRepository
from app.schemas.commerce import CartView, Delivery, PreviewView, RestaurantRef
from app.services.cart import CartService, CartState


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def snapshot(state: CartState, view: CartView) -> str:
    allergens, _, _ = normalize_allergens(state.profile.allergens_raw)
    payload = {
        "restaurant_id": state.restaurant.id,
        "lines": [
            line.model_dump(include={"dish_id", "quantity", "unit_price"}) for line in view.items
        ],
        "total": view.total,
        "budget_cap": view.budget_cap,
        "extra_allergens": sorted(view.extra_allergens),
        "user_id": str(state.cart.user_id),
        "profile_digest": digest(
            json.dumps([state.profile.diet, allergens], separators=(",", ":"))
        ),
    }
    return digest(json.dumps(payload, sort_keys=True, separators=(",", ":")))


class ConfirmationService(CartService):
    async def preview(self, caller: CallerContext, budget_cap: int | None) -> PreviewView:
        async with UnitOfWork(self.factory) as uow:
            await IdentityRepository(uow.session).lock_user(caller)
            repo = CommerceRepository(uow.session, caller)
            state = await self.load(repo, caller, await repo.cart(lock=True))
            if state is None or not state.lines:
                raise AppError(ErrorCode.CART_EMPTY)
            result = self.inspect(state, current=True, budget=budget_cap)
            self.require_valid(result)
            view = result.cart
            if budget_cap is not None:
                state.cart.budget_cap = budget_cap
            await repo.invalidate(state.cart, "SUPERSEDED")
            raw = new_opaque_token("cnf_", 16)
            now = self.clock.now()
            expires = now + timedelta(seconds=self.settings.confirmation_ttl_seconds)
            minutes = view.eta_minutes or 0
            basis = view.eta_basis or "city_centroid_fallback"
            high = view.total > self.settings.high_value_threshold
            uow.session.add(
                OrderConfirmation(
                    id_hash=digest(raw),
                    user_id=repo.user_id,
                    cart_id=state.cart.id,
                    cart_version=state.cart.version,
                    snapshot_hash=snapshot(state, view),
                    total=view.total,
                    eta_minutes=minutes,
                    requires_high_value_ack=high,
                    status="ISSUED",
                    issued_at=now,
                    expires_at=expires,
                )
            )
            return PreviewView(
                confirmation_id=raw,
                expires_at=expires,
                restaurant=RestaurantRef(id=state.restaurant.id, name=state.restaurant.name),
                items=view.items,
                total=view.total,
                eta_minutes=minutes,
                eta_basis=basis,
                requires_high_value_ack=high,
                delivery=Delivery(city=state.restaurant.city, basis=basis),
                budget_cap=view.budget_cap,
                warnings=view.warnings,
            )
