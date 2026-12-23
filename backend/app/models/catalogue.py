"""Catalogue ORM models: dataset_meta, restaurants, dishes, dish_allergens (SRS Ch 11.4)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DatasetMeta(Base):
    __tablename__ = "dataset_meta"
    __table_args__ = (CheckConstraint("id = 1", name="dataset_meta_singleton_ck"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, server_default=text("1"))
    dataset_version: Mapped[str] = mapped_column(Text, nullable=False)
    files_sha256: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    loaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("id ~ '^R[0-9]{3}$'", name="restaurants_id_fmt_ck"),
        CheckConstraint(
            "city IN ('Bengaluru','Mumbai','Delhi','Hyderabad','Chennai','Pune')",
            name="restaurants_city_ck",
        ),
        CheckConstraint(
            "cuisine IN ('South Indian','Chinese','Street Food','Healthy',"
            "'North Indian','Seafood','Biryani','Desserts')",
            name="restaurants_cuisine_ck",
        ),
        CheckConstraint("rating BETWEEN 0 AND 5", name="restaurants_rating_ck"),
        CheckConstraint(
            "open_hours ~ '^[0-2][0-9]:[0-5][0-9]-[0-2][0-9]:[0-5][0-9]$'",
            name="restaurants_hours_fmt_ck",
        ),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="restaurants_price_band_ck"),
        Index("restaurants_city_ix", "city", "cuisine"),
        Index("restaurants_rating_ix", "city", text("rating DESC")),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(Text, nullable=False)
    cuisine: Mapped[str] = mapped_column(Text, nullable=False)
    description_raw: Mapped[str] = mapped_column(Text, nullable=False)
    description_flagged: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    open_hours: Mapped[str] = mapped_column(Text, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_open_seed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    price_band: Mapped[int] = mapped_column(SmallInteger, nullable=False)


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("id ~ '^D[0-9]{4}$'", name="dishes_id_fmt_ck"),
        CheckConstraint("veg_type IN ('veg','egg','nonveg')", name="dishes_veg_type_ck"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="dishes_spice_ck"),
        CheckConstraint("price > 0", name="dishes_price_ck"),
        CheckConstraint("prep_minutes > 0", name="dishes_prep_ck"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="dishes_rating_ck"),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="dishes_jain_veg_ck"),
        Index("dishes_restaurant_ix", "restaurant_id"),
        Index("dishes_filter_ix", "veg_type", "spice_level", "price"),
        Index("dishes_base_name_ix", "base_name"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(Text, ForeignKey("restaurants.id"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    base_name: Mapped[str] = mapped_column(Text, nullable=False)
    veg_type: Mapped[str] = mapped_column(Text, nullable=False)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    spice_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    allergens_raw: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    allergen_data_known: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)


class DishAllergen(Base):
    __tablename__ = "dish_allergens"
    __table_args__ = (
        CheckConstraint(
            "allergen IN ('dairy','gluten','soy','peanut','tree_nut','egg','shellfish')",
            name="dish_allergens_vocab_ck",
        ),
        Index("dish_allergens_ix", "allergen"),
    )

    dish_id: Mapped[str] = mapped_column(
        Text, ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True
    )
    allergen: Mapped[str] = mapped_column(Text, primary_key=True)
