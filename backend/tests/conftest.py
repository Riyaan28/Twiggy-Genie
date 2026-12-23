"""Shared pytest fixtures for Twiggy Genie backend tests."""

from __future__ import annotations

import asyncio
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        database_url="postgresql+psycopg://invalid:invalid@127.0.0.1:1/nonexistent",
        token_pepper="test-pepper-at-least-32-bytes-long-0000000",
        allowed_origins="http://localhost:5173",
        public_base_url="http://localhost:8000",
        enable_test_hooks=False,
    )


@pytest.fixture()
def app(test_settings: Settings) -> FastAPI:
    return create_app(test_settings, manage_database=False)


@pytest.fixture()
def client(app: FastAPI) -> TestClient:
    return TestClient(app)
