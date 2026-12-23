"""Password hashing and opaque token hashing."""

from __future__ import annotations

import hashlib
import hmac
from pathlib import Path

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4, type=Type.ID)
_COMMON_HASHES = frozenset(
    Path(__file__).with_name("common_passwords.sha256").read_text(encoding="ascii").splitlines()
)
# A fixed, valid Argon2id hash used for unknown accounts.
DUMMY_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$ZHVtbXktc2FsdC0xMjM0NQ$"
    "e8cY3+frbO2YFdNSL4pdIr14k9+oJdT9wNcbAJiX2BQ"
)


def password_allowed(password: str, email: str) -> bool:
    return (
        password.casefold() != email.casefold()
        and hashlib.sha256(password.casefold().encode()).hexdigest() not in _COMMON_HASHES
    )


def verify_password(encoded: str, password: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(encoded, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def token_hash(token: str, pepper: str) -> str:
    return hmac.new(pepper.encode(), token.encode(), hashlib.sha256).hexdigest()
