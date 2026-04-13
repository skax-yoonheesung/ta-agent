# Module A: Context Collector & Orchestrator 구현 계획

## 1. 배경 및 목표

`module_b_spec.md`(실제 내용은 Module A 명세) 기반으로 **Context Collector & Orchestrator**를 구현합니다.
CI/CD 웹훅 수신 → Jira 컨텍스트 수집 → Git Diff 조회 → ChromaDB 임베딩 → test_gen_agent에 작업 전달 파이프라인.

---

## 2. User Review Required

> [!IMPORTANT]
> **공유 모듈 추출 전략**: `test_gen_agent`와 `cont_orch_agent`가 공통으로 사용하는 코드를 `shared/` 패키지로 추출합니다.
> - `ChangedFile`, `ChangeType` 등 공통 Pydantic 스키마
> - ChromaDB RAG 서비스 (두 모듈 모두 ChromaDB 사용, 각각 다른 collection)
> - SQLAlchemy DB 패턴 (Base, engine 생성, init_db 등)
> - asyncio.Queue 워커 패턴
> - 기존 `test_gen_agent`의 import를 `shared/`로 리다이렉트하여 하위호환 유지

> [!IMPORTANT]
> **Module B (test_gen_agent) 연동**: MQ 대신 `httpx`로 test_gen_agent의 `POST /api/v1/jobs` 엔드포인트를 직접 호출합니다. test_gen_agent 서버 URL은 설정으로 관리합니다.

> [!NOTE]
> **멱등성(Idempotency)**: 외부 Redis 대신 SQLite 테이블에 `event_id + commit_hash`를 기록하여 중복 방지합니다 (로컬 개발 환경에 맞춤).

> [!NOTE]
> **Jira/Git 외부 API**: Mock 서비스로 추상화하여, 실제 Jira/Git 서버 연동은 향후 설정만 변경하면 되도록 구현합니다.

---

## 3. 아키텍처 개요

```mermaid
flowchart TD
    CICD["CI/CD (Jenkins/GitLab)"] -->|POST /api/v1/webhook/deploy-success| A["FastAPI Server\n(cont_orch_agent)"]
    A -->|"202 Accepted (즉시 반환)"| CICD
    A --> Q["asyncio.Queue"]
    Q --> W["Background Worker"]
    
    W --> S1["Step 1: 멱등성 체크\n(SQLite)"]
    S1 --> S2["Step 2: Jira 컨텍스트 수집\n(Jira API / Mock)"]
    S2 --> S3["Step 3: Git Diff 조회\n(Git API / Mock)"]
    S3 --> S4["Step 4: ChromaDB 임베딩\n(sdlc_knowledge_base)"]
    S4 --> S5["Step 5: test_gen_agent 트리거\n(HTTP POST)"]
    
    S5 -->|"POST /api/v1/jobs"| TGA["test_gen_agent\n(기존 Module B)"]
    
    style A fill:#3498DB,color:#fff
    style W fill:#E67E22,color:#fff
    style S4 fill:#9B59B6,color:#fff
    style TGA fill:#27AE60,color:#fff
```

---

## 4. 공유 모듈(shared/) 추출 계획

### 추출 대상

| 공유 항목 | 원본 위치 (test_gen_agent) | 새 위치 (shared/) |
|----------|--------------------------|-------------------|
| `ChangedFile`, `ChangeType` | `src/models/schemas.py` | `shared/schemas.py` |
| `RAGService` (ChromaDB) | `src/core/rag_service.py` | `shared/rag_service.py` |
| DB 패턴 (Base, engine) | `src/models/database.py` | `shared/database.py` |
| asyncio.Queue 워커 패턴 | `src/workers/job_processor.py` | `shared/base_worker.py` |

### 리다이렉트 전략
- `test_gen_agent` 기존 코드의 import는 **변경하지 않음** (하위호환)
- `test_gen_agent`의 해당 파일에서 `from shared.xxx import *` 형태로 re-export
- `cont_orch_agent`는 직접 `shared/`에서 import

---

## 5. Proposed Changes

### 5.1 프로젝트 구조

```
ta-agent/
├── shared/                        # 🆕 공유 모듈
│   ├── __init__.py
│   ├── schemas.py                 # 공통 Pydantic 스키마
│   ├── rag_service.py             # ChromaDB RAG (collection명 파라미터화)
│   ├── database.py                # DB 엔진 팩토리, Base 클래스
│   └── base_worker.py             # asyncio.Queue 워커 베이스 클래스
│
├── cont_orch_agent/               # 🆕 Module A
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── config/
│   │   ├── __init__.py
│   │   └── settings.py
│   ├── src/
│   │   ├── __init__.py
│   │   ├── main.py                # FastAPI 앱
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   └── routes.py          # 웹훅 + 이벤트 조회 API
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── schemas.py         # 모듈 전용 스키마 (WebhookPayload 등)
│   │   │   └── database.py        # ORM 모델 (WebhookEventORM)
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── jira_client.py     # Jira API 추상화 + Mock
│   │   │   ├── git_client.py      # Git API 추상화 + Mock
│   │   │   ├── context_collector.py  # 컨텍스트 수집 오케스트레이션
│   │   │   └── job_dispatcher.py  # test_gen_agent HTTP 호출
│   │   ├── workers/
│   │   │   ├── __init__.py
│   │   │   └── event_processor.py # 비동기 이벤트 처리 워커
│   │   └── db/
│   │       ├── __init__.py
│   │       └── repository.py      # DB CRUD
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── test_context_collector.py
│   │   ├── test_jira_client.py
│   │   ├── test_webhook_api.py
│   │   └── test_idempotency.py
│   └── README.md
│
└── test_gen_agent/                # 기존 (import 리다이렉트만 추가)
```

---

## 7. Verification Plan

### Automated Tests
```bash
# shared 모듈 테스트
pytest shared/tests/ -v

# cont_orch_agent 테스트
cd cont_orch_agent && pytest tests/ -v

# test_gen_agent 하위호환 검증
cd test_gen_agent && pytest tests/ -v
```

### Manual Verification
1. **cont_orch_agent** 서버 기동: `uvicorn src.main:app --port 8001`
2. **test_gen_agent** 서버 기동: `uvicorn src.main:app --port 8000`
3. 웹훅 POST → cont_orch_agent가 컨텍스트 수집 후 test_gen_agent에 작업 전달 확인
4. 중복 웹훅 전송 시 멱등성 동작 확인
