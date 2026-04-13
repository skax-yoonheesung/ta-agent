"""
Tests for Context Collector - pipeline orchestration.
"""

import pytest
from unittest.mock import AsyncMock, patch

from src.core.context_collector import ContextCollector
from src.core.jira_client import MockJiraClient
from src.core.git_client import MockGitClient
from src.models.schemas import (
    ChangedFile,
    ChangeType,
    DeployEnvironment,
    DeployStatus,
    DeployWebhookPayload,
)


@pytest.fixture
def sample_payload():
    """Create a sample webhook payload."""
    return DeployWebhookPayload(
        event_id="evt_test_001",
        repository="company/core-payment-api",
        commit_hash="a1b2c3d4e5f6",
        author="dev_kim@company.com",
        message="feat(payment): 결제 승인 로직에 예외 처리 추가 (#PAY-1024)",
        changed_files=[
            ChangedFile(
                file_path="src/main/java/com/api/payment/PaymentService.java",
                change_type=ChangeType.MODIFIED,
            ),
        ],
        deploy_environment=DeployEnvironment.INTEGRATION,
        deploy_status=DeployStatus.SUCCESS,
    )


@pytest.fixture
def payload_no_ticket():
    """Payload without Jira ticket in message."""
    return DeployWebhookPayload(
        event_id="evt_test_002",
        repository="company/core-api",
        commit_hash="d4e5f6g7h8",
        author="dev@company.com",
        message="chore: update dependencies",
        changed_files=[
            ChangedFile(
                file_path="src/main/java/com/api/Config.java",
                change_type=ChangeType.MODIFIED,
            ),
        ],
        deploy_environment=DeployEnvironment.INTEGRATION,
        deploy_status=DeployStatus.SUCCESS,
    )


@pytest.fixture
def collector(tmp_path):
    """Create a ContextCollector with mock clients and temp ChromaDB."""
    from shared.rag_service import RAGService

    rag = RAGService(
        persist_dir=str(tmp_path / "chromadb"),
        collection_name="test_knowledge_base",
    )
    return ContextCollector(
        jira_client=MockJiraClient(),
        git_client=MockGitClient(),
        rag_service=rag,
    )


class TestContextCollector:
    """Tests for the context collection pipeline."""

    @pytest.mark.asyncio
    async def test_collect_with_jira_ticket(self, collector, sample_payload):
        """Should extract Jira ticket, fetch context, and embed."""
        jira_ticket, documents = await collector.collect_and_embed(sample_payload)

        assert jira_ticket == "PAY-1024"
        assert len(documents) > 0
        assert "PAY-1024" in documents[0].doc_id

    @pytest.mark.asyncio
    async def test_collect_content_includes_jira(self, collector, sample_payload):
        """Embedded content should include Jira information."""
        jira_ticket, documents = await collector.collect_and_embed(sample_payload)

        content = documents[0].content
        assert "[Jira Title]" in content
        assert "타임아웃" in content

    @pytest.mark.asyncio
    async def test_collect_content_includes_diff(self, collector, sample_payload):
        """Embedded content should include Git diff."""
        jira_ticket, documents = await collector.collect_and_embed(sample_payload)

        content = documents[0].content
        assert "[Code Diff" in content

    @pytest.mark.asyncio
    async def test_collect_without_jira_ticket(self, collector, payload_no_ticket):
        """Should proceed with 'Context Missing' when no Jira ticket found."""
        jira_ticket, documents = await collector.collect_and_embed(payload_no_ticket)

        assert jira_ticket is None
        assert len(documents) > 0
        assert "Context Missing" in documents[0].content

    @pytest.mark.asyncio
    async def test_metadata_includes_commit_info(self, collector, sample_payload):
        """Document metadata should include commit information."""
        jira_ticket, documents = await collector.collect_and_embed(sample_payload)

        meta = documents[0].metadata
        assert meta["repository"] == "company/core-payment-api"
        assert meta["author"] == "dev_kim@company.com"
        assert meta["commit_hash"] == "a1b2c3d4e5f6"
        assert meta["jira_ticket"] == "PAY-1024"

    @pytest.mark.asyncio
    async def test_chromadb_embedding(self, collector, sample_payload):
        """Should actually store documents in ChromaDB."""
        await collector.collect_and_embed(sample_payload)

        count = collector.rag_service.get_count()
        assert count > 0

    @pytest.mark.asyncio
    async def test_jira_failure_graceful(self, collector, sample_payload):
        """Should continue pipeline even if Jira client raises an error."""
        collector.jira_client.fetch_ticket = AsyncMock(
            side_effect=Exception("Jira API down")
        )

        jira_ticket, documents = await collector.collect_and_embed(sample_payload)

        # Should still have documents (with Context Missing)
        assert len(documents) > 0
        assert "Context Missing" in documents[0].content
