"""
Integration tests for the Test Pipeline.
Tests the full pipeline flow with mocked LLM and sandbox.
"""

import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from src.core.llm_service import MockLLMService
from src.core.sandbox import SandboxResult
from src.core.test_pipeline import TestPipeline
from src.models.schemas import (
    ChangedFile,
    ChangeType,
    ExecutionStatus,
    JobPayload,
    JobStatus,
)


@pytest.fixture
def sample_payload():
    """Create a sample job payload."""
    return JobPayload(
        job_id="test_job_001",
        commit_hash="abc123",
        author="test@company.com",
        changed_files=[
            ChangedFile(
                file_path=os.path.join(
                    os.path.dirname(__file__),
                    "fixtures",
                    "PaymentService.java",
                ),
                change_type=ChangeType.MODIFIED,
            ),
        ],
        jira_ticket="PAY-1024",
    )


@pytest.fixture
def mock_llm():
    return MockLLMService()


@pytest.fixture
def pipeline(mock_llm):
    return TestPipeline(llm_service=mock_llm)


class TestTestPipeline:
    """Integration tests for the test generation pipeline."""

    @pytest.mark.asyncio
    async def test_process_file_generates_code(self, pipeline, sample_payload):
        """Should generate test code for a valid Java file."""
        # Mock the DB operations
        with patch("src.core.test_pipeline.job_repo") as mock_job_repo, \
             patch("src.core.test_pipeline.suggestion_repo") as mock_sugg_repo, \
             patch("src.core.test_pipeline.sandbox_manager") as mock_sandbox:

            mock_job_repo.update_job_status = AsyncMock()
            mock_sugg_repo.save_suggestion = AsyncMock()

            # Mock sandbox to return success
            mock_sandbox.execute_test = AsyncMock(
                return_value=SandboxResult(
                    success=True,
                    compile_success=True,
                    test_passed=True,
                    line_coverage=85.0,
                    branch_coverage=70.0,
                )
            )

            await pipeline.process_job(sample_payload)

            # Verify job was updated to PROCESSING then COMPLETED
            assert mock_job_repo.update_job_status.call_count >= 2

            # Verify suggestions were saved
            assert mock_sugg_repo.save_suggestion.called

    @pytest.mark.asyncio
    async def test_skips_deleted_files(self, pipeline):
        """Should skip deleted files."""
        payload = JobPayload(
            job_id="test_job_002",
            commit_hash="def456",
            author="test@company.com",
            changed_files=[
                ChangedFile(
                    file_path="src/main/java/Deleted.java",
                    change_type=ChangeType.DELETED,
                ),
            ],
        )

        with patch("src.core.test_pipeline.job_repo") as mock_job_repo, \
             patch("src.core.test_pipeline.suggestion_repo") as mock_sugg_repo:
            mock_job_repo.update_job_status = AsyncMock()
            mock_sugg_repo.save_suggestion = AsyncMock()

            await pipeline.process_job(payload)

            # No suggestions should be generated for deleted files
            assert not mock_sugg_repo.save_suggestion.called

    @pytest.mark.asyncio
    async def test_skips_non_java_files(self, pipeline):
        """Should skip non-Java files (e.g., .xml, .yaml)."""
        payload = JobPayload(
            job_id="test_job_003",
            commit_hash="ghi789",
            author="test@company.com",
            changed_files=[
                ChangedFile(
                    file_path="src/main/resources/application.yml",
                    change_type=ChangeType.MODIFIED,
                ),
            ],
        )

        with patch("src.core.test_pipeline.job_repo") as mock_job_repo, \
             patch("src.core.test_pipeline.suggestion_repo") as mock_sugg_repo:
            mock_job_repo.update_job_status = AsyncMock()
            mock_sugg_repo.save_suggestion = AsyncMock()

            await pipeline.process_job(payload)

            assert not mock_sugg_repo.save_suggestion.called


class TestMockLLMService:
    """Tests for MockLLMService template generation."""

    @pytest.mark.asyncio
    async def test_generates_junit5_code(self, mock_llm):
        """MockLLMService should generate valid JUnit5 test structure."""
        from src.models.schemas import (
            DependencyInfo,
            MethodInfo,
            TestGenerationContext,
        )

        context = TestGenerationContext(
            target_class="com.api.payment.PaymentService",
            target_methods=[
                MethodInfo(
                    name="processPayment",
                    return_type="PaymentResult",
                    parameters=["PaymentRequest request"],
                    has_branching=True,
                    has_external_calls=True,
                ),
            ],
            dependencies=[
                DependencyInfo(
                    class_name="ExternalPGClient",
                    injection_type="constructor",
                ),
                DependencyInfo(
                    class_name="PaymentRepository",
                    injection_type="constructor",
                ),
            ],
            source_code="public class PaymentService {}",
        )

        code = await mock_llm.generate_test(context)

        # Verify JUnit5/Mockito structure
        assert "@ExtendWith(MockitoExtension.class)" in code
        assert "@Mock" in code
        assert "@InjectMocks" in code
        assert "@Test" in code
        assert "PaymentServiceTest" in code

    @pytest.mark.asyncio
    async def test_generates_bdd_style(self, mock_llm):
        """Generated code should use BDD style comments."""
        from src.models.schemas import (
            MethodInfo,
            TestGenerationContext,
        )

        context = TestGenerationContext(
            target_class="com.test.Service",
            target_methods=[
                MethodInfo(name="doSomething", has_branching=True),
            ],
            dependencies=[],
            source_code="public class Service {}",
        )

        code = await mock_llm.generate_test(context)

        assert "// Given" in code
        assert "// When" in code
        assert "// Then" in code
