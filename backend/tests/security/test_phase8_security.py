"""Phase 8 guardrail and injection sweep checks."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import scrub_secrets
from app.core.ratelimit import RateLimiter
from app.main import create_app


def test_secret_scrubber_redacts_bearers_and_confirmation_ids() -> None:
    value = scrub_secrets(
        None,
        "event",
        {
            "authorization": "Bearer tg_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLM",
            "confirmation_id": "cnf_abcdefghijklmnopqrstuvwxyz",
            "nested": "cnf_not-a-log-value",
        },
    )
    assert "tg_" not in str(value) and "cnf_" not in str(value)
    assert value["authorization"] == "[REDACTED]"


def test_safe_errors_and_security_headers() -> None:
    app: FastAPI = create_app(
        Settings(app_env="test", token_pepper="x" * 40), manage_database=False
    )
    with TestClient(app) as client:
        response = client.get("/api/restaurants", headers={"Authorization": "Bearer bad"})
        assert response.status_code == 401
        assert "Bearer" in response.headers["www-authenticate"]
        assert "x-frame-options" in response.headers
        assert "stack" not in response.text.lower()


def test_rate_limiter_retries_and_expires() -> None:
    now = [0.0]
    limiter = RateLimiter(lambda: now[0])
    limiter.check([("same", 1)])
    with pytest.raises(AppError) as error:
        limiter.check([("same", 1)])
    assert error.value.code == ErrorCode.RATE_LIMITED
    now[0] = 60
    limiter.check([("same", 1)])
