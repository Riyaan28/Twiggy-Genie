"""Group-order lifecycle and participant-scoped eligibility checks."""

import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.allergens import normalize_allergens
from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.core.security import token_hash
from app.db.uow import UnitOfWork
from app.models.catalogue import Dish, Restaurant
from app.models.groups import GroupItem, GroupOrder, GroupParticipant
from app.models.identity import User, UserProfile
from app.policies.eligibility import Subject, is_eligible
from app.schemas.commerce import OrderLine, RestaurantRef
from app.schemas.groups import (
    GroupCreate,
    GroupCreateView,
    GroupItemChange,
    GroupJoin,
    GroupJoinView,
    GroupParticipantView,
    GroupView,
)


class GroupService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        clock: Clock | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.clock = clock or SystemClock()

    def _hash(self, value: str) -> str:
        return token_hash(value, self.settings.token_pepper)

    @staticmethod
    def _secret() -> str:
        return secrets.token_urlsafe(32)

    async def create(self, caller: CallerContext, data: GroupCreate) -> GroupCreateView:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            restaurant = await session.get(Restaurant, data.restaurant_id)
            if restaurant is None:
                raise AppError(ErrorCode.RESTAURANT_NOT_FOUND)
            if not restaurant.is_open:
                raise AppError(ErrorCode.RESTAURANT_CLOSED)
            profile = await session.get(UserProfile, UUID(caller.user_id))
            user = await session.get(User, UUID(caller.user_id))
            if profile is None or user is None:
                raise AppError(ErrorCode.NOT_FOUND)
            now = self.clock.now()
            budget = data.budget_cap_total or profile.default_budget
            per_person = data.per_person_cap or budget
            raw_token, participant_secret = self._secret(), self._secret()
            group = GroupOrder(
                id=uuid4(),
                host_user_id=UUID(caller.user_id),
                restaurant_id=restaurant.id,
                token_hash=self._hash(raw_token),
                budget_cap_total=budget,
                per_person_cap=per_person,
                max_participants=data.max_participants,
                expires_at=now + timedelta(minutes=data.ttl_minutes),
            )
            session.add(group)
            session.add(
                GroupParticipant(
                    group_id=group.id,
                    user_id=UUID(caller.user_id),
                    display_name=user.name,
                    secret_hash=self._hash(participant_secret),
                    diet=profile.diet,
                    allergens=list(profile.allergens_raw),
                    is_host=True,
                )
            )
            await session.flush()
            return GroupCreateView(
                group_id=group.id,
                join_url=f"/api/g/{raw_token}",
                expires_at=group.expires_at,
                participant_secret=participant_secret,
            )

    async def _group(self, session: AsyncSession, token: str, *, lock: bool = False) -> GroupOrder:
        query = select(GroupOrder).where(GroupOrder.token_hash == self._hash(token))
        group = await session.scalar(query.with_for_update() if lock else query)
        if group is None:
            raise AppError(ErrorCode.NOT_FOUND)
        if group.expires_at <= self.clock.now() and group.status in {"OPEN", "LOCKED"}:
            group.status = "EXPIRED"
        if group.status == "EXPIRED":
            raise AppError(ErrorCode.GROUP_EXPIRED)
        return group

    async def join(
        self, token: str, data: GroupJoin, caller: CallerContext | None = None
    ) -> GroupJoinView:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await self._group(session, token, lock=True)
            if group.status != "OPEN":
                raise AppError(ErrorCode.GROUP_LOCKED)
            count = await session.scalar(
                select(func.count())
                .select_from(GroupParticipant)
                .where(GroupParticipant.group_id == group.id, GroupParticipant.left_at.is_(None))
            )
            if count is not None and count >= group.max_participants:
                raise AppError(ErrorCode.GROUP_FULL)
            user_id = UUID(caller.user_id) if caller else None
            if user_id:
                existing = await session.scalar(
                    select(GroupParticipant).where(
                        GroupParticipant.group_id == group.id,
                        GroupParticipant.user_id == user_id,
                        GroupParticipant.left_at.is_(None),
                    )
                )
                if existing:
                    raise AppError(ErrorCode.GROUP_FULL, details={"reason": "already_joined"})
            allergens, _, _ = normalize_allergens(data.allergens)
            secret = self._secret()
            participant = GroupParticipant(
                group_id=group.id,
                user_id=user_id,
                display_name=data.display_name,
                secret_hash=self._hash(secret),
                diet=data.diet,
                allergens=allergens,
            )
            session.add(participant)
            await session.flush()
            return GroupJoinView(
                participant_id=participant.id,
                display_name=participant.display_name,
                participant_secret=secret,
                expires_at=group.expires_at,
            )

    async def _participant(
        self, session: AsyncSession, group: GroupOrder, secret: str, *, lock: bool = False
    ) -> GroupParticipant:
        query = select(GroupParticipant).where(
            GroupParticipant.group_id == group.id,
            GroupParticipant.secret_hash == self._hash(secret),
            GroupParticipant.left_at.is_(None),
        )
        participant = await session.scalar(query.with_for_update() if lock else query)
        if participant is None:
            raise AppError(ErrorCode.UNAUTHENTICATED)
        return participant

    async def add_item(self, token: str, secret: str, data: GroupItemChange) -> None:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await self._group(session, token, lock=True)
            if group.status != "OPEN":
                raise AppError(ErrorCode.GROUP_LOCKED)
            if data.expected_version is not None and data.expected_version != group.version:
                raise AppError(
                    ErrorCode.GROUP_VERSION_CONFLICT, details={"current_version": group.version}
                )
            participant = await self._participant(session, group, secret, lock=True)
            dish = await session.get(Dish, data.dish_id)
            restaurant = await session.get(Restaurant, group.restaurant_id)
            if restaurant is None:
                raise AppError(ErrorCode.RESTAURANT_NOT_FOUND)
            if dish is None:
                raise AppError(ErrorCode.DISH_NOT_FOUND)
            if dish.restaurant_id != group.restaurant_id:
                raise AppError(ErrorCode.CART_RESTAURANT_MISMATCH)
            if restaurant is None or not restaurant.is_open:
                raise AppError(ErrorCode.RESTAURANT_CLOSED)
            allergens, _, _ = normalize_allergens(participant.allergens)
            check = is_eligible(
                dish,
                restaurant,
                Subject(participant.diet, frozenset(allergens)),
                self.clock.now(),
                strict_open_hours=self.settings.strict_open_hours,
            )
            if check.blocked_by:
                raise AppError(ErrorCode(check.blocked_by[0].code))
            line = await session.scalar(
                select(GroupItem)
                .where(
                    GroupItem.group_id == group.id,
                    GroupItem.participant_id == participant.id,
                    GroupItem.dish_id == dish.id,
                )
                .with_for_update()
            )
            if data.quantity == 0:
                if line:
                    await session.delete(line)
            else:
                quantity = data.quantity + (line.quantity if line and data.mode == "add" else 0)
                if quantity > 20:
                    raise AppError(ErrorCode.QUANTITY_INVALID)
                if line:
                    line.quantity, line.unit_price = quantity, dish.price
                else:
                    session.add(
                        GroupItem(
                            group_id=group.id,
                            participant_id=participant.id,
                            dish_id=dish.id,
                            quantity=quantity,
                            unit_price=dish.price,
                        )
                    )
            group.version += 1
            await session.flush()

    async def remove_participant(
        self, caller: CallerContext, group_id: UUID, participant_id: UUID
    ) -> None:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await session.scalar(
                select(GroupOrder)
                .where(GroupOrder.id == group_id, GroupOrder.host_user_id == UUID(caller.user_id))
                .with_for_update()
            )
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            if group.status != "OPEN":
                raise AppError(ErrorCode.GROUP_LOCKED)
            participant = await session.scalar(
                select(GroupParticipant).where(
                    GroupParticipant.id == participant_id,
                    GroupParticipant.group_id == group.id,
                    GroupParticipant.is_host.is_(False),
                    GroupParticipant.left_at.is_(None),
                )
            )
            if participant is None:
                raise AppError(ErrorCode.NOT_FOUND)
            participant.left_at = self.clock.now()
            group.version += 1

    async def summary(self, caller: CallerContext, group_id: UUID) -> GroupView:
        async with self.factory() as session:
            group = await session.scalar(
                select(GroupOrder).where(
                    GroupOrder.id == group_id, GroupOrder.host_user_id == UUID(caller.user_id)
                )
            )
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            restaurant = await session.get(Restaurant, group.restaurant_id)
            if restaurant is None:
                raise AppError(ErrorCode.RESTAURANT_NOT_FOUND)
            participants = list(
                await session.scalars(
                    select(GroupParticipant).where(
                        GroupParticipant.group_id == group.id, GroupParticipant.left_at.is_(None)
                    )
                )
            )
            items = list(
                await session.execute(
                    select(GroupItem, Dish)
                    .join(Dish, GroupItem.dish_id == Dish.id)
                    .where(GroupItem.group_id == group.id)
                    .order_by(GroupItem.id)
                )
            )
            by_participant: dict[UUID, list[OrderLine]] = {p.id: [] for p in participants}
            for item, dish in items:
                by_participant[item.participant_id].append(
                    OrderLine(
                        dish_id=dish.id,
                        name=dish.name,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                        line_total=item.unit_price * item.quantity,
                    )
                )
            views = [
                GroupParticipantView(
                    participant_id=p.id,
                    display_name=p.display_name,
                    is_host=p.is_host,
                    items=by_participant[p.id],
                    subtotal=sum(line.line_total for line in by_participant[p.id]),
                    checked=True,
                )
                for p in participants
            ]
            return GroupView(
                group_id=group.id,
                restaurant=RestaurantRef(id=restaurant.id, name=restaurant.name),
                status=group.status,
                version=group.version,
                expires_at=group.expires_at,
                participants=views,
                total=sum(p.subtotal for p in views),
                budget_cap_total=group.budget_cap_total,
                per_person_cap=group.per_person_cap,
            )
