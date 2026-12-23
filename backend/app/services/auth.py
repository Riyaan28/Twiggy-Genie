"""Authentication, token lifecycle and profile transactions."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import anyio
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.allergens import normalize_allergens
from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.context import CallerContext, TokenKind
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_opaque_token
from app.core.security import (
    DUMMY_HASH,
    PASSWORD_HASHER,
    password_allowed,
    verify_password,
)
from app.db.uow import UnitOfWork
from app.models.identity import ApiToken, User, UserProfile
from app.repositories.identity import IdentityRepository
from app.schemas.auth import (
    AuthResponse,
    EvalRequest,
    PersonalTokenCreated,
    PersonalTokenRequest,
    PersonalTokenView,
    UserView,
)
from app.services.token_service import TokenService

_HASH_LIMITER = anyio.CapacityLimiter(2)


def _identity(user: User) -> UserView:
    return UserView(id=user.id, email=user.email, name=user.name)


def _new_caller(user: User, kind: TokenKind = "session") -> CallerContext:
    # Only called after registration or successful credential verification.
    return CallerContext(str(user.id), str(uuid4()), kind, frozenset({"api", "mcp"}))


class AuthService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        clock: Clock | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.clock = clock or SystemClock()
        self.tokens = TokenService(factory, settings, self.clock)

    async def _issue(
        self,
        repo: IdentityRepository,
        caller: CallerContext,
        kind: TokenKind,
        *,
        label: str | None = None,
        days: int = 1,
    ) -> tuple[str, ApiToken]:
        now = self.clock.now()
        await repo.lock_user(caller)
        live = await repo.live_tokens(caller, kind, now)
        if kind == "personal" and len(live) >= 5:
            raise AppError(ErrorCode.TOKEN_LIMIT)
        if kind == "session" and len(live) >= 10:
            oldest = live[0]
            await repo.revoke_token(caller, oldest.id, now)
        raw = new_opaque_token()
        token = ApiToken(
            id=uuid4(),
            user_id=UUID(caller.user_id),
            token_hash=self.tokens.digest(raw),
            prefix=raw[:8],
            kind=kind,
            label=label,
            scopes=["api", "mcp"],
            created_at=now,
            expires_at=now + timedelta(days=days),
        )
        await repo.add_token(token)
        return raw, token

    async def signup(self, email: str, password: str, name: str) -> AuthResponse:
        if not password_allowed(password, email):
            raise AppError(ErrorCode.VALIDATION_ERROR, details={"fields": ["password"]})
        encoded = await anyio.to_thread.run_sync(
            PASSWORD_HASHER.hash, password, limiter=_HASH_LIMITER
        )
        try:
            async with UnitOfWork(self.factory) as uow:
                repo = IdentityRepository(uow.session)
                if await repo.user_by_email(email):
                    raise AppError(ErrorCode.EMAIL_TAKEN)
                user = await repo.add_user(User(email=email, name=name, password_hash=encoded))
                await repo.add_profile(UserProfile(user_id=user.id))
                raw, token = await self._issue(repo, _new_caller(user), "session")
                return AuthResponse(user=_identity(user), token=raw, expires_at=token.expires_at)
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                == "users_email_uq"
            ):
                raise AppError(ErrorCode.EMAIL_TAKEN) from exc
            raise

    async def login(self, email: str, password: str) -> AuthResponse:
        async with UnitOfWork(self.factory) as uow:
            repo = IdentityRepository(uow.session)
            user = await repo.user_by_email(email)
            encoded = user.password_hash if user and user.password_hash else DUMMY_HASH
            valid = await anyio.to_thread.run_sync(
                verify_password, encoded, password, limiter=_HASH_LIMITER
            )
            if not valid or user is None or user.password_hash is None:
                raise AppError(ErrorCode.INVALID_CREDENTIALS)
            if PASSWORD_HASHER.check_needs_rehash(encoded):
                user.password_hash = await anyio.to_thread.run_sync(
                    PASSWORD_HASHER.hash, password, limiter=_HASH_LIMITER
                )
            raw, token = await self._issue(repo, _new_caller(user), "session")
            return AuthResponse(user=_identity(user), token=raw, expires_at=token.expires_at)

    async def logout(self, caller: CallerContext) -> None:
        async with UnitOfWork(self.factory) as uow:
            await IdentityRepository(uow.session).revoke_token(
                caller, UUID(caller.token_id), self.clock.now()
            )

    async def sweep_eval(self) -> int:
        async with UnitOfWork(self.factory) as uow:
            repo = IdentityRepository(uow.session)
            await repo.lock_eval_capacity()
            return await repo.sweep_eval_users(self.clock.now())

    async def create_eval(self, data: EvalRequest) -> tuple[str, list[str]]:
        if not self.settings.eval_token_enabled:
            raise AppError(ErrorCode.NOT_FOUND)
        canonical, unknown, _ = normalize_allergens(data.allergens)
        async with UnitOfWork(self.factory) as uow:
            repo = IdentityRepository(uow.session)
            await repo.lock_eval_capacity()
            if await repo.sweep_eval_users(self.clock.now()) >= self.settings.eval_user_cap:
                raise AppError(ErrorCode.EVAL_CAPACITY)
            user = await repo.add_user(User(name=f"eval-{uuid4().hex[:12]}", is_eval=True))
            caller = _new_caller(user, "eval")
            await repo.add_profile(
                UserProfile(
                    user_id=user.id,
                    diet=data.diet,
                    city=data.city,
                    allergens_raw=data.allergens,
                    default_budget=data.budget,
                )
            )
            await repo.replace_allergens(caller, canonical)
            raw, _ = await self._issue(repo, caller, "eval")
            return raw, unknown

    async def create_personal(
        self, caller: CallerContext, data: PersonalTokenRequest
    ) -> PersonalTokenCreated:
        if caller.kind != "session":
            raise AppError(ErrorCode.FORBIDDEN_TOKEN_KIND)
        async with UnitOfWork(self.factory) as uow:
            raw, token = await self._issue(
                IdentityRepository(uow.session),
                caller,
                "personal",
                label=data.label,
                days=data.ttl_days,
            )
            return PersonalTokenCreated(
                id=token.id, token=raw, prefix=token.prefix, expires_at=token.expires_at
            )

    async def list_personal(self, caller: CallerContext) -> list[PersonalTokenView]:
        async with UnitOfWork(self.factory) as uow:
            tokens = await IdentityRepository(uow.session).own_tokens(caller)
            return [
                PersonalTokenView(
                    id=t.id,
                    prefix=t.prefix,
                    kind=t.kind,
                    label=t.label,
                    created_at=t.created_at,
                    expires_at=t.expires_at,
                    last_used_at=t.last_used_at,
                    revoked=t.revoked_at is not None,
                )
                for t in tokens
            ]

    async def revoke_personal(self, caller: CallerContext, token_id: UUID) -> None:
        async with UnitOfWork(self.factory) as uow:
            if not await IdentityRepository(uow.session).revoke_token(
                caller, token_id, self.clock.now(), personal_only=True
            ):
                raise AppError(ErrorCode.NOT_FOUND)

    async def cities(self) -> list[tuple[str, int]]:
        async with UnitOfWork(self.factory) as uow:
            return await IdentityRepository(uow.session).city_counts()
