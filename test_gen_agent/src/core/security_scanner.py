"""
Security Scanner for generated test code.
Implements Section 5 of the spec (Security Policy guardrail).
Uses javalang AST to detect dangerous patterns before sandbox execution.
"""

import logging
import re
from dataclasses import dataclass, field
from typing import List

import javalang
from javalang.tree import MethodInvocation, MemberReference

logger = logging.getLogger(__name__)


@dataclass
class SecurityViolation:
    """Represents a detected security policy violation."""
    rule: str
    description: str
    line_hint: str = ""


class SecurityViolationError(Exception):
    """Raised when generated code violates security policy."""

    def __init__(self, violations: List[SecurityViolation]):
        self.violations = violations
        messages = [f"[{v.rule}] {v.description}" for v in violations]
        super().__init__(f"Security violations detected: {'; '.join(messages)}")


# ── Dangerous patterns ───────────────────────────────────────────

# Method calls that are absolutely forbidden
FORBIDDEN_METHOD_CALLS = {
    # System termination
    ("System", "exit"): "System.exit() 호출은 JVM을 종료시킵니다",
    ("Runtime", "exit"): "Runtime.exit() 호출은 JVM을 종료시킵니다",
    ("Runtime", "halt"): "Runtime.halt() 호출은 JVM을 강제 종료시킵니다",

    # File system destructive operations
    ("File", "delete"): "파일 삭제 연산은 허용되지 않습니다",
    ("File", "deleteOnExit"): "파일 삭제 연산은 허용되지 않습니다",
    ("Files", "delete"): "파일 삭제 연산은 허용되지 않습니다",
    ("Files", "deleteIfExists"): "파일 삭제 연산은 허용되지 않습니다",
    ("FileUtils", "deleteDirectory"): "디렉토리 삭제 연산은 허용되지 않습니다",
    ("FileUtils", "forceDelete"): "강제 파일 삭제 연산은 허용되지 않습니다",

    # Process execution
    ("Runtime", "exec"): "외부 프로세스 실행은 허용되지 않습니다",
    ("ProcessBuilder", "start"): "외부 프로세스 실행은 허용되지 않습니다",
}

# Class instantiations that indicate network I/O
FORBIDDEN_NETWORK_PATTERNS = [
    "Socket",
    "ServerSocket",
    "DatagramSocket",
    "HttpURLConnection",
    "HttpsURLConnection",
    "URL",  # Direct URL connection
]

# Regex patterns for quick pre-scan (before AST parsing)
QUICK_SCAN_PATTERNS = [
    (r"System\s*\.\s*exit\s*\(", "System.exit() 호출 감지"),
    (r"Runtime\s*\.\s*getRuntime\s*\(\s*\)\s*\.\s*exec\s*\(", "Runtime.exec() 호출 감지"),
    (r"new\s+ProcessBuilder\s*\(", "ProcessBuilder 사용 감지"),
    (r"\.delete\s*\(\s*\)", "File.delete() 호출 감지"),
    (r"new\s+Socket\s*\(", "Socket 직접 생성 감지"),
    (r"new\s+ServerSocket\s*\(", "ServerSocket 생성 감지"),
    (r"new\s+HttpURLConnection", "HttpURLConnection 직접 생성 감지"),
]


class SecurityScanner:
    """
    Scans generated Java test code for security policy violations.
    Must be run BEFORE sandbox execution to prevent malicious code.
    """

    def scan(self, java_code: str) -> List[SecurityViolation]:
        """
        Scan Java code for security violations.

        Args:
            java_code: The generated Java test source code

        Returns:
            List of SecurityViolation objects (empty if clean)

        Raises:
            SecurityViolationError: If violations are found
        """
        violations = []

        # Phase 1: Quick regex scan
        violations.extend(self._regex_scan(java_code))

        # Phase 2: AST-based deep scan
        violations.extend(self._ast_scan(java_code))

        # Deduplicate by rule
        seen_rules = set()
        unique_violations = []
        for v in violations:
            key = (v.rule, v.description)
            if key not in seen_rules:
                seen_rules.add(key)
                unique_violations.append(v)

        if unique_violations:
            logger.warning(
                f"Security scan found {len(unique_violations)} violation(s)"
            )

        return unique_violations

    def scan_and_raise(self, java_code: str) -> None:
        """Scan and raise SecurityViolationError if violations found."""
        violations = self.scan(java_code)
        if violations:
            raise SecurityViolationError(violations)

    def _regex_scan(self, code: str) -> List[SecurityViolation]:
        """Fast regex-based pre-scan for obvious violations."""
        violations = []

        for pattern, description in QUICK_SCAN_PATTERNS:
            matches = re.findall(pattern, code)
            if matches:
                violations.append(
                    SecurityViolation(
                        rule="REGEX_SCAN",
                        description=description,
                        line_hint=matches[0] if matches else "",
                    )
                )

        return violations

    def _ast_scan(self, code: str) -> List[SecurityViolation]:
        """Deep AST-based scan for method invocations and instantiations."""
        violations = []

        try:
            tree = javalang.parse.parse(code)
        except javalang.parser.JavaSyntaxError:
            # If code can't be parsed, skip AST scan
            # (regex scan already caught obvious issues)
            logger.debug("AST scan skipped: code has syntax errors")
            return violations

        # Check method invocations
        for _, node in tree.filter(MethodInvocation):
            qualifier = node.qualifier or ""
            method_name = node.member

            key = (qualifier, method_name)
            if key in FORBIDDEN_METHOD_CALLS:
                violations.append(
                    SecurityViolation(
                        rule="FORBIDDEN_METHOD",
                        description=FORBIDDEN_METHOD_CALLS[key],
                        line_hint=f"{qualifier}.{method_name}()",
                    )
                )

            # Check for chained calls like Runtime.getRuntime().exec()
            if method_name == "exec" and "runtime" in qualifier.lower():
                violations.append(
                    SecurityViolation(
                        rule="PROCESS_EXECUTION",
                        description="외부 프로세스 실행은 허용되지 않습니다",
                        line_hint=f"{qualifier}.{method_name}()",
                    )
                )

        # Check for forbidden network class instantiation
        # (detected via class creator patterns in the source)
        for pattern in FORBIDDEN_NETWORK_PATTERNS:
            if f"new {pattern}" in code and f"new {pattern}(" in code:
                violations.append(
                    SecurityViolation(
                        rule="NETWORK_IO",
                        description=f"{pattern} 직접 인스턴스 생성은 허용되지 않습니다",
                        line_hint=f"new {pattern}(...)",
                    )
                )

        return violations


# ── Singleton ────────────────────────────────────────────────────
security_scanner = SecurityScanner()
