"""
Pydantic schemas for Context Collector & Orchestrator (Module A).
Module-specific schemas for webhook payloads, context data, etc.
Common schemas (ChangedFile, etc.) are imported from shared.
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field

from shared.schemas import ChangedFile, ChangeType  # noqa: F401


# ── Enums ────────────────────────────────────────────────────────


class EventStatus(str, Enum):
    """Processing status of a webhook event."""
    RECEIVED = "RECEIVED"
    PROCESSING = "PROCESSING"
    CONTEXT_COLLECTED = "CONTEXT_COLLECTED"
    EMBEDDED = "EMBEDDED"
    DISPATCHED = "DISPATCHED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED_DUPLICATE = "SKIPPED_DUPLICATE"
    SKIPPED_NO_BACKEND = "SKIPPED_NO_BACKEND"


class DeployEnvironment(str, Enum):
    """Deployment environment type."""
    DEVELOPMENT = "DEVELOPMENT"
    INTEGRATION = "INTEGRATION"
    STAGING = "STAGING"
    PRODUCTION = "PRODUCTION"


class DeployStatus(str, Enum):
    """Deployment result status."""
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    ROLLBACK = "ROLLBACK"


# ── Input Schemas ────────────────────────────────────────────────


class DeployWebhookPayload(BaseModel):
    """
    CI/CD deployment webhook payload.
    Received at POST /api/v1/webhook/deploy-success.
    """
    event_id: str = Field(..., description="Unique event ID from CI/CD", examples=["evt_ci_987654321"])
    repository: str = Field(..., description="Repository identifier", examples=["company/core-payment-api"])
    commit_hash: str = Field(..., description="Git commit hash", examples=["a1b2c3d4e5f6"])
    author: str = Field(..., description="Commit author email", examples=["dev_kim@company.com"])
    message: str = Field(..., description="Commit message", examples=["feat(payment): 결제 승인 로직에 예외 처리 추가 (#PAY-1024)"])
    changed_files: List[ChangedFile] = Field(..., description="List of changed files")
    deploy_environment: DeployEnvironment = Field(..., description="Deployment environment")
    deploy_status: DeployStatus = Field(..., description="Deployment result")
    timestamp: datetime = Field(default_factory=datetime.utcnow, description="Event timestamp")


# ── Response Schemas ─────────────────────────────────────────────


class WebhookResponse(BaseModel):
    """Response returned immediately after webhook receipt (202)."""
    event_id: str
    status: str = "accepted"
    message: str = "Event received and queued for processing"


class EventStatusResponse(BaseModel):
    """Event processing status for monitoring."""
    event_id: str
    status: EventStatus
    repository: Optional[str] = None
    commit_hash: Optional[str] = None
    jira_ticket: Optional[str] = None
    job_id: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class HealthResponse(BaseModel):
    """Health check response."""
    status: str = "ok"
    version: str = "1.0.0"
    queue_size: int = 0
    test_gen_agent_reachable: bool = False


# ── Internal DTOs ────────────────────────────────────────────────


class JiraContext(BaseModel):
    """Context fetched from Jira for a ticket."""
    ticket_key: str = Field(..., description="Jira ticket key", examples=["PAY-1024"])
    title: str = ""
    description: str = ""
    acceptance_criteria: str = ""
    status: str = ""


class GitDiffContext(BaseModel):
    """Diff information for a single file."""
    file_path: str
    diff_content: str = ""
    additions: int = 0
    deletions: int = 0


class KnowledgeDocument(BaseModel):
    """Document to be stored in the Vector DB (sdlc_knowledge_base)."""
    doc_id: str = Field(..., description="Unique document ID")
    doc_type: str = Field(default="REQUIREMENT_AND_CODE")
    content: str = Field(..., description="Merged text content")
    metadata: dict = Field(default_factory=dict)
