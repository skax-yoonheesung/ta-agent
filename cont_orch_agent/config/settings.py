"""
Application settings for Context Collector & Orchestrator (Module A).
Supports configuration via environment variables with COA_ prefix.
"""

import sys
import os
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

# Ensure shared module is importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Module A application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="COA_",
        case_sensitive=False,
    )

    # ── Application ──────────────────────────────────────────────
    app_name: str = "Context Collector & Orchestrator"
    debug: bool = False

    # ── Database (SQLite) ────────────────────────────────────────
    database_url: str = f"sqlite+aiosqlite:///{BASE_DIR / 'data' / 'orchestrator.db'}"

    # ── ChromaDB (RAG - sdlc_knowledge_base) ─────────────────────
    chroma_persist_dir: str = str(BASE_DIR / "data" / "chromadb")
    chroma_collection_name: str = "sdlc_knowledge_base"

    # ── Jira API Configuration ───────────────────────────────────
    jira_provider: str = "mock"  # "mock" | "http"
    jira_base_url: Optional[str] = None  # e.g., "https://jira.company.com"
    jira_api_token: Optional[str] = None
    jira_username: Optional[str] = None
    jira_max_retries: int = 3

    # ── Git API Configuration ────────────────────────────────────
    git_provider: str = "mock"  # "mock" | "http"
    git_base_url: Optional[str] = None  # e.g., "https://bitbucket.company.com/rest/api/1.0"
    git_api_token: Optional[str] = None
    git_max_retries: int = 3

    # ── test_gen_agent (Module B) Connection ─────────────────────
    test_gen_agent_url: str = "http://localhost:8000"
    test_gen_agent_timeout: int = 30

    # ── Worker Configuration ─────────────────────────────────────
    worker_concurrency: int = 2
    queue_max_size: int = 100

    # ── Idempotency ──────────────────────────────────────────────
    idempotency_ttl_seconds: int = 3600  # 1 hour


settings = Settings()
