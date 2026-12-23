"""Caller identity context propagated through ContextVar (frozen interface, SRS 20.2 & 46.4)."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal

TokenKind = Literal["session", "eval", "personal"]


@dataclass(frozen=True, slots=True)
class CallerContext:
    """Verified identity of the caller. Never constructed from request bodies."""

    user_id: str
    token_id: str
    kind: TokenKind
    scopes: frozenset[str] = field(default_factory=frozenset)


current_caller: ContextVar[CallerContext | None] = ContextVar("current_caller", default=None)
current_request_id: ContextVar[str | None] = ContextVar("current_request_id", default=None)
