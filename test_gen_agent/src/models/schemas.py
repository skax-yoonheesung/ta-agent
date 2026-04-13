"""
Pydantic schemas for API request/response and internal data transfer.
Matches the input/output data models defined in the spec.

Common schemas (ChangeType, ChangedFile, JobPayload) are imported
from shared.schemas for cross-module consistency.
"""

import sys
import os

# Ensure shared module is importable
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field

# ── Re-export from shared (backward-compatible) ─────────────────
from shared.schemas import ChangeType, ChangedFile, JobPayload  # noqa: F401


# ── Module-specific Enums ────────────────────────────────────────


class JobStatus(str, Enum):
    """Processing status of a job."""
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ExecutionStatus(str, Enum):
    """Test execution result status."""
    SUCCESS = "SUCCESS"
    COMPILE_ERROR = "COMPILE_ERROR"
    TEST_FAILURE = "TEST_FAILURE"
    TIMEOUT = "TIMEOUT"
    SECURITY_VIOLATION = "SECURITY_VIOLATION"
    FAIL = "FAIL"


class SuggestionStatus(str, Enum):
    """Status of a test suggestion for Module E polling."""
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    APPLIED = "APPLIED"


# ── Output Schemas ───────────────────────────────────────────────


class CoverageMetrics(BaseModel):
    """JaCoCo coverage metrics."""
    line_coverage: float = Field(0.0, ge=0.0, le=100.0)
    branch_coverage: float = Field(0.0, ge=0.0, le=100.0)


class TestSuggestionResponse(BaseModel):
    """
    Output data matching the test_suggestions schema in the spec.
    Used for API responses and DB storage.
    """
    suggestion_id: str = Field(..., description="Unique suggestion identifier")
    job_id: str
    author: str
    target_class: str = Field(..., description="Fully qualified Java class name")
    generated_test_code: str = Field(..., description="Generated JUnit5 test source code")
    test_framework: str = Field(default="JUnit5")
    execution_status: ExecutionStatus
    coverage_metrics: CoverageMetrics = Field(default_factory=CoverageMetrics)
    suggestion_status: SuggestionStatus = Field(default=SuggestionStatus.PENDING)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class JobStatusResponse(BaseModel):
    """Job status API response."""
    job_id: str
    status: JobStatus
    total_files: int = 0
    processed_files: int = 0
    suggestions_count: int = 0
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class SuggestionUpdateRequest(BaseModel):
    """Request to update a suggestion's status."""
    status: SuggestionStatus


class HealthResponse(BaseModel):
    """Health check response."""
    status: str = "ok"
    version: str = "1.0.0"
    queue_size: int = 0
    docker_available: bool = False


# ── Internal DTOs ────────────────────────────────────────────────


class MethodInfo(BaseModel):
    """Information about a Java method extracted from AST."""
    name: str
    return_type: str = "void"
    parameters: List[str] = Field(default_factory=list)
    modifiers: List[str] = Field(default_factory=list)
    body_source: str = ""
    has_branching: bool = False
    has_external_calls: bool = False
    has_complex_logic: bool = False
    line_number: Optional[int] = None


class DependencyInfo(BaseModel):
    """Dependency information for a Java class."""
    class_name: str
    interface_name: Optional[str] = None
    injection_type: str = ""  # "constructor", "field", "setter"
    methods: List[str] = Field(default_factory=list)


class AnalysisResult(BaseModel):
    """Result of AST analysis for a Java source file."""
    file_path: str
    package_name: str = ""
    class_name: str = ""
    fully_qualified_name: str = ""
    target_methods: List[MethodInfo] = Field(default_factory=list)
    dependencies: List[DependencyInfo] = Field(default_factory=list)
    source_code: str = ""


class TestGenerationContext(BaseModel):
    """Context assembled for LLM test generation."""
    target_class: str
    target_methods: List[MethodInfo]
    dependencies: List[DependencyInfo]
    source_code: str
    jira_requirements: List[str] = Field(default_factory=list)
    existing_test_patterns: List[str] = Field(default_factory=list)
