"""ID generation helpers."""

from __future__ import annotations

import secrets
import uuid


def new_uuid_str() -> str:
    """Generate a random UUIDv4 string."""
    return str(uuid.uuid4())


def new_request_id() -> str:
    """Generate a request correlation ID."""
    return str(uuid.uuid4())


def new_opaque_token(prefix: str = "tg_", nbytes: int = 32) -> str:
    """Generate a cryptographically random opaque bearer token."""
    return f"{prefix}{secrets.token_urlsafe(nbytes)}"
