# Walkthrough: Test Gen Agent (Module B) 구현

## 요약

`module_a_spec.md` 명세서를 기반으로 **Test Gen Agent** 전체 시스템을 Python으로 풀스택 구현했습니다.

## 생성된 파일 (19개)

### 프로젝트 기반
| 파일 | 설명 |
|------|------|
| [requirements.txt](file:///Users/a08451/ta-agent/test_gen_agent/requirements.txt) | Python 의존성 (FastAPI, SQLAlchemy, javalang, ChromaDB 등) |
| [config/settings.py](file:///Users/a08451/ta-agent/test_gen_agent/config/settings.py) | Pydantic Settings 기반 설정 (환경변수 `TA_` prefix) |
| [pytest.ini](file:///Users/a08451/ta-agent/test_gen_agent/pytest.ini) | Pytest 설정 |
| [README.md](file:///Users/a08451/ta-agent/test_gen_agent/README.md) | 프로젝트 문서 |

### 데이터 모델 & DB
| 파일 | 설명 |
|------|------|
| [src/models/schemas.py](file:///Users/a08451/ta-agent/test_gen_agent/src/models/schemas.py) | Pydantic 스키마 (JobPayload, TestSuggestion, MethodInfo 등) |
| [src/models/database.py](file:///Users/a08451/ta-agent/test_gen_agent/src/models/database.py) | SQLAlchemy ORM + SQLite async 엔진 |
| [src/db/repository.py](file:///Users/a08451/ta-agent/test_gen_agent/src/db/repository.py) | Job/Suggestion CRUD 연산 |

### 핵심 처리 로직
| 파일 | 설명 |
|------|------|
| [src/core/ast_analyzer.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/ast_analyzer.py) | javalang 기반 Java AST 분석 & 필터링 |
| [src/core/dependency_analyzer.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/dependency_analyzer.py) | 의존성 시그니처 추출 |
| [src/core/rag_service.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/rag_service.py) | ChromaDB RAG (Jira 요구사항 검색) |
| [src/core/llm_service.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/llm_service.py) | LLM 추상화 (Mock + HTTP) |
| [src/core/security_scanner.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/security_scanner.py) | 보안 정적분석 (regex + AST) |
| [src/core/sandbox.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/sandbox.py) | Docker 샌드박스 관리 |
| [src/core/test_pipeline.py](file:///Users/a08451/ta-agent/test_gen_agent/src/core/test_pipeline.py) | 전체 파이프라인 오케스트레이션 |

### API & 워커
| 파일 | 설명 |
|------|------|
| [src/api/routes.py](file:///Users/a08451/ta-agent/test_gen_agent/src/api/routes.py) | REST API 엔드포인트 (MQ 대체) |
| [src/workers/job_processor.py](file:///Users/a08451/ta-agent/test_gen_agent/src/workers/job_processor.py) | asyncio.Queue 기반 비동기 워커 |
| [src/main.py](file:///Users/a08451/ta-agent/test_gen_agent/src/main.py) | FastAPI 앱 + lifespan |

### 인프라 & 테스트
| 파일 | 설명 |
|------|------|
| [docker/Dockerfile.sandbox](file:///Users/a08451/ta-agent/test_gen_agent/docker/Dockerfile.sandbox) | 샌드박스 Docker 이미지 |
| [tests/fixtures/PaymentService.java](file:///Users/a08451/ta-agent/test_gen_agent/tests/fixtures/PaymentService.java) | 테스트용 Java 예제 |

## 주요 설계 결정

### 1. 메시지 브로커 → FastAPI + asyncio.Queue
- MQ 없이 HTTP POST로 작업 제출
- SQLite에 작업 상태 기록으로 영속성 보완 (서버 재시작 시 자동 복구)
- 향후 MQ 전환 시 Queue 추상 레이어만 교체

### 2. LLM → Mock + 추상 인터페이스
- `BaseLLMService` ABC로 추상화
- Mock: JUnit5 + Mockito 템플릿 코드 생성
- HTTP: OpenAI 호환 API (`/v1/chat/completions`) → `TA_LLM_PROVIDER=http` 설정 시 활성화

### 3. AST 필터링 룰
- **제외**: getters, setters, 빈 생성자, 단순 CRUD
- **포함**: if/switch 분기, 외부 API 호출, 복잡한 계산식/예외처리
- `PaymentService.java` 기준: 6개 메서드 중 2개(processPayment, calculateFee)만 대상 선정

## 테스트 결과

```
25 passed in 4.80s ✅
├── test_ast_analyzer.py: 11 tests (파싱, 필터링, 의존성, 에러 핸들링)
├── test_pipeline.py: 5 tests (파이프라인 통합, Mock LLM)
└── test_security_scanner.py: 9 tests (보안 패턴 탐지)
```

## API 동작 확인

```
✅ GET  /api/v1/health          → {"status": "ok", "queue_size": 0}
✅ POST /api/v1/jobs             → 202 Accepted (비동기 큐 등록)
✅ GET  /api/v1/jobs/{id}        → {"status": "COMPLETED", "suggestions_count": 1}
✅ GET  /api/v1/suggestions      → [생성된 JUnit5 테스트 코드]
```

## 파이프라인 실행 로그 (end-to-end)

```
🚀 Starting Test Gen Agent...
✅ Database initialized
✅ Job processor started (2 workers)
🟢 Test Gen Agent is ready

→ POST /api/v1/jobs (job_be_98765)
→ Step 1: AST 분석 → 6 methods, 2 targets (processPayment, calculateFee)
→ Step 2: 의존성 3개, Jira 요구사항 0개
→ Step 3: Mock LLM → 2611 chars 테스트 코드 생성
→ Step 4: Security scan passed ✅
→ Step 5: Sandbox skip (Docker 미설치) → SUCCESS
→ Result: sug_01KNX... → PENDING 상태로 DB 저장
```

## 실행 방법

```bash
# 설치
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# 테스트
pytest tests/ -v

# 서버 실행
uvicorn src.main:app --reload --port 8000

# Swagger UI
open http://localhost:8000/docs
```
