# 📄 [SDD] Module A: Context Collector & Orchestrator 개발 명세서

## 1. 모듈 개요 (Overview)
`Context Collector & Orchestrator`는 사내 CI/CD 파이프라인(Jenkins, GitLab CI 등)의 배포 성공 이벤트를 수신하는 진입점(API Gateway)입니다. 배포 파이프라인의 속도를 저하시키지 않기 위해 **완전 비동기(Non-blocking)**로 동작합니다. 웹훅을 수신하면 변경된 코드의 Diff와 연관된 Jira 티켓의 요구사항을 수집하여 RAG(Vector DB)에 임베딩하고, 이후 백엔드 단위 테스트 생성을 위해 Message Queue에 작업을 할당(Orchestration)합니다.

## 2. 시스템 인터페이스 (System Interface)
* **Trigger 방식:** HTTP REST API (CI/CD Webhook)
* **통신 프로토콜:** 비동기 HTTP (수신 즉시 `202 Accepted` 반환)
* **외부 연동 (Outbound):**
  * **Jira API:** 커밋 메시지에 포함된 이슈 번호로 요구사항 조회
  * **Git/Bitbucket API:** 커밋 해시(Hash) 기반 코드 Diff 조회
  * **Vector DB:** 추출된 컨텍스트 임베딩 및 적재 (e.g., Milvus, ChromaDB)
  * **Message Queue:** `ai-test-pipeline.backend.gen.queue` 로 작업 발행 (Publish)

---

## 3. 데이터 모델 사양 (Data Models)

### 3.1 Input Payload (CI/CD Webhook 수신)
* **Endpoint:** `POST /api/v1/webhook/deploy-success`
* **Content-Type:** `application/json`
```json
{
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
}
```

### 3.2 Vector DB Document Schema (RAG 적재용)
* **Collection:** `sdlc_knowledge_base`
```json
{
  "doc_id": "PAY-1024_a1b2c3d4e5f6",
  "doc_type": "REQUIREMENT_AND_CODE",
  "content": "[Jira Title]: 결제 승인 타임아웃 예외 처리\n[Acceptance Criteria]: PG사 타임아웃 시 PaymentFailedException 발생...\n[Code Diff]: + if (pgResponse.isTimeout()) { throw new PaymentFailedException(); }",
  "metadata": {
    "repository": "company/core-payment-api",
    "author": "dev_kim@company.com",
    "commit_hash": "a1b2c3d4e5f6",
    "jira_ticket": "PAY-1024",
    "created_at": "2026-04-10T09:55:05Z"
  }
}
```

### 3.3 Output Payload (Message Queue 발행)
* **Target Queue:** `ai-test-pipeline.backend.gen.queue` (Module B 수신용)
```json
{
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
}
```

---

## 4. 핵심 처리 로직 (Processing Logic)

### Step 1: 비동기 웹훅 수신 및 조기 응답 (Non-blocking)
1. CI/CD로부터 `POST` 요청 수신.
2. 페이로드 유효성(Schema Validation) 검증.
3. 데이터베이스(또는 Redis)에 `event_id`를 기록하여 중복 호출(Idempotency) 방지.
4. **즉시 `HTTP 202 Accepted` 반환**하여 CI/CD 파이프라인의 블로킹(대기)을 해제.
5. 이후 작업은 백그라운드 스레드(또는 Celery/Sidekiq 등 비동기 워커)로 전달.

### Step 2: 컨텍스트 수집 (Context Aggregation)
1. **Jira 추출:** `message` 필드에서 정규식(Regex: `#[A-Z]+-[0-9]+`)을 사용해 Jira 티켓 번호(`PAY-1024`) 추출.
2. **Jira 연동:** 사내 Jira API를 호출하여 해당 티켓의 제목, 설명(Description), 인수 조건(Acceptance Criteria)을 Fetch.
3. **Git 연동:** Git 서버 API를 호출하여 `commit_hash`에 해당하는 소스코드 변경분(Diff) Fetch.

### Step 3: 벡터 DB 임베딩 (Knowledge Embedding)
1. 수집된 Jira 요구사항과 Git Diff를 하나의 텍스트 청크(Chunk)로 병합(Merge).
2. 사내 온프레미스 임베딩 모델(e.g., BGE-m3, OpenAI text-embedding-3-small 호환 API)을 호출하여 벡터 값 추출.
3. Vector DB(Milvus/Chroma)에 메타데이터와 함께 저장(Upsert).
   *(이 데이터는 향후 `Failure Analyst Agent`가 결함 원인을 추적할 때 RAG 컨텍스트로 사용됨)*

### Step 4: 오케스트레이션 및 MQ 발행 (Job Orchestration)
1. 수집된 정보를 바탕으로 백엔드 테스트 생성이 필요한지 판단(예: `.java`, `.py` 등 백엔드 소스 파일이 포함된 경우).
2. UUID를 생성하여 `job_id`를 발급.
3. Message Queue(`ai-test-pipeline.backend.gen.queue`)에 페이로드를 Publish하여 **Module B (Test Gen Agent)**를 백그라운드에서 트리거.

---

## 5. 예외 처리 및 방어 로직 (Guardrails)

1. **웹훅 멱등성 보장 (Idempotency Guard):** 네트워크 재시도로 인해 동일한 `event_id`나 `commit_hash`가 중복 수신될 경우, Redis의 중복 키(TTL 1시간)를 확인하여 두 번째 요청부터는 로직을 무시(Skip)합니다.
2. **외부 API 장애 Fallback:** Jira 또는 Git 서버 API가 일시적으로 응답하지 않는 경우(5xx 에러), 지수 백오프(Exponential Backoff) 알고리즘을 적용하여 최대 3회 재시도합니다. 최종 실패 시 DLQ(Dead Letter Queue)로 보내어 알림을 발생시킵니다.
3. **티켓 매핑 실패 예외:** 커밋 메시지에 Jira 티켓 번호가 누락되었거나 오타가 난 경우, 예외를 발생시키지 않고 "요구사항 정보 없음(Context Missing)" 상태로 Git Diff만 Vector DB에 임베딩한 뒤 파이프라인을 계속 진행합니다.