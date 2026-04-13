"""
REST API routes for the Test Gen Agent.
Replaces MQ publish/subscribe with HTTP endpoints.
"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from src.db.repository import job_repo, suggestion_repo
from src.models.schemas import (
    HealthResponse,
    JobPayload,
    JobStatusResponse,
    SuggestionStatus,
    SuggestionUpdateRequest,
    TestSuggestionResponse,
)
from src.workers.job_processor import get_job_processor

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["Test Gen Agent"])


# ── Health Check ─────────────────────────────────────────────────


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="서비스 상태 확인",
)
async def health_check():
    """Check the health status of the Test Gen Agent service."""
    from src.core.sandbox import sandbox_manager

    processor = get_job_processor()
    return HealthResponse(
        status="ok",
        queue_size=processor.queue_size,
        docker_available=sandbox_manager.is_available,
    )


# ── Job Endpoints ────────────────────────────────────────────────


@router.post(
    "/jobs",
    response_model=JobStatusResponse,
    status_code=202,
    summary="테스트 생성 작업 제출",
    description="MQ publish를 대체하는 REST API. 작업을 비동기 큐에 추가합니다.",
)
async def submit_job(payload: JobPayload):
    """
    Submit a new test generation job.
    Replaces the MQ publish pattern - the job is enqueued and
    processed asynchronously by the background worker.
    """
    # Check if job already exists
    existing = await job_repo.get_job(payload.job_id)
    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Job {payload.job_id} already exists",
        )

    # Persist job to DB first (for recovery)
    await job_repo.create_job(payload)

    # Enqueue for async processing
    processor = get_job_processor()
    enqueued = await processor.enqueue(payload)

    if not enqueued:
        await job_repo.update_job_status(
            payload.job_id,
            status=__import__("src.models.schemas", fromlist=["JobStatus"]).JobStatus.FAILED,
            error_message="Queue is full",
        )
        raise HTTPException(
            status_code=503,
            detail="Processing queue is full. Try again later.",
        )

    # Return the initial job status
    job_status = await job_repo.get_job_status(payload.job_id)
    return job_status


@router.get(
    "/jobs/{job_id}",
    response_model=JobStatusResponse,
    summary="작업 상태 조회",
)
async def get_job_status(job_id: str):
    """Get the current status of a submitted job."""
    job_status = await job_repo.get_job_status(job_id)
    if not job_status:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    return job_status


# ── Suggestion Endpoints ─────────────────────────────────────────


@router.get(
    "/suggestions",
    response_model=list[TestSuggestionResponse],
    summary="테스트 제안 목록 조회",
    description="Module E (IDE Code Assistant)가 폴링하는 엔드포인트",
)
async def list_suggestions(
    status: Optional[SuggestionStatus] = Query(
        None, description="제안 상태 필터"
    ),
    author: Optional[str] = Query(None, description="작성자 필터"),
    job_id: Optional[str] = Query(None, description="작업 ID 필터"),
    limit: int = Query(50, ge=1, le=200, description="최대 결과 수"),
    offset: int = Query(0, ge=0, description="페이지 오프셋"),
):
    """
    List test suggestions with optional filters.
    Module E polls this endpoint with status=PENDING to get new suggestions.
    """
    return await suggestion_repo.get_suggestions(
        status=status,
        author=author,
        job_id=job_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/suggestions/{suggestion_id}",
    response_model=TestSuggestionResponse,
    summary="개별 테스트 제안 조회",
)
async def get_suggestion(suggestion_id: str):
    """Get a specific test suggestion by ID."""
    suggestion = await suggestion_repo.get_suggestion(suggestion_id)
    if not suggestion:
        raise HTTPException(
            status_code=404, detail=f"Suggestion {suggestion_id} not found"
        )
    return suggestion


@router.patch(
    "/suggestions/{suggestion_id}",
    summary="테스트 제안 상태 업데이트",
    description="Module E가 제안을 수락/거부할 때 사용합니다.",
)
async def update_suggestion(
    suggestion_id: str, request: SuggestionUpdateRequest
):
    """
    Update a suggestion's status.
    Used by Module E when a developer accepts or rejects a suggestion.
    """
    updated = await suggestion_repo.update_suggestion_status(
        suggestion_id, request.status
    )
    if not updated:
        raise HTTPException(
            status_code=404, detail=f"Suggestion {suggestion_id} not found"
        )
    return {"message": f"Suggestion {suggestion_id} updated to {request.status.value}"}
