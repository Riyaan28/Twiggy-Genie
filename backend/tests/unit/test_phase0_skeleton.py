"""Phase 0 tests: TC-NFR-002, TC-NFR-003, TC-NFR-006 (baseline), TC-NFR-007, core contracts."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import constants
from app.core.clock import FakeClock, SystemClock
from app.core.config import Settings
from app.core.context import CallerContext, current_caller
from app.core.errors import ERROR_CATALOGUE, AppError, ErrorCode
from app.core.ids import new_opaque_token, new_request_id
from app.core.logging import configure_logging, scrub_secrets
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_healthz_no_db_and_headers(client: TestClient) -> None:
    """TC-NFR-002: /healthz returns 200 ok with no DB dependency and baseline headers."""
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "x-request-id" in response.headers
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("referrer-policy") == "no-referrer"
    assert response.headers.get("x-frame-options") == "DENY"
    assert "default-src 'self'" in response.headers.get("content-security-policy", "")


def test_readyz_reports_degraded_without_database(client: TestClient) -> None:
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "degraded"}


def test_request_id_echo_and_sanitization(client: TestClient) -> None:
    """Valid X-Request-ID is echoed; malformed values are replaced."""
    valid_id = "req_12345678-abcd"
    resp_valid = client.get("/healthz", headers={"X-Request-ID": valid_id})
    assert resp_valid.headers["x-request-id"] == valid_id

    resp_bad = client.get("/healthz", headers={"X-Request-ID": "bad\nvalue!"})
    assert resp_bad.headers["x-request-id"] != "bad\nvalue!"
    assert len(resp_bad.headers["x-request-id"]) >= 8


def test_error_envelope_for_not_found(client: TestClient) -> None:
    """Unknown routes return the canonical Chapter 37 error envelope."""
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert set(body.keys()) == {"error"}
    err = body["error"]
    assert err["code"] == ErrorCode.NOT_FOUND.value
    assert err["retryable"] is False
    assert err["request_id"] == response.headers["x-request-id"]
    assert isinstance(err["details"], dict)
    assert isinstance(err["message"], str) and err["message"]


def test_app_error_handler(app: FastAPI) -> None:
    """AppError is serialized into the canonical envelope."""

    @app.get("/_test/app-error")
    async def raise_app_error() -> None:
        raise AppError(ErrorCode.ALLERGEN_BLOCKED, details={"allergen": "peanuts"})

    @app.get("/_test/validation/{item_id}")
    async def validation_route(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    @app.get("/_test/boom")
    async def boom_route() -> None:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/_test/app-error")
        assert response.status_code == 409
        err = response.json()["error"]
        assert err["code"] == "ALLERGEN_BLOCKED"
        assert err["details"] == {"allergen": "peanuts"}
        assert err["retryable"] is False
        assert err["request_id"] == response.headers["x-request-id"]

        val_resp = client.get("/_test/validation/not-an-int")
        assert val_resp.status_code == 422
        assert val_resp.json()["error"]["code"] == ErrorCode.VALIDATION_ERROR.value
        assert val_resp.json()["error"]["details"]["fields"]

        boom_resp = client.get("/_test/boom")
        assert boom_resp.status_code == 500
        assert boom_resp.json()["error"]["code"] == ErrorCode.INTERNAL_ERROR.value


def test_body_size_limit_rejects_oversized_payload(client: TestClient) -> None:
    """Oversized Content-Length returns 413 PAYLOAD_TOO_LARGE."""
    response = client.post(
        "/healthz",
        headers={"Content-Length": str(constants.MAX_REQUEST_BODY_BYTES + 1)},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == ErrorCode.PAYLOAD_TOO_LARGE.value


def test_body_size_limit_counts_streamed_bytes(client: TestClient) -> None:
    response = client.post(
        "/healthz",
        content=iter([b"x" * constants.MAX_REQUEST_BODY_BYTES, b"x"]),
    )
    assert response.status_code == 413
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


def test_production_hides_docs_by_default_and_sets_hsts() -> None:
    """Production defaults disable /docs unless ENABLE_DOCS=true and emit HSTS."""
    prod_settings = Settings(
        app_env="production",
        enable_docs=None,
        token_pepper="prod-test-pepper-at-least-32-bytes-long-0000",
    )
    assert prod_settings.docs_enabled is False
    prod_app = create_app(prod_settings, manage_database=False)
    with TestClient(prod_app) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        assert "strict-transport-security" in resp.headers
        assert client.get("/docs").status_code == 404

    with pytest.raises(ValueError, match="TOKEN_PEPPER"):
        Settings(app_env="production", token_pepper="short").validate_runtime()

    with pytest.raises(ValueError, match="TOKEN_PEPPER"):
        Settings(
            app_env="production", token_pepper="change-me-generate-with-python-secrets"
        ).validate_runtime()

    with pytest.raises(ValueError, match="ENABLE_TEST_HOOKS"):
        Settings(
            app_env="production",
            token_pepper="prod-test-pepper-at-least-32-bytes-long-0000",
            enable_test_hooks=True,
        ).validate_runtime()


def test_docs_and_env_example_complete() -> None:
    """TC-NFR-003: README, ARCHITECTURE.md, and .env.example exist and cover all Settings."""
    readme = REPO_ROOT / "README.md"
    arch = REPO_ROOT / "ARCHITECTURE.md"
    env_example = REPO_ROOT / ".env.example"

    assert readme.is_file()
    assert arch.is_file()
    assert env_example.is_file()

    env_lines = [
        line.strip()
        for line in env_example.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    env_keys = {line.split("=", 1)[0].strip().upper() for line in env_lines if "=" in line}
    settings_keys = {name.upper() for name in Settings.model_fields}

    missing = settings_keys - env_keys
    assert not missing, f"Variables missing from .env.example: {sorted(missing)}"

    # Ensure no obvious real API key shapes leaked into .env.example
    raw = env_example.read_text(encoding="utf-8")
    assert not re.search(r"(AIza[0-9A-Za-z_\-]{20,}|gsk_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{20,})", raw)


def test_error_catalogue_complete() -> None:
    """TC-NFR-006 baseline: every ErrorCode is registered in ERROR_CATALOGUE."""
    assert set(ERROR_CATALOGUE.keys()) == set(ErrorCode)
    for code, spec in ERROR_CATALOGUE.items():
        assert 200 <= spec.http_status <= 599, f"Invalid status for {code}"
        assert spec.message_en
        assert spec.message_hinglish


def test_structured_logging_and_secret_scrubbing(capsys: pytest.CaptureFixture[str]) -> None:
    """TC-NFR-007: structlog emits JSON with request_id and scrubs secrets."""
    scrubbed = scrub_secrets(
        None,
        "info",
        {
            "event": "auth_check",
            "password": "super-secret-password",
            "confirmation_id": "cnf_1234567890",
            "note": "Authorization: Bearer abcdefghij123456 and tg_secretTokenValue12345",
            "nested": {"api_key": "xyz", "ok": "visible"},
        },
    )
    assert scrubbed["password"] == "[REDACTED]"
    assert scrubbed["confirmation_id"] == "[REDACTED]"
    assert "tg_secretTokenValue12345" not in scrubbed["note"]
    assert "abcdefghij123456" not in scrubbed["note"]
    assert scrubbed["nested"]["api_key"] == "[REDACTED]"
    assert scrubbed["nested"]["ok"] == "visible"

    configure_logging("INFO")
    from app.core.logging import get_logger

    get_logger("test").info("hello_structured", request_id="req-test-123456")
    captured = capsys.readouterr().out.strip().splitlines()
    assert captured
    payload = json.loads(captured[-1])
    assert payload["event"] == "hello_structured"
    assert payload["request_id"] == "req-test-123456"
    assert payload["level"] == "info"
    assert "ts" in payload


def test_clock_context_and_constants() -> None:
    """Verify FakeClock, SystemClock, CallerContext, IDs, and Ch 8.3 constants."""
    assert SystemClock().now().tzinfo is not None

    fake = FakeClock(datetime(2026, 12, 23, 10, 0, tzinfo=UTC))
    fake.advance(minutes=5, seconds=30)
    assert fake.now() == datetime(2026, 12, 23, 10, 5, 30, tzinfo=UTC)

    caller = CallerContext(user_id="u1", token_id="t1", kind="session")
    token = current_caller.set(caller)
    try:
        assert current_caller.get() == caller
    finally:
        current_caller.reset(token)
    assert current_caller.get() is None

    assert new_opaque_token().startswith("tg_")
    assert len(new_request_id()) >= 32
    assert len(constants.CITIES) == 6
    assert constants.HIGH_VALUE_THRESHOLD == 2000
    assert constants.MAX_QTY_PER_LINE == 20
    assert constants.MAX_UNITS == 50
