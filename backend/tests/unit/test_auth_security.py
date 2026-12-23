"""Password parameters, aliases and deterministic rate limits."""

import pytest
from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import VerifyMismatchError
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.allergens import normalize_allergens
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.ratelimit import RateLimiter
from app.core.security import DUMMY_HASH, PASSWORD_HASHER, password_allowed, token_hash


def test_argon2_parameters_and_dummy_hash() -> None:
    defaults = PasswordHasher()
    assert (defaults.type, defaults.time_cost, defaults.memory_cost, defaults.parallelism) == (
        Type.ID,
        3,
        65536,
        4,
    )
    params = extract_parameters(DUMMY_HASH)
    assert (params.type, params.time_cost, params.memory_cost, params.parallelism) == (
        Type.ID,
        3,
        65536,
        4,
    )
    assert (
        PASSWORD_HASHER.type,
        PASSWORD_HASHER.time_cost,
        PASSWORD_HASHER.memory_cost,
        PASSWORD_HASHER.parallelism,
    ) == (Type.ID, 3, 65536, 4)
    with pytest.raises(VerifyMismatchError):
        PASSWORD_HASHER.verify(DUMMY_HASH, "unrelated password")
    assert not password_allowed("1234567890", "user@example.com")
    assert not password_allowed("user@example.com", "user@example.com")
    assert password_allowed("a distinctive passphrase", "user@example.com")
    assert token_hash("opaque", "first") != token_hash("opaque", "second")


def test_aliases_and_warnings() -> None:
    canonical, unknown, warnings = normalize_allergens([" Nuts ", "milk", "seafood", "unknown"])
    assert canonical == ["dairy", "peanut", "shellfish", "tree_nut"]
    assert unknown == ["unknown"]
    assert warnings == [
        "fish allergies cannot be verified from this data",
        "Unrecognized allergen: unknown",
    ]


def test_sliding_window_and_retry_after() -> None:
    now = [0.0]
    limiter = RateLimiter(lambda: now[0])
    limiter.check([("ip", 2)])
    now[0] = 10
    limiter.check([("ip", 2)])
    with pytest.raises(AppError) as exc:
        limiter.check([("ip", 2)])
    assert exc.value.code == ErrorCode.RATE_LIMITED
    assert exc.value.details["retry_after"] == 50
    now[0] = 60
    limiter.check([("ip", 2)])


def test_startup_requires_real_pepper() -> None:
    for pepper in ("", "change-me-" + "x" * 32, "dev-only-" + "x" * 32):
        with pytest.raises(ValueError, match="TOKEN_PEPPER"):
            Settings(token_pepper=pepper).validate_auth_startup()
    Settings(token_pepper="x" * 32).validate_auth_startup()


def test_public_cities_rate_limit(app: FastAPI, client: TestClient) -> None:
    for _ in range(300):
        app.state.rate_limiter.check([("cities:ip:testclient", 300)])
    response = client.get("/api/public/cities")
    assert response.status_code == 429 and "retry-after" in response.headers
