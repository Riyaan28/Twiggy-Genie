from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.context import CallerContext
from app.services.conversations import ConversationService


class FakeGraph:
    async def ainvoke(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"turn": 1, "assistant_message": "Hello!", "gate": None}


class FakeSession:
    def __init__(self, conversation: SimpleNamespace) -> None:
        self.conversation = conversation

    def add(self, message: object) -> None:
        pass

    async def get(self, model: type[Any], conversation_id: object) -> SimpleNamespace:
        return self.conversation


class FakeUnitOfWork:
    def __init__(self, factory: object, conversation: SimpleNamespace) -> None:
        self.session = FakeSession(conversation)

    async def __aenter__(self) -> FakeUnitOfWork:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None


async def test_turn_persists_when_graph_gate_is_none(monkeypatch: Any) -> None:
    conversation = SimpleNamespace(
        id=uuid4(), user_id=uuid4(), last_turn=0, gate_pending=False
    )

    class ConversationUnitOfWork(FakeUnitOfWork):
        def __init__(self, factory: object) -> None:
            super().__init__(factory, conversation)

    async def get_conversation(caller: CallerContext, conversation_id: object) -> SimpleNamespace:
        return conversation

    monkeypatch.setattr("app.services.conversations.UnitOfWork", ConversationUnitOfWork)
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker()
    service = ConversationService(factory, FakeGraph(), None, lambda caller: None)
    monkeypatch.setattr(service, "get", get_conversation)

    result = await service.turn(
        CallerContext(user_id=str(conversation.user_id), token_id="test", kind="session"),
        conversation.id,
        "Hello",
        None,
    )

    assert result["assistant_message"] == "Hello!"
    assert conversation.last_turn == 1
    assert conversation.gate_pending is False
