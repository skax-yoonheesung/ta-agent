"""
Jira API Client abstraction.
Provides mock and HTTP implementations for fetching ticket context.
Implements Step 2 of the spec (Jira portion).
"""

import logging
import re
from abc import ABC, abstractmethod
from typing import List, Optional

import httpx

from config.settings import settings
from src.models.schemas import JiraContext

logger = logging.getLogger(__name__)

# Regex for extracting Jira ticket keys from commit messages
JIRA_TICKET_PATTERN = re.compile(r"#?([A-Z][A-Z0-9]+-\d+)")


def extract_jira_tickets(message: str) -> List[str]:
    """
    Extract Jira ticket keys from a commit message.
    Matches patterns like #PAY-1024, PAY-1024, FEAT-123.

    Args:
        message: Commit message string

    Returns:
        List of unique ticket keys found
    """
    matches = JIRA_TICKET_PATTERN.findall(message)
    # Deduplicate while preserving order
    seen = set()
    unique = []
    for ticket in matches:
        if ticket not in seen:
            seen.add(ticket)
            unique.append(ticket)
    return unique


# ── Abstract Base ────────────────────────────────────────────────


class BaseJiraClient(ABC):
    """Abstract interface for Jira ticket fetching."""

    @abstractmethod
    async def fetch_ticket(self, ticket_key: str) -> Optional[JiraContext]:
        """
        Fetch ticket information from Jira.

        Args:
            ticket_key: Jira ticket key (e.g., "PAY-1024")

        Returns:
            JiraContext with ticket details, or None if not found
        """
        ...


# ── Mock Implementation ──────────────────────────────────────────


class MockJiraClient(BaseJiraClient):
    """
    Mock Jira client that returns sample ticket data.
    Used when no Jira server is configured.
    """

    # Pre-defined sample tickets for realistic demo behavior
    SAMPLE_TICKETS = {
        "PAY-1024": JiraContext(
            ticket_key="PAY-1024",
            title="결제 승인 타임아웃 예외 처리",
            description="외부 PG사 연동 시 타임아웃 상황에 대한 예외 처리를 추가합니다.",
            acceptance_criteria="결제 승인 시 외부 PG사 타임아웃이 발생하면 PaymentFailedException을 던져야 한다. "
                                "타임아웃 시간은 5초이며, 3회 재시도 후 최종 실패 처리한다.",
            status="In Progress",
        ),
        "AUTH-512": JiraContext(
            ticket_key="AUTH-512",
            title="JWT 토큰 갱신 로직 개선",
            description="Refresh Token 만료 시 자동 재로그인 유도 로직을 추가합니다.",
            acceptance_criteria="Refresh Token이 만료된 경우 401 응답과 함께 re-auth 필요 메시지를 반환해야 한다.",
            status="In Progress",
        ),
    }

    async def fetch_ticket(self, ticket_key: str) -> Optional[JiraContext]:
        logger.info(f"[MockJira] Fetching ticket: {ticket_key}")

        if ticket_key in self.SAMPLE_TICKETS:
            return self.SAMPLE_TICKETS[ticket_key]

        # Return a generic ticket for unknown keys
        return JiraContext(
            ticket_key=ticket_key,
            title=f"[Mock] Task {ticket_key}",
            description=f"Auto-generated mock description for {ticket_key}",
            acceptance_criteria=f"Acceptance criteria for {ticket_key}",
            status="Open",
        )


# ── HTTP Implementation ──────────────────────────────────────────


class HTTPJiraClient(BaseJiraClient):
    """
    HTTP-based Jira client for real Jira REST API.
    Implements exponential backoff retry (max 3 times) per spec.
    """

    def __init__(
        self,
        base_url: str,
        username: Optional[str] = None,
        api_token: Optional[str] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.AsyncClient(timeout=15.0)
        self._auth = None
        if username and api_token:
            self._auth = (username, api_token)

    async def fetch_ticket(self, ticket_key: str) -> Optional[JiraContext]:
        """Fetch ticket via Jira REST API with exponential backoff retry."""
        import asyncio

        url = f"{self.base_url}/rest/api/2/issue/{ticket_key}"
        headers = {"Accept": "application/json"}

        for attempt in range(settings.jira_max_retries):
            try:
                response = await self.client.get(
                    url, headers=headers, auth=self._auth
                )

                if response.status_code == 404:
                    logger.warning(f"Jira ticket {ticket_key} not found")
                    return None

                response.raise_for_status()
                data = response.json()

                fields = data.get("fields", {})
                return JiraContext(
                    ticket_key=ticket_key,
                    title=fields.get("summary", ""),
                    description=fields.get("description", "") or "",
                    acceptance_criteria=self._extract_acceptance_criteria(fields),
                    status=fields.get("status", {}).get("name", ""),
                )

            except httpx.HTTPStatusError as e:
                if e.response.status_code >= 500:
                    wait = 2 ** attempt
                    logger.warning(
                        f"Jira API 5xx error (attempt {attempt + 1}/{settings.jira_max_retries}), "
                        f"retrying in {wait}s: {e}"
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error(f"Jira API error: {e}")
                    return None
            except Exception as e:
                wait = 2 ** attempt
                logger.warning(
                    f"Jira API error (attempt {attempt + 1}/{settings.jira_max_retries}), "
                    f"retrying in {wait}s: {e}"
                )
                await asyncio.sleep(wait)

        logger.error(f"Jira API failed after {settings.jira_max_retries} retries for {ticket_key}")
        return None

    def _extract_acceptance_criteria(self, fields: dict) -> str:
        """Extract acceptance criteria from custom fields or description."""
        # Common Jira custom field names for AC
        for field_name in ["customfield_10200", "customfield_10201", "acceptance_criteria"]:
            if field_name in fields and fields[field_name]:
                return str(fields[field_name])
        return ""

    async def close(self):
        await self.client.aclose()


# ── Factory ──────────────────────────────────────────────────────


def create_jira_client() -> BaseJiraClient:
    """Create Jira client based on configuration."""
    if settings.jira_provider == "http" and settings.jira_base_url:
        logger.info(f"Using HTTP Jira client: {settings.jira_base_url}")
        return HTTPJiraClient(
            base_url=settings.jira_base_url,
            username=settings.jira_username,
            api_token=settings.jira_api_token,
        )
    else:
        logger.info("Using Mock Jira client")
        return MockJiraClient()
