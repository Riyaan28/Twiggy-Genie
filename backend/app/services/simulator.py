"""Advance persisted order transitions during reads."""

from datetime import datetime, timedelta

from sqlalchemy import select, update

from app.core.errors import AppError, ErrorCode
from app.models.commerce import Order, OrderEvent
from app.policies.lifecycle import STAGES, require_transition, status_at
from app.repositories.commerce import CommerceRepository


async def advance_if_due(repo: CommerceRepository, order: Order, now: datetime) -> None:
    if order.status in ("CANCELLED", "DELIVERED"):
        return
    target = STAGES.index(status_at(order.placed_at, order.stage_offsets_s, now))
    rank = STAGES.index(order.status)
    for index in range(rank + 1, target + 1):
        due = order.placed_at + timedelta(seconds=order.stage_offsets_s[index - 1])
        previous, next_status = STAGES[index - 1], STAGES[index]
        require_transition(previous, next_status)
        advanced = await repo.session.scalar(
            update(Order)
            .where(Order.id == order.id, Order.user_id == repo.user_id, Order.status == previous)
            .values(status=next_status, status_changed_at=due)
            .returning(Order.id)
        )
        if advanced is None:
            latest = await repo.session.scalar(
                select(Order.status).where(Order.id == order.id, Order.user_id == repo.user_id)
            )
            if latest == "CANCELLED" or latest == "DELIVERED":
                order.status = latest
                break
            if latest in STAGES and STAGES.index(latest) >= index:
                order.status = latest
                continue
            raise AppError(ErrorCode.INVALID_TRANSITION)
        order.status = next_status
        repo.session.add(
            OrderEvent(
                order_id=order.id,
                seq=index + 1,
                event_type="STATUS_CHANGED",
                from_status=previous,
                to_status=next_status,
                actor="simulator",
                occurred_at=due,
            )
        )
    await repo.session.flush()
