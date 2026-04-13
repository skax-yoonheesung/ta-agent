"""
Shared database utilities.
Provides factory functions for creating async SQLAlchemy engines and sessions.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared base class for all ORM models across modules."""
    pass


def create_db_engine(database_url: str, debug: bool = False):
    """
    Create an async SQLAlchemy engine.

    Args:
        database_url: SQLAlchemy async database URL
        debug: If True, enables SQL echo logging

    Returns:
        AsyncEngine instance
    """
    connect_args = {}
    if "sqlite" in database_url:
        connect_args["check_same_thread"] = False

    return create_async_engine(
        database_url,
        echo=debug,
        connect_args=connect_args,
    )


def create_session_factory(engine) -> async_sessionmaker[AsyncSession]:
    """
    Create an async session factory bound to the given engine.

    Args:
        engine: AsyncEngine instance

    Returns:
        async_sessionmaker instance
    """
    return async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
