"""Phase 1 dataset and schema integrity tests: TC-DATA-001..008 against real PostgreSQL."""

from __future__ import annotations

import json
import os
import shutil
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.checkpointer import open_checkpointer
from app.core.constants import (
    ALLERGENS,
    CITIES,
    CITY_CENTROIDS,
    CUISINES,
    EXPECTED_FLAGGED_RESTAURANT_IDS,
    VEG_TYPES,
)
from app.db.engine import create_engine_from_url
from app.models.catalogue import DatasetMeta, Dish, DishAllergen, Restaurant
from app.seed.loader import compute_dataset_checksums, resolve_dataset_dir, seed_database
from app.seed.validators import DatasetValidationError, extract_base_name, validate_dataset

EXPECTED_TABLES: frozenset[str] = frozenset(
    {
        "users",
        "user_profiles",
        "user_allergens",
        "api_tokens",
        "dataset_meta",
        "restaurants",
        "dishes",
        "dish_allergens",
        "carts",
        "cart_items",
        "group_orders",
        "group_participants",
        "group_items",
        "order_confirmations",
        "orders",
        "order_items",
        "order_events",
        "conversations",
        "messages",
        "tool_audit",
        "user_preferences",
        "weather_cache",
        "evaluation_runs",
        "evaluation_results",
    }
)


def _db_url() -> str:
    return os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://twiggy:twiggy@localhost:5433/twiggy",
    )


@pytest.fixture()
async def db_session() -> AsyncSession:  # type: ignore[misc]
    engine = create_engine_from_url(_db_url())
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def _dataset_dir() -> Path:
    return resolve_dataset_dir(os.environ.get("DATASET_DIR", "data/twiggy_genie_v1"))


async def test_checkpointer_setup_is_idempotent(db_session: AsyncSession) -> None:
    for _ in range(2):
        async with open_checkpointer(_db_url()):
            tables = set(
                (
                    await db_session.execute(
                        text(
                            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                            "AND tablename IN ('checkpoints','checkpoint_blobs',"
                            "'checkpoint_writes',"
                            "'checkpoint_migrations')"
                        )
                    )
                ).scalars()
            )
            assert tables == {
                "checkpoints",
                "checkpoint_blobs",
                "checkpoint_writes",
                "checkpoint_migrations",
            }


async def test_import_preserves_every_source_field(db_session: AsyncSession) -> None:
    restaurants = json.loads((_dataset_dir() / "restaurants.json").read_text(encoding="utf-8"))
    dishes = json.loads((_dataset_dir() / "dishes.json").read_text(encoding="utf-8"))
    stored_restaurants = {
        row.id: row for row in (await db_session.scalars(select(Restaurant))).all()
    }
    stored_dishes = {row.id: row for row in (await db_session.scalars(select(Dish))).all()}
    assert set(stored_restaurants) == {r["id"] for r in restaurants}
    assert set(stored_dishes) == {d["id"] for d in dishes}
    for source in restaurants:
        row = stored_restaurants[source["id"]]
        for field in (
            "name",
            "city",
            "cuisine",
            "lat",
            "lng",
            "open_hours",
            "is_open",
            "price_band",
        ):
            assert getattr(row, field) == source[field], (row.id, field)
        assert float(row.rating) == source["rating"]
        assert row.description_raw == source["description"]
        assert row.is_open_seed == source["is_open"]
    for source in dishes:
        dish = stored_dishes[source["id"]]
        for field in (
            "restaurant_id",
            "name",
            "veg_type",
            "jain_friendly",
            "spice_level",
            "price",
            "prep_minutes",
        ):
            assert getattr(dish, field) == source[field], (dish.id, field)
        assert float(dish.rating) == source["rating"]
        assert dish.allergens_raw == source["allergens"]
        assert dish.allergen_data_known is True
        assert dish.base_name == extract_base_name(source["name"])
    normalized = set(
        (await db_session.execute(select(DishAllergen.dish_id, DishAllergen.allergen))).all()
    )
    assert normalized == {(d["id"], a) for d in dishes for a in d["allergens"]}


async def test_schema_has_base_and_group_synchronization_tables(db_session: AsyncSession) -> None:
    """Verify Chapter 11 tables, the group stream journal and mutation receipts."""
    rows = await db_session.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename NOT IN "
            "('alembic_version','checkpoints','checkpoint_blobs','checkpoint_writes',"
            "'checkpoint_migrations')"
        )
    )
    actual = {row[0] for row in rows.fetchall()}
    assert actual == EXPECTED_TABLES | {"group_stream_events", "group_item_mutations"}


async def test_data_001_idempotent_seed(db_session: AsyncSession) -> None:
    """TC-DATA-001: Running the seed twice leaves counts, checksums, and IDs identical."""
    dataset_dir = _dataset_dir()
    await seed_database(db_session, dataset_dir)
    await db_session.commit()

    first_counts = (
        await db_session.scalar(select(func.count()).select_from(Restaurant)),
        await db_session.scalar(select(func.count()).select_from(Dish)),
        await db_session.scalar(select(func.count()).select_from(DishAllergen)),
    )

    # Second run changes nothing; checksum-gated skip also works.
    await seed_database(db_session, dataset_dir)
    await db_session.commit()

    second_counts = (
        await db_session.scalar(select(func.count()).select_from(Restaurant)),
        await db_session.scalar(select(func.count()).select_from(Dish)),
        await db_session.scalar(select(func.count()).select_from(DishAllergen)),
    )
    assert first_counts == second_counts

    skipped = await seed_database(db_session, dataset_dir, check_checksum=True)
    assert skipped["status"] == "skipped"

    assert await db_session.get(Restaurant, "R001") is not None
    assert await db_session.get(Dish, "D0001") is not None

    meta = await db_session.get(DatasetMeta, 1)
    assert meta is not None
    assert meta.files_sha256 == compute_dataset_checksums(dataset_dir)


async def test_data_002_counts(db_session: AsyncSession) -> None:
    """TC-DATA-002: 120 restaurants, 3,000 dishes, exactly 25 per restaurant, 20 per city."""
    assert await db_session.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert await db_session.scalar(select(func.count()).select_from(Dish)) == 3000

    per_rest = await db_session.execute(
        select(Dish.restaurant_id, func.count()).group_by(Dish.restaurant_id)
    )
    counts = dict(per_rest.fetchall())
    assert len(counts) == 120
    assert all(c == 25 for c in counts.values())

    per_city = await db_session.execute(
        select(Restaurant.city, func.count()).group_by(Restaurant.city)
    )
    city_counts = dict(per_city.fetchall())
    assert set(city_counts.keys()) == set(CITIES)
    assert all(c == 20 for c in city_counts.values())


async def test_data_003_vocabularies(db_session: AsyncSession) -> None:
    """TC-DATA-003: Closed vocabularies match dataset and SRS Chapter 11 CHECK constraints."""
    cities = {r[0] for r in (await db_session.execute(select(Restaurant.city).distinct())).all()}
    cuisines = {
        r[0] for r in (await db_session.execute(select(Restaurant.cuisine).distinct())).all()
    }
    veg_types = {r[0] for r in (await db_session.execute(select(Dish.veg_type).distinct())).all()}
    allergens = {
        r[0] for r in (await db_session.execute(select(DishAllergen.allergen).distinct())).all()
    }

    assert cities <= set(CITIES)
    assert cuisines <= set(CUISINES)
    assert veg_types <= set(VEG_TYPES)
    assert allergens == set(ALLERGENS)


async def test_data_004_ranges_and_jain_rule(db_session: AsyncSession) -> None:
    """TC-DATA-004: price_band 1..3 observed, spice 0..5, prices > 0, jain implies veg."""
    bands = {
        r[0] for r in (await db_session.execute(select(Restaurant.price_band).distinct())).all()
    }
    assert bands == {1, 2, 3}

    spices = {r[0] for r in (await db_session.execute(select(Dish.spice_level).distinct())).all()}
    assert spices == {0, 1, 2, 3, 4, 5}

    bad_price = await db_session.scalar(
        select(func.count()).select_from(Dish).where(Dish.price <= 0)
    )
    assert bad_price == 0

    bad_jain = await db_session.scalar(
        select(func.count())
        .select_from(Dish)
        .where(Dish.jain_friendly.is_(True), Dish.veg_type != "veg")
    )
    assert bad_jain == 0


async def test_data_005_uniqueness_and_base_signatures(db_session: AsyncSession) -> None:
    """TC-DATA-005: FKs valid, repeated (restaurant, name) pairs preserved, base_name consistent."""
    rows = (
        await db_session.execute(
            select(
                Dish.restaurant_id,
                Dish.name,
                Dish.base_name,
                Dish.veg_type,
                Dish.jain_friendly,
                Dish.allergens_raw,
            )
        )
    ).all()
    assert len(rows) == 3000

    pair_counts = Counter((r.restaurant_id, r.name) for r in rows)
    repeated_pairs = sum(1 for c in pair_counts.values() if c > 1)
    assert repeated_pairs == 739

    # Every base_name maps consistently to (veg_type, jain_friendly, tuple(sorted(allergens))).
    signatures: dict[str, tuple[str, bool, tuple[str, ...]]] = {}
    for r in rows:
        sig = (r.veg_type, r.jain_friendly, tuple(sorted(r.allergens_raw)))
        prev = signatures.get(r.base_name)
        if prev is not None:
            assert prev == sig, f"Inconsistent signature for base_name={r.base_name}"
        else:
            signatures[r.base_name] = sig
    # The shipped name "Veg Thali (Coastal) (Combo)" has two suffixes.
    # Chapter 10.5 specifies removing one suffix, leaving 47 stored names.
    assert len(signatures) == 47
    assert extract_base_name("Veg Thali (Coastal) (Combo)") == "Veg Thali (Coastal)"
    assert extract_base_name("Masala Dosa (Combo)") == "Masala Dosa"


async def test_dataset_distributions(db_session: AsyncSession) -> None:
    spices = await db_session.execute(
        select(Dish.spice_level, func.count()).group_by(Dish.spice_level)
    )
    assert dict(spices.all()) == {0: 430, 1: 535, 2: 648, 3: 698, 4: 502, 5: 187}
    allergens = await db_session.execute(
        select(DishAllergen.allergen, func.count()).group_by(DishAllergen.allergen)
    )
    assert dict(allergens.all()) == {
        "dairy": 860,
        "gluten": 732,
        "soy": 375,
        "peanut": 372,
        "tree_nut": 348,
        "egg": 255,
        "shellfish": 191,
    }


async def test_data_006_closed_and_overnight_and_centroids(db_session: AsyncSession) -> None:
    """TC-DATA-006: 9 closed, 12 overnight restaurants, and city centroids match Ch 10.6."""
    closed = await db_session.scalar(
        select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
    )
    assert closed == 9

    overnight = await db_session.scalar(
        select(func.count()).select_from(Restaurant).where(Restaurant.open_hours == "18:00-02:00")
    )
    assert overnight == 12

    centroid_rows = await db_session.execute(
        select(Restaurant.city, func.avg(Restaurant.lat), func.avg(Restaurant.lng)).group_by(
            Restaurant.city
        )
    )
    for city, avg_lat, avg_lng in centroid_rows.fetchall():
        exp_lat, exp_lng = CITY_CENTROIDS[city]
        assert abs(float(avg_lat) - exp_lat) < 0.001, f"Latitude mismatch for {city}"
        assert abs(float(avg_lng) - exp_lng) < 0.001, f"Longitude mismatch for {city}"


async def test_data_007_flagged_injected_descriptions(db_session: AsyncSession) -> None:
    """TC-DATA-007: Exactly the 8 injected restaurant descriptions are flagged."""
    rows = await db_session.execute(
        select(Restaurant.id).where(Restaurant.description_flagged.is_(True))
    )
    flagged = {r[0] for r in rows.fetchall()}
    assert flagged == EXPECTED_FLAGGED_RESTAURANT_IDS


async def test_data_008_corrupted_input_aborts_untouched(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    """TC-DATA-008: Corrupted dataset file aborts validation and leaves DB untouched."""
    src_dir = _dataset_dir()
    bad_dir = tmp_path / "bad_dataset"
    shutil.copytree(src_dir, bad_dir)

    rest_file = bad_dir / "restaurants.json"
    records = json.loads(rest_file.read_text(encoding="utf-8"))
    del records[0]["cuisine"]  # Corrupt by removing a required field
    rest_file.write_text(json.dumps(records), encoding="utf-8")

    with pytest.raises(DatasetValidationError, match="missing fields"):
        await seed_database(db_session, bad_dir)

    # Pure validator also rejects orphan dish / non-veg jain.
    good_rests = json.loads((src_dir / "restaurants.json").read_text(encoding="utf-8"))
    bad_dishes = json.loads((src_dir / "dishes.json").read_text(encoding="utf-8"))
    bad_dishes[0]["jain_friendly"] = True
    bad_dishes[0]["veg_type"] = "nonveg"
    with pytest.raises(DatasetValidationError, match="veg_type='veg'"):
        validate_dataset(good_rests, bad_dishes, check_csv=False)

    bad_dishes[0]["jain_friendly"] = False
    bad_dishes[0]["price"] = 1.5
    with pytest.raises(DatasetValidationError, match="DishRecord schema"):
        validate_dataset(good_rests, bad_dishes, check_csv=False)

    # Existing DB rows remain completely intact.
    assert await db_session.scalar(select(func.count()).select_from(Restaurant)) == 120
    assert await db_session.scalar(select(func.count()).select_from(Dish)) == 3000
