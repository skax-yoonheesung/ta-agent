"""
SQLAlchemy async ORM models and database engine configuration.
Uses SQLite with aiosqlite for fully async operations.
"""

import json
from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    event,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from config.settings import settings


# ── Engine & Session ─────────────────────────────────────────────

engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    connect_args={"check_same_thread": False},  # SQLite specific
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """Base class for all ORM models."""
    pass


# ── ORM Models ───────────────────────────────────────────────────


class JobORM(Base):
    """Tracks submitted jobs and their processing status."""

    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(String(100), unique=True, nullable=False, index=True)
    commit_hash = Column(String(64), nullable=False)
    author = Column(String(255), nullable=False)
    changed_files_json = Column(Text, nullable=False, default="[]")
    jira_ticket = Column(String(50), nullable=True)
    status = Column(String(20), nullable=False, default="QUEUED")
    total_files = Column(Integer, default=0)
    processed_files = Column(Integer, default=0)
    suggestions_count = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def changed_files(self) -> list:
        return json.loads(self.changed_files_json) if self.changed_files_json else []

    @changed_files.setter
    def changed_files(self, value: list):
        self.changed_files_json = json.dumps(value, default=str)


class TestSuggestionORM(Base):
    """Stores generated test suggestions for Module E polling."""

    __tablename__ = "test_suggestions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    suggestion_id = Column(String(100), unique=True, nullable=False, index=True)
    job_id = Column(String(100), nullable=False, index=True)
    author = Column(String(255), nullable=False)
    target_class = Column(String(500), nullable=False)
    generated_test_code = Column(Text, nullable=False)
    test_framework = Column(String(50), default="JUnit5")
    execution_status = Column(String(30), nullable=False)
    line_coverage = Column(Float, default=0.0)
    branch_coverage = Column(Float, default=0.0)
    suggestion_status = Column(String(20), default="PENDING", index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# ── Database Initialization ──────────────────────────────────────


async def init_db():
    """Create all tables if they don't exist."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncSession:
    """Dependency for FastAPI - yields an async session."""
    async with async_session_factory() as session:
        yield session
