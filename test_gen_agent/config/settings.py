"""
Application settings using Pydantic BaseSettings.
Supports configuration via environment variables and .env files.
"""

from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Global application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="TA_",
        case_sensitive=False,
    )

    # ── Application ──────────────────────────────────────────────
    app_name: str = "Test Gen Agent"
    debug: bool = False

    # ── Database (SQLite) ────────────────────────────────────────
    database_url: str = f"sqlite+aiosqlite:///{BASE_DIR / 'data' / 'test_agent.db'}"

    # ── ChromaDB (RAG) ──────────────────────────────────────────
    chroma_persist_dir: str = str(BASE_DIR / "data" / "chromadb")
    chroma_collection_name: str = "jira_requirements"

    # ── LLM Configuration ────────────────────────────────────────
    llm_provider: str = "mock"  # "mock" | "http"
    llm_endpoint_url: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_model_name: str = "qwen-3.5"
    llm_max_retries: int = 2  # Self-correction retries for compilation errors
    llm_temperature: float = 0.2
    llm_max_tokens: int = 4096

    # ── Docker Sandbox ───────────────────────────────────────────
    sandbox_enabled: bool = True
    sandbox_image: str = "ta-agent-sandbox:latest"
    sandbox_timeout_seconds: int = 30
    sandbox_memory_limit: str = "512m"
    sandbox_cpu_limit: float = 1.0

    # ── Git Repository ───────────────────────────────────────────
    git_repo_path: Optional[str] = None  # Path to the Java project git repo

    # ── Worker Configuration ─────────────────────────────────────
    worker_concurrency: int = 2
    queue_max_size: int = 100

    # ── Coverage Thresholds ──────────────────────────────────────
    min_line_coverage: float = 60.0
    min_branch_coverage: float = 50.0


settings = Settings()
