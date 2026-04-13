📄 [SDD] Module B: Test Gen Agent (백엔드 단위 테스트) 개발 명세서
1. 모듈 개요 (Overview)
Test Gen Agent는 CI/CD 배포 파이프라인과 완벽히 분리되어 **비동기 백그라운드(Shadow Mode)**로 동작하는 지능형 워커(Worker)입니다. 개발자가 백엔드 코드(Java/Spring 등)를 커밋하면, AST(추상 구문 트리) 기반으로 핵심 비즈니스 로직만 추출한 뒤, LLM과 RAG를 활용해 JUnit5 + Mockito 기반의 단위 테스트를 생성하고 샌드박스에서 검증(컴파일 및 실행)합니다.

2. 시스템 인터페이스 (System Interface)
Trigger 방식: 메인 오케스트레이터(Module A)로부터 Message Queue(예: RabbitMQ, Kafka, AWS SQS) 구독을 통해 작업을 할당받음.

Queue Name: ai-test-pipeline.backend.gen.queue

통신 프로토콜: Asynchronous Worker (Consumer)

3. 데이터 모델 사양 (Data Models)
3.1 Input Payload (Message Queue 수신)
JSON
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
3.2 Output Data Schema (DB 저장 - 제안 캐싱용)
Collection / Table: test_suggestions

JSON
{
  "suggestion_id": "sug_55432",
  "job_id": "job_be_98765",
  "author": "dev_kim@company.com",
  "target_class": "com.api.payment.PaymentService",
  "generated_test_code": "package com.api.payment;\n\nimport org.junit.jupiter.api.Test;\n...",
  "test_framework": "JUnit5",
  "execution_status": "SUCCESS",
  "coverage_metrics": {
    "line_coverage": 85.5,
    "branch_coverage": 70.0
  },
  "created_at": "2026-04-10T11:00:00Z"
}
4. 핵심 처리 로직 (Processing Logic)
Step 1: AST 기반 분석 및 대상 필터링 (Test Impact Analysis)
무분별한 LLM 호출을 막기 위해 변경된 코드의 구조를 분석합니다.

JavaParser 또는 Eclipse JDT를 사용하여 PaymentService.java의 AST를 추출합니다.

필터링 룰: * 단순 Getter/Setter, 빈 생성자, 단순 CRUD(단일 Repository 호출 후 반환) 메서드는 테스트 생성 대상에서 제외합니다.

if-else 분기문이 존재하거나, 외부 API 연동 로직, 복잡한 계산식(예: 금리/포인트 계산)이 포함된 핵심 비즈니스 메서드만 식별합니다.

Step 2: 의존성 분석 및 RAG 컨텍스트 병합
LLM이 테스트를 정확히 짤 수 있도록 주변 문맥을 수집합니다.

식별된 타겟 메서드가 의존하는(Inject 받는) 클래스/인터페이스(PaymentRepository, ExternalPGClient 등)의 시그니처를 추출합니다.

Vector DB(RAG)를 호출하여 연관된 Jira 요구사항(PAY-1024의 Acceptance Criteria)을 가져옵니다.

Step 3: LLM 기반 단위 테스트 생성 (Prompting)
준비된 컨텍스트를 바탕으로 사내 온프레미스 LLM(또는 Enterprise API)에 추론을 요청합니다.

[System Prompt Structure]

Plaintext
당신은 Senior Java Backend QA Engineer입니다.
다음 제공된 비즈니스 로직에 대한 JUnit5 및 Mockito 기반 단위 테스트 코드를 작성하십시오.

[제약 사항]
1. @ExtendWith(MockitoExtension.class)를 사용할 것.
2. Given-When-Then 패턴(BDD 스타일)으로 주석을 달아 작성할 것.
3. Edge Case(예: Null 입력, 외부 API 타임아웃 예외 발생)를 포함하여 최소 3개의 @Test 메서드를 작성할 것.
4. 마크다운 코드 블록(```java) 안에만 결과물을 출력할 것.

[컨텍스트]
- Target Class: PaymentService.java
- Dependencies: ExternalPGClient.java (가짜 응답을 Mocking할 것)
- Jira Requirement: "결제 승인 시 외부 PG사 타임아웃이 발생하면 PaymentFailedException을 던져야 한다."

[Target Code]
{Target Method Code...}
Step 4: 샌드박스 컴파일 및 실행 검증 (Dry-run & Coverage)
LLM이 생성한 코드가 환각(Hallucination)으로 인해 문법 오류가 없는지, 실제 동작하는지 검증합니다.

격리 환경 (Sandbox): Docker Testcontainers 등을 활용하여 원본 프로젝트와 격리된 컨테이너를 스핀업합니다.

코드 주입: 생성된 PaymentServiceTest.java를 컨테이너 내 테스트 디렉토리에 주입합니다.

컴파일 체크: javac를 통해 문법 유효성(Syntax Error) 및 의존성 임포트 오류를 1차 확인합니다. 오류 발생 시 LLM에 에러 로그를 주고 1회 재시도(Retry)합니다.

실행 및 커버리지 측정: gradlew test jacocoTestReport 명령을 실행합니다.

결과 판정: 빌드가 성공하고(Test Pass), JaCoCo 커버리지가 일정 수준 이상 확보된 경우에만 DB에 SUCCESS 상태로 저장합니다.

Step 5: 종료 처리
샌드박스 컨테이너를 파기(Terminate)합니다.

성공적으로 저장된 테스트 건에 대해 Module E (IDE Code Assistant)가 아침에 폴링(Polling)해 갈 수 있도록 상태를 대기(Pending)로 둡니다.

5. 예외 처리 및 방어 로직 (Guardrails)
무한 루프 방지 (Timeout Guard): 샌드박스 내 테스트 실행 시간이 30초를 초과하면 무한 루프 또는 데드락으로 간주하고 프로세스를 강제 종료(SIGKILL) 및 FAIL 처리합니다.

LLM Hallucination 방어 (컴파일러 피드백): 존재하지 않는 라이브러리나 메서드를 Mocking한 경우, 샌드박스 컴파일 에러 로그를 파싱하여 LLM에게 "다음 컴파일 에러를 수정해서 다시 작성해"라고 최대 2회까지만 Self-Correction 루프를 돌립니다.

보안 제약 (Security Policy): 생성된 테스트 코드 내에 System.exit(), 파일 시스템 I/O 삭제(File.delete()), 네트워크 외부 아웃바운드 호출 시도를 감지하는 정적 분석기(AST 스캐너)를 샌드박스 실행 직전에 배치하여 악성 코드를 차단합니다.

6. 필요 기술 스택 (Tech Stack)
언어 & 프레임워크: Java 17+, Spring Boot, Python (Agent Orchestration)

코드 분석 (AST): JavaParser, Eclipse JDT

테스트 도구: JUnit 5, Mockito, JaCoCo

샌드박스 인프라: Docker SDK, Testcontainers

LLM & RAG 연동: LangChain4j / LlamaIndex (모델: Qwen 3.5 등 온프레미스 LLM 연동)

메시지 브로커: RabbitMQ / Apache Kafka