# Module B: Test Gen Agent 풀스택 구현 계획

## 1. 배경 및 목표

`module_a_spec.md` 기반으로 **Test Gen Agent**를 Python으로 풀스택 구현합니다.
개발자가 백엔드 코드(Java/Spring)를 커밋하면, AST 분석 → LLM 테스트 생성 → 샌드박스 검증 파이프라인을 비동기로 수행합니다.

---

## 2. User Review Required

> [!IMPORTANT]
> **메시지 브로커 제거 방안**: MQ 대신 **FastAPI + `asyncio.Queue`** 패턴을 채택합니다.
> - Module A(오케스트레이터)가 HTTP POST로 작업을 제출
> - 내부 `asyncio.Queue`에서 비동기로 작업을 소비/처리
> - 로컬 개발에 외부 인프라 의존성 없음
> - 향후 MQ 전환이 필요하면 Queue 추상 레이어만 교체

> [!WARNING]
> **LLM 엔드포인트 미확정**: LLM Service를 추상 인터페이스로 구현하고, 기본값으로 **Mock LLM**(사전 정의된 테스트 코드 반환)을 제공합니다. 향후 실제 엔드포인트 연결 시 `config/settings.py`에서 설정만 변경하면 됩니다.

> [!NOTE]
> **Docker 샌드박스**: 로컬에 Docker가 설치되어 있어야 샌드박스 검증이 동작합니다. Docker 미설치 시 "dry-run skip" 모드로 폴백합니다.

---

## 3. 아키텍처 개요

```mermaid
flowchart TD
    A["Module A (Orchestrator)"] -->|HTTP POST /api/v1/jobs| B["FastAPI Server"]
    B --> C["asyncio.Queue"]
    C --> D["Job Processor Worker"]
    D --> E["Step 1: AST Analyzer\n(javalang)"]
    E --> F["Step 2: Dependency Analyzer\n+ RAG (ChromaDB)"]
    F --> G["Step 3: LLM Test Generator"]
    G --> H["Step 4: Security Scanner"]
    H --> I["Step 5: Docker Sandbox\n(Compile & Run)"]
    I --> J["Step 6: Result Storage\n(SQLite)"]
    K["GET /api/v1/suggestions\n(Module E Polling)"]
    
    style B fill:#4A90D9,color:#fff
    style D fill:#E67E22,color:#fff
    style I fill:#C0392B,color:#fff
    style J fill:#27AE60,color:#fff
```

---

## 4. 기술 스택

| 영역 | 기술 | 이유 |
|------|------|------|
| **웹 프레임워크** | FastAPI | 비동기 지원, 자동 API 문서, 타입 안전 |
| **Java AST 분석** | `javalang` | 순수 Python Java 파서, 외부 의존성 없음 |
| **Vector DB (RAG)** | ChromaDB | 로컬 설치, Python 네이티브 |
| **로컬 DB** | SQLite (via SQLAlchemy) | 설치 불필요, 파일 기반 |
| **LLM 연동** | 추상 인터페이스 + Mock | 향후 엔드포인트 추가 대비 |
| **샌드박스** | Docker SDK (`docker-py`) | 격리 실행 환경 |
| **보안 스캐너** | `javalang` AST 기반 정적분석 | 악성 패턴 탐지 |
| **설정 관리** | Pydantic Settings | 환경변수/파일 기반 설정 |

---

## 5. Proposed Changes

### 5.1 프로젝트 구조

```
ta-agent/
├── pyproject.toml
├── requirements.txt
├── config/
│   └── settings.py              # Pydantic Settings (DB, LLM, Docker 등)
├── src/
│   ├── __init__.py
│   ├── main.py                  # FastAPI 앱 + lifespan (Queue Worker 시작)
│   ├── api/
│   │   ├── __init__.py
│   │   └── routes.py            # REST API 엔드포인트
│   ├── models/
│   │   ├── __init__.py
│   │   ├── schemas.py           # Pydantic Input/Output 스키마
│   │   └── database.py          # SQLAlchemy ORM 모델 + 엔진 설정
│   ├── core/
│   │   ├── __init__.py
│   │   ├── ast_analyzer.py      # Java AST 분석 (javalang)
│   │   ├── dependency_analyzer.py  # 의존성 추출
│   │   ├── rag_service.py       # ChromaDB RAG 서비스
│   │   ├── llm_service.py       # LLM 추상 인터페이스 + Mock
│   │   ├── sandbox.py           # Docker 샌드박스 관리
│   │   ├── security_scanner.py  # 보안 정책 정적분석
│   │   └── test_pipeline.py     # 전체 파이프라인 오케스트레이션
│   ├── workers/
│   │   ├── __init__.py
│   │   └── job_processor.py     # asyncio.Queue Consumer
│   └── db/
│       ├── __init__.py
│       └── repository.py        # DB CRUD 연산
├── docker/
│   └── Dockerfile.sandbox       # 샌드박스 컨테이너 이미지
├── tests/
│   ├── __init__.py
│   ├── test_ast_analyzer.py
│   ├── test_security_scanner.py
│   ├── test_pipeline.py
│   └── fixtures/
│       └── PaymentService.java  # 테스트용 Java 파일
└── README.md
```

---

## 6. 메시지 브로커 제거 검토 결과

### 결론: **FastAPI + asyncio.Queue로 대체 가능**

| 항목 | MQ 방식 | FastAPI + asyncio.Queue |
|------|---------|------------------------|
| **외부 인프라** | RabbitMQ/Kafka 필요 | 불필요 |
| **작업 영속성** | 브로커가 보장 | 프로세스 재시작 시 유실 (SQLite에 상태 기록으로 보완) |
| **확장성** | 다수 워커 분산 가능 | 단일 프로세스 내 비동기 처리 |
| **전환 용이성** | - | Queue 추상 레이어로 향후 MQ 전환 가능 |

**영속성 보완 방안**:
- 작업 수신 시 즉시 SQLite `jobs` 테이블에 `QUEUED` 상태로 기록
- 서버 재시작 시 `QUEUED`/`PROCESSING` 상태 작업 자동 재큐잉
- 이를 통해 MQ 수준의 "at-least-once" 보장 근사 구현

---

## 7. Open Questions

> [!IMPORTANT]
> **Java 소스 파일 접근**: 변경된 Java 파일(`changed_files[].file_path`)을 어떻게 읽나요?
> - 옵션 A: Git 리포지토리 경로를 설정에 지정하고, `commit_hash`로 체크아웃하여 파일 읽기
> - 옵션 B: Job payload에 파일 내용(`content` 필드)을 포함시키기
> - **현재 계획: 옵션 A** (Git 리포지토리 경로 설정 방식)

---

## 8. Verification Plan

### Automated Tests
```bash
# 단위 테스트 실행
pytest tests/ -v

# AST 분석 검증 (PaymentService.java 파싱)
pytest tests/test_ast_analyzer.py -v

# 보안 스캐너 검증
pytest tests/test_security_scanner.py -v

# 통합 테스트 (Mock LLM + SQLite)
pytest tests/test_pipeline.py -v
```

### Manual Verification
1. `uvicorn src.main:app --reload`로 서버 기동
2. Swagger UI (`/docs`)에서 API 엔드포인트 테스트
3. `POST /api/v1/jobs`로 샘플 작업 제출
4. `GET /api/v1/jobs/{job_id}`로 처리 상태 확인
5. `GET /api/v1/suggestions`로 생성된 테스트 제안 확인
