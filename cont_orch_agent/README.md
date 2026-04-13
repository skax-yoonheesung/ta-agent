# Context Collector & Orchestrator (Module A)

> CI/CD 배포 성공 이벤트를 수신하여 컨텍스트를 수집하고, 테스트 생성을 오케스트레이션합니다.

## 🏗 아키텍처

```
[CI/CD Pipeline] ──POST──▶ [FastAPI :8001]
                                  │
                        ┌─────────┴─────────┐
                        ▼                   ▼
                  202 Accepted        asyncio.Queue
                  (즉시 반환)              │
                                     [Background Worker]
                                           │
                              ┌────────────┼────────────┐
                              ▼            ▼            ▼
                         [Jira API]  [Git API]   [ChromaDB]
                         (컨텍스트)   (Diff)     (임베딩)
                              │            │            │
                              └────────────┼────────────┘
                                           ▼
                              [test_gen_agent :8000]
                              (HTTP POST /api/v1/jobs)
```

## ⚡ 빠른 시작

### 1. 환경 설정

```bash
# Python 가상환경 생성
python -m venv venv
source venv/bin/activate

# 의존성 설치
pip install -r requirements.txt
```

### 2. 서버 실행

```bash
# Module A (Orchestrator) - 포트 8001
uvicorn src.main:app --port 8001 --reload

# Module B (Test Gen Agent) - 포트 8000 (별도 터미널)
cd ../test_gen_agent
uvicorn src.main:app --port 8000 --reload
```

### 3. API 문서
- Orchestrator: http://localhost:8001/docs
- Test Gen Agent: http://localhost:8000/docs

## 📡 API 엔드포인트

| Method | Path | 설명 |
|--------|------|------|
| `POST` | `/api/v1/webhook/deploy-success` | 배포 성공 웹훅 수신 (202 즉시 반환) |
| `GET` | `/api/v1/events/{event_id}` | 이벤트 처리 상태 조회 |
| `GET` | `/api/v1/events` | 이벤트 목록 조회 |
| `GET` | `/api/v1/health` | 헬스체크 |

### 웹훅 전송 예시

```bash
curl -X POST http://localhost:8001/api/v1/webhook/deploy-success \
  -H "Content-Type: application/json" \
  -d '{
    "event_id": "evt_ci_987654321",
    "repository": "company/core-payment-api",
    "commit_hash": "a1b2c3d4e5f6",
    "author": "dev_kim@company.com",
    "message": "feat(payment): 결제 승인 로직에 예외 처리 추가 (#PAY-1024)",
    "changed_files": [
      {
        "file_path": "src/main/java/com/api/payment/PaymentService.java",
        "change_type": "MODIFIED"
      }
    ],
    "deploy_environment": "INTEGRATION",
    "deploy_status": "SUCCESS",
    "timestamp": "2026-04-10T09:55:00Z"
  }'
```

## 🔧 설정

환경변수 (`COA_` prefix):

| 변수 | 기본값 | 설명 |
|------|--------|------|
| `COA_DEBUG` | `false` | 디버그 모드 |
| `COA_JIRA_PROVIDER` | `mock` | Jira 클라이언트 (`mock`/`http`) |
| `COA_JIRA_BASE_URL` | - | Jira 서버 URL |
| `COA_JIRA_API_TOKEN` | - | Jira API 토큰 |
| `COA_GIT_PROVIDER` | `mock` | Git 클라이언트 (`mock`/`http`) |
| `COA_GIT_BASE_URL` | - | Git 서버 URL |
| `COA_GIT_API_TOKEN` | - | Git API 토큰 |
| `COA_TEST_GEN_AGENT_URL` | `http://localhost:8000` | test_gen_agent URL |
| `COA_WORKER_CONCURRENCY` | `2` | 동시 처리 워커 수 |

## 🧪 테스트

```bash
pytest tests/ -v
```

## 🔗 shared 모듈 (공유)

`test_gen_agent`와 공유하는 코드는 `../shared/`에 있습니다:
- `shared/schemas.py` - 공통 Pydantic 스키마 (ChangedFile, JobPayload)
- `shared/rag_service.py` - ChromaDB RAG 서비스
- `shared/base_worker.py` - asyncio.Queue 워커 베이스
- `shared/database.py` - SQLAlchemy DB 유틸리티

## 📁 프로젝트 구조

```
cont_orch_agent/
├── config/settings.py              # 앱 설정
├── src/
│   ├── main.py                     # FastAPI 앱
│   ├── api/routes.py               # 웹훅 + 이벤트 API
│   ├── models/
│   │   ├── schemas.py              # 웹훅 전용 스키마
│   │   └── database.py             # ORM 모델
│   ├── core/
│   │   ├── jira_client.py          # Jira API (Mock/HTTP)
│   │   ├── git_client.py           # Git API (Mock/HTTP)
│   │   ├── context_collector.py    # 컨텍스트 수집 파이프라인
│   │   └── job_dispatcher.py       # test_gen_agent HTTP 트리거
│   ├── workers/event_processor.py  # 비동기 이벤트 워커
│   └── db/repository.py            # DB CRUD
├── tests/
└── requirements.txt
```
