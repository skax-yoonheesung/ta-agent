"""
Async Job Processor using asyncio.Queue.
Replaces MQ consumer pattern with an in-process async queue.
Includes persistence-based recovery on server restart.
"""

import asyncio
import logging
from typing import Optional

from src.core.test_pipeline import TestPipeline
from src.db.repository import job_repo
from src.models.schemas import JobPayload, JobStatus

logger = logging.getLogger(__name__)


class JobProcessor:
    """
    Async job processor that consumes jobs from an internal asyncio.Queue.
    Acts as a replacement for MQ consumer workers.

    Features:
    - Configurable concurrency via worker count
    - Graceful shutdown with pending job drainage
    - Job recovery on startup (re-queues QUEUED/PROCESSING jobs from DB)
    """

    def __init__(self, max_queue_size: int = 100, worker_count: int = 2):
        self._queue: asyncio.Queue[Optional[JobPayload]] = asyncio.Queue(
            maxsize=max_queue_size
        )
        self._worker_count = worker_count
        self._workers: list[asyncio.Task] = []
        self._pipeline = TestPipeline()
        self._running = False

    @property
    def queue_size(self) -> int:
        """Current number of items in the queue."""
        return self._queue.qsize()

    async def start(self) -> None:
        """Start the worker tasks."""
        if self._running:
            logger.warning("JobProcessor already running")
            return

        self._running = True
        logger.info(f"Starting {self._worker_count} worker(s)")

        # Start worker coroutines
        for i in range(self._worker_count):
            task = asyncio.create_task(
                self._worker(worker_id=i),
                name=f"job-worker-{i}",
            )
            self._workers.append(task)

        # Recover any pending jobs from DB
        await self._recover_pending_jobs()

    async def stop(self) -> None:
        """Gracefully stop all workers."""
        if not self._running:
            return

        logger.info("Stopping JobProcessor...")
        self._running = False

        # Send poison pills to all workers
        for _ in self._workers:
            await self._queue.put(None)

        # Wait for workers to finish
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
            self._workers.clear()

        logger.info("JobProcessor stopped")

    async def enqueue(self, payload: JobPayload) -> bool:
        """
        Add a job to the processing queue.

        Args:
            payload: The job to process

        Returns:
            True if the job was enqueued, False if the queue is full
        """
        if not self._running:
            logger.error("JobProcessor is not running")
            return False

        try:
            self._queue.put_nowait(payload)
            logger.info(
                f"Job {payload.job_id} enqueued (queue size: {self._queue.qsize()})"
            )
            return True
        except asyncio.QueueFull:
            logger.error(f"Queue full, cannot enqueue job {payload.job_id}")
            return False

    async def _worker(self, worker_id: int) -> None:
        """
        Worker coroutine that continuously processes jobs from the queue.
        Exits when it receives None (poison pill).
        """
        logger.info(f"Worker {worker_id} started")

        while self._running:
            try:
                # Wait for a job (blocks until available)
                payload = await self._queue.get()

                # Poison pill check
                if payload is None:
                    self._queue.task_done()
                    break

                logger.info(
                    f"Worker {worker_id} processing job {payload.job_id}"
                )

                try:
                    await self._pipeline.process_job(payload)
                except Exception as e:
                    logger.error(
                        f"Worker {worker_id} failed to process "
                        f"job {payload.job_id}: {e}",
                        exc_info=True,
                    )
                    # Mark job as failed in DB
                    try:
                        await job_repo.update_job_status(
                            payload.job_id,
                            JobStatus.FAILED,
                            error_message=str(e),
                        )
                    except Exception:
                        pass
                finally:
                    self._queue.task_done()

            except asyncio.CancelledError:
                logger.info(f"Worker {worker_id} cancelled")
                break
            except Exception as e:
                logger.error(f"Worker {worker_id} unexpected error: {e}", exc_info=True)

        logger.info(f"Worker {worker_id} stopped")

    async def _recover_pending_jobs(self) -> None:
        """
        Recover jobs that were QUEUED or PROCESSING when the server
        last stopped. Re-enqueues them for processing.
        This provides "at-least-once" semantics without an external MQ.
        """
        try:
            pending_jobs = await job_repo.get_queued_jobs()
            if not pending_jobs:
                logger.info("No pending jobs to recover")
                return

            logger.info(f"Recovering {len(pending_jobs)} pending job(s)")

            for job_orm in pending_jobs:
                payload = JobPayload(
                    job_id=job_orm.job_id,
                    commit_hash=job_orm.commit_hash,
                    author=job_orm.author,
                    changed_files=[],  # Will re-parse from JSON
                    jira_ticket=job_orm.jira_ticket,
                )

                # Parse changed_files from JSON
                import json
                from src.models.schemas import ChangedFile

                changed_files_data = json.loads(job_orm.changed_files_json)
                payload.changed_files = [
                    ChangedFile(**f) for f in changed_files_data
                ]

                await self.enqueue(payload)

        except Exception as e:
            logger.error(f"Failed to recover pending jobs: {e}", exc_info=True)


# ── Singleton ────────────────────────────────────────────────────
job_processor: Optional[JobProcessor] = None


def get_job_processor() -> JobProcessor:
    """Get or create the global job processor instance."""
    global job_processor
    if job_processor is None:
        from config.settings import settings

        job_processor = JobProcessor(
            max_queue_size=settings.queue_max_size,
            worker_count=settings.worker_concurrency,
        )
    return job_processor
