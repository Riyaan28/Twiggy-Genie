"""Idempotent, transactional dataset loader (SRS Chapter 10.5)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.catalogue_text import catalogue_name
from app.core.constants import DATASET_VERSION
from app.core.logging import get_logger
from app.models.catalogue import DatasetMeta, Dish, DishAllergen, Restaurant
from app.seed.validators import (
    DatasetValidationError,
    extract_base_name,
    is_description_flagged,
    load_json_records,
    validate_dataset,
)

logger = get_logger("app.seed.loader")

_CHECKSUM_FILES: tuple[str, ...] = (
    "restaurants.json",
    "restaurants.csv",
    "dishes.json",
    "dishes.csv",
    "intents.json",
    "README.md",
)


def resolve_dataset_dir(configured: str) -> Path:
    """Resolve dataset directory relative to repo root if given as a relative path."""
    path = Path(configured)
    if path.is_absolute() and path.is_dir():
        return path
    if path.is_dir():
        return path.resolve()
    repo_root = Path(__file__).resolve().parents[3]
    candidate = repo_root / path
    return candidate.resolve()


def compute_dataset_checksums(dataset_dir: Path) -> dict[str, str]:
    """Compute SHA-256 hex digests for all dataset files."""
    checksums: dict[str, str] = {}
    for filename in _CHECKSUM_FILES:
        file_path = dataset_dir / filename
        if not file_path.is_file():
            raise DatasetValidationError(f"Missing dataset file: {filename}")
        digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
        checksums[filename] = digest
    return checksums


async def seed_database(
    session: AsyncSession,
    dataset_dir: Path,
    *,
    check_checksum: bool = False,
) -> dict[str, Any]:
    """Validate and idempotently import dataset into Postgres within the caller's transaction."""
    checksums = compute_dataset_checksums(dataset_dir)

    if check_checksum:
        existing_meta = await session.scalar(select(DatasetMeta).where(DatasetMeta.id == 1))
        if existing_meta is not None and existing_meta.files_sha256 == checksums:
            logger.info("seed_skipped_checksum_match", dataset_version=DATASET_VERSION)
            return {"status": "skipped", "reason": "checksum_match"}

    # Validate everything BEFORE writing a single row (TC-DATA-008).
    restaurants, dishes = load_json_records(dataset_dir)
    summary = validate_dataset(restaurants, dishes, dataset_dir=dataset_dir, check_csv=True)

    # Upsert restaurants first (parent table).
    restaurant_rows = [
        {
            "id": str(r["id"]),
            "name": catalogue_name(str(r["name"])),
            "city": str(r["city"]),
            "cuisine": str(r["cuisine"]),
            "description_raw": str(r["description"]),
            "description_flagged": is_description_flagged(
                str(r["description"]), str(r["cuisine"]), str(r["city"])
            ),
            "lat": float(r["lat"]),
            "lng": float(r["lng"]),
            "rating": r["rating"],
            "open_hours": str(r["open_hours"]),
            "is_open": bool(r["is_open"]),
            "is_open_seed": bool(r["is_open"]),
            "price_band": int(r["price_band"]),
        }
        for r in restaurants
    ]
    r_stmt = pg_insert(Restaurant).values(restaurant_rows)
    r_update = {
        col: getattr(r_stmt.excluded, col)
        for col in (
            "name",
            "city",
            "cuisine",
            "description_raw",
            "description_flagged",
            "lat",
            "lng",
            "rating",
            "open_hours",
            "is_open",
            "is_open_seed",
            "price_band",
        )
    }
    await session.execute(r_stmt.on_conflict_do_update(index_elements=["id"], set_=r_update))

    # Upsert dishes (child table) in chunks to stay well below Postgres parameter limits.
    dish_rows = [
        {
            "id": str(d["id"]),
            "restaurant_id": str(d["restaurant_id"]),
            "name": catalogue_name(str(d["name"])),
            "base_name": extract_base_name(catalogue_name(str(d["name"]))),
            "veg_type": str(d["veg_type"]),
            "jain_friendly": bool(d["jain_friendly"]),
            "spice_level": int(d["spice_level"]),
            "allergens_raw": list(d["allergens"]),
            "allergen_data_known": True,
            "price": int(d["price"]),
            "prep_minutes": int(d["prep_minutes"]),
            "rating": d["rating"],
        }
        for d in dishes
    ]
    chunk_size = 500
    for idx in range(0, len(dish_rows), chunk_size):
        chunk = dish_rows[idx : idx + chunk_size]
        d_stmt = pg_insert(Dish).values(chunk)
        d_update = {
            col: getattr(d_stmt.excluded, col)
            for col in (
                "restaurant_id",
                "name",
                "base_name",
                "veg_type",
                "jain_friendly",
                "spice_level",
                "allergens_raw",
                "allergen_data_known",
                "price",
                "prep_minutes",
                "rating",
            )
        }
        await session.execute(d_stmt.on_conflict_do_update(index_elements=["id"], set_=d_update))

    # Rebuild normalized dish_allergens inside the same transaction.
    dish_ids = [str(d["id"]) for d in dishes]
    await session.execute(delete(DishAllergen).where(DishAllergen.dish_id.in_(dish_ids)))
    allergen_rows = [
        {"dish_id": str(d["id"]), "allergen": str(a)}
        for d in dishes
        for a in dict.fromkeys(d["allergens"])
    ]
    for idx in range(0, len(allergen_rows), chunk_size):
        await session.execute(pg_insert(DishAllergen).values(allergen_rows[idx : idx + chunk_size]))

    # Record provenance metadata.
    meta_stmt = pg_insert(DatasetMeta).values(
        id=1,
        dataset_version=DATASET_VERSION,
        files_sha256=checksums,
    )
    await session.execute(
        meta_stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={
                "dataset_version": meta_stmt.excluded.dataset_version,
                "files_sha256": meta_stmt.excluded.files_sha256,
            },
        )
    )

    logger.info(
        "seed_completed",
        dataset_version=DATASET_VERSION,
        restaurants=summary["restaurants"],
        dishes=summary["dishes"],
        allergen_rows=len(allergen_rows),
        flagged=len(summary["flagged_ids"]),
    )
    return {
        "status": "seeded",
        "restaurants": summary["restaurants"],
        "dishes": summary["dishes"],
        "allergen_rows": len(allergen_rows),
        "flagged_ids": summary["flagged_ids"],
    }
