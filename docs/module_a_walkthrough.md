# Walkthrough: Module A (Context Collector & Orchestrator) 구현

## 요약

`module_b_spec.md` 명세서를 기반으로 **Context Collector & Orchestrator (Module A)**를 풀스택 구현했습니다.
`test_gen_agent`와 공통 모듈을 `shared/`로 추출하여 코드 재사용성을 확보했습니다.

---

## 프로젝트 구조 변경

```
ta-agent/
├── shared/                   # 🆕 공유 모듈 (5개 파일)
├── cont_orch_agent/          # 🆕 Module A (19개 파일)
└── test_gen_agent/           # 기존 Module B (2개 파일 수정)
```

## 생성/수정된 파일

### shared/ (공유 모듈) - 5개 신규

| 파일 | 설명 |
|------|------|
| [schemas.py](file:///Users/a08451/ta-agent/shared/schemas.py) | `ChangeType`, `ChangedFile`, `JobPayload` (단일 소스) |
| [rag_service.py](file:///Users/a08451/ta-agent/shared/rag_service.py) | ChromaDB RAG (persist_dir, collection_name 파라미터화) |
| [database.py](file:///Users/a08451/ta-agent/shared/database.py) | DB 엔진/세션 팩토리, 공통 Base 클래스 |
| [base_worker.py](file:///Users/a08451/ta-agent/shared/base_worker.py) | `BaseAsyncWorker` (asyncio.Queue 추상 클래스) |

### cont_orch_agent/ (Module A) - 14개 신규

| 파일 | 설명 |
|------|------|
| [config/settings.py](file:///Users/a08451/ta-agent/cont_orch_agent/config/settings.py) | `COA_` prefix 환경변수 설정 |
| [src/models/schemas.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/models/schemas.py) | 웹훅 전용 스키마 (DeployWebhookPayload 등) |
| [src/models/database.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/models/database.py) | `WebhookEventORM` (이벤트 추적 + 멱등성) |
| [src/db/repository.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/db/repository.py) | 이벤트 CRUD + 중복 감지 |
| [src/core/jira_client.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/core/jira_client.py) | Jira API (ABC + Mock + HTTP) |
| [src/core/git_client.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/core/git_client.py) | Git API (ABC + Mock + HTTP) |
| [src/core/context_collector.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/core/context_collector.py) | 파이프라인 오케스트레이터 (Jira+Git+ChromaDB) |
| [src/core/job_dispatcher.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/core/job_dispatcher.py) | test_gen_agent HTTP POST 트리거 |
| [src/workers/event_processor.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/workers/event_processor.py) | `BaseAsyncWorker` 확장 비동기 워커 |
| [src/api/routes.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/api/routes.py) | 웹훅 + 이벤트 모니터링 API |
| [src/main.py](file:///Users/a08451/ta-agent/cont_orch_agent/src/main.py) | FastAPI 앱 (lifespan) |

### test_gen_agent/ (Module B) - 2개 수정

| 파일 | 변경 내용 |
|------|----------|
| [src/models/schemas.py](file:///Users/a08451/ta-agent/test_gen_agent/src/models/schemas.py) | `shared.schemas`에서 re-export (하위호환) |
| [src/core/rag_service.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/rag_service.py) | `shared.rag_service` 위임 패턴 |

## 주요 설계 결정

### 1. shared/ 공유 모듈
- `ChangeType`, `ChangedFile`, `JobPayload`: 두 모듈 간 통신 스키마의 단일 소스
- `RAGService`: persist_dir, collection_name을 생성자 인자로 받아 모듈별 다른 collection 사용
- `BaseAsyncWorker`: Generic[T] + `process_item()` 추상 메서드로 모듈별 확장
- test_gen_agent 기존 import 경로 유지 (re-export 패턴)

### 2. MQ 대신 HTTP POST
- `JobDispatcher`가 `httpx.AsyncClient`로 `POST /api/v1/jobs` 직접 호출
- test_gen_agent 서버 미실행 시 graceful failure → `FAILED` 상태 기록

### 3. 멱등성 (Idempotency)
- Redis 대신 SQLite `webhook_events` 테이블의 `event_id` unique 제약조건 활용
- 중복 요청 시 `202 Accepted` + `status: skipped` 반환 (CI/CD 파이프라인 비차단)

### 4. Jira 티켓 미발견 시
- `Context Missing` 상태로 Git Diff만 ChromaDB에 임베딩 후 파이프라인 계속 진행
- 명세서의 "티켓 매핑 실패 예외" 정책 준수

## 테스트 결과

```
cont_orch_agent: 21 passed ✅
├── test_context_collector.py: 7 tests (파이프라인, 임베딩, 에러 핸들링)
├── test_jira_client.py:       9 tests (regex 추출, Mock 클라이언트)
└── test_webhook_api.py:       5 tests (API, 멱등성, validation)

test_gen_agent: 25 passed ✅ (하위호환 완벽)
├── test_ast_analyzer.py:      11 tests
├── test_pipeline.py:          5 tests
└── test_security_scanner.py:  9 tests

Total: 46 tests passed ✅
```

## E2E 파이프라인 실행 로그

```
🚀 Starting Context Collector & Orchestrator...
✅ Database initialized
✅ Event processor started (2 workers)
🟢 Context Collector & Orchestrator is ready

→ POST /api/v1/webhook/deploy-success (evt_ci_987654321) → 202 Accepted
→ Step 1: 이벤트 수신, 멱등성 체크 → 신규 이벤트
→ Step 2: Jira 추출 PAY-1024 → "결제 승인 타임아웃 예외 처리"
→ Step 2: Git Diff 조회 → 1 file diff
→ Step 3: ChromaDB sdlc_knowledge_base 임베딩 → 1 document
→ Step 4: test_gen_agent 트리거 → 연결 실패 (미실행 상태)

→ POST 동일 웹훅 재전송 → "skipped" ← 멱등성 동작 ✅
```

## 실행 방법

```bash
# ── Module A (Orchestrator) ───────
cd cont_orch_agent
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
uvicorn src.main:app --port 8001 --reload

# ── Module B (Test Gen Agent) ─────
cd test_gen_agent
source venv/bin/activate
uvicorn src.main:app --port 8000 --reload
```
