"""CLI entry point for `python -m app.seed`."""

from __future__ import annotations

import argparse
import asyncio
import sys

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.engine import dispose_engine
from app.db.uow import UnitOfWork
from app.seed.loader import resolve_dataset_dir, seed_database


async def _run(check_checksum: bool) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    dataset_dir = resolve_dataset_dir(settings.dataset_dir)
    try:
        async with UnitOfWork() as uow:
            result = await seed_database(
                uow.session,
                dataset_dir,
                check_checksum=check_checksum,
            )
        print(result)
        return 0
    finally:
        await dispose_engine()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Twiggy Genie dataset (idempotent).")
    parser.add_argument(
        "--check-checksum",
        action="store_true",
        help="Skip seeding if stored dataset_meta checksums match.",
    )
    args = parser.parse_args()
    return asyncio.run(_run(check_checksum=bool(args.check_checksum)))


if __name__ == "__main__":
    # psycopg async requires SelectorEventLoop on Windows.
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(main())
