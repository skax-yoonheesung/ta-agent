"""
FastAPI Application Entry Point.
Configures the app, lifespan events, and includes all routers.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.settings import settings

# Configure logging
logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan handler.
    - Startup: Initialize DB, start job processor workers
    - Shutdown: Gracefully stop workers
    """
    # ── Startup ──────────────────────────────────────────────
    logger.info("🚀 Starting Test Gen Agent...")

    # Ensure data directory exists
    data_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
    os.makedirs(data_dir, exist_ok=True)

    # Initialize database
    from src.models.database import init_db
    await init_db()
    logger.info("✅ Database initialized")

    # Start job processor
    from src.workers.job_processor import get_job_processor
    processor = get_job_processor()
    await processor.start()
    logger.info(f"✅ Job processor started ({settings.worker_concurrency} workers)")

    logger.info("🟢 Test Gen Agent is ready")

    yield  # Application runs here

    # ── Shutdown ─────────────────────────────────────────────
    logger.info("🔴 Shutting down Test Gen Agent...")

    await processor.stop()
    logger.info("✅ Job processor stopped")

    logger.info("👋 Test Gen Agent shutdown complete")


# ── App Configuration ────────────────────────────────────────────

app = FastAPI(
    title="Test Gen Agent (Module B)",
    description=(
        "지능형 백엔드 단위 테스트 자동 생성 에이전트.\n\n"
        "Java/Spring 코드의 커밋을 분석하여 JUnit5 + Mockito 기반 "
        "단위 테스트를 자동 생성하고, 샌드박스에서 검증합니다.\n\n"
        "**주요 기능:**\n"
        "- AST 기반 핵심 비즈니스 로직 식별\n"
        "- LLM 기반 JUnit5 테스트 코드 생성\n"
        "- Docker 샌드박스 컴파일 & 실행 검증\n"
        "- JaCoCo 커버리지 측정\n"
        "- Module E (IDE) 폴링 지원"
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
from src.api.routes import router
app.include_router(router)


# ── Root Endpoint ────────────────────────────────────────────────

@app.get("/", tags=["Root"])
async def root():
    """Root endpoint with service information."""
    return {
        "service": settings.app_name,
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/v1/health",
    }
