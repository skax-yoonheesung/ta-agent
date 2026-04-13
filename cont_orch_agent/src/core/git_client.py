"""
Git API Client abstraction.
Provides mock and HTTP implementations for fetching code diffs.
Implements Step 2 of the spec (Git portion).
"""

import logging
from abc import ABC, abstractmethod
from typing import List, Optional

import httpx

from config.settings import settings
from src.models.schemas import GitDiffContext

logger = logging.getLogger(__name__)


# ── Abstract Base ────────────────────────────────────────────────


class BaseGitClient(ABC):
    """Abstract interface for Git diff fetching."""

    @abstractmethod
    async def fetch_diff(
        self, repository: str, commit_hash: str
    ) -> List[GitDiffContext]:
        """
        Fetch code diff for a specific commit.

        Args:
            repository: Repository identifier (e.g., "company/core-payment-api")
            commit_hash: Git commit hash

        Returns:
            List of GitDiffContext for each changed file
        """
        ...


# ── Mock Implementation ──────────────────────────────────────────


class MockGitClient(BaseGitClient):
    """
    Mock Git client that returns sample diff data.
    Used when no Git server is configured.
    """

    async def fetch_diff(
        self, repository: str, commit_hash: str
    ) -> List[GitDiffContext]:
        logger.info(f"[MockGit] Fetching diff for {repository}@{commit_hash}")

        return [
            GitDiffContext(
                file_path="src/main/java/com/api/payment/PaymentService.java",
                diff_content=(
                    "@@ -45,6 +45,15 @@ public class PaymentService {\n"
                    "+    public PaymentResult processPayment(PaymentRequest request) {\n"
                    "+        if (request == null) {\n"
                    "+            throw new IllegalArgumentException(\"Payment request cannot be null\");\n"
                    "+        }\n"
                    "+        try {\n"
                    "+            PGResponse pgResponse = externalPGClient.authorize(request);\n"
                    "+            if (pgResponse.isTimeout()) {\n"
                    "+                throw new PaymentFailedException(\"PG timeout\");\n"
                    "+            }\n"
                    "+        } catch (PGTimeoutException e) {\n"
                    "+            throw new PaymentFailedException(e.getMessage(), e);\n"
                    "+        }\n"
                ),
                additions=12,
                deletions=0,
            ),
        ]


# ── HTTP Implementation ──────────────────────────────────────────


class HTTPGitClient(BaseGitClient):
    """
    HTTP-based Git client for Bitbucket/GitLab REST API.
    Implements exponential backoff retry per spec.
    """

    def __init__(self, base_url: str, api_token: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        headers = {"Accept": "application/json"}
        if api_token:
            headers["Authorization"] = f"Bearer {api_token}"
        self.client = httpx.AsyncClient(timeout=15.0, headers=headers)

    async def fetch_diff(
        self, repository: str, commit_hash: str
    ) -> List[GitDiffContext]:
        """Fetch diff via Git server API with exponential backoff retry."""
        import asyncio

        # Bitbucket-style API: /rest/api/1.0/projects/{project}/repos/{repo}/commits/{hash}/diff
        # GitLab-style API: /api/v4/projects/{id}/repository/commits/{sha}/diff
        url = f"{self.base_url}/repos/{repository}/commits/{commit_hash}/diff"

        for attempt in range(settings.git_max_retries):
            try:
                response = await self.client.get(url)
                response.raise_for_status()
                data = response.json()

                return self._parse_diff_response(data)

            except httpx.HTTPStatusError as e:
                if e.response.status_code >= 500:
                    wait = 2 ** attempt
                    logger.warning(
                        f"Git API 5xx error (attempt {attempt + 1}/{settings.git_max_retries}), "
                        f"retrying in {wait}s"
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error(f"Git API error: {e}")
                    return []
            except Exception as e:
                wait = 2 ** attempt
                logger.warning(
                    f"Git API error (attempt {attempt + 1}/{settings.git_max_retries}), "
                    f"retrying in {wait}s: {e}"
                )
                await asyncio.sleep(wait)

        logger.error(f"Git API failed after {settings.git_max_retries} retries")
        return []

    def _parse_diff_response(self, data) -> List[GitDiffContext]:
        """Parse Git API diff response into GitDiffContext objects."""
        diffs = []

        if isinstance(data, list):
            # GitLab-style response
            for item in data:
                diffs.append(
                    GitDiffContext(
                        file_path=item.get("new_path", item.get("old_path", "")),
                        diff_content=item.get("diff", ""),
                        additions=item.get("additions", 0) if "additions" in item else 0,
                        deletions=item.get("deletions", 0) if "deletions" in item else 0,
                    )
                )
        elif isinstance(data, dict) and "diffs" in data:
            # Bitbucket-style response
            for item in data.get("diffs", []):
                dest = item.get("destination", {})
                diffs.append(
                    GitDiffContext(
                        file_path=dest.get("toString", ""),
                        diff_content=str(item.get("hunks", "")),
                    )
                )

        return diffs

    async def close(self):
        await self.client.aclose()


# ── Factory ──────────────────────────────────────────────────────


def create_git_client() -> BaseGitClient:
    """Create Git client based on configuration."""
    if settings.git_provider == "http" and settings.git_base_url:
        logger.info(f"Using HTTP Git client: {settings.git_base_url}")
        return HTTPGitClient(
            base_url=settings.git_base_url,
            api_token=settings.git_api_token,
        )
    else:
        logger.info("Using Mock Git client")
        return MockGitClient()
