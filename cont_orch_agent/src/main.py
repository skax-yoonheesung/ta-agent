"""
FastAPI application for Context Collector & Orchestrator (Module A).
Entry point: uvicorn src.main:app --port 8001
"""

import logging
import sys
import os
from contextlib import asynccontextmanager

# Ensure shared module is importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.settings import settings

# Configure structured logging
logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle: startup and shutdown."""

    # ── Startup ──────────────────────────────────────────────────
    logger.info("🚀 Starting Context Collector & Orchestrator...")

    # Initialize database
    from src.models.database import init_db
    await init_db()
    logger.info("✅ Database initialized")

    # Start event processor (background worker)
    from src.workers.event_processor import EventProcessor
    import src.workers.event_processor as ep_module

    processor = EventProcessor(
        max_queue_size=settings.queue_max_size,
        worker_count=settings.worker_concurrency,
    )
    await processor.start()
    ep_module._event_processor = processor
    logger.info(f"✅ Event processor started ({settings.worker_concurrency} workers)")

    logger.info("🟢 Context Collector & Orchestrator is ready")

    yield

    # ── Shutdown ─────────────────────────────────────────────────
    logger.info("🔴 Shutting down Context Collector & Orchestrator...")

    await processor.stop()
    logger.info("✅ Event processor stopped")


# ── App ──────────────────────────────────────────────────────────

app = FastAPI(
    title="Context Collector & Orchestrator (Module A)",
    description=(
        "CI/CD 배포 성공 이벤트를 수신하여 Jira 컨텍스트 수집, "
        "Git Diff 조회, ChromaDB 임베딩, test_gen_agent 트리거를 수행합니다."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routes
from src.api.routes import router
app.include_router(router)
