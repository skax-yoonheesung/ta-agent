# Test Gen Agent (Module B)

> 지능형 백엔드 단위 테스트 자동 생성 에이전트

Java/Spring 코드의 커밋을 분석하여 **JUnit5 + Mockito** 기반 단위 테스트를 자동으로 생성하고, Docker 샌드박스에서 검증합니다.

## 🏗 아키텍처

```
[Module A] ──HTTP POST──▶ [FastAPI] ──▶ [asyncio.Queue]
                                              │
                                      ┌───────┴───────┐
                                      ▼               ▼
                                  [Worker 1]      [Worker 2]
                                      │
                          ┌───────────┼───────────┐
                          ▼           ▼           ▼
                    [AST Analyzer] [RAG/ChromaDB] [LLM Service]
                          │           │           │
                          └───────────┼───────────┘
                                      ▼
                              [Security Scanner]
                                      ▼
                            [Docker Sandbox]
                                      ▼
                              [SQLite DB] ──▶ [Module E Polling]
```

## ⚡ 빠른 시작

### 1. 환경 설정

```bash
# Python 가상환경 생성
python -m venv venv
source venv/bin/activate  # macOS/Linux

# 의존성 설치
pip install -r requirements.txt
```

### 2. 서버 실행

```bash
# 개발 모드 (auto-reload)
uvicorn src.main:app --reload --port 8000

# 프로덕션 모드
uvicorn src.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### 3. API 문서 확인

서버 실행 후 → http://localhost:8000/docs (Swagger UI)

### 4. Docker 샌드박스 설정 (선택)

```bash
# 샌드박스 이미지 빌드
docker build -t ta-agent-sandbox -f docker/Dockerfile.sandbox docker/
```

## 📡 API 엔드포인트

| Method | Path | 설명 |
|--------|------|------|
| `POST` | `/api/v1/jobs` | 테스트 생성 작업 제출 |
| `GET`  | `/api/v1/jobs/{job_id}` | 작업 상태 조회 |
| `GET`  | `/api/v1/suggestions` | 테스트 제안 목록 (Module E 폴링) |
| `GET`  | `/api/v1/suggestions/{id}` | 개별 제안 상세 |
| `PATCH`| `/api/v1/suggestions/{id}` | 제안 상태 업데이트 |
| `GET`  | `/api/v1/health` | 헬스체크 |

### 작업 제출 예시

```bash
curl -X POST http://localhost:8000/api/v1/jobs \
  -H "Content-Type: application/json" \
  -d '{
    "job_id": "job_be_98765",
    "commit_hash": "a1b2c3d4e5f6",
    "author": "dev_kim@company.com",
    "changed_files": [
      {
        "file_path": "src/main/java/com/api/payment/PaymentService.java",
        "change_type": "MODIFIED"
      }
    ],
    "jira_ticket": "PAY-1024"
  }'
```

## 🔧 설정

환경변수 (`.env` 파일 또는 시스템 환경변수):

| 변수 | 기본값 | 설명 |
|------|--------|------|
| `TA_DEBUG` | `false` | 디버그 모드 |
| `TA_LLM_PROVIDER` | `mock` | LLM 프로바이더 (`mock`/`http`) |
| `TA_LLM_ENDPOINT_URL` | - | LLM API 엔드포인트 URL |
| `TA_LLM_API_KEY` | - | LLM API 키 |
| `TA_GIT_REPO_PATH` | - | Java 프로젝트 Git 리포 경로 |
| `TA_SANDBOX_ENABLED` | `true` | Docker 샌드박스 사용 여부 |
| `TA_WORKER_CONCURRENCY` | `2` | 동시 처리 워커 수 |

## 🧪 테스트

```bash
# 전체 테스트
pytest tests/ -v

# 특정 테스트
pytest tests/test_ast_analyzer.py -v
pytest tests/test_security_scanner.py -v
pytest tests/test_pipeline.py -v
```

## 📁 프로젝트 구조

```
ta-agent/
├── config/settings.py           # 앱 설정
├── src/
│   ├── main.py                  # FastAPI 앱
│   ├── api/routes.py            # REST API
│   ├── models/
│   │   ├── schemas.py           # Pydantic 스키마
│   │   └── database.py          # SQLAlchemy ORM
│   ├── core/
│   │   ├── ast_analyzer.py      # Java AST 분석
│   │   ├── dependency_analyzer.py
│   │   ├── rag_service.py       # ChromaDB RAG
│   │   ├── llm_service.py       # LLM (Mock/HTTP)
│   │   ├── security_scanner.py  # 보안 스캐너
│   │   ├── sandbox.py           # Docker 샌드박스
│   │   └── test_pipeline.py     # 파이프라인 오케스트레이터
│   ├── workers/job_processor.py # 비동기 Queue 워커
│   └── db/repository.py         # DB CRUD
├── docker/Dockerfile.sandbox    # 샌드박스 이미지
├── tests/                       # 테스트 코드
└── requirements.txt
```

## 🔌 LLM 연동

현재 Mock 모드로 동작합니다. 실제 LLM 연동 시:

```env
TA_LLM_PROVIDER=http
TA_LLM_ENDPOINT_URL=http://your-llm-server:8080
TA_LLM_API_KEY=your-api-key
TA_LLM_MODEL_NAME=qwen-3.5
```

OpenAI 호환 API 형식(`/v1/chat/completions`)을 지원합니다.
