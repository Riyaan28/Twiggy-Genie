"""Phase 2 API and persistence checks against the migrated PostgreSQL database."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import auth_service, profile_service, token_service
from app.api.routers.catalogue import catalog_service
from app.api.routers.commerce import carts, confirmations, orders
from app.core.clock import FakeClock, SystemClock
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.security import token_hash
from app.db.engine import create_engine_from_url
from app.main import create_app
from app.models.catalogue import Dish, Restaurant
from app.models.identity import ApiToken, User, UserAllergen, UserProfile
from app.schemas.commerce import AddItem
from app.services.auth import AuthService
from app.services.cart import CartService
from app.services.catalogue import CatalogService
from app.services.confirmation import ConfirmationService
from app.services.conversations import ConversationService
from app.services.groups import GroupService
from app.services.orders import OrderService
from app.services.profile import ProfileService

PASSWORD = "an unusual test passphrase 314159"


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
