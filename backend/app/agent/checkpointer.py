"""Lifecycle for the library-managed PostgreSQL checkpoint tables."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy.engine import make_url

from app.core.clock import SystemClock


@asynccontextmanager
async def open_checkpointer(database_url: str) -> AsyncIterator[AsyncPostgresSaver]:
    """Open the dedicated pool and initialize the saver before accepting requests."""
    url = make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    pool: AsyncConnectionPool[AsyncConnection[dict[str, Any]]] = AsyncConnectionPool(
        conninfo=url,
        min_size=1,
        max_size=3,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    async with pool:
        saver = AsyncPostgresSaver(pool)
        await saver.setup()
        async with pool.connection() as connection:
            rows = await connection.execute(
                "SELECT id FROM conversations WHERE updated_at < %s",
                (SystemClock().now() - timedelta(days=7),),
            )
            expired = [str(row["id"]) for row in await rows.fetchall()]
        for thread_id in expired:
            await saver.adelete_thread(thread_id)
        yield saver
