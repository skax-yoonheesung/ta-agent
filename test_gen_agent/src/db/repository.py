"""
Database repository layer for CRUD operations.
Abstracts all database interactions for jobs and test suggestions.
"""

import json
import logging
from datetime import datetime
from typing import List, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.database import JobORM, TestSuggestionORM, async_session_factory
from src.models.schemas import (
    CoverageMetrics,
    ExecutionStatus,
    JobPayload,
    JobStatus,
    JobStatusResponse,
    SuggestionStatus,
    TestSuggestionResponse,
)

logger = logging.getLogger(__name__)


class JobRepository:
    """Handles all job-related database operations."""

    async def create_job(self, payload: JobPayload) -> JobORM:
        """Create a new job record from the incoming payload."""
        async with async_session_factory() as session:
            job = JobORM(
                job_id=payload.job_id,
                commit_hash=payload.commit_hash,
                author=payload.author,
                changed_files_json=json.dumps(
                    [f.model_dump() for f in payload.changed_files]
                ),
                jira_ticket=payload.jira_ticket,
                status=JobStatus.QUEUED.value,
                total_files=len(payload.changed_files),
            )
            session.add(job)
            await session.commit()
            await session.refresh(job)
            logger.info(f"Created job record: {payload.job_id}")
            return job

    async def get_job(self, job_id: str) -> Optional[JobORM]:
        """Retrieve a job by its ID."""
        async with async_session_factory() as session:
            result = await session.execute(
                select(JobORM).where(JobORM.job_id == job_id)
            )
            return result.scalar_one_or_none()

    async def update_job_status(
        self,
        job_id: str,
        status: JobStatus,
        error_message: Optional[str] = None,
        processed_files: Optional[int] = None,
        suggestions_count: Optional[int] = None,
    ) -> None:
        """Update the status of a job."""
        async with async_session_factory() as session:
            values = {
                "status": status.value,
                "updated_at": datetime.utcnow(),
            }
            if error_message is not None:
                values["error_message"] = error_message
            if processed_files is not None:
                values["processed_files"] = processed_files
            if suggestions_count is not None:
                values["suggestions_count"] = suggestions_count

            await session.execute(
                update(JobORM).where(JobORM.job_id == job_id).values(**values)
            )
            await session.commit()
            logger.info(f"Updated job {job_id} status to {status.value}")

    async def get_job_status(self, job_id: str) -> Optional[JobStatusResponse]:
        """Get job status as an API response."""
        job = await self.get_job(job_id)
        if not job:
            return None
        return JobStatusResponse(
            job_id=job.job_id,
            status=JobStatus(job.status),
            total_files=job.total_files,
            processed_files=job.processed_files,
            suggestions_count=job.suggestions_count,
            error_message=job.error_message,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )

    async def get_queued_jobs(self) -> List[JobORM]:
        """Retrieve all jobs in QUEUED or PROCESSING state (for recovery)."""
        async with async_session_factory() as session:
            result = await session.execute(
                select(JobORM).where(
                    JobORM.status.in_([JobStatus.QUEUED.value, JobStatus.PROCESSING.value])
                )
            )
            return list(result.scalars().all())


class SuggestionRepository:
    """Handles all test suggestion database operations."""

    async def save_suggestion(
        self,
        suggestion_id: str,
        job_id: str,
        author: str,
        target_class: str,
        generated_test_code: str,
        execution_status: ExecutionStatus,
        line_coverage: float = 0.0,
        branch_coverage: float = 0.0,
    ) -> TestSuggestionORM:
        """Save a new test suggestion to the database."""
        async with async_session_factory() as session:
            suggestion = TestSuggestionORM(
                suggestion_id=suggestion_id,
                job_id=job_id,
                author=author,
                target_class=target_class,
                generated_test_code=generated_test_code,
                execution_status=execution_status.value,
                line_coverage=line_coverage,
                branch_coverage=branch_coverage,
                suggestion_status=SuggestionStatus.PENDING.value,
            )
            session.add(suggestion)
            await session.commit()
            await session.refresh(suggestion)
            logger.info(
                f"Saved suggestion {suggestion_id} for {target_class} "
                f"[{execution_status.value}]"
            )
            return suggestion

    async def get_suggestion(self, suggestion_id: str) -> Optional[TestSuggestionResponse]:
        """Retrieve a single suggestion by ID."""
        async with async_session_factory() as session:
            result = await session.execute(
                select(TestSuggestionORM).where(
                    TestSuggestionORM.suggestion_id == suggestion_id
                )
            )
            orm = result.scalar_one_or_none()
            if not orm:
                return None
            return self._to_response(orm)

    async def get_suggestions(
        self,
        status: Optional[SuggestionStatus] = None,
        author: Optional[str] = None,
        job_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[TestSuggestionResponse]:
        """Retrieve suggestions with optional filters."""
        async with async_session_factory() as session:
            query = select(TestSuggestionORM)

            if status:
                query = query.where(TestSuggestionORM.suggestion_status == status.value)
            if author:
                query = query.where(TestSuggestionORM.author == author)
            if job_id:
                query = query.where(TestSuggestionORM.job_id == job_id)

            query = query.order_by(TestSuggestionORM.created_at.desc())
            query = query.limit(limit).offset(offset)

            result = await session.execute(query)
            return [self._to_response(orm) for orm in result.scalars().all()]

    async def update_suggestion_status(
        self, suggestion_id: str, status: SuggestionStatus
    ) -> bool:
        """Update the status of a suggestion (e.g., PENDING -> ACCEPTED)."""
        async with async_session_factory() as session:
            result = await session.execute(
                update(TestSuggestionORM)
                .where(TestSuggestionORM.suggestion_id == suggestion_id)
                .values(
                    suggestion_status=status.value,
                    updated_at=datetime.utcnow(),
                )
            )
            await session.commit()
            return result.rowcount > 0

    @staticmethod
    def _to_response(orm: TestSuggestionORM) -> TestSuggestionResponse:
        """Convert ORM model to API response schema."""
        return TestSuggestionResponse(
            suggestion_id=orm.suggestion_id,
            job_id=orm.job_id,
            author=orm.author,
            target_class=orm.target_class,
            generated_test_code=orm.generated_test_code,
            test_framework=orm.test_framework,
            execution_status=ExecutionStatus(orm.execution_status),
            coverage_metrics=CoverageMetrics(
                line_coverage=orm.line_coverage,
                branch_coverage=orm.branch_coverage,
            ),
            suggestion_status=SuggestionStatus(orm.suggestion_status),
            created_at=orm.created_at,
        )


# ── Singleton instances ──────────────────────────────────────────
job_repo = JobRepository()
suggestion_repo = SuggestionRepository()
