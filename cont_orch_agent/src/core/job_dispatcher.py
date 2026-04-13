"""
Job Dispatcher - triggers test_gen_agent (Module B) via HTTP POST.
Implements Step 4 of the spec (job orchestration).
Replaces MQ publish with direct HTTP call to test_gen_agent.
"""

import logging
from typing import Optional

import httpx
from ulid import ULID

from config.settings import settings
from shared.schemas import ChangedFile, JobPayload, has_backend_files
from src.models.schemas import DeployWebhookPayload

logger = logging.getLogger(__name__)


class JobDispatcher:
    """
    Dispatches test generation jobs to test_gen_agent (Module B).
    Uses HTTP POST instead of MQ publish per architecture decision.
    """

    def __init__(self, base_url: Optional[str] = None):
        self.base_url = (base_url or settings.test_gen_agent_url).rstrip("/")
        self.client = httpx.AsyncClient(
            timeout=settings.test_gen_agent_timeout,
        )

    async def dispatch(
        self,
        payload: DeployWebhookPayload,
        jira_ticket: Optional[str] = None,
    ) -> Optional[str]:
        """
        Dispatch a test generation job to test_gen_agent.

        Args:
            payload: The original webhook payload
            jira_ticket: Extracted Jira ticket key

        Returns:
            job_id if dispatched successfully, None if skipped or failed
        """
        # Step 4.1: Check if backend files are present
        if not has_backend_files(payload.changed_files):
            logger.info(
                f"No backend source files in commit {payload.commit_hash}. "
                "Skipping test generation."
            )
            return None

        # Step 4.2: Generate job_id
        job_id = f"job_be_{ULID()}"

        # Step 4.3: Build job payload (matches test_gen_agent's JobPayload schema)
        job_payload = JobPayload(
            job_id=job_id,
            commit_hash=payload.commit_hash,
            author=payload.author,
            changed_files=payload.changed_files,
            jira_ticket=jira_ticket,
        )

        # Step 4.4: POST to test_gen_agent
        url = f"{self.base_url}/api/v1/jobs"

        try:
            response = await self.client.post(
                url,
                json=job_payload.model_dump(),
            )

            if response.status_code in (200, 201, 202):
                logger.info(
                    f"Job {job_id} dispatched to test_gen_agent "
                    f"({response.status_code})"
                )
                return job_id
            elif response.status_code == 409:
                logger.warning(f"Job already exists in test_gen_agent: {job_id}")
                return job_id
            else:
                logger.error(
                    f"test_gen_agent rejected job {job_id}: "
                    f"{response.status_code} {response.text}"
                )
                return None

        except httpx.ConnectError:
            logger.error(
                f"Cannot connect to test_gen_agent at {self.base_url}. "
                "Is it running?"
            )
            return None
        except httpx.TimeoutException:
            logger.error(f"Timeout connecting to test_gen_agent at {self.base_url}")
            return None
        except Exception as e:
            logger.error(f"Failed to dispatch job {job_id}: {e}")
            return None

    async def check_health(self) -> bool:
        """Check if test_gen_agent is reachable."""
        try:
            response = await self.client.get(
                f"{self.base_url}/api/v1/health",
                timeout=5.0,
            )
            return response.status_code == 200
        except Exception:
            return False

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()
