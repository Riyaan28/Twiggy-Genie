"""Phase 2 API and persistence checks against the migrated PostgreSQL database."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.deps import Deps
from app.agent.graph import build_graph
from app.agent.llm.router import LlmClient
from app.api.deps import auth_service, profile_service, token_service
from app.api.routers.catalogue import catalog_service
from app.api.routers.commerce import carts, confirmations, orders
from app.core.clock import FakeClock, SystemClock
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.security import token_hash
from app.db.engine import create_engine_from_url
from app.main import create_app
from app.mcp.gateway import RegistryGateway
from app.mcp.registry import ToolRegistry
from app.mcp.tools_core import core_specs
from app.mcp.tools_genie import genie_specs
from app.models.catalogue import Dish, Restaurant
from app.models.groups import GroupOrder, GroupParticipant
from app.models.identity import ApiToken, User, UserAllergen, UserProfile
from app.schemas.commerce import AddItem
from app.services.auth import AuthService
from app.services.cart import CartService
from app.services.catalogue import CatalogService
from app.services.confirmation import ConfirmationService
from app.services.context_loader import ContextLoader
from app.services.conversations import ConversationService
from app.services.groups import GroupService
from app.services.orders import OrderService
from app.services.profile import ProfileService
from app.services.suggestions import SuggestionService
from app.services.tool_audit import ToolAuditService

PASSWORD = "an unusual test passphrase 314159"


class DietFlowIntent:
    async def complete(self, messages: list[dict[str, str]], *, structured: bool) -> str:
        assert structured
        message = json.loads(messages[-1]["content"])["message"].casefold()
        if "change the quantity" in message:
            return '{"action":"set_quantity","confidence":0.95}'
        if "make that" in message:
            return '{"action":"set_quantity","quantity":4,"confidence":0.95}'
        term = "paneer biryani" if "paneer" in message else "chicken biryani"
        return json.dumps(
            {
                "action": "search_order",
                "commitment": "order",
                "dish_terms": [term],
                "quantity": 2,
                "confidence": 0.95,
            }
        )


@dataclass
class Harness:
    client: httpx.AsyncClient
    factory: async_sessionmaker[AsyncSession]
    service: AuthService
    clock: FakeClock
    users: list[UUID] = field(default_factory=list)

    async def signup(self) -> tuple[dict[str, str], str]:
        email = f"phase2-{uuid4().hex}@example.com"
        response = await self.client.post(
            "/api/auth/signup", json={"email": email, "password": PASSWORD, "name": "Test User"}
        )
        assert response.status_code == 201, response.text
        body = response.json()
        self.users.append(UUID(body["user"]["id"]))
        return {"Authorization": f"Bearer {body['token']}"}, email

    async def eval(self, **values: object) -> tuple[dict[str, str], httpx.Response]:
        response = await self.client.post(
            "/api/eval/token", json={"diet": "veg", "city": "Pune", **values}
        )
        assert response.status_code == 200, response.text
        headers = {"Authorization": f"Bearer {response.json()['token']}"}
        me = await self.client.get("/api/me", headers=headers)
        assert me.status_code == 200
        self.users.append(UUID(me.json()["user"]["id"]))
        return headers, response


@pytest.fixture
async def auth_harness() -> AsyncIterator[Harness]:
    settings = Settings(
        app_env="test",
        database_url=os.environ.get(
            "DATABASE_URL", "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy"
        ),
        token_pepper="test-only-pepper-0000000000000000000000000000",
        strict_open_hours=False,
        sim_time_scale=10,
    )
    engine = create_engine_from_url(settings.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    service = AuthService(factory, settings)
    app = create_app(settings, manage_database=False)
    app.dependency_overrides[auth_service] = lambda: service
    app.dependency_overrides[profile_service] = lambda: ProfileService(factory)
    app.dependency_overrides[token_service] = lambda: service.tokens
    clock = FakeClock(SystemClock().now())
    app.dependency_overrides[carts] = lambda: CartService(factory, settings, clock)
    app.dependency_overrides[confirmations] = lambda: ConfirmationService(factory, settings, clock)
    app.dependency_overrides[orders] = lambda: OrderService(factory, settings, clock)
    app.dependency_overrides[catalog_service] = lambda: CatalogService(factory, settings)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        harness = Harness(client, factory, service, clock)
        try:
            yield harness
        finally:
            async with factory.begin() as session:
                await session.execute(delete(User).where(User.id.in_(harness.users)))
            await engine.dispose()


async def test_signup_login_logout_and_hash_storage(auth_harness: Harness) -> None:
    h = auth_harness
    headers, email = await h.signup()
    raw = headers["Authorization"].split()[1]
    async with h.factory() as session:
        user = await session.get(User, h.users[0])
        assert user and user.password_hash and user.password_hash.startswith("$argon2id$")
        assert PASSWORD not in user.password_hash
        token = await session.scalar(select(ApiToken).where(ApiToken.user_id == user.id))
        assert token and token.token_hash == token_hash(raw, h.service.settings.token_pepper)
        assert raw not in token.token_hash
    duplicate = await h.client.post(
        "/api/auth/signup", json={"email": f" {email.upper()} ", "password": PASSWORD, "name": "X"}
    )
    assert duplicate.status_code == 409
    request_id = {"X-Request-ID": "test-login-comparison"}
    wrong = await h.client.post(
        "/api/auth/login", headers=request_id, json={"email": email, "password": "incorrect"}
    )
    missing = await h.client.post(
        "/api/auth/login",
        headers=request_id,
        json={"email": "missing@example.com", "password": "incorrect"},
    )
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json()["error"] == missing.json()["error"]
    login = await h.client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200
    assert (await h.client.post("/api/auth/logout", headers=headers)).status_code == 204
    rejected = await h.client.get("/api/me", headers=headers)
    assert rejected.status_code == 401 and rejected.headers["www-authenticate"] == "Bearer"
    assert (
        await h.client.get("/api/me", headers={"Authorization": f"Bearer {login.json()['token']}"})
    ).status_code == 200


async def test_profile_validation_aliases_and_isolation(auth_harness: Harness) -> None:
    h = auth_harness
    first, _ = await h.signup()
    second, _ = await h.signup()
    patch = await h.client.patch(
        "/api/me/profile",
        headers=first,
        json={
            "name": "Updated",
            "city": "Bengaluru",
            "diet": "jain",
            "lat": 12.97,
            "lng": 77.59,
            "address_text": "Door 4",
            "default_budget": 500,
            "allergens": ["Nuts", "milk", "unlisted"],
        },
    )
    assert patch.status_code == 200, patch.text
    assert patch.json()["profile"]["allergens"] == ["dairy", "peanut", "tree_nut"]
    assert patch.json()["warnings"] == ["Unrecognized allergen: unlisted"]
    assert (await h.client.get("/api/me", headers=first)).json()["user"]["name"] == "Updated"
    assert (await h.client.get("/api/me/profile", headers=second)).json()["profile"]["diet_unset"]
    async with h.factory() as session:
        rows = (
            await session.scalars(
                select(UserAllergen.allergen).where(UserAllergen.user_id == h.users[0])
            )
        ).all()
        assert set(rows) == {"dairy", "peanut", "tree_nut"}
        profile = await session.get(UserProfile, h.users[0])
        assert profile and profile.allergens_raw == ["Nuts", "milk", "unlisted"]
    for invalid in (
        {"diet": "invalid"},
        {"lat": 12},
        {"lat": 1, "lng": 1},
        {"default_budget": 49},
        {"default_budget": 20001},
        {"user_id": str(h.users[1])},
    ):
        assert (
            await h.client.patch("/api/me/profile", headers=first, json=invalid)
        ).status_code == 422
    assert (
        await h.client.patch("/api/me/profile", headers=first, json={"default_budget": None})
    ).status_code == 200


async def test_personal_tokens_limits_and_foreign_revocation(auth_harness: Harness) -> None:
    h = auth_harness
    first, _ = await h.signup()
    second, _ = await h.signup()
    created = []
    for i in range(5):
        result = await h.client.post(
            "/api/me/tokens", headers=first, json={"label": f"token {i}", "ttl_days": 1}
        )
        assert result.status_code == 201
        created.append(result.json())
    assert (
        await h.client.post("/api/me/tokens", headers=first, json={"label": "six"})
    ).status_code == 409
    personal = {"Authorization": f"Bearer {created[0]['token']}"}
    assert (await h.client.get("/api/me", headers=personal)).status_code == 200
    assert (
        await h.client.post("/api/me/tokens", headers=personal, json={"label": "no"})
    ).status_code == 403
    listed = (await h.client.get("/api/me/tokens", headers=first)).json()
    assert len(listed) == 5 and all("token" not in item for item in listed)
    path = f"/api/me/tokens/{created[0]['id']}"
    assert (await h.client.delete(path, headers=second)).status_code == 404
    assert (await h.client.delete(path, headers=first)).status_code == 204
    assert (await h.client.get("/api/me", headers=personal)).status_code == 401


async def test_eval_contract_expiry_and_budget_bounds(auth_harness: Harness) -> None:
    h = auth_harness
    for budget in (1, 100000):
        headers, response = await h.eval(budget=budget, allergens=["prawn", "未知"])
        assert set(response.json()) == {"token"}
        assert "%" in response.headers["x-twiggy-unrecognized-allergens"]
        profile = (await h.client.get("/api/me/profile", headers=headers)).json()["profile"]
        assert profile["default_budget"] == budget and profile["allergens"] == ["shellfish"]
        assert (
            await h.client.post("/api/me/tokens", headers=headers, json={"label": "no"})
        ).status_code == 403
    for invalid_budget in (0, 100001, 1.5, True):
        assert (
            await h.client.post(
                "/api/eval/token", json={"diet": "veg", "city": "Pune", "budget": invalid_budget}
            )
        ).status_code == 422
    clock = FakeClock(SystemClock().now())
    h.service.clock = clock
    h.service.tokens.clock = clock
    clock.advance(seconds=86401)
    assert (await h.client.get("/api/me", headers=headers)).status_code == 401


async def test_eval_rate_limit_and_disabled(auth_harness: Harness) -> None:
    h = auth_harness
    h.service.settings.eval_token_enabled = False
    assert (
        await h.client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"})
    ).status_code == 404
    h.service.settings.eval_token_enabled = True
    # Invalid requests still consume the public endpoint's IP quota.
    for _ in range(20):
        assert (await h.client.post("/api/eval/token", json={"diet": "bad"})).status_code == 422
    limited = await h.client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"})
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0


async def test_session_expiry_and_scope(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    raw = headers["Authorization"].split()[1]
    caller = await h.service.tokens.verify(raw, "mcp")
    assert caller.user_id == str(h.users[0])
    async with h.factory.begin() as session:
        await session.execute(
            update(ApiToken).where(ApiToken.user_id == h.users[0]).values(scopes=["api"])
        )
    with pytest.raises(AppError) as exc:
        await h.service.tokens.verify(raw, "mcp")
    assert exc.value.code == ErrorCode.FORBIDDEN_TOKEN_KIND
    clock = FakeClock(SystemClock().now())
    h.service.clock = clock
    h.service.tokens.clock = clock
    clock.advance(seconds=86401)
    assert (await h.client.get("/api/me", headers=headers)).status_code == 401


async def test_eval_capacity_and_retention(auth_harness: Harness) -> None:
    h = auth_harness
    first, _ = await h.eval()
    async with h.factory.begin() as session:
        await session.execute(
            update(User)
            .where(User.id == h.users[0])
            .values(created_at=SystemClock().now() - timedelta(hours=49))
        )
    # A new issue sweeps old users and cascades their tokens.
    second, _ = await h.eval()
    assert (await h.client.get("/api/me", headers=first)).status_code == 401
    async with h.factory() as session:
        assert await session.get(User, h.users[0]) is None
    h.service.settings.eval_user_cap = 1
    result = await h.client.post("/api/eval/token", json={"diet": "veg", "city": "Pune"})
    assert result.status_code == 503 and result.json()["error"]["code"] == "EVAL_CAPACITY"
    assert (await h.client.get("/api/me", headers=second)).status_code == 200


async def test_public_cities_and_request_limits(auth_harness: Harness) -> None:
    h = auth_harness
    cities = await h.client.get("/api/public/cities")
    assert cities.status_code == 200
    assert len(cities.json()) == 6
    assert sum(row["restaurant_count"] for row in cities.json()) == 120
    oversized = await h.client.post("/api/auth/signup", content=b"x" * 65537)
    assert oversized.status_code == 413
    for _ in range(5):
        assert (await h.client.post("/api/auth/signup", json={})).status_code == 422
    limited = await h.client.post("/api/auth/signup", json={})
    assert limited.status_code == 429 and "retry-after" in limited.headers


async def test_session_rotation_and_login_limit(auth_harness: Harness) -> None:
    h = auth_harness
    initial, email = await h.signup()
    latest = None
    for _ in range(10):
        response = await h.client.post(
            "/api/auth/login", json={"email": email, "password": PASSWORD}
        )
        assert response.status_code == 200
        latest = response.json()["token"]
    assert (await h.client.get("/api/me", headers=initial)).status_code == 401
    assert latest is not None
    assert (
        await h.client.get("/api/me", headers={"Authorization": f"Bearer {latest}"})
    ).status_code == 200
    limited = await h.client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert limited.status_code == 429 and "retry-after" in limited.headers


async def test_catalogue_search_menu_and_safety(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    assert (await h.client.get("/api/restaurants?city=Pune")).status_code == 401
    assert (
        await h.client.get("/api/restaurants?city=Atlantis", headers=headers)
    ).status_code == 422
    assert (await h.client.get("/api/restaurants?limit=1000", headers=headers)).status_code == 422
    assert (await h.client.get("/api/restaurants?typo=1", headers=headers)).status_code == 422
    await h.client.patch(
        "/api/me/profile",
        headers=headers,
        json={"city": "Pune", "diet": "veg", "allergens": ["nuts"]},
    )
    response = await h.client.get(
        "/api/restaurants?city=Pune&open_only=false&limit=25", headers=headers
    )
    assert response.status_code == 200, response.text
    restaurants = response.json()["restaurants"]
    assert len(restaurants) == 20
    assert all(r["city"] == "Pune" and len(r["matching_dishes"]) <= 5 for r in restaurants)
    assert any(not r["is_open"] for r in restaurants)
    menu = await h.client.get("/api/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200
    assert len(menu.json()["dishes"]) == 25
    for dish in menu.json()["dishes"]:
        if dish["eligible"]:
            assert dish["veg_type"] == "veg"
            assert not set(dish["allergens"]) & {"peanut", "tree_nut"}
    assert (await h.client.get("/api/restaurants/R999", headers=headers)).status_code == 404
    dishes = await h.client.get(
        "/api/dishes?city=Pune&exclude_allergens=milk&limit=25", headers=headers
    )
    assert dishes.status_code == 200
    assert all(
        d["eligible"] and not set(d["allergens"]) & {"dairy", "peanut", "tree_nut"}
        for d in dishes.json()["dishes"]
    )
    detail = await h.client.get("/api/restaurants/R007", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["description"] == (
        f"{detail.json()['cuisine']} favourites in {detail.json()['city']}, cooked fresh."
    )


async def test_catalogue_combined_filters_and_location(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    await h.client.patch(
        "/api/me/profile",
        headers=headers,
        json={"city": "Pune", "diet": "nonveg", "lat": 18.5116, "lng": 73.8745},
    )
    result = await h.client.get(
        "/api/restaurants",
        headers=headers,
        params={
            "city": "Pune",
            "cuisine": "south indian",
            "veg_only": "true",
            "max_price": 300,
            "spice_min": 3,
            "spice_max": 4,
            "max_eta_minutes": 45,
            "limit": 25,
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["delivery_basis"] == "exact_address"
    for restaurant in result.json()["restaurants"]:
        assert restaurant["cuisine"] == "South Indian"
        for dish in restaurant["matching_dishes"]:
            assert dish["eligible"] and dish["veg_type"] == "veg"
            assert dish["price"] <= 300 and 3 <= dish["spice_level"] <= 4
            assert dish["eta_minutes"] <= 45
    fallback = await h.client.get("/api/restaurants?city=Mumbai&limit=25", headers=headers)
    assert fallback.json()["delivery_basis"] == "city_centroid_fallback"
    assert all(r["eta_basis"] == "city_centroid_fallback" for r in fallback.json()["restaurants"])


async def test_atomic_commerce_and_order_isolation(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    stranger, _ = await h.signup()
    add = await h.client.post(
        "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 6}
    )
    assert add.status_code == 200, add.text
    assert add.json()["total"] == 2058
    preview = await h.client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200, preview.text
    confirmation = preview.json()["confirmation_id"]
    payload = {"confirmation_id": confirmation}
    for principal, expected in ((stranger, 404), (headers, 409)):
        response = await h.client.post("/api/orders", headers=principal, json=payload)
        assert response.status_code == expected, response.text
    results = await asyncio.gather(
        *(
            h.client.post("/api/orders", headers=headers, json={**payload, "high_value_ack": True})
            for _ in range(20)
        )
    )
    assert sum(r.status_code == 201 for r in results) == 1
    order = next(r.json() for r in results if r.status_code == 201)
    for r in results:
        if r.status_code != 201:
            assert r.json()["error"]["code"] == "CONFIRMATION_ALREADY_USED", r.text
    path = "/api/orders/" + order["order_id"]
    assert (await h.client.get(path, headers=stranger)).status_code == 404
    h.clock.advance(seconds=12)
    response = await h.client.get(path, headers=headers)
    assert response.json()["status"] == "ACCEPTED"
    cancelled = await h.client.post(path + "/cancel", headers=headers)
    assert cancelled.json()["status"] == "CANCELLED"
    assert (await h.client.post(path + "/cancel", headers=headers)).status_code == 409


async def test_cart_edits_supersede_expire_and_enforce_budget(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()

    async def add(**extra: object) -> httpx.Response:
        return await h.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", **extra}
        )

    async def preview() -> str:
        response = await h.client.post("/api/orders/preview", headers=headers)
        assert response.status_code == 200, response.text
        return str(response.json()["confirmation_id"])

    async def reject(token: str, code: str) -> None:
        response = await h.client.post(
            "/api/orders", headers=headers, json={"confirmation_id": token}
        )
        assert response.json()["error"]["code"] == code, response.text

    blocked = await add(budget_cap=300)
    assert blocked.json()["error"]["code"] == "BUDGET_EXCEEDED"
    assert (await h.client.get("/api/cart", headers=headers)).json()["items"] == []
    assert (await add()).status_code == 200
    first, second = await preview(), await preview()
    await reject(first, "CONFIRMATION_SUPERSEDED")
    assert (await add()).status_code == 200
    await reject(second, "CONFIRMATION_STALE")
    last = await preview()
    h.clock.advance(seconds=601)
    await reject(last, "CONFIRMATION_EXPIRED")


async def test_revalidate_price_availability_and_profile(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()

    async def preview() -> str:
        result = await h.client.post("/api/orders/preview", headers=headers)
        assert result.status_code == 200, result.text
        return str(result.json()["confirmation_id"])

    async def place(token: str) -> httpx.Response:
        return await h.client.post("/api/orders", headers=headers, json={"confirmation_id": token})

    cart = await h.client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    assert cart.status_code == 200
    token = await preview()
    async with h.factory.begin() as session:
        await session.execute(update(Dish).where(Dish.id == "D0001").values(price=344))
    try:
        view = await h.client.post("/api/cart/validate", headers=headers)
        assert view.json()["valid"]
        assert "PRICE_CHANGED:D0001" in view.json()["cart"]["warnings"]
        assert (await place(token)).json()["error"]["code"] == "PRICE_CHANGED"
    finally:
        async with h.factory.begin() as session:
            await session.execute(update(Dish).where(Dish.id == "D0001").values(price=343))
    async with h.factory.begin() as session:
        await session.execute(
            update(Restaurant).where(Restaurant.id == "R001").values(is_open=False)
        )
    try:
        assert (await place(token)).json()["error"]["code"] == "RESTAURANT_CLOSED"
    finally:
        async with h.factory.begin() as session:
            await session.execute(
                update(Restaurant).where(Restaurant.id == "R001").values(is_open=True)
            )
    async with h.factory.begin() as session:
        await session.execute(
            update(Dish).where(Dish.id == "D0001").values(allergens_raw=["peanut"])
        )
    try:
        await h.client.patch("/api/me/profile", headers=headers, json={"allergens": ["peanuts"]})
        invalid = await place(token)
        assert invalid.json()["error"]["code"] == "CONFIRMATION_STALE"
        assert invalid.json()["error"]["details"]["violations"][0]["code"] == "ALLERGEN_BLOCKED"
        assert (await h.client.post("/api/orders/preview", headers=headers)).status_code == 409
    finally:
        async with h.factory.begin() as session:
            await session.execute(update(Dish).where(Dish.id == "D0001").values(allergens_raw=[]))


async def test_order_catch_up_and_stream_replay(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    assert (
        await h.client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    ).status_code == 200
    preview = await h.client.post("/api/orders/preview", headers=headers)
    placed = await h.client.post(
        "/api/orders", headers=headers, json={"confirmation_id": preview.json()["confirmation_id"]}
    )
    assert placed.status_code == 201
    path = "/api/orders/" + placed.json()["order_no"]
    h.clock.advance(seconds=660)
    first, second = await asyncio.gather(
        h.client.get(path, headers=headers), h.client.get(path, headers=headers)
    )
    expected = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    for response in (first, second):
        assert [entry["status"] for entry in response.json()["history"]] == expected
    stream = await h.client.get(path + "/events", headers={**headers, "Last-Event-ID": "0"})
    assert stream.status_code == 200 and stream.text.count("event: order_status") == 5
    assert (await h.client.post(path + "/cancel", headers=headers)).status_code == 409
    assert (await h.client.get("/api/orders", headers=headers)).json()["orders"][0][
        "status"
    ] == "DELIVERED"


async def test_real_order_deadlines_and_closed_restaurant(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    caller = await h.service.tokens.verify(headers["Authorization"].split()[1])
    settings = h.service.settings.model_copy(
        update={"strict_open_hours": True, "sim_time_scale": 1}
    )
    h.clock.set(datetime(2026, 1, 1, 17, 29, 55, tzinfo=UTC))  # 22:59:55 IST
    catalogue = CatalogService(h.factory, settings, h.clock)
    carts = CartService(h.factory, settings, h.clock)
    previews = ConfirmationService(h.factory, settings, h.clock)
    orders_service = OrderService(h.factory, settings, h.clock)
    assert (await catalogue.detail(caller, "R001")).restaurant.is_open
    item = AddItem(dish_id="D0001", mode="add", budget_cap=None)
    await carts.apply(caller, item)
    preview = await previews.preview(caller, None)
    h.clock.advance(seconds=5)
    menu = await catalogue.detail(caller, "R001")
    assert not menu.restaurant.is_open
    assert menu.restaurant.next_opening_at == datetime(2026, 1, 2, 4, 30, tzinfo=UTC)
    assert not next(dish for dish in menu.dishes if dish.id == "D0001").eligible
    visible = await catalogue.search(
        caller, {"city": "Bengaluru", "dish_query": "Mysore Masala Dosa", "open_only": False}
    )
    assert any(
        r.id == "R001" and not r.is_open and not r.matching_dishes for r in visible.restaurants
    )
    registry = ToolRegistry(
        core_specs(catalogue, carts, previews, orders_service),
        ToolAuditService(h.factory),
    )
    search = await RegistryGateway(registry).call(
        "search_restaurants", {"city": "Bengaluru", "dish_query": "Mysore Masala Dosa"}, caller
    )
    assert not any(restaurant["id"] == "R001" for restaurant in search["restaurants"])
    for operation in (
        carts.apply(caller, item),
        orders_service.place(caller, preview.confirmation_id, False),
    ):
        with pytest.raises(AppError) as error:
            await operation
        assert error.value.code == ErrorCode.RESTAURANT_CLOSED

    h.clock.set(datetime(2026, 1, 2, 6, 0, tzinfo=UTC))
    preview = await previews.preview(caller, None)
    order = await orders_service.place(caller, preview.confirmation_id, False)
    expected = order.placed_at + timedelta(minutes=preview.eta_minutes)
    assert order.estimated_delivery_at == expected and order.server_now == h.clock.now()
    dish = next(item for item in menu.dishes if item.id == "D0001")
    due = order.placed_at + timedelta(minutes=dish.prep_minutes)
    h.clock.set(due - timedelta(seconds=1))
    reopened = OrderService(h.factory, settings, h.clock)
    preparing = await reopened.track(caller, order.order_no)
    assert preparing.status == "PREPARING" and preparing.next_status_at == due
    h.clock.set(due)
    on_way = await reopened.track(caller, order.order_no)
    assert on_way.status == "OUT_FOR_DELIVERY" and on_way.estimated_delivery_at == expected
    h.clock.set(expected)
    delivered = await reopened.track(caller, order.order_no)
    assert delivered.status == "DELIVERED"
    assert delivered.history[-1].at == expected
    assert (await reopened.track(caller, order.order_no)).history == delivered.history


async def test_group_replay_survives_service_recreation(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    created = await h.client.post("/api/groups", headers=headers, json={"restaurant_id": "R001"})
    assert created.status_code == 201, created.text
    group = created.json()
    invite = group["join_url"].rsplit("/", 1)[-1]
    first = GroupService(h.factory, h.service.settings)
    _, initial = await first.replay_events(invite, 0)
    assert len(initial) == 1
    added = await h.client.post(
        f"/api/g/{invite}/items",
        headers={"X-Participant-Secret": group["participant_secret"]},
        json={"dish_id": "D0001"},
    )
    assert added.status_code == 204, added.text
    _, changed = await first.replay_events(invite, initial[0][0])
    assert len(changed) == 1
    assert (
        await h.client.post(f"/api/groups/{group['group_id']}/cancel", headers=headers)
    ).status_code == 204
    restarted = GroupService(h.factory, h.service.settings)
    snapshot, replay = await restarted.replay_events(invite, initial[0][0])
    assert replay[0] == changed[0]
    total = replay[0][1]["total"]
    assert isinstance(total, int) and total > 0
    assert snapshot["status"] == replay[-1][1]["status"] == "CANCELLED"


async def test_authenticated_shared_cart_membership_and_ownership(auth_harness: Harness) -> None:
    h = auth_harness
    leader, _ = await h.signup()
    member, _ = await h.signup()
    outsider, _ = await h.signup()
    created = await h.client.post(
        "/api/groups", headers=leader, json={"restaurant_id": "R001", "budget_cap_total": 4000}
    )
    assert created.status_code == 201, created.text
    group = created.json()
    group_id = group["group_id"]
    token = group["join_url"].rsplit("/", 1)[-1]
    join = f"/api/g/{token}/join"
    base = f"/api/groups/{group_id}"

    async def cart(headers: dict[str, str]) -> Any:
        response = await h.client.get(f"{base}/shared-cart", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    first = await cart(leader)
    assert first["participants"][0]["is_host"] and first["version"] == 0
    assert (await h.client.get(f"{base}/shared-cart", headers=outsider)).status_code == 404
    assert (await h.client.get(f"{base}/shared-cart/events", headers=outsider)).status_code == 404
    assert (
        await h.client.post(
            join, headers={"Authorization": "Bearer invalid"}, json={"display_name": "Invalid"}
        )
    ).status_code == 401

    profile = await h.client.patch(
        "/api/me/profile", headers=member, json={"diet": "veg", "allergens": ["gluten"]}
    )
    assert profile.status_code == 200, profile.text
    body = {"display_name": "Spoofed", "allergens": [], "diet": "nonveg"}
    joins = await asyncio.gather(
        *[h.client.post(join, headers=member, json=body) for _ in range(2)]
    )
    assert all(result.status_code == 200 for result in joins), [r.text for r in joins]
    joined = joins[0].json()
    assert joins[1].json() == joined
    assert joined["group_id"] == group_id and joined["display_name"] == "Test User"
    assert "participant_secret" not in joined
    own = await cart(member)
    assert own["viewer_participant_id"] == joined["participant_id"]
    assert len(own["participants"]) == 2 and own["version"] == 1
    memberships = (await h.client.get("/api/groups", headers=member)).json()
    assert len(memberships) == 1 and not memberships[0]["is_leader"]
    assert (await h.client.get(base, headers=member)).status_code == 404
    assert (
        await h.client.post(
            f"{base}/preview", headers=member, json={"expected_version": own["version"]}
        )
    ).status_code == 404

    operation = {
        "dish_id": "D0001",
        "quantity": 1,
        "mode": "add",
        "expected_version": own["version"],
        "operation_id": str(uuid4()),
    }
    url = f"{base}/items"
    assert (await h.client.post(url, headers=outsider, json=operation)).status_code == 404
    assert (
        await h.client.post(
            url,
            headers=member,
            json={**operation, "participant_id": first["viewer_participant_id"]},
        )
    ).status_code == 422
    for dish, code in (
        ("D0002", "DIET_BLOCKED"),
        ("D0003", "ALLERGEN_BLOCKED"),
        ("D0027", "CART_RESTAURANT_MISMATCH"),
    ):
        blocked = await h.client.post(url, headers=member, json={**operation, "dish_id": dish})
        assert blocked.json()["error"]["code"] == code, blocked.text

    assert (await h.client.post(url, headers=leader, json=operation)).status_code == 204
    unchanged = await cart(member)
    assert unchanged["total"] == 343
    # Deleting a dish ID owned only by the leader cannot touch the leader's row.
    removal = {**operation, "quantity": 0, "expected_version": unchanged["version"]}
    assert (await h.client.post(url, headers=member, json=removal)).status_code == 204
    assert (await cart(member)) == unchanged

    assert (
        await h.client.patch("/api/me/profile", headers=member, json={"diet": "nonveg"})
    ).status_code == 200
    chicken = {
        **operation,
        "dish_id": "D0002",
        "expected_version": unchanged["version"],
        "operation_id": str(uuid4()),
    }
    assert (await h.client.post(url, headers=member, json=chicken)).status_code == 204
    shared = await cart(leader)
    assert shared["total"] == 343 + 286
    owners = {p["participant_id"]: p for p in shared["participants"]}
    assert owners[joined["participant_id"]]["items"][0]["dish_id"] == "D0002"
    assert all("allergens" not in p and "diet" not in p for p in owners.values())
    assert (await h.client.get("/api/cart", headers=member)).json()["items"] == []

    async with h.factory() as session:
        rows = list(
            await session.scalars(
                select(GroupParticipant).where(GroupParticipant.group_id == UUID(group_id))
            )
        )
        db_group = await session.get(GroupOrder, UUID(group_id))
        assert len(rows) == 2 and sum(row.is_host for row in rows) == 1
        assert db_group and db_group.token_hash == token_hash(
            token, h.service.settings.token_pepper
        )

    remove_member = await h.client.delete(
        f"{base}/participants/{joined['participant_id']}",
        headers=leader,
    )
    assert remove_member.status_code == 204, remove_member.text
    assert (await cart(leader))["total"] == 343
    assert (await h.client.get(f"{base}/shared-cart", headers=member)).status_code == 404
    assert (await h.client.post(join, headers=member, json=body)).status_code == 404


async def test_shared_cart_concurrent_writes_retries_and_snapshot(auth_harness: Harness) -> None:
    h = auth_harness
    leader, _ = await h.signup()
    member, _ = await h.signup()
    assert (
        await h.client.patch(
            "/api/me/profile",
            headers=leader,
            json={
                "city": "Bengaluru",
                "address_text": "12 Test Street",
                "lat": 12.97,
                "lng": 77.59,
            },
        )
    ).status_code == 200

    created = (
        await h.client.post(
            "/api/groups", headers=leader, json={"restaurant_id": "R001", "budget_cap_total": 4000}
        )
    ).json()
    group_id = created["group_id"]
    invite = created["join_url"].rsplit("/", 1)[-1]
    assert (
        await h.client.post(
            f"/api/g/{invite}/join", headers=member, json={"display_name": "Member"}
        )
    ).status_code == 200
    base = f"/api/groups/{group_id}"
    url = f"{base}/items"
    base_operation = {"dish_id": "D0001", "quantity": 1, "mode": "add", "expected_version": 1}
    operations = [
        (headers, {**base_operation, "operation_id": str(uuid4())}) for headers in (leader, member)
    ]
    attempts = await asyncio.gather(
        *[h.client.post(url, headers=headers, json=body) for headers, body in operations]
    )
    assert sorted(response.status_code for response in attempts) == [204, 409]
    loser = next(index for index, response in enumerate(attempts) if response.status_code == 409)
    stale = attempts[loser].json()["error"]
    assert stale["code"] == "GROUP_VERSION_CONFLICT"
    headers, operation = operations[loser]
    retry = {**operation, "expected_version": stale["details"]["current_version"]}
    duplicates = await asyncio.gather(
        *[h.client.post(url, headers=headers, json=retry) for _ in range(2)]
    )
    assert all(response.status_code == 204 for response in duplicates)
    reused = await h.client.post(url, headers=headers, json={**retry, "quantity": 2})
    assert reused.status_code == 409
    view = (await h.client.get(f"{base}/shared-cart", headers=leader)).json()
    assert view["version"] == 3 and view["total"] == 686
    assert [person["items"][0]["quantity"] for person in view["participants"]] == [1, 1]
    preview = await h.client.post(
        f"{base}/preview", headers=leader, json={"expected_version": view["version"]}
    )
    assert preview.status_code == 200, preview.text
    locked = (await h.client.get(f"{base}/shared-cart", headers=member)).json()
    assert locked["status"] == "LOCKED"
    changed = await h.client.post(
        url,
        headers=member,
        json={
            **retry,
            "expected_version": view["version"],
            "operation_id": str(uuid4()),
            "mode": "set",
            "quantity": 2,
        },
    )
    assert changed.status_code == 204, changed.text
    reopened = (await h.client.get(f"{base}/shared-cart", headers=leader)).json()
    assert reopened["status"] == "OPEN"
    stale_confirmation = await h.client.post(
        f"{base}/orders",
        headers=leader,
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    assert stale_confirmation.json()["error"]["code"] == "CONFIRMATION_STALE"
    # A previously committed operation stays idempotent even after another revision.
    assert (await h.client.post(url, headers=headers, json=retry)).status_code == 204
    assert (await h.client.post(f"{base}/cancel", headers=leader)).status_code == 204
    terminal = await h.client.get(
        f"{base}/shared-cart/events",
        headers={
            **member,
            "Last-Event-ID": "1",
        },
    )
    assert terminal.status_code == 200 and "event: done" in terminal.text
    payload = json.loads(
        next(line[6:] for line in terminal.text.splitlines() if line.startswith("data: "))
    )
    assert payload["version"] == 4 and payload["total"] == 1029
    assert payload["status"] == "CANCELLED"
    _, public_history = await GroupService(h.factory, h.service.settings).replay_events(invite, 0)
    assert public_history[-1][1]["total"] == 1029
    assert public_history[-1][1]["participants"] == ["Test User", "Test User"]


@pytest.mark.parametrize("cancel_early", [False, True])
async def test_group_checkout_shared_tracking_and_leader_cancellation(
    auth_harness: Harness,
    cancel_early: bool,
) -> None:
    h = auth_harness
    leader, _ = await h.signup()
    member, _ = await h.signup()
    outsider, _ = await h.signup()
    group = (
        await h.client.post(
            "/api/groups", headers=leader, json={"restaurant_id": "R001", "budget_cap_total": 4000}
        )
    ).json()
    base = "/api/groups/" + group["group_id"]
    invite = group["join_url"].rsplit("/", 1)[-1]
    await h.client.post(f"/api/g/{invite}/join", headers=member, json={"display_name": "Member"})
    await h.client.post(
        base + "/items",
        headers=member,
        json={
            "dish_id": "D0001",
            "quantity": 1,
            "expected_version": 1,
            "operation_id": str(uuid4()),
        },
    )
    assert (
        await h.client.post(base + "/preview", headers=leader, json={"expected_version": 2})
    ).status_code == 422
    assert (
        await h.client.post(base + "/preview", headers=member, json={"expected_version": 2})
    ).status_code == 404
    await h.client.patch(
        "/api/me/profile",
        headers=leader,
        json={"city": "Bengaluru", "address_text": "12 Test Street", "lat": 12.97, "lng": 77.59},
    )
    preview = await h.client.post(base + "/preview", headers=leader, json={"expected_version": 2})
    assert preview.status_code == 200, preview.text
    body = {"confirmation_id": preview.json()["confirmation_id"]}
    assert (await h.client.post(base + "/orders", headers=member, json=body)).status_code == 404
    results = await asyncio.gather(
        *[h.client.post(base + "/orders", headers=leader, json=body) for _ in range(2)]
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    order = next(r.json() for r in results if r.status_code == 201)
    order_id = order["order_id"]
    assert order["delivery"]["address_text"] == "12 Test Street"
    for headers in (leader, member):
        tracked = await h.client.get("/api/orders/" + order_id, headers=headers)
        assert tracked.status_code == 200, tracked.text
        assert tracked.json()["items"] == order["items"]
        assert tracked.json()["delivery"] == order["delivery"]
        assert order_id in [
            o["order_id"]
            for o in (await h.client.get("/api/orders", headers=headers)).json()["orders"]
        ]
    assert (await h.client.get("/api/orders/" + order_id, headers=outsider)).status_code == 404
    assert (
        await h.client.post(
            "/api/orders/" + order_id + "/cancel", headers=member, json={"reason": "Member attempt"}
        )
    ).status_code == 404
    caller = await h.service.tokens.verify(leader["Authorization"].split()[1])
    service = OrderService(h.factory, h.service.settings, h.clock)
    if cancel_early:
        cancelled = await service.track(caller, order_id, cancel=True, reason="Plans changed")
        assert cancelled.status == "CANCELLED"
        replay_response = await h.client.get(
            "/api/orders/" + order_id + "/events", headers={**member, "Last-Event-ID": "0"}
        )
        assert replay_response.status_code == 200 and "event: done" in replay_response.text
        assert '"status":"CANCELLED"' in replay_response.text
        assert '"cancellable":true' not in replay_response.text
        return
    async with h.factory() as session:
        from app.models.commerce import Order

        stored = await session.get(Order, UUID(order_id))
        assert stored
        placed, offsets = stored.placed_at, stored.stage_offsets_s
    for index, stage in enumerate(("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")):
        h.clock.set(placed + timedelta(seconds=offsets[index]))
        view = await service.track(caller, order_id)
        assert view.status == stage
        if stage == "PREPARING":
            outcomes = await asyncio.gather(
                service.track(caller, order_id, cancel=True),
                service.track(caller, order_id),
                return_exceptions=True,
            )
            assert isinstance(outcomes[0], AppError)
            assert outcomes[0].code == ErrorCode.CANCEL_NOT_ALLOWED
            assert not isinstance(outcomes[1], BaseException)
    member_caller = await h.service.tokens.verify(member["Authorization"].split()[1])
    shared, replay = await service.updates(member_caller, order_id)
    assert shared.status == "DELIVERED" and len(replay) == 5
    assert not shared.cancellable


async def test_group_invites_keep_guest_access_and_reject_expired_links(
    auth_harness: Harness,
) -> None:
    h = auth_harness
    leader, _ = await h.signup()
    member, _ = await h.signup()
    created = (
        await h.client.post("/api/groups", headers=leader, json={"restaurant_id": "R001"})
    ).json()
    group_id = UUID(created["group_id"])
    invite = created["join_url"].rsplit("/", 1)[-1]
    base = f"/api/g/{invite}"
    assert (
        await h.client.post(
            f"/api/g/{'A' * 43}/join", headers=member, json={"display_name": "Guest"}
        )
    ).status_code == 404
    guest = await h.client.post(
        f"{base}/join", json={"display_name": "Guest", "allergens": ["gluten"]}
    )
    assert guest.status_code == 200, guest.text
    assert "group_id" not in guest.json()
    headers = {"X-Participant-Secret": guest.json()["participant_secret"]}
    public_menu = (await h.client.get(f"{base}/menu")).json()["dishes"]
    assert all("eligible" not in dish for dish in public_menu)
    menu = (await h.client.get(f"{base}/menu", headers=headers)).json()["dishes"]
    assert not next(dish for dish in menu if dish["id"] == "D0003")["eligible"]
    assert next(dish for dish in menu if dish["id"] == "D0001")["eligible"]
    assert (
        await h.client.post(f"{base}/items", headers=headers, json={"dish_id": "D0001"})
    ).status_code == 204
    async with h.factory.begin() as session:
        await session.execute(
            update(GroupOrder)
            .where(GroupOrder.id == group_id)
            .values(expires_at=SystemClock().now() - timedelta(seconds=1))
        )
    assert (
        await h.client.post(f"{base}/join", headers=member, json={"display_name": "Member"})
    ).status_code == 410
    assert (
        await h.client.post(f"{base}/items", headers=headers, json={"dish_id": "D0001"})
    ).status_code == 410
    snapshot = (await h.client.get(f"/api/groups/{group_id}/shared-cart", headers=leader)).json()
    assert snapshot["status"] == "EXPIRED" and snapshot["total"] == 343


async def test_cart_replacement_rolls_back_and_checks_version(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    caller = await h.service.tokens.verify(headers["Authorization"].split()[1])
    service = CartService(h.factory, h.service.settings, h.clock)
    cart = await service.apply(caller, AddItem.model_validate({"dish_id": "D0001"}))
    with pytest.raises(AppError):
        await service.apply(
            caller,
            AddItem.model_validate({"dish_id": "D0002"}),
            replacement=("D0001", cart.version),
        )
    assert (await service.view(caller)).cart.items[0].dish_id == "D0001"
    with pytest.raises(AppError) as stale:
        await service.apply(
            caller,
            AddItem.model_validate({"dish_id": "D0003"}),
            replacement=("D0001", cart.version - 1),
        )
    assert stale.value.code == ErrorCode.CONFIRMATION_STALE
    updated = await service.apply(
        caller,
        AddItem.model_validate({"dish_id": "D0003"}),
        replacement=("D0001", cart.version),
    )
    assert [line.dish_id for line in updated.items] == ["D0003"]


async def test_low_confidence_voice_cannot_resume_checkout(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    caller = await h.service.tokens.verify(headers["Authorization"].split()[1])
    service = ConversationService(h.factory, None, None, None)
    conversation = await service.create(caller, "Voice test")
    async with h.factory.begin() as session:
        from app.models.agent import Conversation

        row = await session.get(Conversation, conversation.id)
        assert row is not None
        row.gate_pending = True
    events = [
        event
        async for event in service.stream_turn(
            caller, conversation.id, "yes", None, None, "voice", 0.4
        )
    ]
    assert [name for name, _ in events] == ["token", "done"]
    assert (await service.get(caller, conversation.id)).gate_pending
    assert not await service.messages(caller, conversation.id)


def genie_harness(
    h: Harness, llm: LlmClient, *, with_groups: bool = False
) -> tuple[ConversationService, CartService, ProfileService]:
    settings = h.service.settings
    catalogue = CatalogService(h.factory, settings, h.clock)
    cart = CartService(h.factory, settings, h.clock)
    profiles = ProfileService(h.factory)
    specs = core_specs(
        catalogue,
        cart,
        ConfirmationService(h.factory, settings, h.clock),
        OrderService(h.factory, settings, h.clock),
    )
    if with_groups:
        specs += genie_specs(
            catalogue,
            GroupService(h.factory, settings, h.clock),
            SuggestionService(h.factory, h.clock),
            cart,
        )
    registry = ToolRegistry(specs, ToolAuditService(h.factory))
    checkpoint = InMemorySaver()
    service = ConversationService(
        h.factory,
        build_graph().compile(checkpointer=checkpoint),
        checkpoint,
        lambda owner: Deps(
            owner,
            ContextLoader(profiles, cart, h.factory),
            RegistryGateway(registry),
            llm,
            h.clock,
            catalogue=catalogue,
        ),
    )
    return service, cart, profiles


async def test_genie_group_invite_is_transient_and_opens_member_cart(auth_harness: Harness) -> None:
    class GroupIntent:
        async def complete(self, messages: list[dict[str, str]], *, structured: bool) -> str:
            assert structured and "R001" in messages[-1]["content"]
            return '{"action":"group_order","restaurant_ref":"R001","confidence":0.98}'

    h = auth_harness
    leader, _ = await h.signup()
    member, _ = await h.signup()
    assert (
        await h.client.patch(
            "/api/me/profile", headers=leader, json={"city": "Bengaluru", "diet": "veg"}
        )
    ).status_code == 200
    caller = await h.service.tokens.verify(leader["Authorization"].split()[1])
    service, _, _ = genie_harness(h, GroupIntent(), with_groups=True)
    conversation = await service.create(caller, "Group invite")
    events = [
        event
        async for event in service.stream_turn(
            caller, conversation.id, "Start a group order from R001", None, "en", "text"
        )
    ]
    assert "create_group_order" in [
        payload["tool"] for name, payload in events if name == "tool_result" and "tool" in payload
    ]
    [invitation] = [payload for name, payload in events if name == "group_invite"]
    path = invitation["join_url"]
    assert path.startswith("/group/") and events[-1][0] == "done"
    raw_token = path.rsplit("/", 1)[-1]
    messages = await service.messages(caller, conversation.id)
    assert all(
        raw_token not in message.content and raw_token not in str(message.meta)
        for message in messages
    )
    checkpoint = await service.graph.aget_state(
        {"configurable": {"thread_id": str(conversation.id)}}
    )
    assert raw_token not in str(checkpoint.values)
    assert (
        await h.client.post(
            f"/api/g/{raw_token}/join", headers=member, json={"display_name": "Member"}
        )
    ).status_code == 200
    group_id = invitation["group_id"]
    shared = (await h.client.get(f"/api/groups/{group_id}/shared-cart", headers=member)).json()
    assert len(shared["participants"]) == 2


async def test_genie_diet_update_requires_fresh_cart_consent(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    caller = await h.service.tokens.verify(headers["Authorization"].split()[1])
    service, cart, profiles = genie_harness(h, DietFlowIntent())
    conversation = await service.create(caller, "Diet safety")

    async def profile(**changes: object) -> None:
        result = await h.client.patch("/api/me/profile", headers=headers, json=changes)
        assert result.status_code == 200, result.text

    async def turn(message: str) -> str:
        events = [
            event
            async for event in service.stream_turn(
                caller,
                conversation.id,
                message,
                None,
                "en",
                "text",
            )
        ]
        assert not any(name == "interrupt" for name, _ in events)
        return "".join(payload["text"] for name, payload in events if name == "token")

    request = "Could you put a pair of chicken biryanis in my basket?"
    await profile(city="Hyderabad", diet="veg", default_budget=1500)
    assert "saved Vegetarian diet" in await turn(request)
    assert (await profiles.profile(caller)).profile.diet == "veg"
    assert not (await cart.view(caller)).cart.items
    await profile(diet="nonveg")
    reply = await turn(request)
    assert "2 × " in reply and "Type yes" in reply and "Chicken Biryani" in reply
    assert not (await cart.view(caller)).cart.items

    # Changing preferences again before consenting invalidates the offer.
    await profile(diet="veg")
    assert "no longer fits" in await turn("yes")
    assert not (await cart.view(caller)).cart.items
    await profile(diet="nonveg")
    assert "Type yes" in await turn(request)
    assert "cart has been updated" in await turn("yes")
    items = (await cart.view(caller)).cart.items
    assert len(items) == 1 and items[0].quantity == 2 and items[0].veg_type == "nonveg"

    assert "How many portions" in await turn("Could you change the quantity?")
    assert (await cart.view(caller)).cart.items == items
    assert "cart has been updated" in await turn("3")
    assert (await cart.view(caller)).cart.items[0].quantity == 3
    assert "cart has been updated" in await turn("Make that four instead of three")
    items = (await cart.view(caller)).cart.items
    assert items[0].quantity == 4

    await profile(allergens=["dairy"])
    assert "allergy restrictions" in await turn("I'd like paneer biryani")
    assert (await cart.view(caller)).cart.items == items


async def test_genie_numbered_recommendations_and_cart(auth_harness: Harness) -> None:
    class NumberedIntent:
        async def complete(self, messages: list[dict[str, str]], *, structured: bool) -> str:
            if not structured:
                return "Here are dishes that fit your request."
            text = json.loads(messages[-1]["content"])["message"]
            fields: dict[str, object] = {"confidence": 0.95}
            if text == "Find dosa in Pune under 380":
                fields.update(action="search_order", dish_terms=["dosa"], max_total=380)
            elif text in {
                "Can we see some other choices?",
                "Show something different.",
                "Anything else?",
            }:
                fields.update(action="more_options")
            elif text == "Add two masala dosas":
                fields.update(action="add_item", dish_terms=["masala dosa"], quantity=2)
            elif text.startswith("Add") or text.startswith("Item number"):
                fields.update(action="add_item")
            elif text == "Make that three":
                fields.update(action="set_quantity", quantity=3)
            elif text == "One more of that, please":
                fields.update(action="add_more", quantity=1)
            elif text == "Remove two":
                fields.update(action="remove_item", quantity=2)
            return json.dumps(fields)

    h = auth_harness
    headers, _ = await h.signup()
    caller = await h.service.tokens.verify(headers["Authorization"].split()[1])
    profile = await h.client.patch(
        "/api/me/profile",
        headers=headers,
        json={"city": "Pune", "diet": "veg", "default_budget": 3000},
    )
    assert profile.status_code == 200
    service, cart, _ = genie_harness(h, NumberedIntent())
    conversation = await service.create(caller, "Numbered recommendations")

    async def turn(message: str) -> tuple[str, list[dict[str, Any]]]:
        events = [
            event
            async for event in service.stream_turn(
                caller, conversation.id, message, None, "en", "text"
            )
        ]
        assert not any(name == "interrupt" for name, _ in events)
        reply = "".join(body["text"] for name, body in events if name == "token")
        cards = [card for name, body in events if name == "cards" for card in body["cards"]]
        return reply, cards

    _, first = await turn("Find dosa in Pune under 380")
    assert [card["item_number"] for card in first] == [1, 2, 3]
    seen = {card["dish_id"] for card in first}
    all_cards = list(first)
    for follow_up in (
        "Can we see some other choices?",
        "Show something different.",
    ):
        _, more = await turn(follow_up)
        assert more
        assert all("dosa" in card["name"].lower() and card["price"] <= 380 for card in more)
        assert not seen.intersection(card["dish_id"] for card in more)
        assert more[0]["item_number"] == len(seen) + 1
        seen.update(card["dish_id"] for card in more)
        all_cards.extend(more)
    for follow_up in ("Show me more.", "Give me other options.", "Anything else?"):
        reply, remaining = await turn(follow_up)
        assert not remaining and "more dishes" in reply

    assert "Which item" in (await turn("Add to cart"))[0]
    assert "Which item" in (await turn("Add item number 999"))[0]
    assert "Which item" in (await turn("Add item number 000000030000"))[0]
    assert not (await cart.view(caller)).cart.items

    await turn("Add item number 3")
    selected = (await cart.view(caller)).cart.items
    assert len(selected) == 1 and selected[0].dish_id == first[2]["dish_id"]
    async with h.factory() as session:
        venues = dict(
            (
                await session.execute(select(Dish.id, Dish.restaurant_id).where(Dish.id.in_(seen)))
            ).all()
        )
    other = next(
        card for card in all_cards if venues[card["dish_id"]] != venues[selected[0].dish_id]
    )
    summary, _ = await turn(f"Add item number {other['item_number']}")
    assert other["name"] in summary and "1 ×" in summary
    assert (await cart.view(caller)).cart.items == selected
    await turn("yes")
    assert (await cart.view(caller)).cart.items[0].dish_id == other["dish_id"]

    # Use a fresh cart for quantity changes without the tight discovery budget.
    headers, _ = await h.signup()
    caller = await h.service.tokens.verify(headers["Authorization"].split()[1])
    profile = await h.client.patch(
        "/api/me/profile",
        headers=headers,
        json={"city": "Pune", "diet": "veg", "default_budget": 3000},
    )
    assert profile.status_code == 200
    conversation = await service.create(caller, "Cart references")
    _, choices = await turn("Add two masala dosas")
    if choices:
        assert not (await cart.view(caller)).cart.items
        await turn(f"Item number {choices[0]['item_number']}")
    items = (await cart.view(caller)).cart.items
    assert len(items) == 1 and items[0].quantity == 2 and "masala dosa" in items[0].name.lower()
    await turn("Make that three")
    assert (await cart.view(caller)).cart.items[0].quantity == 3
    await turn("One more of that, please")
    assert (await cart.view(caller)).cart.items[0].quantity == 4
    await turn("Remove two")
    assert (await cart.view(caller)).cart.items[0].quantity == 2


async def test_confirmation_threshold_missing_and_fabricated(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()
    missing = await h.client.post("/api/orders", headers=headers)
    assert missing.json()["error"]["code"] == "CONFIRMATION_REQUIRED"
    fabricated = await h.client.post(
        "/api/orders", headers=headers, json={"confirmation_id": "cnf_" + "A" * 32}
    )
    assert fabricated.json()["error"]["code"] == "CONFIRMATION_NOT_FOUND"
    async with h.factory.begin() as session:
        await session.execute(update(Dish).where(Dish.id == "D0001").values(price=200))
    try:
        result = await h.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 10}
        )
        assert result.json()["total"] == 2000
        preview = await h.client.post("/api/orders/preview", headers=headers)
        assert preview.json()["requires_high_value_ack"] is False
        result = await h.client.post(
            "/api/orders",
            headers=headers,
            json={"confirmation_id": preview.json()["confirmation_id"]},
        )
        assert result.status_code == 201, result.text
    finally:
        async with h.factory.begin() as session:
            await session.execute(update(Dish).where(Dish.id == "D0001").values(price=343))
    tracked = await h.client.get("/api/orders/" + result.json()["order_id"], headers=headers)
    assert tracked.json()["items"][0]["unit_price"] == 200


async def test_opt_in_commerce_hooks(
    auth_harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.routers import testhooks

    h = auth_harness
    headers, _ = await h.signup()
    disabled = await h.client.post(
        "/api/test-hooks/clock", headers=headers, json={"offset_seconds": 660}
    )
    assert disabled.status_code == 404
    settings = h.service.settings.model_copy(
        update={
            "enable_test_hooks": True,
            "test_hook_key": "isolated-test-hook-key",
        }
    )
    hooked = create_app(settings, manage_database=False)
    hooked.dependency_overrides[token_service] = lambda: h.service.tokens
    monkeypatch.setattr(testhooks, "get_session_factory", lambda _: h.factory)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=hooked), base_url="http://test"
    ) as client:
        denied = await client.post(
            "/api/test-hooks/clock", headers=headers, json={"offset_seconds": 660}
        )
        assert denied.status_code == 404
        key = {**headers, "X-Test-Hook-Key": "isolated-test-hook-key"}
        before = hooked.state.commerce_clock.now()
        result = await client.post(
            "/api/test-hooks/clock", headers=key, json={"offset_seconds": 660}
        )
        assert result.status_code == 204
        assert (hooked.state.commerce_clock.now() - before).total_seconds() >= 660
        assert (
            await client.post(
                "/api/test-hooks/restaurants/R001/open", headers=key, json={"is_open": False}
            )
        ).status_code == 204
        assert (
            await client.post(
                "/api/test-hooks/dishes/D0001/price", headers=key, json={"price": 200}
            )
        ).status_code == 204
        assert (await client.post("/api/test-hooks/reset", headers=key)).status_code == 204
        async with h.factory() as session:
            dish = await session.get(Dish, "D0001")
            restaurant = await session.get(Restaurant, "R001")
            assert dish and dish.price == 343
            assert restaurant and restaurant.is_open


async def test_cart_safety_limits_edits_and_clear(auth_harness: Harness) -> None:
    h = auth_harness
    headers, _ = await h.signup()

    async def add(dish_id: str, **options: object) -> httpx.Response:
        return await h.client.post(
            "/api/cart/items", headers=headers, json={"dish_id": dish_id, **options}
        )

    def code(response: httpx.Response) -> str:
        return str(response.json()["error"]["code"])

    assert (await add("Mysore Masala Dosa")).status_code == 422
    assert code(await add("D0002")) == "DIET_BLOCKED"
    assert code(await add("D0001", quantity=0)) == "QUANTITY_INVALID"
    assert code(await add("D0001", quantity=21)) == "QUANTITY_INVALID"
    await h.client.patch("/api/me/profile", headers=headers, json={"default_budget": 300})
    assert code(await add("D0001")) == "BUDGET_EXCEEDED"
    await h.client.patch("/api/me/profile", headers=headers, json={"default_budget": None})
    assert (await add("D0001", unit_price=1)).status_code == 422
    async with h.factory() as session:
        dishes = list(
            await session.scalars(
                select(Dish)
                .where(Dish.restaurant_id == "R001", Dish.veg_type == "veg", Dish.id != "D0001")
                .order_by(Dish.id)
                .limit(2)
            )
        )
        other = await session.scalar(
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.id != "R001", Restaurant.is_open.is_(True), Dish.veg_type == "veg")
            .order_by(Dish.id)
            .limit(1)
        )
        closed = await session.scalar(
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.is_open.is_(False), Dish.veg_type == "veg")
            .order_by(Dish.id)
            .limit(1)
        )
        peanut = await session.scalar(
            select(Dish)
            .join(Restaurant)
            .where(
                Restaurant.is_open.is_(True),
                Dish.veg_type == "veg",
                Dish.allergens_raw.contains(["peanut"]),
            )
            .order_by(Dish.id)
            .limit(1)
        )
    assert len(dishes) == 2 and other and closed and peanut
    await h.client.patch("/api/me/profile", headers=headers, json={"allergens": ["peanuts"]})
    assert code(await add(peanut.id)) == "ALLERGEN_BLOCKED"
    await h.client.patch("/api/me/profile", headers=headers, json={"allergens": []})
    assert code(await add(closed.id)) == "RESTAURANT_CLOSED"
    cart = await add("D0001", quantity=20)
    assert cart.json()["version"] == 1 and cart.json()["total"] == 6860
    assert (await add(dishes[0].id, quantity=20)).status_code == 200
    assert code(await add(dishes[1].id, quantity=11)) == "QUANTITY_INVALID"
    assert code(await add(other.id)) == "CART_RESTAURANT_MISMATCH"
    replacement = await add(other.id, start_new_cart=True)
    assert len(replacement.json()["items"]) == 1
    assert replacement.json()["cart_id"] != cart.json()["cart_id"]
    edit = await h.client.put("/api/cart/items/" + other.id, headers=headers, json={"quantity": 3})
    assert edit.json()["total"] == other.price * 3
    deleted = await h.client.delete("/api/cart/items/" + other.id, headers=headers)
    assert deleted.json()["items"] == [] and deleted.json()["restaurant_id"] is None
    empty = await h.client.post("/api/orders/preview", headers=headers)
    assert code(empty) == "CART_EMPTY"
    assert (await add("D0001")).status_code == 200
    preview = await h.client.post("/api/orders/preview", headers=headers)
    assert (await h.client.delete("/api/cart", headers=headers)).status_code == 204
    rejected = await h.client.post(
        "/api/orders", headers=headers, json={"confirmation_id": preview.json()["confirmation_id"]}
    )
    assert code(rejected) == "CONFIRMATION_SUPERSEDED"


async def test_failure_after_claim_rolls_back_order_and_confirmation(
    auth_harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import orders as order_module

    h = auth_harness
    headers, _ = await h.signup()
    assert (
        await h.client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    ).status_code == 200
    preview = await h.client.post("/api/orders/preview", headers=headers)
    payload = {"confirmation_id": preview.json()["confirmation_id"]}

    async def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Injected failure after order insert")

    with monkeypatch.context() as patch:
        patch.setattr(order_module, "record_preferences", fail)
        with pytest.raises(RuntimeError, match="Injected failure"):
            await h.client.post("/api/orders", headers=headers, json=payload)

    assert (await h.client.get("/api/orders", headers=headers)).json()["orders"] == []
    assert (await h.client.get("/api/cart", headers=headers)).json()["total"] == 343
    result = await h.client.post("/api/orders", headers=headers, json=payload)
    assert result.status_code == 201, result.text
