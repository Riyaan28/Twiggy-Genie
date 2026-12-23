"""Declarative SQLAlchemy base class for all 24 application tables."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative metadata base (Alembic targets Base.metadata)."""
