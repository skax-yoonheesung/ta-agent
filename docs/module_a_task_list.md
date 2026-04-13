# Task: Module A (Context Collector & Orchestrator) 구현

## Phase 1: shared/ 공유 모듈 추출
- [x] shared/__init__.py
- [x] shared/schemas.py (공통 Pydantic 스키마)
- [x] shared/rag_service.py (ChromaDB RAG 파라미터화)
- [x] shared/database.py (DB 엔진 팩토리)
- [x] shared/base_worker.py (asyncio.Queue 워커 베이스)

## Phase 2: test_gen_agent 하위호환 수정
- [x] test_gen_agent/src/models/schemas.py (shared re-export)
- [x] test_gen_agent/src/core/rag_service.py (shared 활용)
- [x] test_gen_agent 기존 25개 테스트 통과 ✅

## Phase 3: cont_orch_agent 구현
- [x] requirements.txt
- [x] config/settings.py
- [x] src/models/schemas.py (웹훅 전용 스키마)
- [x] src/models/database.py (ORM 모델)
- [x] src/db/repository.py (CRUD)
- [x] src/core/jira_client.py (Jira API 추상화)
- [x] src/core/git_client.py (Git API 추상화)
- [x] src/core/context_collector.py (파이프라인)
- [x] src/core/job_dispatcher.py (test_gen_agent 호출)
- [x] src/workers/event_processor.py (비동기 워커)
- [x] src/api/routes.py (웹훅 API)
- [x] src/main.py (FastAPI 앱)
- [x] README.md

## Phase 4: 테스트
- [x] tests/test_context_collector.py (7 tests)
- [x] tests/test_jira_client.py (9 tests)
- [x] tests/test_webhook_api.py (5 tests)

## Phase 5: 검증
- [x] cont_orch_agent 21/21 pytest 통과 ✅
- [x] test_gen_agent 25/25 하위호환 pytest 통과 ✅
- [x] 서버 기동 테스트 ✅
- [x] 웹훅 수신 → 컨텍스트 수집 → ChromaDB 임베딩 E2E 확인 ✅
- [x] 멱등성(중복 이벤트 skip) 확인 ✅
