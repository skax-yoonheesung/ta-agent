"""
Database repository for Context Collector & Orchestrator.
Handles webhook event CRUD and idempotency checking.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy import select, update

from src.models.database import WebhookEventORM, async_session_factory
from src.models.schemas import DeployWebhookPayload, EventStatus, EventStatusResponse

logger = logging.getLogger(__name__)


class EventRepository:
    """Handles all webhook event database operations."""

    async def check_duplicate(self, event_id: str) -> bool:
        """
        Check if an event has already been processed (idempotency guard).
        Returns True if duplicate, False if new.
        """
        async with async_session_factory() as session:
            result = await session.execute(
                select(WebhookEventORM).where(WebhookEventORM.event_id == event_id)
            )
            existing = result.scalar_one_or_none()
            if existing:
                logger.info(f"Duplicate event detected: {event_id}")
                return True
            return False

    async def create_event(self, payload: DeployWebhookPayload) -> WebhookEventORM:
        """Create a new webhook event record."""
        async with async_session_factory() as session:
            event = WebhookEventORM(
                event_id=payload.event_id,
                commit_hash=payload.commit_hash,
                repository=payload.repository,
                author=payload.author,
                message=payload.message,
                changed_files_json=json.dumps(
                    [f.model_dump() for f in payload.changed_files]
                ),
                deploy_environment=payload.deploy_environment.value,
                status=EventStatus.RECEIVED.value,
            )
            session.add(event)
            await session.commit()
            await session.refresh(event)
            logger.info(f"Created event record: {payload.event_id}")
            return event

    async def update_event_status(
        self,
        event_id: str,
        status: EventStatus,
        jira_ticket: Optional[str] = None,
        job_id: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """Update the processing status of an event."""
        async with async_session_factory() as session:
            values = {
                "status": status.value,
                "updated_at": datetime.utcnow(),
            }
            if jira_ticket is not None:
                values["jira_ticket"] = jira_ticket
            if job_id is not None:
                values["job_id"] = job_id
            if error_message is not None:
                values["error_message"] = error_message

            await session.execute(
                update(WebhookEventORM)
                .where(WebhookEventORM.event_id == event_id)
                .values(**values)
            )
            await session.commit()
            logger.info(f"Updated event {event_id} status to {status.value}")

    async def get_event(self, event_id: str) -> Optional[EventStatusResponse]:
        """Get event status as an API response."""
        async with async_session_factory() as session:
            result = await session.execute(
                select(WebhookEventORM).where(WebhookEventORM.event_id == event_id)
            )
            orm = result.scalar_one_or_none()
            if not orm:
                return None
            return EventStatusResponse(
                event_id=orm.event_id,
                status=EventStatus(orm.status),
                repository=orm.repository,
                commit_hash=orm.commit_hash,
                jira_ticket=orm.jira_ticket,
                job_id=orm.job_id,
                error_message=orm.error_message,
                created_at=orm.created_at,
                updated_at=orm.updated_at,
            )

    async def get_events(
        self,
        limit: int = 50,
        offset: int = 0,
        status: Optional[EventStatus] = None,
    ) -> List[EventStatusResponse]:
        """List events with optional status filter."""
        async with async_session_factory() as session:
            query = select(WebhookEventORM)
            if status:
                query = query.where(WebhookEventORM.status == status.value)
            query = query.order_by(WebhookEventORM.created_at.desc())
            query = query.limit(limit).offset(offset)

            result = await session.execute(query)
            return [
                EventStatusResponse(
                    event_id=orm.event_id,
                    status=EventStatus(orm.status),
                    repository=orm.repository,
                    commit_hash=orm.commit_hash,
                    jira_ticket=orm.jira_ticket,
                    job_id=orm.job_id,
                    error_message=orm.error_message,
                    created_at=orm.created_at,
                    updated_at=orm.updated_at,
                )
                for orm in result.scalars().all()
            ]


# ── Singleton ────────────────────────────────────────────────────
event_repo = EventRepository()
