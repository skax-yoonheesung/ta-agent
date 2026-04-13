"""
Tests for Webhook API - endpoint behavior, idempotency, and validation.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from fastapi.testclient import TestClient


@pytest.fixture
def sample_webhook_body():
    """Valid webhook request body."""
    return {
        "event_id": "evt_test_api_001",
        "repository": "company/core-payment-api",
        "commit_hash": "abc123def456",
        "author": "dev_kim@company.com",
        "message": "feat(payment): 결제 승인 로직에 예외 처리 추가 (#PAY-1024)",
        "changed_files": [
            {
                "file_path": "src/main/java/com/api/payment/PaymentService.java",
                "change_type": "MODIFIED",
            }
        ],
        "deploy_environment": "INTEGRATION",
        "deploy_status": "SUCCESS",
        "timestamp": "2026-04-10T09:55:00Z",
    }


class TestWebhookAPI:
    """Tests for the webhook API endpoint."""

    @pytest.mark.asyncio
    async def test_webhook_returns_202(self, sample_webhook_body):
        """Should return 202 Accepted for valid webhooks."""
        import src.workers.event_processor as ep_module

        mock_proc = MagicMock()
        mock_proc.enqueue = AsyncMock(return_value=True)
        original_proc = ep_module._event_processor
        ep_module._event_processor = mock_proc

        try:
            with patch("src.api.routes.event_repo") as mock_repo:
                mock_repo.check_duplicate = AsyncMock(return_value=False)
                mock_repo.create_event = AsyncMock()

                from src.main import app
                client = TestClient(app, raise_server_exceptions=False)

                response = client.post(
                    "/api/v1/webhook/deploy-success",
                    json=sample_webhook_body,
                )

                assert response.status_code == 202
                data = response.json()
                assert data["event_id"] == "evt_test_api_001"
                assert data["status"] == "accepted"
        finally:
            ep_module._event_processor = original_proc

    @pytest.mark.asyncio
    async def test_webhook_validates_payload(self):
        """Should return 422 for invalid payload."""
        from src.main import app
        client = TestClient(app, raise_server_exceptions=False)

        response = client.post(
            "/api/v1/webhook/deploy-success",
            json={"invalid": "payload"},
        )

        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_health_endpoint(self):
        """Should return health status."""
        from src.main import app
        client = TestClient(app, raise_server_exceptions=False)

        response = client.get("/api/v1/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "version" in data


class TestIdempotency:
    """Tests for webhook idempotency (duplicate detection)."""

    @pytest.mark.asyncio
    async def test_duplicate_event_skipped(self, sample_webhook_body):
        """Duplicate event_id should return 'skipped' status."""
        with patch("src.api.routes.event_repo") as mock_repo:
            mock_repo.check_duplicate = AsyncMock(return_value=True)

            from src.main import app
            client = TestClient(app, raise_server_exceptions=False)

            response = client.post(
                "/api/v1/webhook/deploy-success",
                json=sample_webhook_body,
            )

            assert response.status_code == 202
            data = response.json()
            assert data["status"] == "skipped"
            assert "Duplicate" in data["message"]

            # Should NOT create event or enqueue
            mock_repo.create_event.assert_not_called()

    @pytest.mark.asyncio
    async def test_new_event_accepted(self, sample_webhook_body):
        """New event_id should be accepted and queued."""
        import src.workers.event_processor as ep_module

        mock_proc = MagicMock()
        mock_proc.enqueue = AsyncMock(return_value=True)
        original_proc = ep_module._event_processor
        ep_module._event_processor = mock_proc

        try:
            with patch("src.api.routes.event_repo") as mock_repo:
                mock_repo.check_duplicate = AsyncMock(return_value=False)
                mock_repo.create_event = AsyncMock()

                from src.main import app
                client = TestClient(app, raise_server_exceptions=False)

                response = client.post(
                    "/api/v1/webhook/deploy-success",
                    json=sample_webhook_body,
                )

                assert response.status_code == 202
                data = response.json()
                assert data["status"] == "accepted"

                mock_repo.create_event.assert_called_once()
        finally:
            ep_module._event_processor = original_proc
