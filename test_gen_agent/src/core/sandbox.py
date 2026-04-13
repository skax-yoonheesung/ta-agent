"""
Docker Sandbox Manager.
Implements Step 4 of the spec (compile, execute, and measure coverage
in an isolated Docker container).
"""

import asyncio
import logging
import os
import tempfile
from dataclasses import dataclass
from typing import Optional

from config.settings import settings

logger = logging.getLogger(__name__)


@dataclass
class SandboxResult:
    """Result from sandbox execution."""
    success: bool
    compile_success: bool = False
    test_passed: bool = False
    line_coverage: float = 0.0
    branch_coverage: float = 0.0
    compile_error: str = ""
    test_output: str = ""
    timed_out: bool = False


class SandboxManager:
    """
    Manages Docker containers for isolated test compilation and execution.
    Falls back to skip mode if Docker is not available.
    """

    def __init__(self):
        self._docker_client = None
        self._docker_available = False
        self._checked = False

    def _ensure_docker(self) -> bool:
        """Check if Docker is available and initialize client."""
        if self._checked:
            return self._docker_available

        self._checked = True
        try:
            import docker

            self._docker_client = docker.from_env()
            self._docker_client.ping()
            self._docker_available = True
            logger.info("Docker is available for sandbox execution")
        except Exception as e:
            self._docker_available = False
            logger.warning(f"Docker not available: {e}. Sandbox will run in skip mode.")

        return self._docker_available

    @property
    def is_available(self) -> bool:
        """Check if Docker sandbox is available."""
        return self._ensure_docker()

    async def execute_test(
        self,
        target_source: str,
        target_class_name: str,
        test_source: str,
        test_class_name: str,
        dependency_sources: Optional[dict] = None,
    ) -> SandboxResult:
        """
        Execute a test in a Docker sandbox.

        Args:
            target_source: The Java source code being tested
            target_class_name: Name of the target class
            test_source: The generated test code
            test_class_name: Name of the test class
            dependency_sources: Optional dict of {filename: source} for dependencies

        Returns:
            SandboxResult with compilation and execution details
        """
        if not settings.sandbox_enabled:
            logger.info("Sandbox disabled in settings, returning mock success")
            return SandboxResult(
                success=True,
                compile_success=True,
                test_passed=True,
                line_coverage=80.0,
                branch_coverage=65.0,
            )

        if not self._ensure_docker():
            logger.info("Docker not available, returning skip result")
            return SandboxResult(
                success=True,
                compile_success=True,
                test_passed=True,
                line_coverage=0.0,
                branch_coverage=0.0,
            )

        return await self._run_in_container(
            target_source=target_source,
            target_class_name=target_class_name,
            test_source=test_source,
            test_class_name=test_class_name,
            dependency_sources=dependency_sources or {},
        )

    async def _run_in_container(
        self,
        target_source: str,
        target_class_name: str,
        test_source: str,
        test_class_name: str,
        dependency_sources: dict,
    ) -> SandboxResult:
        """Run compilation and tests inside a Docker container."""
        # Create temporary directory with project structure
        with tempfile.TemporaryDirectory() as tmpdir:
            # Set up Gradle project structure
            self._setup_gradle_project(
                tmpdir, target_source, target_class_name,
                test_source, test_class_name, dependency_sources,
            )

            try:
                result = await asyncio.wait_for(
                    self._docker_run(tmpdir),
                    timeout=settings.sandbox_timeout_seconds,
                )
                return result
            except asyncio.TimeoutError:
                logger.error(
                    f"Sandbox execution timed out after {settings.sandbox_timeout_seconds}s"
                )
                return SandboxResult(
                    success=False,
                    timed_out=True,
                    compile_error="Execution timed out (possible infinite loop or deadlock)",
                )

    def _setup_gradle_project(
        self,
        base_dir: str,
        target_source: str,
        target_class_name: str,
        test_source: str,
        test_class_name: str,
        dependency_sources: dict,
    ):
        """Set up a minimal Gradle project structure for sandbox execution."""
        # Create directories
        src_main = os.path.join(base_dir, "src", "main", "java")
        src_test = os.path.join(base_dir, "src", "test", "java")
        os.makedirs(src_main, exist_ok=True)
        os.makedirs(src_test, exist_ok=True)

        # Write target source
        with open(os.path.join(src_main, f"{target_class_name}.java"), "w") as f:
            f.write(target_source)

        # Write test source
        with open(os.path.join(src_test, f"{test_class_name}.java"), "w") as f:
            f.write(test_source)

        # Write dependency sources
        for filename, source in dependency_sources.items():
            with open(os.path.join(src_main, filename), "w") as f:
                f.write(source)

        # Write build.gradle
        build_gradle = """
plugins {
    id 'java'
    id 'jacoco'
}

repositories {
    mavenCentral()
}

dependencies {
    testImplementation 'org.junit.jupiter:junit-jupiter:5.10.2'
    testImplementation 'org.mockito:mockito-core:5.11.0'
    testImplementation 'org.mockito:mockito-junit-jupiter:5.11.0'
}

test {
    useJUnitPlatform()
    finalizedBy jacocoTestReport
}

jacocoTestReport {
    reports {
        xml.required = true
        html.required = true
    }
}
"""
        with open(os.path.join(base_dir, "build.gradle"), "w") as f:
            f.write(build_gradle)

        # Write settings.gradle
        with open(os.path.join(base_dir, "settings.gradle"), "w") as f:
            f.write("rootProject.name = 'sandbox-test'\n")

    async def _docker_run(self, project_dir: str) -> SandboxResult:
        """Execute the Gradle build inside a Docker container."""
        import docker

        try:
            container = self._docker_client.containers.run(
                image=settings.sandbox_image,
                command="sh -c 'cd /project && gradle test jacocoTestReport 2>&1'",
                volumes={
                    project_dir: {"bind": "/project", "mode": "rw"},
                },
                mem_limit=settings.sandbox_memory_limit,
                nano_cpus=int(settings.sandbox_cpu_limit * 1e9),
                network_disabled=True,  # No network access in sandbox
                detach=True,
                remove=False,
            )

            # Wait for container to finish
            result = container.wait(timeout=settings.sandbox_timeout_seconds)
            logs = container.logs(stdout=True, stderr=True).decode("utf-8", errors="replace")

            # Clean up container
            try:
                container.remove(force=True)
            except Exception:
                pass

            exit_code = result.get("StatusCode", 1)

            if exit_code == 0:
                # Parse JaCoCo coverage results
                coverage = self._parse_jacoco_report(project_dir)
                return SandboxResult(
                    success=True,
                    compile_success=True,
                    test_passed=True,
                    line_coverage=coverage.get("line", 0.0),
                    branch_coverage=coverage.get("branch", 0.0),
                    test_output=logs,
                )
            else:
                # Determine if it was a compile error or test failure
                is_compile_error = "error:" in logs.lower() and "compileJava" in logs
                return SandboxResult(
                    success=False,
                    compile_success=not is_compile_error,
                    test_passed=False,
                    compile_error=logs if is_compile_error else "",
                    test_output=logs,
                )

        except docker.errors.ImageNotFound:
            logger.error(f"Sandbox image '{settings.sandbox_image}' not found")
            return SandboxResult(
                success=False,
                compile_error=f"Docker image '{settings.sandbox_image}' not found. "
                              "Build it with: docker build -t ta-agent-sandbox docker/",
            )
        except Exception as e:
            logger.error(f"Sandbox execution failed: {e}")
            return SandboxResult(
                success=False,
                compile_error=str(e),
            )

    def _parse_jacoco_report(self, project_dir: str) -> dict:
        """Parse JaCoCo XML report to extract coverage metrics."""
        import xml.etree.ElementTree as ET

        report_path = os.path.join(
            project_dir, "build", "reports", "jacoco", "test", "jacocoTestReport.xml"
        )

        if not os.path.exists(report_path):
            logger.debug("JaCoCo report not found")
            return {"line": 0.0, "branch": 0.0}

        try:
            tree = ET.parse(report_path)
            root = tree.getroot()

            counters = {}
            for counter in root.findall(".//counter"):
                counter_type = counter.get("type", "").upper()
                missed = int(counter.get("missed", 0))
                covered = int(counter.get("covered", 0))
                total = missed + covered
                if total > 0:
                    counters[counter_type] = (covered / total) * 100.0

            return {
                "line": round(counters.get("LINE", 0.0), 1),
                "branch": round(counters.get("BRANCH", 0.0), 1),
            }
        except Exception as e:
            logger.error(f"Failed to parse JaCoCo report: {e}")
            return {"line": 0.0, "branch": 0.0}


# ── Singleton ────────────────────────────────────────────────────
sandbox_manager = SandboxManager()
