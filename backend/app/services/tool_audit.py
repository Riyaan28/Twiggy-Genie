"""Persist minimal MCP audit records without storing tool payloads."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.context import CallerContext, current_request_id
from app.db.uow import UnitOfWork
from app.models.agent import ToolAudit


class ToolAuditService:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.factory = factory

    async def record(
        self, caller: CallerContext, source: str, name: str, outcome: str, latency_ms: int
    ) -> None:
        async with UnitOfWork(self.factory) as uow:
            uow.session.add(
                ToolAudit(
                    user_id=UUID(caller.user_id),
                    request_id=current_request_id.get(),
                    source=source,
                    tool=name,
                    outcome_code=outcome,
                    latency_ms=latency_ms,
                    details={"caller_kind": caller.kind},
                )
            )
