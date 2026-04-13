"""
Shared Pydantic schemas used across multiple modules.
Contains common data models for inter-module communication.
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


# ── Common Enums ─────────────────────────────────────────────────


class ChangeType(str, Enum):
    """Type of file change in a commit."""
    ADDED = "ADDED"
    MODIFIED = "MODIFIED"
    DELETED = "DELETED"
    RENAMED = "RENAMED"


# ── Common Schemas ───────────────────────────────────────────────


class ChangedFile(BaseModel):
    """A file changed in the commit. Used by both Module A and Module B."""
    file_path: str = Field(..., description="Relative path to the changed file")
    change_type: ChangeType = Field(..., description="Type of change")


class JobPayload(BaseModel):
    """
    Job payload for test generation.
    Produced by Module A (Orchestrator), consumed by Module B (Test Gen Agent).
    """
    job_id: str = Field(..., description="Unique job identifier", examples=["job_be_98765"])
    commit_hash: str = Field(..., description="Git commit hash", examples=["a1b2c3d4e5f6"])
    author: str = Field(..., description="Commit author email", examples=["dev_kim@company.com"])
    changed_files: List[ChangedFile] = Field(..., description="List of changed files")
    jira_ticket: Optional[str] = Field(None, description="Related Jira ticket", examples=["PAY-1024"])


# ── Backend file extensions ──────────────────────────────────────

BACKEND_EXTENSIONS = {".java", ".py", ".kt", ".scala", ".go", ".cs"}


def has_backend_files(changed_files: List[ChangedFile]) -> bool:
    """Check if any changed files are backend source files."""
    import os
    return any(
        os.path.splitext(f.file_path)[1] in BACKEND_EXTENSIONS
        for f in changed_files
        if f.change_type != ChangeType.DELETED
    )
