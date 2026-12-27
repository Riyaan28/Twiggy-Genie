"""Atomic placement and caller-scoped order tracking."""

import math
import re
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update

from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.db.uow import UnitOfWork
from app.models.commerce import Order, OrderConfirmation, OrderEvent, OrderItem
from app.policies.lifecycle import CANCELLABLE, STAGES, require_transition, schedule
from app.repositories.commerce import CommerceRepository
from app.repositories.identity import IdentityRepository
from app.schemas.commerce import (
    Delivery,
    HistoryEntry,
    OrderLine,
    OrderList,
    OrderView,
    RestaurantRef,
    Simulation,
)
from app.services.cart import CartService
from app.services.confirmation import digest, snapshot
from app.services.preferences import order_dishes, record_preferences
from app.services.simulator import advance_if_due


class OrderService(CartService):
    async def place(self, caller: CallerContext, raw: str | None, ack: bool) -> OrderView:
        if not raw:
            raise AppError(ErrorCode.CONFIRMATION_REQUIRED)
        if not re.fullmatch(r"cnf_[A-Za-z0-9_-]{32}", raw):
            raise AppError(ErrorCode.CONFIRMATION_NOT_FOUND)
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            await IdentityRepository(session).lock_user(caller)
            repo = CommerceRepository(session, caller)
            key, oid, now = digest(raw), uuid4(), self.clock.now()
            claim = await session.scalar(
                update(OrderConfirmation)
                .where(
                    OrderConfirmation.id_hash == key,
                    OrderConfirmation.user_id == repo.user_id,
                    OrderConfirmation.status == "ISSUED",
                    OrderConfirmation.expires_at > now,
                    OrderConfirmation.cart_id.is_not(None),
                )
                .values(status="CONSUMED", consumed_at=now, consumed_order_id=oid)
                .returning(OrderConfirmation)
            )
            if claim is None:
                row = await session.scalar(
                    select(OrderConfirmation).where(
                        OrderConfirmation.id_hash == key,
                        OrderConfirmation.user_id == repo.user_id,
                        OrderConfirmation.cart_id.is_not(None),
                    )
                )
                if row is None:
                    raise AppError(ErrorCode.CONFIRMATION_NOT_FOUND)
                if row.status == "CONSUMED":
                    raise AppError(
                        ErrorCode.CONFIRMATION_ALREADY_USED,
                        details={"order_id": str(row.consumed_order_id)},
                    )
                if row.status == "SUPERSEDED":
                    raise AppError(ErrorCode.CONFIRMATION_SUPERSEDED)
                if row.status == "STALE":
                    raise AppError(ErrorCode.CONFIRMATION_STALE)
                if row.status == "ISSUED" and row.expires_at <= now:
                    row.status = "EXPIRED"
                    await uow.commit()
                raise AppError(ErrorCode.CONFIRMATION_EXPIRED)
            state = await self.load(repo, caller, await repo.cart(lock=True))
            if (
                state is None
                or state.cart.id != claim.cart_id
                or state.cart.version != claim.cart_version
            ):
                raise AppError(ErrorCode.CONFIRMATION_STALE)
            result = self.inspect(state, current=True)
            if not result.valid:
                if any(
                    v.code in ("ALLERGEN_BLOCKED", "ALLERGEN_DATA_UNKNOWN", "DIET_BLOCKED")
                    for v in result.violations
                ):
                    raise AppError(
                        ErrorCode.CONFIRMATION_STALE,
                        details={
                            "violations": [
                                v.model_dump(exclude_none=True) for v in result.violations
                            ]
                        },
                    )
                self.require_valid(result)
            if snapshot(state, result.cart) != claim.snapshot_hash:
                price_changed = result.cart.total != claim.total or any(
                    line.unit_price != dish.price for line, dish in state.lines
                )
                code = ErrorCode.PRICE_CHANGED if price_changed else ErrorCode.CONFIRMATION_STALE
                raise AppError(code)
            if claim.requires_high_value_ack and not ack:
                raise AppError(ErrorCode.HIGH_VALUE_ACK_REQUIRED)
            lat, lng = state.point
            scale = self.settings.sim_time_scale
            alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
            order = Order(
                id=oid,
                order_no="ORD-" + "".join(secrets.choice(alphabet) for _ in range(6)),
                user_id=repo.user_id,
                restaurant_id=state.restaurant.id,
                confirmation_hash=key,
                status="PLACED",
                total=claim.total,
                eta_minutes=claim.eta_minutes,
                eta_basis=result.cart.eta_basis,
                delivery_city=state.restaurant.city,
                delivery_address_text=state.profile.address_text if state.coordinates else None,
                delivery_lat=lat,
                delivery_lng=lng,
                high_value_ack=ack,
                schedule_mode="realistic" if scale == 1 else "demo",
                stage_offsets_s=schedule(
                    state.prep,
                    claim.eta_minutes,
                    scale,
                    cancel_window=self.settings.cancel_window_seconds,
                ),
                placed_at=now,
                status_changed_at=now,
            )
            session.add(order)
            await session.flush()
            for line in result.cart.items:
                session.add(
                    OrderItem(
                        order_id=oid,
                        dish_id=line.dish_id,
                        dish_name=line.name,
                        restaurant_name=state.restaurant.name,
                        quantity=line.quantity,
                        unit_price=line.unit_price,
                    )
                )
            session.add(
                OrderEvent(
                    order_id=oid,
                    seq=1,
                    event_type="CREATED",
                    to_status="PLACED",
                    actor="user",
                    occurred_at=now,
                )
            )
            await record_preferences(
                session,
                repo.user_id,
                state.restaurant,
                [dish for _, dish in state.lines],
                now,
                delta=1,
            )
            state.cart.status = "CHECKED_OUT"
            await session.flush()
            return await self.render(repo, order)

    async def render(self, repo: CommerceRepository, order: Order) -> OrderView:
        events = await repo.events(order)
        lines = await repo.order_lines(order)
        restaurant = await repo.restaurant(order.restaurant_id)
        terminal = order.status in ("DELIVERED", "CANCELLED")
        next_rank = 0 if terminal else STAGES.index(order.status) + 1
        next_at = (
            None
            if terminal
            else order.placed_at + timedelta(seconds=order.stage_offsets_s[next_rank - 1])
        )
        scale = 1 if order.schedule_mode == "realistic" else round(300 / order.stage_offsets_s[1])
        now = self.clock.now()
        arrival = order.placed_at + timedelta(seconds=order.stage_offsets_s[-1])
        remaining = max(
            0,
            (arrival - now).total_seconds(),
        )
        return OrderView(
            order_id=order.id,
            order_no=order.order_no,
            status=order.status,
            restaurant=RestaurantRef(
                id=order.restaurant_id, name=restaurant.name if restaurant else ""
            ),
            items=[
                OrderLine(
                    dish_id=line.dish_id,
                    name=line.dish_name,
                    quantity=line.quantity,
                    unit_price=line.unit_price,
                    line_total=line.quantity * line.unit_price,
                )
                for line in lines
            ],
            total=order.total,
            eta_minutes=order.eta_minutes,
            eta_basis=order.eta_basis,
            placed_at=order.placed_at,
            server_now=now,
            estimated_delivery_at=None if order.status == "CANCELLED" else arrival,
            history=[HistoryEntry(status=e.to_status, at=e.occurred_at) for e in events],
            next_status=None if terminal else STAGES[next_rank],
            next_status_at=next_at,
            minutes_remaining=0 if terminal else math.ceil(remaining * scale / 60),
            group_id=order.group_id,
            delivery=Delivery(
                city=order.delivery_city,
                basis=order.eta_basis,
                address_text=order.delivery_address_text,
                lat=order.delivery_lat,
                lng=order.delivery_lng,
            ),
            cancellable=order.status in CANCELLABLE and order.user_id == repo.user_id,
            simulation=Simulation(
                time_scale=scale,
                mode=order.schedule_mode,
                note=f"demo time runs ×{scale}" if order.schedule_mode == "demo" else None,
            ),
        )

    async def track(
        self, caller: CallerContext, key: str, *, cancel: bool = False, reason: str | None = None
    ) -> OrderView:
        denied: ErrorCode | None = None
        async with UnitOfWork(self.factory) as uow:
            if cancel:
                await IdentityRepository(uow.session).lock_user(caller)
            repo = CommerceRepository(uow.session, caller)
            order = await repo.order(key)
            if order is None:
                raise AppError(ErrorCode.ORDER_NOT_FOUND)
            if cancel and order.user_id != repo.user_id:
                raise AppError(ErrorCode.ORDER_NOT_FOUND)
            now = self.clock.now()
            await advance_if_due(repo.session, order, now)
            if cancel:
                if order.status == "CANCELLED":
                    denied = ErrorCode.ALREADY_CANCELLED
                elif order.status not in CANCELLABLE:
                    denied = ErrorCode.CANCEL_NOT_ALLOWED
                else:
                    restaurant = await repo.restaurant(order.restaurant_id)
                    if restaurant is not None:
                        lines = await repo.order_lines(order)
                        dishes = await order_dishes(uow.session, [line.dish_id for line in lines])
                        await record_preferences(
                            uow.session, repo.user_id, restaurant, dishes, now, delta=-1
                        )
                    old = order.status
                    require_transition(old, "CANCELLED")
                    order.cancellation_reason = reason
                    order.status = "CANCELLED"
                    order.cancelled_at = order.status_changed_at = now
                    uow.session.add(
                        OrderEvent(
                            order_id=order.id,
                            seq=STAGES.index(old) + 2,
                            event_type="CANCELLED",
                            from_status=old,
                            to_status="CANCELLED",
                            actor="user",
                            occurred_at=now,
                        )
                    )
                    await uow.session.flush()
            view = await self.render(repo, order)
        if denied:
            raise AppError(denied, details={"status": view.status})
        return view

    async def updates(self, caller: CallerContext, key: str) -> tuple[OrderView, list[OrderEvent]]:
        async with UnitOfWork(self.factory) as uow:
            repo = CommerceRepository(uow.session, caller)
            order = await repo.order(key)
            if order is None:
                raise AppError(ErrorCode.ORDER_NOT_FOUND)
            await advance_if_due(repo.session, order, self.clock.now())
            return await self.render(repo, order), await repo.events(order)

    async def history(self, caller: CallerContext, limit: int, cursor: UUID | None) -> OrderList:
        async with UnitOfWork(self.factory) as uow:
            repo = CommerceRepository(uow.session, caller)
            query = select(Order).where(repo.visible_orders())
            if cursor:
                anchor = await repo.order(str(cursor), lock=False)
                if anchor is None:
                    raise AppError(ErrorCode.ORDER_NOT_FOUND)
                from sqlalchemy import tuple_

                query = query.where(
                    tuple_(Order.placed_at, Order.id) < (anchor.placed_at, anchor.id)
                )
            query = query.order_by(Order.placed_at.desc(), Order.id.desc()).limit(limit + 1)
            rows = list(await uow.session.scalars(query.with_for_update()))
            views = []
            for order in rows[:limit]:
                await advance_if_due(repo.session, order, self.clock.now())
                views.append(await self.render(repo, order))
            return OrderList(
                orders=views, next_cursor=str(rows[limit - 1].id) if len(rows) > limit else None
            )
