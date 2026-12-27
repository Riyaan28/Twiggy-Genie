"""Group-order ORM models: group_orders, group_participants, group_items (SRS Ch 11.4)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class GroupOrder(Base):
    __tablename__ = "group_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('OPEN','LOCKED','ORDERED','CANCELLED','EXPIRED')",
            name="group_orders_status_ck",
        ),
        CheckConstraint("budget_cap_total > 0", name="group_orders_budget_ck"),
        CheckConstraint("per_person_cap > 0", name="group_orders_per_person_ck"),
        CheckConstraint("max_participants BETWEEN 2 AND 20", name="group_orders_max_part_ck"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    host_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    restaurant_id: Mapped[str] = mapped_column(Text, ForeignKey("restaurants.id"), nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'OPEN'"))
    budget_cap_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    per_person_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_participants: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("10")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", name="group_order_fk", use_alter=True),
        nullable=True,
    )


class GroupParticipant(Base):
    __tablename__ = "group_participants"
    __table_args__ = (
        CheckConstraint("char_length(display_name) BETWEEN 1 AND 40", name="gp_name_len_ck"),
        CheckConstraint("diet IN ('veg','nonveg','jain','eggetarian')", name="gp_diet_ck"),
        Index(
            "group_participants_user_uq",
            "group_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("group_orders.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    secret_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    diet: Mapped[str | None] = mapped_column(Text, nullable=True)
    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    is_host: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GroupItem(Base):
    __tablename__ = "group_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 20", name="group_items_qty_ck"),
        CheckConstraint("unit_price > 0", name="group_items_price_ck"),
        UniqueConstraint(
            "participant_id", "dish_id", name="group_items_participant_id_dish_id_key"
        ),
        Index("group_items_group_ix", "group_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("group_orders.id", ondelete="CASCADE"), nullable=False
    )
    participant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("group_participants.id", ondelete="CASCADE"),
        nullable=False,
    )
    dish_id: Mapped[str] = mapped_column(Text, ForeignKey("dishes.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)


class GroupItemMutation(Base):
    """Durable receipt for an authenticated cart operation."""

    __tablename__ = "group_item_mutations"

    participant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("group_participants.id", ondelete="CASCADE"),
        primary_key=True,
    )
    operation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
