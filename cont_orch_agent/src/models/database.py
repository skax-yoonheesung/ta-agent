"""
SQLAlchemy ORM models for Context Collector & Orchestrator.
Uses shared database utilities for engine/session creation.
"""

import json
from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, Text

from shared.database import Base, create_db_engine, create_session_factory
from config.settings import settings


# ── Engine & Session ─────────────────────────────────────────────

engine = create_db_engine(settings.database_url, settings.debug)
async_session_factory = create_session_factory(engine)


# ── ORM Models ───────────────────────────────────────────────────


class WebhookEventORM(Base):
    """
    Tracks webhook events for processing status and idempotency.
    event_id + commit_hash combination ensures deduplication.
    """

    __tablename__ = "webhook_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(100), unique=True, nullable=False, index=True)
    commit_hash = Column(String(64), nullable=False, index=True)
    repository = Column(String(500), nullable=False)
    author = Column(String(255), nullable=False)
    message = Column(Text, nullable=True)
    changed_files_json = Column(Text, nullable=False, default="[]")
    deploy_environment = Column(String(30), nullable=True)
    jira_ticket = Column(String(50), nullable=True)
    job_id = Column(String(100), nullable=True)
    status = Column(String(30), nullable=False, default="RECEIVED")
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def changed_files(self) -> list:
        return json.loads(self.changed_files_json) if self.changed_files_json else []

    @changed_files.setter
    def changed_files(self, value: list):
        self.changed_files_json = json.dumps(value, default=str)


# ── Database Initialization ──────────────────────────────────────


async def init_db():
    """Create all tables if they don't exist."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
