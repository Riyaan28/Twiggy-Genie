"""Group-order lifecycle and participant-scoped eligibility checks."""

import json
import math
import re
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.allergens import normalize_allergens
from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.core.security import token_hash
from app.db.uow import UnitOfWork
from app.models.catalogue import Dish, Restaurant
from app.models.commerce import Order, OrderConfirmation, OrderEvent, OrderItem
from app.models.groups import GroupItem, GroupItemMutation, GroupOrder, GroupParticipant
from app.models.identity import User, UserProfile
from app.policies.eligibility import Subject, is_eligible
from app.policies.eta import eta, within_hours
from app.policies.lifecycle import schedule
from app.repositories.commerce import CommerceRepository
from app.schemas.commerce import CartLine, Delivery, OrderLine, OrderView, RestaurantRef
from app.schemas.groups import (
    GroupAccountJoinView,
    GroupCreate,
    GroupCreateView,
    GroupItemChange,
    GroupJoin,
    GroupJoinView,
    GroupMemberItemChange,
    GroupMembership,
    GroupParticipantView,
    GroupPreviewRequest,
    GroupPreviewView,
    GroupSharedCart,
    GroupView,
)
from app.services.confirmation import digest
from app.services.orders import OrderService
from app.services.simulator import advance_if_due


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

    @staticmethod
    def _require_delivery(profile: UserProfile, restaurant: Restaurant) -> tuple[float, float]:
        if (
            not profile.address_text
            or len(profile.address_text.strip()) < 5
            or profile.city != restaurant.city
            or profile.lat is None
            or profile.lng is None
            or not math.isfinite(profile.lat)
            or not math.isfinite(profile.lng)
            or not -90 <= profile.lat <= 90
            or not -180 <= profile.lng <= 180
        ):
            raise AppError(ErrorCode.VALIDATION_ERROR, details={"fields": ["delivery_location"]})

        assert profile.lat is not None and profile.lng is not None
        return profile.lat, profile.lng

    async def create(self, caller: CallerContext, data: GroupCreate) -> GroupCreateView:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            restaurant = await session.get(Restaurant, data.restaurant_id)
            if restaurant is None:
                raise AppError(ErrorCode.RESTAURANT_NOT_FOUND)
            if not restaurant.is_open or (
                self.settings.enforce_open_hours
                and not within_hours(restaurant.open_hours, self.clock.now())
            ):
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
                    display_name=user.name[:40],
                    secret_hash=self._hash(participant_secret),
                    diet=profile.diet,
                    allergens=list(profile.allergens_raw),
                    is_host=True,
                )
            )
            await session.flush()
            return GroupCreateView(
                group_id=group.id,
                join_url=f"/group/{raw_token}",
                expires_at=group.expires_at,
                participant_secret=participant_secret,
            )

    async def _group(self, session: AsyncSession, token: str, *, lock: bool = False) -> GroupOrder:
        query = select(GroupOrder).where(GroupOrder.token_hash == self._hash(token))
        group = await session.scalar(query.with_for_update() if lock else query)
        if group is None:
            raise AppError(ErrorCode.NOT_FOUND)
        if self._status(group) == "EXPIRED":
            raise AppError(ErrorCode.GROUP_EXPIRED)
        return group

    def _status(self, group: GroupOrder) -> str:
        if group.expires_at <= self.clock.now() and group.status in {"OPEN", "LOCKED"}:
            return "EXPIRED"
        return group.status

    async def join(
        self, token: str, data: GroupJoin, caller: CallerContext | None = None
    ) -> GroupJoinView | GroupAccountJoinView:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await self._group(session, token, lock=True)
            if group.expires_at <= self.clock.now():
                raise AppError(ErrorCode.GROUP_EXPIRED)
            user_id = UUID(caller.user_id) if caller else None
            name = data.display_name
            diet: str | None = data.diet
            allergens, _, _ = normalize_allergens(data.allergens)
            if user_id is not None:
                existing = await session.scalar(
                    select(GroupParticipant).where(
                        GroupParticipant.group_id == group.id, GroupParticipant.user_id == user_id
                    )
                )
                if existing is not None:
                    if existing.left_at is not None:
                        raise AppError(ErrorCode.NOT_FOUND)
                    return GroupAccountJoinView(
                        group_id=group.id,
                        participant_id=existing.id,
                        display_name=existing.display_name,
                        expires_at=group.expires_at,
                    )
                user = await session.get(User, user_id)
                profile = await session.get(UserProfile, user_id)
                if user is None or profile is None:
                    raise AppError(ErrorCode.NOT_FOUND)
                name, diet = user.name[:40], profile.diet
                allergens = list(profile.allergens_raw)
            if group.status != "OPEN":
                raise AppError(ErrorCode.GROUP_LOCKED)
            count = await session.scalar(
                select(func.count())
                .select_from(GroupParticipant)
                .where(GroupParticipant.group_id == group.id, GroupParticipant.left_at.is_(None))
            )
            if count is not None and count >= group.max_participants:
                raise AppError(ErrorCode.GROUP_FULL)
            secret = self._secret()
            participant = GroupParticipant(
                group_id=group.id,
                user_id=user_id,
                display_name=name,
                secret_hash=self._hash(secret),
                diet=diet,
                allergens=allergens,
            )
            session.add(participant)
            group.version += 1
            await session.flush()
            if caller is not None:
                return GroupAccountJoinView(
                    group_id=group.id,
                    participant_id=participant.id,
                    display_name=participant.display_name,
                    expires_at=group.expires_at,
                )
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
            raise AppError(ErrorCode.NOT_FOUND)
        return participant

    async def _member(
        self, session: AsyncSession, group_id: UUID, caller: CallerContext
    ) -> GroupParticipant:
        member = await session.scalar(
            select(GroupParticipant).where(
                GroupParticipant.group_id == group_id,
                GroupParticipant.user_id == UUID(caller.user_id),
                GroupParticipant.left_at.is_(None),
            )
        )
        if member is None:
            raise AppError(ErrorCode.NOT_FOUND)
        return member

    async def _subject(self, session: AsyncSession, participant: GroupParticipant) -> Subject:
        if participant.user_id is not None:
            profile = await session.get(UserProfile, participant.user_id)
            if profile is None:
                raise AppError(ErrorCode.NOT_FOUND)
            allergens, _, _ = normalize_allergens(profile.allergens_raw)
            return Subject(profile.diet, frozenset(allergens))
        allergens, _, _ = normalize_allergens(participant.allergens)
        return Subject(participant.diet, frozenset(allergens))

    async def add_item(self, token: str, secret: str, data: GroupItemChange) -> None:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await self._group(session, token, lock=True)
            participant = await self._participant(session, group, secret)
            await self._change_item(session, group, participant, data)

    async def change_member_item(
        self, caller: CallerContext, group_id: UUID, data: GroupMemberItemChange
    ) -> None:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await session.get(GroupOrder, group_id, with_for_update=True)
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            participant = await self._member(session, group_id, caller)
            fingerprint = f"{data.dish_id}:{data.mode}:{data.quantity}"
            receipt = await session.get(GroupItemMutation, (participant.id, data.operation_id))
            if receipt is not None:
                if receipt.fingerprint != fingerprint:
                    raise AppError(
                        ErrorCode.GROUP_VERSION_CONFLICT,
                        details={"current_version": group.version, "reason": "operation_id_reused"},
                    )
                return
            await self._change_item(session, group, participant, data)
            session.add(
                GroupItemMutation(
                    participant_id=participant.id,
                    operation_id=data.operation_id,
                    fingerprint=fingerprint,
                )
            )

    async def _change_item(
        self,
        session: AsyncSession,
        group: GroupOrder,
        participant: GroupParticipant,
        data: GroupItemChange,
    ) -> None:
        status = self._status(group)
        if status == "EXPIRED":
            raise AppError(ErrorCode.GROUP_EXPIRED)
        if status not in {"OPEN", "LOCKED"}:
            raise AppError(ErrorCode.GROUP_LOCKED)
        if data.expected_version is not None and data.expected_version != group.version:
            raise AppError(
                ErrorCode.GROUP_VERSION_CONFLICT, details={"current_version": group.version}
            )
        dish = await session.get(Dish, data.dish_id)
        if dish is None:
            raise AppError(ErrorCode.DISH_NOT_FOUND)
        if dish.restaurant_id != group.restaurant_id:
            raise AppError(ErrorCode.CART_RESTAURANT_MISMATCH)
        line = await session.scalar(
            select(GroupItem).where(
                GroupItem.group_id == group.id,
                GroupItem.participant_id == participant.id,
                GroupItem.dish_id == dish.id,
            )
        )
        # Deletions must remain possible after an item becomes ineligible or the restaurant closes.
        if data.quantity == 0:
            if line is None:
                return
            await session.delete(line)
        else:
            restaurant = await session.get(Restaurant, group.restaurant_id)
            if restaurant is None:
                raise AppError(ErrorCode.RESTAURANT_NOT_FOUND)
            check = is_eligible(
                dish,
                restaurant,
                await self._subject(session, participant),
                self.clock.now(),
                strict_open_hours=self.settings.enforce_open_hours,
            )
            if check.blocked_by:
                raise AppError(ErrorCode(check.blocked_by[0].code))
            quantity = data.quantity + (line.quantity if line and data.mode == "add" else 0)
            if quantity > 20:
                raise AppError(ErrorCode.QUANTITY_INVALID)
            if group.per_person_cap is not None:
                other_lines = await session.scalar(
                    select(func.sum(GroupItem.quantity * GroupItem.unit_price)).where(
                        GroupItem.participant_id == participant.id, GroupItem.dish_id != dish.id
                    )
                )
                if (other_lines or 0) + quantity * dish.price > group.per_person_cap:
                    raise AppError(ErrorCode.BUDGET_EXCEEDED)
            if line is not None:
                if (line.quantity, line.unit_price) == (quantity, dish.price):
                    return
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
        if status == "LOCKED":
            await session.execute(
                update(OrderConfirmation)
                .where(OrderConfirmation.group_id == group.id, OrderConfirmation.status == "ISSUED")
                .values(status="SUPERSEDED")
            )
            group.status = "OPEN"
            group.locked_at = None
        group.version += 1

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
            await session.execute(
                delete(GroupItem).where(GroupItem.participant_id == participant.id)
            )
            participant.left_at = self.clock.now()
            group.version += 1

    async def preview(
        self, caller: CallerContext, group_id: UUID, data: GroupPreviewRequest
    ) -> GroupPreviewView:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await session.scalar(
                select(GroupOrder)
                .where(GroupOrder.id == group_id, GroupOrder.host_user_id == UUID(caller.user_id))
                .with_for_update()
            )
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            if self._status(group) == "EXPIRED":
                raise AppError(ErrorCode.GROUP_EXPIRED)
            if group.status != "OPEN":
                raise AppError(ErrorCode.GROUP_LOCKED)
            if group.version != data.expected_version:
                raise AppError(
                    ErrorCode.GROUP_VERSION_CONFLICT, details={"current_version": group.version}
                )
            restaurant = await session.get(Restaurant, group.restaurant_id)
            profile = await session.get(UserProfile, UUID(caller.user_id))
            if restaurant is None or profile is None:
                raise AppError(ErrorCode.NOT_FOUND)
            rows = list(
                await session.execute(
                    select(GroupItem, GroupParticipant, Dish)
                    .join(GroupParticipant, GroupItem.participant_id == GroupParticipant.id)
                    .join(Dish, GroupItem.dish_id == Dish.id)
                    .where(GroupItem.group_id == group.id, GroupParticipant.left_at.is_(None))
                    .order_by(GroupItem.id)
                )
            )
            if not rows:
                raise AppError(ErrorCode.CART_EMPTY)
            lines: list[CartLine] = []
            total = 0
            prep = 0
            for item, participant, dish in rows:
                check = is_eligible(
                    dish,
                    restaurant,
                    await self._subject(session, participant),
                    self.clock.now(),
                    strict_open_hours=self.settings.enforce_open_hours,
                )
                if check.blocked_by:
                    raise AppError(ErrorCode(check.blocked_by[0].code))
                if dish.restaurant_id != group.restaurant_id:
                    raise AppError(ErrorCode.CART_RESTAURANT_MISMATCH)
                if item.unit_price != dish.price:
                    raise AppError(ErrorCode.PRICE_CHANGED)
                line_total = item.unit_price * item.quantity
                total += line_total
                prep = max(prep, dish.prep_minutes)
                lines.append(
                    CartLine(
                        dish_id=dish.id,
                        name=dish.name,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                        line_total=line_total,
                        veg_type=dish.veg_type,
                        spice_level=dish.spice_level,
                    )
                )
            cap = data.budget_cap or group.budget_cap_total
            if cap is not None and total > cap:
                raise AppError(ErrorCode.BUDGET_EXCEEDED, details={"total": total, "cap": cap})
            if group.per_person_cap is not None:
                subtotals: dict[UUID, int] = {}
                for item, participant, _ in rows:
                    subtotals[participant.id] = (
                        subtotals.get(participant.id, 0) + item.unit_price * item.quantity
                    )
                if any(value > group.per_person_cap for value in subtotals.values()):
                    raise AppError(ErrorCode.BUDGET_EXCEEDED)
            point = self._require_delivery(profile, restaurant)
            _, _, eta_minutes, eta_basis = eta(
                (restaurant.lat, restaurant.lng), restaurant.city, point, prep
            )
            now = self.clock.now()
            expires = now + timedelta(seconds=self.settings.confirmation_ttl_seconds)
            raw = f"cnf_{secrets.token_urlsafe(24)}"
            snapshot_hash = digest(
                json.dumps(
                    {
                        "group_id": str(group.id),
                        "version": group.version,
                        "delivery": [profile.address_text, profile.lat, profile.lng, profile.city],
                        "lines": [line.model_dump() for line in lines],
                        "total": total,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )
            await session.execute(
                update(OrderConfirmation)
                .where(
                    OrderConfirmation.group_id == group.id,
                    OrderConfirmation.status == "ISSUED",
                )
                .values(status="SUPERSEDED")
            )
            session.add(
                OrderConfirmation(
                    id_hash=digest(raw),
                    user_id=UUID(caller.user_id),
                    group_id=group.id,
                    cart_version=group.version,
                    snapshot_hash=snapshot_hash,
                    total=total,
                    eta_minutes=eta_minutes,
                    requires_high_value_ack=total > self.settings.high_value_threshold,
                    status="ISSUED",
                    issued_at=now,
                    expires_at=expires,
                )
            )
            group.status = "LOCKED"
            group.locked_at = now
            return GroupPreviewView(
                confirmation_id=raw,
                expires_at=expires,
                restaurant=RestaurantRef(id=restaurant.id, name=restaurant.name),
                items=lines,
                total=total,
                eta_minutes=eta_minutes,
                eta_basis=eta_basis,
                requires_high_value_ack=total > self.settings.high_value_threshold,
                delivery=Delivery(
                    city=restaurant.city,
                    basis=eta_basis,
                    address_text=profile.address_text,
                    lat=profile.lat,
                    lng=profile.lng,
                ),
                budget_cap=cap,
                warnings=[],
                group_id=group.id,
                version=group.version,
            )

    async def place(
        self, caller: CallerContext, group_id: UUID, raw_confirmation: str, high_value_ack: bool
    ) -> OrderView:
        if not re.fullmatch(r"cnf_[A-Za-z0-9_-]{32}", raw_confirmation):
            raise AppError(ErrorCode.CONFIRMATION_NOT_FOUND)
        key = digest(raw_confirmation)
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await session.scalar(
                select(GroupOrder)
                .where(GroupOrder.id == group_id, GroupOrder.host_user_id == UUID(caller.user_id))
                .with_for_update()
            )
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            now = self.clock.now()
            if self._status(group) == "EXPIRED":
                raise AppError(ErrorCode.GROUP_EXPIRED)
            claim = await session.scalar(
                update(OrderConfirmation)
                .where(
                    OrderConfirmation.id_hash == key,
                    OrderConfirmation.user_id == UUID(caller.user_id),
                    OrderConfirmation.group_id == group.id,
                    OrderConfirmation.status == "ISSUED",
                    OrderConfirmation.expires_at > now,
                )
                .values(status="CONSUMED", consumed_at=now)
                .returning(OrderConfirmation)
            )
            if claim is None:
                raise AppError(ErrorCode.CONFIRMATION_STALE)
            if group.status != "LOCKED" or group.version != claim.cart_version:
                raise AppError(ErrorCode.CONFIRMATION_STALE)
            restaurant = await session.get(Restaurant, group.restaurant_id)
            profile = await session.get(UserProfile, UUID(caller.user_id))
            if restaurant is None or profile is None or not restaurant.is_open:
                raise AppError(ErrorCode.RESTAURANT_CLOSED)
            rows = list(
                await session.execute(
                    select(GroupItem, GroupParticipant, Dish)
                    .join(GroupParticipant, GroupItem.participant_id == GroupParticipant.id)
                    .join(Dish, GroupItem.dish_id == Dish.id)
                    .where(GroupItem.group_id == group.id, GroupParticipant.left_at.is_(None))
                    .order_by(GroupItem.id)
                )
            )
            lines = []
            total = 0
            prep = 0
            for item, participant, dish in rows:
                eligibility = is_eligible(
                    dish,
                    restaurant,
                    await self._subject(session, participant),
                    now,
                    strict_open_hours=self.settings.enforce_open_hours,
                )
                if dish.restaurant_id != group.restaurant_id or item.unit_price != dish.price:
                    raise AppError(ErrorCode.CONFIRMATION_STALE)
                if eligibility.blocked_by:
                    raise AppError(ErrorCode.CONFIRMATION_STALE)
                total += item.unit_price * item.quantity
                prep = max(prep, dish.prep_minutes)
                lines.append((item, dish))
            if total != claim.total:
                raise AppError(ErrorCode.CONFIRMATION_STALE)
            if claim.requires_high_value_ack and not high_value_ack:
                raise AppError(ErrorCode.HIGH_VALUE_ACK_REQUIRED)
            point = self._require_delivery(profile, restaurant)
            current_snapshot = digest(
                json.dumps(
                    {
                        "group_id": str(group.id),
                        "version": group.version,
                        "delivery": [profile.address_text, profile.lat, profile.lng, profile.city],
                        "lines": [
                            CartLine(
                                dish_id=dish.id,
                                name=dish.name,
                                quantity=item.quantity,
                                unit_price=item.unit_price,
                                line_total=item.unit_price * item.quantity,
                                veg_type=dish.veg_type,
                                spice_level=dish.spice_level,
                            ).model_dump()
                            for item, dish in lines
                        ],
                        "total": total,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )
            if current_snapshot != claim.snapshot_hash:
                raise AppError(ErrorCode.CONFIRMATION_STALE)
            _, _, eta_minutes, eta_basis = eta(
                (restaurant.lat, restaurant.lng), restaurant.city, point, prep
            )
            order_id = uuid4()
            scale = self.settings.sim_time_scale
            alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
            order = Order(
                id=order_id,
                order_no="ORD-" + "".join(secrets.choice(alphabet) for _ in range(6)),
                user_id=UUID(caller.user_id),
                restaurant_id=restaurant.id,
                group_id=group.id,
                confirmation_hash=key,
                status="PLACED",
                total=total,
                eta_minutes=eta_minutes,
                eta_basis=eta_basis,
                delivery_city=restaurant.city,
                delivery_address_text=profile.address_text,
                delivery_lat=point[0],
                delivery_lng=point[1],
                high_value_ack=high_value_ack,
                schedule_mode="realistic" if scale == 1 else "demo",
                stage_offsets_s=schedule(
                    prep, eta_minutes, scale, cancel_window=self.settings.cancel_window_seconds
                ),
                placed_at=now,
                status_changed_at=now,
            )
            session.add(order)
            await session.flush()
            claim.consumed_order_id = order_id
            for item, dish in lines:
                session.add(
                    OrderItem(
                        order_id=order_id,
                        dish_id=dish.id,
                        dish_name=dish.name,
                        restaurant_name=restaurant.name,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                        participant_id=item.participant_id,
                    )
                )
            session.add(
                OrderEvent(
                    order_id=order_id,
                    seq=1,
                    event_type="CREATED",
                    to_status="PLACED",
                    actor="user",
                    occurred_at=now,
                )
            )
            group.status = "ORDERED"
            group.order_id = order_id
            await session.flush()
            repo = CommerceRepository(session, caller)
            # Rendering uses the transaction session, so it sees the new order and event.
            return await OrderService(self.factory, self.settings, self.clock).render(repo, order)

    async def cancel(self, caller: CallerContext, group_id: UUID) -> None:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await session.scalar(
                select(GroupOrder)
                .where(GroupOrder.id == group_id, GroupOrder.host_user_id == UUID(caller.user_id))
                .with_for_update()
            )
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            if group.status not in {"OPEN", "LOCKED"}:
                raise AppError(ErrorCode.CANCEL_NOT_ALLOWED)
            await session.execute(
                update(OrderConfirmation)
                .where(
                    OrderConfirmation.group_id == group.id,
                    OrderConfirmation.status == "ISSUED",
                )
                .values(status="SUPERSEDED")
            )
            group.status = "CANCELLED"

    async def public_status(self, token: str) -> dict[str, object]:
        async with UnitOfWork(self.factory) as uow:
            group = await self._group(uow.session, token)
            return await self._public_snapshot(uow.session, group)

    async def replay_events(
        self, token: str, cursor: int
    ) -> tuple[dict[str, object], list[tuple[int, dict[str, object]]]]:
        async with UnitOfWork(self.factory) as uow:
            session = uow.session
            group = await self._group(session, token, lock=True)
            payload = await self._public_snapshot(session, group)
            latest = (
                await session.execute(
                    text(
                        "SELECT seq, payload FROM group_stream_events "
                        "WHERE group_id = :group_id ORDER BY seq DESC LIMIT 1"
                    ),
                    {"group_id": group.id},
                )
            ).first()
            if latest is None or latest.payload != payload:
                sequence = latest.seq + 1 if latest else 1
                await session.execute(
                    text(
                        "INSERT INTO group_stream_events (group_id, seq, payload) "
                        "VALUES (:group_id, :seq, CAST(:payload AS jsonb))"
                    ),
                    {"group_id": group.id, "seq": sequence, "payload": json.dumps(payload)},
                )
                await session.execute(
                    text(
                        "DELETE FROM group_stream_events WHERE group_id = :group_id "
                        "AND seq <= :cutoff"
                    ),
                    {"group_id": group.id, "cutoff": sequence - 100},
                )
            rows = await session.execute(
                text(
                    "SELECT seq, payload FROM group_stream_events "
                    "WHERE group_id = :group_id AND seq > :cursor ORDER BY seq"
                ),
                {"group_id": group.id, "cursor": cursor},
            )
            return payload, [(row.seq, row.payload) for row in rows]

    async def _public_snapshot(self, session: AsyncSession, group: GroupOrder) -> dict[str, object]:
        participants = list(
            await session.scalars(
                select(GroupParticipant.display_name).where(
                    GroupParticipant.group_id == group.id,
                    GroupParticipant.left_at.is_(None),
                )
            )
        )
        order_status: str | None = None
        if group.order_id:
            order = await session.scalar(
                select(Order)
                .where(Order.id == group.order_id, Order.user_id == group.host_user_id)
                .with_for_update()
            )
            if order is not None:
                await advance_if_due(session, order, self.clock.now())
                order_status = order.status
        lines = list(
            (
                await session.scalars(
                    select(GroupItem)
                    .join(GroupParticipant, GroupParticipant.id == GroupItem.participant_id)
                    .where(GroupItem.group_id == group.id, GroupParticipant.left_at.is_(None))
                )
            ).all()
        )
        return {
            "group_id": str(group.id),
            "restaurant_id": group.restaurant_id,
            "status": group.status,
            "order_status": order_status,
            "participants": participants,
            "participant_count": len(participants),
            "item_count": sum(item.quantity for item in lines),
            "total": sum(item.quantity * item.unit_price for item in lines),
            "version": group.version,
            "expires_at": group.expires_at.isoformat(),
        }

    async def public_menu(self, token: str, secret: str | None = None) -> dict[str, object]:
        async with self.factory() as session:
            group = await self._group(session, token)
            subject = None
            restaurant = None
            if secret is not None:
                participant = await self._participant(session, group, secret)
                subject = await self._subject(session, participant)
                restaurant = await session.get(Restaurant, group.restaurant_id)
            dishes = list(
                (
                    await session.scalars(
                        select(Dish).where(Dish.restaurant_id == group.restaurant_id)
                    )
                ).all()
            )
            now = self.clock.now()
            menu: list[dict[str, object]] = []
            for dish in dishes:
                entry: dict[str, object] = {
                    "id": dish.id,
                    "name": dish.name,
                    "price": dish.price,
                    "allergens": dish.allergens_raw,
                    "veg_type": dish.veg_type,
                }
                if restaurant is not None and subject is not None:
                    entry["eligible"] = is_eligible(
                        dish,
                        restaurant,
                        subject,
                        now,
                        strict_open_hours=self.settings.enforce_open_hours,
                    ).eligible
                menu.append(entry)
            return {"restaurant_id": group.restaurant_id, "dishes": menu}

    async def summary(self, caller: CallerContext, group_id: UUID) -> GroupView:
        async with self.factory() as session:
            group = await session.scalar(
                select(GroupOrder).where(
                    GroupOrder.id == group_id, GroupOrder.host_user_id == UUID(caller.user_id)
                )
            )
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            return await self._summary(session, group)

    async def memberships(self, caller: CallerContext) -> list[GroupMembership]:
        async with self.factory() as session:
            rows = await session.execute(
                select(GroupOrder, GroupParticipant, Restaurant)
                .join(GroupParticipant, GroupParticipant.group_id == GroupOrder.id)
                .join(Restaurant, Restaurant.id == GroupOrder.restaurant_id)
                .where(
                    GroupParticipant.user_id == UUID(caller.user_id),
                    GroupParticipant.left_at.is_(None),
                )
                .order_by(GroupOrder.created_at.desc())
            )
            return [
                GroupMembership(
                    group_id=group.id,
                    restaurant=RestaurantRef(id=restaurant.id, name=restaurant.name),
                    participant_id=member.id,
                    is_leader=member.is_host,
                    status=self._status(group),
                )
                for group, member, restaurant in rows
            ]

    async def shared_cart(self, caller: CallerContext, group_id: UUID) -> GroupSharedCart:
        async with self.factory() as session:
            # Synchronize the version, membership and lines with writers' group-row lock.
            group = await session.get(GroupOrder, group_id, with_for_update={"read": True})
            if group is None:
                raise AppError(ErrorCode.NOT_FOUND)
            member = await self._member(session, group.id, caller)
            view = await self._summary(session, group)
            return GroupSharedCart(**view.model_dump(), viewer_participant_id=member.id)

    async def _summary(self, session: AsyncSession, group: GroupOrder) -> GroupView:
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
            if item.participant_id not in by_participant:
                continue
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
            order_id=group.order_id,
            group_id=group.id,
            restaurant=RestaurantRef(id=restaurant.id, name=restaurant.name),
            status=self._status(group),
            version=group.version,
            expires_at=group.expires_at,
            participants=views,
            total=sum(p.subtotal for p in views),
            budget_cap_total=group.budget_cap_total,
            per_person_cap=group.per_person_cap,
        )
