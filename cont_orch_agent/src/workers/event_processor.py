"""
Event Processor - async background worker for processing webhook events.
Extends shared BaseAsyncWorker for consistent worker pattern.
"""

import logging

from shared.base_worker import BaseAsyncWorker
from shared.schemas import has_backend_files
from src.core.context_collector import ContextCollector
from src.core.job_dispatcher import JobDispatcher
from src.db.repository import event_repo
from src.models.schemas import DeployWebhookPayload, EventStatus

logger = logging.getLogger(__name__)


class EventProcessor(BaseAsyncWorker[DeployWebhookPayload]):
    """
    Processes webhook events in the background.
    Extends the shared BaseAsyncWorker pattern.

    Processing pipeline:
    1. Context collection (Jira + Git + ChromaDB embedding)
    2. Job dispatch to test_gen_agent (if backend files present)
    """

    def __init__(self, max_queue_size: int = 100, worker_count: int = 2):
        super().__init__(
            max_queue_size=max_queue_size,
            worker_count=worker_count,
            name="event-processor",
        )
        self.context_collector = ContextCollector()
        self.job_dispatcher = JobDispatcher()

    async def process_item(self, item: DeployWebhookPayload) -> None:
        """Process a single webhook event through the pipeline."""
        event_id = item.event_id
        logger.info(f"Processing event {event_id}")

        try:
            # ── Step 2-3: Context Collection & Embedding ─────────
            await event_repo.update_event_status(event_id, EventStatus.PROCESSING)

            jira_ticket, documents = await self.context_collector.collect_and_embed(item)

            await event_repo.update_event_status(
                event_id,
                EventStatus.EMBEDDED,
                jira_ticket=jira_ticket,
            )

            logger.info(
                f"Event {event_id}: context collected, "
                f"jira={jira_ticket}, docs={len(documents)}"
            )

            # ── Step 4: Job Dispatch ─────────────────────────────
            if not has_backend_files(item.changed_files):
                await event_repo.update_event_status(
                    event_id, EventStatus.SKIPPED_NO_BACKEND
                )
                logger.info(f"Event {event_id}: no backend files, skipping dispatch")
                return

            job_id = await self.job_dispatcher.dispatch(
                payload=item,
                jira_ticket=jira_ticket,
            )

            if job_id:
                await event_repo.update_event_status(
                    event_id,
                    EventStatus.COMPLETED,
                    job_id=job_id,
                )
                logger.info(f"Event {event_id}: dispatched as job {job_id}")
            else:
                await event_repo.update_event_status(
                    event_id,
                    EventStatus.FAILED,
                    error_message="Failed to dispatch job to test_gen_agent",
                )

        except Exception as e:
            logger.error(f"Event {event_id} processing failed: {e}", exc_info=True)
            await event_repo.update_event_status(
                event_id,
                EventStatus.FAILED,
                error_message=str(e),
            )

    async def on_error(self, item: DeployWebhookPayload, error: Exception) -> None:
        """Handle processing errors by marking event as FAILED."""
        try:
            await event_repo.update_event_status(
                item.event_id,
                EventStatus.FAILED,
                error_message=str(error),
            )
        except Exception:
            pass
        await super().on_error(item, error)


# ── Module-level singleton (set by main.py on startup) ───────────
_event_processor: EventProcessor = None

