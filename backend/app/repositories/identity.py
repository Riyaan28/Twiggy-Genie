"""Identity persistence. User-owned reads and writes require a verified caller."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.context import CallerContext
from app.models.agent import ToolAudit
from app.models.catalogue import Restaurant
from app.models.identity import ApiToken, User, UserAllergen, UserProfile


class IdentityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def user_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(func.lower(User.email) == email))

    async def add_user(self, user: User) -> User:
        self.session.add(user)
        await self.session.flush()
        return user

    async def lock_user(self, caller: CallerContext) -> None:
        await self.session.execute(
            select(User.id).where(User.id == UUID(caller.user_id)).with_for_update()
        )

    async def own_user(self, caller: CallerContext) -> User | None:
        return await self.session.scalar(select(User).where(User.id == UUID(caller.user_id)))

    async def own_profile(self, caller: CallerContext) -> UserProfile | None:
        return await self.session.scalar(
            select(UserProfile).where(UserProfile.user_id == UUID(caller.user_id))
        )

    async def add_profile(self, profile: UserProfile) -> None:
        self.session.add(profile)
        await self.session.flush()

    async def replace_allergens(self, caller: CallerContext, values: list[str]) -> None:
        user_id = UUID(caller.user_id)
        await self.session.execute(delete(UserAllergen).where(UserAllergen.user_id == user_id))
        self.session.add_all(UserAllergen(user_id=user_id, allergen=value) for value in values)
        await self.session.flush()

    async def add_token(self, token: ApiToken) -> None:
        self.session.add(token)
        await self.session.flush()

    async def token_by_hash(self, digest: str) -> ApiToken | None:
        return await self.session.scalar(select(ApiToken).where(ApiToken.token_hash == digest))

    async def touch_token(self, caller: CallerContext, now: datetime) -> None:
        await self.session.execute(
            update(ApiToken)
            .where(
                ApiToken.id == UUID(caller.token_id),
                ApiToken.user_id == UUID(caller.user_id),
                or_(
                    ApiToken.last_used_at.is_(None),
                    ApiToken.last_used_at < now - timedelta(minutes=1),
                ),
            )
            .values(last_used_at=now)
        )

    async def own_tokens(self, caller: CallerContext) -> list[ApiToken]:
        return list(
            (
                await self.session.scalars(
                    select(ApiToken)
                    .where(ApiToken.user_id == UUID(caller.user_id), ApiToken.kind == "personal")
                    .order_by(ApiToken.created_at.desc())
                )
            ).all()
        )

    async def revoke_token(
        self, caller: CallerContext, token_id: UUID, now: datetime, *, personal_only: bool = False
    ) -> bool:
        statement = update(ApiToken).where(
            ApiToken.id == token_id, ApiToken.user_id == UUID(caller.user_id)
        )
        if personal_only:
            statement = statement.where(ApiToken.kind == "personal")
        result = await self.session.execute(statement.values(revoked_at=now).returning(ApiToken.id))
        return result.scalar_one_or_none() is not None

    async def live_tokens(self, caller: CallerContext, kind: str, now: datetime) -> list[ApiToken]:
        return list(
            (
                await self.session.scalars(
                    select(ApiToken)
                    .where(
                        ApiToken.user_id == UUID(caller.user_id),
                        ApiToken.kind == kind,
                        ApiToken.revoked_at.is_(None),
                        ApiToken.expires_at > now,
                    )
                    .order_by(ApiToken.created_at, ApiToken.id)
                )
            ).all()
        )

    async def lock_eval_capacity(self) -> None:
        await self.session.execute(select(func.pg_advisory_xact_lock(716251102)))

    async def sweep_eval_users(self, now: datetime) -> int:
        live = exists(
            select(ApiToken.id).where(
                ApiToken.user_id == User.id,
                ApiToken.kind == "eval",
                ApiToken.revoked_at.is_(None),
                ApiToken.expires_at > now,
            )
        )
        # Retain expired records until the 48-hour privacy retention deadline.
        await self.session.execute(
            delete(User).where(User.is_eval.is_(True), User.created_at <= now - timedelta(hours=48))
        )
        await self.session.execute(
            delete(ToolAudit).where(ToolAudit.occurred_at < now - timedelta(days=30))
        )
        return int(
            await self.session.scalar(
                select(func.count()).select_from(User).where(User.is_eval.is_(True), live)
            )
            or 0
        )

    async def city_counts(self) -> list[tuple[str, int]]:
        rows = await self.session.execute(
            select(Restaurant.city, func.count())
            .group_by(Restaurant.city)
            .order_by(Restaurant.city)
        )
        return [(city, count) for city, count in rows]
