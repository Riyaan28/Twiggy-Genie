"""Wait until PostgreSQL accepts TCP connections (helper for local/CI scripts)."""

from __future__ import annotations

import os
import socket
import sys
import time
from urllib.parse import urlparse


def wait_for_db(url: str, timeout_seconds: int = 30) -> int:
    parsed = urlparse(url.replace("postgresql+psycopg://", "postgresql://"))
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432
    deadline = time.monotonic() + timeout_seconds

    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=2):
                print(f"Database reachable at {host}:{port}")
                return 0
        except OSError:
            time.sleep(1)

    print(f"Timed out waiting for database at {host}:{port}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    db_url = os.environ.get("DATABASE_URL", "postgresql://localhost:5432/twiggy")
    raise SystemExit(wait_for_db(db_url))
