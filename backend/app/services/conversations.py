"""Conversation ownership and checkpointed turn execution."""

from collections.abc import AsyncIterator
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

    async def pending_preview(
        self, caller: CallerContext, conversation_id: UUID
    ) -> dict[str, Any] | None:
        await self.get(caller, conversation_id)
        snapshot = await self.graph.aget_state(
            {"configurable": {"thread_id": str(conversation_id)}}
        )
        values = snapshot.values or {}
        if not snapshot.interrupts or not values.get("preview_card"):
            return None
        return {
            "preview": values["preview_card"],
            "gate": values.get("gate"),
            "interrupt": snapshot.interrupts[0].value,
        }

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
        await self._save_turn(caller, conversation_id, text, decision, input_mode, result)
        return dict(result)

    async def stream_turn(
        self,
        caller: CallerContext,
        conversation_id: UUID,
        text: str | None,
        decision: str | None,
        language_hint: str | None,
        input_mode: str | None,
        transcript_confidence: float | None = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        conversation = await self.get(caller, conversation_id)
        if input_mode == "voice" and (transcript_confidence or 0) < 0.6:
            yield "token", {"text": f"I heard: ‘{text or ''}’. Is that right? Review and send it."}
            yield "done", {}
            return
        if input_mode == "voice" and decision:
            raise AppError(ErrorCode.GATE_VIOLATION)
        if input_mode == "voice" and conversation.gate_pending:
            spoken = (text or "").strip().casefold()
            if spoken in {"no", "decline", "nahi", "nahin"}:
                decision = "decline"
            elif spoken in {
                "yes",
                "yes please",
                "confirm",
                "place it",
                "place the order",
                "haan",
                "haan karo",
            }:
                pending = await self.pending_preview(caller, conversation_id)
                if not pending or pending["preview"]["requires_high_value_ack"]:
                    yield (
                        "token",
                        {"text": "Please use the confirmation button on the order preview."},
                    )
                    yield "done", {}
                    return
                decision = "approve"
            else:
                yield "token", {"text": "Review the pending order or tap Decline to change it."}
                yield "done", {}
                return
        if decision and not conversation.gate_pending:
            raise AppError(ErrorCode.NO_PENDING_PREVIEW)
        graph_input: Any = (
            Command(resume={"decision": decision})
            if decision
            else {
                "conversation_id": str(conversation_id),
                "user_id": caller.user_id,
                "text": text or "",
                "language_hint": language_hint,
                "input_mode": input_mode or "text",
                "meta": {},
            }
        )
        config = {"configurable": {"thread_id": str(conversation_id)}}
        deps = self.deps_factory(caller)
        async for update in self.graph.astream(
            graph_input, config=config, context=deps, stream_mode="updates"
        ):
            for event in deps.tool_events:
                yield "tool_result", event
            deps.tool_events.clear()
            for node, value in update.items():
                if node == "__interrupt__":
                    yield "interrupt", value[0].value
                    continue
                yield "progress", {"node": node, "label": node.replace("_", " ")}
                if isinstance(value, dict):
                    for call in value.get("tool_calls", []):
                        yield "tool_result", call
                    if value.get("preview_card"):
                        yield "preview", {"preview": value["preview_card"]}
                    if value.get("assistant_message"):
                        words = value["assistant_message"].split(" ")
                        for index, word in enumerate(words):
                            yield "token", {"text": (" " if index else "") + word}
                    if value.get("cards"):
                        yield "cards", {"cards": value["cards"]}
                    if value.get("error"):
                        yield "error", value["error"]
        snapshot = await self.graph.aget_state(config)
        result = dict(snapshot.values or {})
        result["__interrupt__"] = snapshot.interrupts
        await self._save_turn(caller, conversation_id, text, decision, input_mode, result)
        for invitation in deps.group_invites:
            yield "group_invite", invitation
        yield "done", {}

    async def _save_turn(
        self,
        caller: CallerContext,
        conversation_id: UUID,
        text: str | None,
        decision: str | None,
        input_mode: str | None,
        result: dict[str, Any],
    ) -> None:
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
