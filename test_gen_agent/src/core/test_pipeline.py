"""
Test Generation Pipeline Orchestrator.
Integrates all core components into a unified workflow (Steps 1-5 of spec).
"""

import logging
import os
import subprocess
from typing import Optional

from ulid import ULID

from config.settings import settings
from src.core.ast_analyzer import ast_analyzer
from src.core.dependency_analyzer import dependency_analyzer
from src.core.llm_service import BaseLLMService, create_llm_service
from src.core.rag_service import rag_service
from src.core.sandbox import SandboxResult, sandbox_manager
from src.core.security_scanner import SecurityViolationError, security_scanner
from src.db.repository import job_repo, suggestion_repo
from src.models.schemas import (
    AnalysisResult,
    ChangedFile,
    ExecutionStatus,
    JobPayload,
    JobStatus,
    TestGenerationContext,
)

logger = logging.getLogger(__name__)


class TestPipeline:
    """
    Orchestrates the full test generation pipeline:
    Step 1: AST Analysis & Filtering
    Step 2: Dependency Analysis & RAG Context
    Step 3: LLM Test Generation
    Step 4: Security Scan + Sandbox Verification
    Step 5: Result Storage & Cleanup
    """

    def __init__(self, llm_service: Optional[BaseLLMService] = None):
        self.llm_service = llm_service or create_llm_service()

    async def process_job(self, payload: JobPayload) -> None:
        """
        Process a complete job through the pipeline.

        Args:
            payload: The job payload with commit info and changed files
        """
        logger.info(f"Starting pipeline for job {payload.job_id}")

        # Update job status to PROCESSING
        await job_repo.update_job_status(payload.job_id, JobStatus.PROCESSING)

        processed = 0
        suggestions_count = 0
        errors = []

        for changed_file in payload.changed_files:
            # Only process Java files
            if not changed_file.file_path.endswith(".java"):
                logger.debug(f"Skipping non-Java file: {changed_file.file_path}")
                processed += 1
                continue

            # Skip deleted files
            if changed_file.change_type == "DELETED":
                logger.debug(f"Skipping deleted file: {changed_file.file_path}")
                processed += 1
                continue

            try:
                suggestion_count = await self._process_file(
                    payload=payload,
                    changed_file=changed_file,
                )
                suggestions_count += suggestion_count
            except Exception as e:
                logger.error(
                    f"Error processing {changed_file.file_path}: {e}",
                    exc_info=True,
                )
                errors.append(f"{changed_file.file_path}: {str(e)}")

            processed += 1
            await job_repo.update_job_status(
                payload.job_id,
                JobStatus.PROCESSING,
                processed_files=processed,
                suggestions_count=suggestions_count,
            )

        # Final status update
        final_status = JobStatus.COMPLETED if not errors else JobStatus.FAILED
        error_msg = "; ".join(errors) if errors else None

        await job_repo.update_job_status(
            payload.job_id,
            final_status,
            processed_files=processed,
            suggestions_count=suggestions_count,
            error_message=error_msg,
        )

        logger.info(
            f"Pipeline completed for job {payload.job_id}: "
            f"{suggestions_count} suggestions, {len(errors)} errors"
        )

    async def _process_file(
        self,
        payload: JobPayload,
        changed_file: ChangedFile,
    ) -> int:
        """
        Process a single changed file through the pipeline.

        Returns:
            Number of suggestions generated for this file
        """
        # ── Step 1: Read source & AST Analysis ──────────────────
        source_code = self._read_source_file(
            changed_file.file_path, payload.commit_hash
        )
        if not source_code:
            logger.warning(f"Could not read source: {changed_file.file_path}")
            return 0

        analysis = ast_analyzer.analyze(source_code, changed_file.file_path)

        if not analysis.target_methods:
            logger.info(
                f"No target methods found in {changed_file.file_path} "
                "(all filtered out)"
            )
            return 0

        logger.info(
            f"Step 1 complete: {len(analysis.target_methods)} target methods "
            f"in {analysis.fully_qualified_name}"
        )

        # ── Step 2: Dependency Analysis & RAG ────────────────────
        enriched_deps = dependency_analyzer.analyze_dependencies(
            analysis, settings.git_repo_path
        )
        analysis.dependencies = enriched_deps

        jira_requirements = []
        if payload.jira_ticket:
            jira_requirements = rag_service.query_requirements(payload.jira_ticket)

        logger.info(
            f"Step 2 complete: {len(enriched_deps)} dependencies, "
            f"{len(jira_requirements)} Jira requirements"
        )

        # ── Step 3: LLM Test Generation ──────────────────────────
        context = TestGenerationContext(
            target_class=analysis.fully_qualified_name,
            target_methods=analysis.target_methods,
            dependencies=analysis.dependencies,
            source_code=source_code,
            jira_requirements=jira_requirements,
        )

        generated_code = await self.llm_service.generate_test(context)
        logger.info(f"Step 3 complete: Test code generated ({len(generated_code)} chars)")

        # ── Step 4: Security Scan ────────────────────────────────
        try:
            security_scanner.scan_and_raise(generated_code)
            logger.info("Step 4a: Security scan passed")
        except SecurityViolationError as e:
            logger.error(f"Security violation detected: {e}")
            # Save as SECURITY_VIOLATION and skip sandbox
            await self._save_suggestion(
                payload=payload,
                analysis=analysis,
                generated_code=generated_code,
                execution_status=ExecutionStatus.SECURITY_VIOLATION,
            )
            return 1

        # ── Step 5: Sandbox Compile & Execute ────────────────────
        sandbox_result = await self._execute_with_retry(
            analysis=analysis,
            generated_code=generated_code,
        )

        # Determine execution status
        if sandbox_result.timed_out:
            execution_status = ExecutionStatus.TIMEOUT
        elif not sandbox_result.compile_success:
            execution_status = ExecutionStatus.COMPILE_ERROR
        elif not sandbox_result.test_passed:
            execution_status = ExecutionStatus.TEST_FAILURE
        elif sandbox_result.success:
            execution_status = ExecutionStatus.SUCCESS
        else:
            execution_status = ExecutionStatus.FAIL

        # ── Step 6: Save Result ──────────────────────────────────
        await self._save_suggestion(
            payload=payload,
            analysis=analysis,
            generated_code=generated_code,
            execution_status=execution_status,
            line_coverage=sandbox_result.line_coverage,
            branch_coverage=sandbox_result.branch_coverage,
        )

        logger.info(
            f"Pipeline result for {analysis.fully_qualified_name}: "
            f"{execution_status.value} "
            f"(line={sandbox_result.line_coverage}%, branch={sandbox_result.branch_coverage}%)"
        )

        return 1

    async def _execute_with_retry(
        self,
        analysis: AnalysisResult,
        generated_code: str,
    ) -> SandboxResult:
        """
        Execute test in sandbox with LLM self-correction retry.
        Max retries defined by settings.llm_max_retries (default: 2).
        """
        current_code = generated_code
        class_name = analysis.class_name
        test_class_name = f"{class_name}Test"

        for attempt in range(1 + settings.llm_max_retries):
            logger.info(
                f"Sandbox execution attempt {attempt + 1}/{1 + settings.llm_max_retries}"
            )

            result = await sandbox_manager.execute_test(
                target_source=analysis.source_code,
                target_class_name=class_name,
                test_source=current_code,
                test_class_name=test_class_name,
            )

            if result.success or result.timed_out:
                return result

            # If compile error and retries remain, ask LLM to fix
            if (
                not result.compile_success
                and result.compile_error
                and attempt < settings.llm_max_retries
            ):
                logger.info(
                    f"Compilation failed, requesting LLM self-correction "
                    f"(attempt {attempt + 1})"
                )
                try:
                    current_code = await self.llm_service.fix_compilation_error(
                        code=current_code,
                        error_log=result.compile_error,
                    )
                    # Re-scan for security after correction
                    security_scanner.scan_and_raise(current_code)
                except SecurityViolationError:
                    logger.error("Security violation in corrected code")
                    return result
                except Exception as e:
                    logger.error(f"LLM correction failed: {e}")
                    return result
            else:
                return result

        return result  # type: ignore

    async def _save_suggestion(
        self,
        payload: JobPayload,
        analysis: AnalysisResult,
        generated_code: str,
        execution_status: ExecutionStatus,
        line_coverage: float = 0.0,
        branch_coverage: float = 0.0,
    ) -> None:
        """Save a test suggestion to the database."""
        suggestion_id = f"sug_{ULID()}"

        await suggestion_repo.save_suggestion(
            suggestion_id=suggestion_id,
            job_id=payload.job_id,
            author=payload.author,
            target_class=analysis.fully_qualified_name,
            generated_test_code=generated_code,
            execution_status=execution_status,
            line_coverage=line_coverage,
            branch_coverage=branch_coverage,
        )

    def _read_source_file(
        self, file_path: str, commit_hash: str
    ) -> Optional[str]:
        """
        Read a Java source file from the git repository.
        Uses git show to read the file at a specific commit.
        """
        repo_path = settings.git_repo_path
        if not repo_path:
            # Try reading from the file_path directly (development fallback)
            if os.path.exists(file_path):
                with open(file_path, "r", encoding="utf-8") as f:
                    return f.read()
            logger.error(
                "No git_repo_path configured and file not found at direct path"
            )
            return None

        try:
            result = subprocess.run(
                ["git", "show", f"{commit_hash}:{file_path}"],
                cwd=repo_path,
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                return result.stdout
            else:
                logger.error(
                    f"git show failed: {result.stderr.strip()}"
                )
                # Fallback: try reading from working directory
                full_path = os.path.join(repo_path, file_path)
                if os.path.exists(full_path):
                    with open(full_path, "r", encoding="utf-8") as f:
                        return f.read()
                return None
        except subprocess.TimeoutExpired:
            logger.error("git show timed out")
            return None
        except FileNotFoundError:
            logger.error("git command not found")
            return None
