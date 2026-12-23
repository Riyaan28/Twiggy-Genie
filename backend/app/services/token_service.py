"""The shared bearer token verifier used by every transport."""

from __future__ import annotations

import re
from datetime import datetime
from typing import cast

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.clock import Clock, SystemClock
from app.core.config import Settings
from app.core.context import CallerContext, TokenKind
from app.core.errors import AppError, ErrorCode
from app.core.security import token_hash
from app.db.uow import UnitOfWork
from app.repositories.identity import IdentityRepository


class TokenService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        clock: Clock | None = None,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.clock = clock or SystemClock()

    def digest(self, token: str) -> str:
        if len(self.settings.token_pepper.encode()) < 32:
            raise RuntimeError("TOKEN_PEPPER must be configured before using authentication")
        return token_hash(token, self.settings.token_pepper)

    async def verify(self, raw: str, scope: str = "api") -> CallerContext:
        caller, _ = await self.verify_with_expiry(raw, scope)
        return caller

    async def verify_with_expiry(self, raw: str, scope: str) -> tuple[CallerContext, datetime]:
        if not re.fullmatch(r"tg_[A-Za-z0-9_-]{43}", raw):
            raise AppError(ErrorCode.UNAUTHENTICATED)
        digest = self.digest(raw)
        now = self.clock.now()
        async with UnitOfWork(self.factory) as uow:
            repo = IdentityRepository(uow.session)
            token = await repo.token_by_hash(digest)
            if token is None or token.revoked_at is not None or token.expires_at <= now:
                raise AppError(ErrorCode.UNAUTHENTICATED)
            if scope not in token.scopes:
                raise AppError(ErrorCode.FORBIDDEN_TOKEN_KIND)
            caller = CallerContext(
                str(token.user_id),
                str(token.id),
                cast(TokenKind, token.kind),
                frozenset(token.scopes),
            )
            await repo.touch_token(caller, now)
            return caller, token.expires_at
