"""Commerce ORM models: carts, cart_items, order_confirmations, orders, items, events."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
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


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE','CHECKED_OUT','ABANDONED')", name="carts_status_ck"),
        CheckConstraint("budget_cap > 0", name="carts_budget_ck"),
        Index(
            "carts_one_active_uq",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    restaurant_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("restaurants.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ACTIVE'"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    budget_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extra_allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity BETWEEN 1 AND 20", name="cart_items_qty_ck"),
        CheckConstraint("unit_price > 0", name="cart_items_price_ck"),
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(Text, ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"
    __table_args__ = (
        CheckConstraint("total > 0", name="conf_total_ck"),
        CheckConstraint(
            "status IN ('ISSUED','CONSUMED','EXPIRED','SUPERSEDED','STALE')",
            name="conf_status_ck",
        ),
        CheckConstraint("(cart_id IS NOT NULL) <> (group_id IS NOT NULL)", name="conf_target_ck"),
        Index(
            "conf_one_issued_cart_uq",
            "cart_id",
            unique=True,
            postgresql_where=text("status = 'ISSUED' AND cart_id IS NOT NULL"),
        ),
        Index(
            "conf_one_issued_group_uq",
            "group_id",
            unique=True,
            postgresql_where=text("status = 'ISSUED' AND group_id IS NOT NULL"),
        ),
        Index("conf_user_ix", "user_id", text("issued_at DESC")),
    )

    id_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    cart_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("carts.id", ondelete="CASCADE"), nullable=True
    )
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("group_orders.id", ondelete="CASCADE"), nullable=True
    )
    cart_version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(Text, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    requires_high_value_ack: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ISSUED'"))
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "orders.id",
            name="conf_order_fk",
            deferrable=True,
            initially="DEFERRED",
            use_alter=True,
        ),
        nullable=True,
    )


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY',"
            "'DELIVERED','CANCELLED')",
            name="orders_status_ck",
        ),
        CheckConstraint("total > 0", name="orders_total_ck"),
        CheckConstraint(
            "eta_basis IN ('exact_address','city_centroid_fallback')",
            name="orders_eta_basis_ck",
        ),
        CheckConstraint("schedule_mode IN ('demo','realistic')", name="orders_schedule_mode_ck"),
        CheckConstraint("array_length(stage_offsets_s, 1) = 4", name="orders_offsets_ck"),
        Index("orders_user_ix", "user_id", text("placed_at DESC")),
        Index(
            "orders_open_ix",
            "status",
            postgresql_where=text("status NOT IN ('DELIVERED','CANCELLED')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    order_no: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    restaurant_id: Mapped[str] = mapped_column(Text, ForeignKey("restaurants.id"), nullable=False)
    group_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("group_orders.id"), nullable=True
    )
    confirmation_hash: Mapped[str] = mapped_column(
        Text,
        ForeignKey("order_confirmations.id_hash"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'PLACED'"))
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    eta_basis: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_city: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_address_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_lat: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_lng: Mapped[float] = mapped_column(Float, nullable=False)
    high_value_ack: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    schedule_mode: Mapped[str] = mapped_column(Text, nullable=False)
    stage_offsets_s: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False)
    placed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="order_items_qty_ck"),
        CheckConstraint("unit_price > 0", name="order_items_price_ck"),
        Index(
            "order_items_uq",
            "order_id",
            "dish_id",
            text("COALESCE(participant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    dish_id: Mapped[str] = mapped_column(Text, ForeignKey("dishes.id"), nullable=False)
    dish_name: Mapped[str] = mapped_column(Text, nullable=False)
    restaurant_name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)
    participant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("group_participants.id"), nullable=True
    )


class OrderEvent(Base):
    __tablename__ = "order_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('CREATED','STATUS_CHANGED','CANCELLED')",
            name="order_events_type_ck",
        ),
        CheckConstraint("actor IN ('user','simulator','system')", name="order_events_actor_ck"),
        UniqueConstraint("order_id", "seq", name="order_events_order_id_seq_key"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    from_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
