"""Caller-scoped persistence for carts, confirmations and orders."""

from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.context import CallerContext
from app.models.catalogue import Dish, Restaurant
from app.models.commerce import Cart, CartItem, Order, OrderConfirmation, OrderEvent, OrderItem
from app.models.groups import GroupParticipant


class CommerceRepository:
    def __init__(self, session: AsyncSession, caller: CallerContext) -> None:
        self.session = session
        self.user_id = UUID(caller.user_id)

    async def cart(self, *, lock: bool = False) -> Cart | None:
        query = select(Cart).where(Cart.user_id == self.user_id, Cart.status == "ACTIVE")
        return await self.session.scalar(query.with_for_update() if lock else query)

    async def lines(self, cart: Cart) -> list[tuple[CartItem, Dish]]:
        rows = await self.session.execute(
            select(CartItem, Dish)
            .join(Dish, CartItem.dish_id == Dish.id)
            .join(Cart, CartItem.cart_id == Cart.id)
            .where(Cart.user_id == self.user_id, Cart.id == cart.id)
            .order_by(CartItem.dish_id)
        )
        return [(item, dish) for item, dish in rows]

    async def invalidate(self, cart: Cart, status: str) -> None:
        await self.session.execute(
            update(OrderConfirmation)
            .where(
                OrderConfirmation.user_id == self.user_id,
                OrderConfirmation.cart_id == cart.id,
                OrderConfirmation.status == "ISSUED",
            )
            .values(status=status)
        )

    async def restaurant(self, rid: str) -> Restaurant | None:
        return await self.session.get(Restaurant, rid)

    def visible_orders(self) -> ColumnElement[bool]:
        membership = select(GroupParticipant.group_id).where(
            GroupParticipant.user_id == self.user_id, GroupParticipant.left_at.is_(None)
        )
        return or_(Order.user_id == self.user_id, Order.group_id.in_(membership))

    async def order(self, key: str, *, lock: bool = True) -> Order | None:
        try:
            oid = UUID(key)
        except ValueError:
            oid = None
        query = select(Order).where(
            self.visible_orders(), or_(Order.id == oid, Order.order_no == key)
        )
        return await self.session.scalar(query.with_for_update() if lock else query)

    async def events(self, order: Order) -> list[OrderEvent]:
        return list(
            await self.session.scalars(
                select(OrderEvent)
                .join(Order)
                .where(self.visible_orders(), OrderEvent.order_id == order.id)
                .order_by(OrderEvent.seq)
            )
        )

    async def order_lines(self, order: Order) -> list[OrderItem]:
        return list(
            await self.session.scalars(
                select(OrderItem)
                .join(Order)
                .where(self.visible_orders(), OrderItem.order_id == order.id)
                .order_by(OrderItem.id)
            )
        )
