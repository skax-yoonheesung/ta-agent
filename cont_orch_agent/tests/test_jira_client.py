"""
Tests for Jira Client - ticket extraction and mock client behavior.
"""

import pytest

from src.core.jira_client import MockJiraClient, extract_jira_tickets


class TestExtractJiraTickets:
    """Tests for regex-based Jira ticket extraction from commit messages."""

    def test_extract_hash_prefix(self):
        """Should extract ticket with # prefix."""
        tickets = extract_jira_tickets("feat(payment): 결제 로직 추가 (#PAY-1024)")
        assert tickets == ["PAY-1024"]

    def test_extract_without_hash(self):
        """Should extract ticket without # prefix."""
        tickets = extract_jira_tickets("PAY-1024 결제 로직 추가")
        assert tickets == ["PAY-1024"]

    def test_extract_multiple_tickets(self):
        """Should extract multiple unique tickets."""
        tickets = extract_jira_tickets("fix: #PAY-1024 #AUTH-512 관련 수정")
        assert "PAY-1024" in tickets
        assert "AUTH-512" in tickets
        assert len(tickets) == 2

    def test_deduplicate_tickets(self):
        """Should deduplicate repeated ticket references."""
        tickets = extract_jira_tickets("#PAY-1024 duplicate #PAY-1024")
        assert tickets == ["PAY-1024"]

    def test_no_ticket_found(self):
        """Should return empty list when no ticket pattern found."""
        tickets = extract_jira_tickets("chore: update dependencies")
        assert tickets == []

    def test_complex_commit_message(self):
        """Should extract from a realistic commit message."""
        msg = "feat(payment): 결제 승인 로직에 예외 처리 추가 (#PAY-1024)"
        tickets = extract_jira_tickets(msg)
        assert tickets == ["PAY-1024"]

    def test_various_project_keys(self):
        """Should handle various Jira project key formats."""
        tickets = extract_jira_tickets("#FEAT-1 #AB12-99 PROJ-12345")
        assert "FEAT-1" in tickets
        assert "AB12-99" in tickets
        assert "PROJ-12345" in tickets


class TestMockJiraClient:
    """Tests for the Mock Jira client."""

    @pytest.mark.asyncio
    async def test_known_ticket(self):
        """Should return pre-defined data for known tickets."""
        client = MockJiraClient()
        context = await client.fetch_ticket("PAY-1024")

        assert context is not None
        assert context.ticket_key == "PAY-1024"
        assert "타임아웃" in context.title
        assert len(context.acceptance_criteria) > 0

    @pytest.mark.asyncio
    async def test_unknown_ticket(self):
        """Should return generic mock data for unknown tickets."""
        client = MockJiraClient()
        context = await client.fetch_ticket("UNKNOWN-999")

        assert context is not None
        assert context.ticket_key == "UNKNOWN-999"
        assert "[Mock]" in context.title
