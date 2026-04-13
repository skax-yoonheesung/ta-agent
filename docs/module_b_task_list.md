# Task: Test Gen Agent 풀스택 구현

## Phase 1: 프로젝트 기반
- [x] requirements.txt 생성
- [x] config/settings.py 생성

## Phase 2: 데이터 모델
- [x] src/models/schemas.py (Pydantic 스키마)
- [x] src/models/database.py (SQLAlchemy ORM)
- [x] src/db/repository.py (CRUD 연산)

## Phase 3: 핵심 로직
- [x] src/core/ast_analyzer.py (Java AST 분석)
- [x] src/core/dependency_analyzer.py (의존성 추출)
- [x] src/core/rag_service.py (ChromaDB RAG)
- [x] src/core/llm_service.py (LLM 추상 + Mock)
- [x] src/core/security_scanner.py (보안 스캐너)
- [x] src/core/sandbox.py (Docker 샌드박스)
- [x] src/core/test_pipeline.py (파이프라인 오케스트레이션)

## Phase 4: 비동기 처리 & API
- [x] src/workers/job_processor.py (asyncio Queue)
- [x] src/api/routes.py (REST API)
- [x] src/main.py (FastAPI 앱)

## Phase 5: Docker & 테스트
- [x] docker/Dockerfile.sandbox
- [x] tests/fixtures/PaymentService.java
- [x] tests/test_ast_analyzer.py
- [x] tests/test_security_scanner.py
- [x] tests/test_pipeline.py
- [x] README.md

## Phase 6: 검증
- [x] pytest 실행 ✅
- [x] 서버 기동 테스트 ✅
