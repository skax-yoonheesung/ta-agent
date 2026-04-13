"""
REST API routes for Context Collector & Orchestrator (Module A).
Webhook reception, event monitoring, and health check.
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from src.db.repository import event_repo
from src.models.schemas import (
    DeployWebhookPayload,
    EventStatus,
    EventStatusResponse,
    HealthResponse,
    WebhookResponse,
)
import src.workers.event_processor as ep_module

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Context Collector & Orchestrator"])


# ── Health Check ─────────────────────────────────────────────────


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="서비스 상태 확인",
)
async def health_check():
    """Check the health status of the orchestrator service."""
    from src.core.job_dispatcher import JobDispatcher

    dispatcher = JobDispatcher()
    tga_reachable = await dispatcher.check_health()
    await dispatcher.close()

    queue_size = ep_module._event_processor.queue_size if ep_module._event_processor else 0

    return HealthResponse(
        status="ok",
        queue_size=queue_size,
        test_gen_agent_reachable=tga_reachable,
    )


# ── Webhook Endpoint ─────────────────────────────────────────────


@router.post(
    "/webhook/deploy-success",
    response_model=WebhookResponse,
    status_code=202,
    summary="배포 성공 웹훅 수신",
    description="CI/CD 파이프라인에서 배포 성공 시 호출. 즉시 202 Accepted 반환.",
)
async def receive_deploy_webhook(payload: DeployWebhookPayload):
    """
    Receive a deployment success webhook from CI/CD.

    Step 1 of the spec:
    1. Validate payload
    2. Check idempotency (duplicate event_id)
    3. Return 202 Accepted immediately
    4. Process asynchronously in background
    """
    # Idempotency check
    is_duplicate = await event_repo.check_duplicate(payload.event_id)
    if is_duplicate:
        return WebhookResponse(
            event_id=payload.event_id,
            status="skipped",
            message="Duplicate event - already processed or in progress",
        )

    # Persist event to DB
    await event_repo.create_event(payload)

    # Enqueue for async processing
    if ep_module._event_processor:
        enqueued = await ep_module._event_processor.enqueue(payload)
        if not enqueued:
            await event_repo.update_event_status(
                payload.event_id,
                EventStatus.FAILED,
                error_message="Processing queue is full",
            )
            raise HTTPException(
                status_code=503,
                detail="Processing queue is full. Try again later.",
            )

    logger.info(f"Webhook received and queued: {payload.event_id}")

    return WebhookResponse(
        event_id=payload.event_id,
        status="accepted",
        message="Event received and queued for processing",
    )


# ── Event Monitoring ─────────────────────────────────────────────


@router.get(
    "/events/{event_id}",
    response_model=EventStatusResponse,
    summary="이벤트 처리 상태 조회",
)
async def get_event_status(event_id: str):
    """Get the current processing status of a webhook event."""
    event = await event_repo.get_event(event_id)
    if not event:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return event


@router.get(
    "/events",
    response_model=list[EventStatusResponse],
    summary="이벤트 목록 조회",
)
async def list_events(
    status: Optional[EventStatus] = Query(None, description="상태 필터"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List webhook events with optional status filter."""
    return await event_repo.get_events(
        limit=limit,
        offset=offset,
        status=status,
    )
