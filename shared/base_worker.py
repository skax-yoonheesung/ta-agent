"""
Shared async worker base class.
Provides reusable asyncio.Queue-based producer-consumer pattern.
"""

import asyncio
import logging
from abc import ABC, abstractmethod
from typing import Generic, Optional, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class BaseAsyncWorker(ABC, Generic[T]):
    """
    Abstract base class for asyncio.Queue-based background workers.

    Subclasses only need to implement `process_item()`.

    Usage:
        class MyWorker(BaseAsyncWorker[MyPayload]):
            async def process_item(self, item: MyPayload) -> None:
                # do work
                ...

        worker = MyWorker(max_queue_size=100, worker_count=2, name="my-worker")
        await worker.start()
        await worker.enqueue(payload)
        await worker.stop()
    """

    def __init__(
        self,
        max_queue_size: int = 100,
        worker_count: int = 2,
        name: str = "worker",
    ):
        self._queue: asyncio.Queue[Optional[T]] = asyncio.Queue(maxsize=max_queue_size)
        self._worker_count = worker_count
        self._workers: list[asyncio.Task] = []
        self._running = False
        self._name = name

    @property
    def queue_size(self) -> int:
        """Current number of items in the queue."""
        return self._queue.qsize()

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        """Start the worker tasks."""
        if self._running:
            logger.warning(f"{self._name}: already running")
            return

        self._running = True
        logger.info(f"{self._name}: starting {self._worker_count} worker(s)")

        for i in range(self._worker_count):
            task = asyncio.create_task(
                self._worker_loop(worker_id=i),
                name=f"{self._name}-{i}",
            )
            self._workers.append(task)

    async def stop(self) -> None:
        """Gracefully stop all workers."""
        if not self._running:
            return

        logger.info(f"{self._name}: stopping...")
        self._running = False

        # Send poison pills
        for _ in self._workers:
            await self._queue.put(None)

        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)
            self._workers.clear()

        logger.info(f"{self._name}: stopped")

    async def enqueue(self, item: T) -> bool:
        """
        Add an item to the processing queue.

        Returns:
            True if enqueued, False if queue is full
        """
        if not self._running:
            logger.error(f"{self._name}: not running, cannot enqueue")
            return False

        try:
            self._queue.put_nowait(item)
            logger.info(f"{self._name}: item enqueued (queue size: {self._queue.qsize()})")
            return True
        except asyncio.QueueFull:
            logger.error(f"{self._name}: queue full, cannot enqueue")
            return False

    @abstractmethod
    async def process_item(self, item: T) -> None:
        """
        Process a single item from the queue.
        Subclasses must implement this method.
        """
        ...

    async def on_error(self, item: T, error: Exception) -> None:
        """
        Called when process_item raises an exception.
        Override to add custom error handling (e.g., update DB status).
        """
        logger.error(f"{self._name}: error processing item: {error}", exc_info=True)

    async def _worker_loop(self, worker_id: int) -> None:
        """Internal worker loop - pulls items from queue and processes them."""
        logger.info(f"{self._name}-{worker_id}: started")

        while self._running:
            try:
                item = await self._queue.get()

                if item is None:
                    self._queue.task_done()
                    break

                try:
                    await self.process_item(item)
                except Exception as e:
                    await self.on_error(item, e)
                finally:
                    self._queue.task_done()

            except asyncio.CancelledError:
                logger.info(f"{self._name}-{worker_id}: cancelled")
                break
            except Exception as e:
                logger.error(f"{self._name}-{worker_id}: unexpected error: {e}", exc_info=True)

        logger.info(f"{self._name}-{worker_id}: stopped")
