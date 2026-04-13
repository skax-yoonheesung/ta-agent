"""
LLM Service abstraction layer.
Provides a pluggable interface for test code generation.
Implements Step 3 of the spec (LLM-based unit test generation).
"""

import logging
from abc import ABC, abstractmethod
from typing import Optional

import httpx

from config.settings import settings
from src.models.schemas import TestGenerationContext

logger = logging.getLogger(__name__)


# ── System Prompt (from spec) ────────────────────────────────────

SYSTEM_PROMPT = """당신은 Senior Java Backend QA Engineer입니다.
다음 제공된 비즈니스 로직에 대한 JUnit5 및 Mockito 기반 단위 테스트 코드를 작성하십시오.

[제약 사항]
1. @ExtendWith(MockitoExtension.class)를 사용할 것.
2. Given-When-Then 패턴(BDD 스타일)으로 주석을 달아 작성할 것.
3. Edge Case(예: Null 입력, 외부 API 타임아웃 예외 발생)를 포함하여 최소 3개의 @Test 메서드를 작성할 것.
4. 마크다운 코드 블록(```java) 안에만 결과물을 출력할 것."""

CORRECTION_PROMPT = """이전에 생성한 테스트 코드에서 다음 컴파일 에러가 발생했습니다.
에러를 수정하여 다시 완전한 테스트 코드를 작성해 주세요.

[컴파일 에러]
{error_log}

[기존 코드]
{previous_code}

수정된 코드만 마크다운 코드 블록(```java) 안에 출력하세요."""


def _build_user_prompt(context: TestGenerationContext) -> str:
    """Build the user prompt from the test generation context."""
    # Target methods
    methods_text = ""
    for m in context.target_methods:
        params = ", ".join(m.parameters) if m.parameters else ""
        methods_text += f"\n- {m.return_type} {m.name}({params})"
        if m.has_branching:
            methods_text += " [분기 로직 포함]"
        if m.has_external_calls:
            methods_text += " [외부 API 호출]"

    # Dependencies
    deps_text = ""
    for dep in context.dependencies:
        deps_text += f"\n- {dep.class_name} ({dep.injection_type})"
        if dep.methods:
            for sig in dep.methods:
                deps_text += f"\n    └ {sig}"

    # Jira requirements
    jira_text = ""
    if context.jira_requirements:
        for req in context.jira_requirements:
            jira_text += f"\n- {req}"

    prompt = f"""[컨텍스트]
- Target Class: {context.target_class}
- Target Methods: {methods_text}
- Dependencies (Mocking 대상): {deps_text}
"""
    if jira_text:
        prompt += f"- Jira Requirements: {jira_text}\n"

    prompt += f"""
[Target Code]
```java
{context.source_code}
```"""

    return prompt


# ── Abstract Base ────────────────────────────────────────────────


class BaseLLMService(ABC):
    """Abstract interface for LLM-based test generation."""

    @abstractmethod
    async def generate_test(self, context: TestGenerationContext) -> str:
        """
        Generate JUnit5 test code for the given context.

        Args:
            context: All information needed for test generation

        Returns:
            Generated Java test source code
        """
        ...

    @abstractmethod
    async def fix_compilation_error(
        self, code: str, error_log: str
    ) -> str:
        """
        Ask the LLM to fix compilation errors in previously generated code.

        Args:
            code: The code that failed compilation
            error_log: The compilation error output

        Returns:
            Fixed Java test source code
        """
        ...

    def _extract_java_code(self, response: str) -> str:
        """Extract Java code from markdown code blocks in LLM response."""
        # Look for ```java ... ``` blocks
        import re

        pattern = r"```java\s*\n(.*?)```"
        matches = re.findall(pattern, response, re.DOTALL)
        if matches:
            return matches[0].strip()

        # Fallback: try generic code blocks
        pattern = r"```\s*\n(.*?)```"
        matches = re.findall(pattern, response, re.DOTALL)
        if matches:
            return matches[0].strip()

        # Last resort: return the whole response
        return response.strip()


# ── Mock Implementation ──────────────────────────────────────────


class MockLLMService(BaseLLMService):
    """
    Mock LLM that returns template-based test code.
    Used when no LLM endpoint is configured.
    """

    async def generate_test(self, context: TestGenerationContext) -> str:
        """Generate a template-based JUnit5 test."""
        logger.info(f"[MockLLM] Generating test for {context.target_class}")

        class_name = context.target_class.split(".")[-1]
        test_class_name = f"{class_name}Test"

        # Build mock fields
        mock_fields = ""
        for dep in context.dependencies:
            mock_fields += f"    @Mock\n    private {dep.class_name} {self._to_field_name(dep.class_name)};\n\n"

        # Build test methods
        test_methods = ""
        for i, method in enumerate(context.target_methods):
            test_methods += self._generate_test_method(method, context.dependencies, i)

        package_name = ".".join(context.target_class.split(".")[:-1])
        package_line = f"package {package_name};\n\n" if package_name else ""

        code = f"""{package_line}import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.mockito.ArgumentMatchers.*;

@ExtendWith(MockitoExtension.class)
class {test_class_name} {{

{mock_fields}    @InjectMocks
    private {class_name} {self._to_field_name(class_name)};

{test_methods}}}
"""
        return code

    async def fix_compilation_error(self, code: str, error_log: str) -> str:
        """Mock fix: return the original code with a comment about the error."""
        logger.info(f"[MockLLM] Attempting to fix compilation error")
        # In mock mode, just return the original code
        # A real LLM would analyze and fix the error
        return code

    def _generate_test_method(self, method, dependencies, index):
        """Generate a single test method with BDD-style comments."""
        method_name = method.name
        capitalized = method_name[0].upper() + method_name[1:]

        test = f"""    @Test
    @DisplayName("{method_name} - 정상 동작 테스트")
    void test{capitalized}_Success() {{
        // Given - 테스트 데이터 준비
        // TODO: Set up test data and mock behaviors

        // When - 대상 메서드 실행
        // TODO: Call the target method

        // Then - 결과 검증
        // TODO: Assert expected outcomes
    }}

    @Test
    @DisplayName("{method_name} - Null 입력 예외 테스트")
    void test{capitalized}_NullInput() {{
        // Given - Null 입력값 준비
        // TODO: Prepare null input

        // When & Then - 예외 발생 검증
        assertThrows(IllegalArgumentException.class, () -> {{
            // TODO: Call with null input
        }});
    }}

    @Test
    @DisplayName("{method_name} - 외부 API 타임아웃 테스트")
    void test{capitalized}_ExternalTimeout() {{
        // Given - 외부 API 타임아웃 Mock 설정
        // TODO: Mock external service to throw timeout

        // When & Then - 예외 처리 검증
        // TODO: Verify exception handling
    }}

"""
        return test

    @staticmethod
    def _to_field_name(class_name: str) -> str:
        """Convert ClassName to fieldName (camelCase)."""
        if not class_name:
            return "instance"
        return class_name[0].lower() + class_name[1:]


# ── HTTP Implementation ──────────────────────────────────────────


class HTTPLLMService(BaseLLMService):
    """
    HTTP-based LLM service for calling OpenAI-compatible endpoints.
    Supports on-premise LLMs (Qwen, etc.) via standard API.
    """

    def __init__(
        self,
        endpoint_url: str,
        api_key: Optional[str] = None,
        model_name: str = "qwen-3.5",
    ):
        self.endpoint_url = endpoint_url.rstrip("/")
        self.api_key = api_key
        self.model_name = model_name
        self.client = httpx.AsyncClient(timeout=120.0)

    async def generate_test(self, context: TestGenerationContext) -> str:
        """Generate test code by calling the LLM API."""
        user_prompt = _build_user_prompt(context)

        response_text = await self._chat_completion(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
        )

        return self._extract_java_code(response_text)

    async def fix_compilation_error(self, code: str, error_log: str) -> str:
        """Ask the LLM to fix a compilation error."""
        user_prompt = CORRECTION_PROMPT.format(
            error_log=error_log,
            previous_code=code,
        )

        response_text = await self._chat_completion(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=user_prompt,
        )

        return self._extract_java_code(response_text)

    async def _chat_completion(self, system_prompt: str, user_prompt: str) -> str:
        """Make a chat completion API call (OpenAI-compatible format)."""
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": settings.llm_temperature,
            "max_tokens": settings.llm_max_tokens,
        }

        url = f"{self.endpoint_url}/v1/chat/completions"
        logger.info(f"Calling LLM API: {url}")

        response = await self.client.post(url, json=payload, headers=headers)
        response.raise_for_status()

        data = response.json()
        return data["choices"][0]["message"]["content"]

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()


# ── Factory ──────────────────────────────────────────────────────


def create_llm_service() -> BaseLLMService:
    """
    Factory function to create the appropriate LLM service
    based on configuration.
    """
    if settings.llm_provider == "http" and settings.llm_endpoint_url:
        logger.info(f"Using HTTP LLM service: {settings.llm_endpoint_url}")
        return HTTPLLMService(
            endpoint_url=settings.llm_endpoint_url,
            api_key=settings.llm_api_key,
            model_name=settings.llm_model_name,
        )
    else:
        logger.info("Using Mock LLM service (no endpoint configured)")
        return MockLLMService()
