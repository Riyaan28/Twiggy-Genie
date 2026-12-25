"""Conversation ownership and checkpointed turn execution."""

from typing import Any
from uuid import UUID, uuid4

from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.context import CallerContext
from app.core.errors import AppError, ErrorCode
from app.db.uow import UnitOfWork
from app.models.agent import Conversation, Message


class ConversationService:
    def __init__(
        self,
        factory: async_sessionmaker[AsyncSession],
        graph: Any,
        checkpointer: Any,
        deps_factory: Any,
    ) -> None:
        self.factory, self.graph, self.checkpointer, self.deps_factory = (
            factory,
            graph,
            checkpointer,
            deps_factory,
        )

    async def create(self, caller: CallerContext, title: str | None) -> Conversation:
        async with UnitOfWork(self.factory) as uow:
            row = Conversation(id=uuid4(), user_id=UUID(caller.user_id), title=title)
            uow.session.add(row)
            await uow.session.flush()
            return row

    async def get(self, caller: CallerContext, conversation_id: UUID) -> Conversation:
        async with self.factory() as session:
            row = await session.scalar(
                select(Conversation).where(
                    Conversation.id == conversation_id, Conversation.user_id == UUID(caller.user_id)
                )
            )
            if row is None:
                raise AppError(ErrorCode.CONVERSATION_NOT_FOUND)
            return row

    async def messages(self, caller: CallerContext, conversation_id: UUID) -> list[Message]:
        async with self.factory() as session:
            if (
                await session.scalar(
                    select(Conversation.id).where(
                        Conversation.id == conversation_id,
                        Conversation.user_id == UUID(caller.user_id),
                    )
                )
                is None
            ):
                raise AppError(ErrorCode.CONVERSATION_NOT_FOUND)
            return list(
                await session.scalars(
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.id)
                )
            )

    async def turn(
        self,
        caller: CallerContext,
        conversation_id: UUID,
        text: str | None,
        decision: str | None,
        language_hint: str | None = None,
        input_mode: str | None = None,
    ) -> dict[str, Any]:
        conversation = await self.get(caller, conversation_id)
        if decision and not conversation.gate_pending:
            raise AppError(ErrorCode.NO_PENDING_PREVIEW)
        deps = self.deps_factory(caller)
        if decision:
            graph_input: Any = Command(resume={"decision": decision})
        else:
            graph_input = {
                "conversation_id": str(conversation_id),
                "user_id": caller.user_id,
                "text": text or "",
                "meta": {},
            }
            graph_input["language_hint"] = language_hint
            graph_input["input_mode"] = input_mode or "text"
        result = await self.graph.ainvoke(
            graph_input,
            config={"configurable": {"thread_id": str(conversation_id)}},
            context=deps,
        )
        message = result.get("assistant_message", "")
        interrupted = bool(result.get("__interrupt__"))
        async with UnitOfWork(self.factory) as uow:
            uow.session.add(
                Message(
                    conversation_id=conversation_id,
                    turn=result.get("turn", 0),
                    role="user",
                    content=text or decision or "",
                    meta={
                        "language": result.get("lang", "en"),
                        "reply_style": result.get("reply_style", "en"),
                        "input_mode": input_mode or "text",
                    },
                )
            )
            if message:
                uow.session.add(
                    Message(
                        conversation_id=conversation_id,
                        turn=result.get("turn", 0),
                        role="assistant",
                        content=message,
                        meta={"cards": result.get("cards", [])},
                    )
                )
            row = await uow.session.get(Conversation, conversation_id)
            if row:
                row.last_turn = result.get("turn", row.last_turn)
                row.gate_pending = interrupted or bool((result.get("gate") or {}).get("pending"))
        return dict(result)
