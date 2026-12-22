# 데모 시나리오

환경 준비가 끝났다면([팀원 세팅](../setup/00-team-onboarding.md)) 시나리오를 골라 진행합니다.
시나리오마다 폴더 하나에 **대본, 동작 원리, 체크리스트, 리셋 절차, 작업 로그**를 함께 둡니다. 한 환경에서는 한 번에 한 시나리오만 돌립니다(같은 환경을 ① → 리셋 → ② 순으로 재사용할 수 있음).

| # | 시나리오 | 보여 주는 Datadog 기능 | 시간 | 상태 |
|---|---|---|---|---|
| 01 | [타임세일 트래픽 폭주 → DB 병목](./01-flash-sale-db/README.md) | Infra · APM · Logs · RUM · DBM · Composite Monitor · Bits AI SRE/Chat · Workflow Automation(Slack 승인) · MCP | 약 31분 | ✅ 공유 repo 실검증 2026-12-16 |
| 02 | [배포 후 결제 에러 급증](./02-bad-deploy/README.md) | APM(Deployment Tracking, Error Tracking) · Logs · RUM · Bits Autonomous Ops(조사 → 롤백 승인) · Workflow Automation(예비) · MCP | 약 18분 | ✅ 공유 repo 실검증 2026-12-22 |

## 한눈에 보는 동작 원리

| | ① 타임세일 DB 병목 | ② 배포 후 결제 에러 |
|---|---|---|
| **이야기** | 타임세일로 트래픽이 급증하며 결제가 멈춤. 원인이 두 개(인덱스 없는 인기상품 집계 쿼리, 세일가 반영 배치의 락)라 하나씩 분리해 해결 | backend-api v1.1.0("쿠폰 코드 대소문자 무시") 배포 직후 **쿠폰 없이 주문한 고객만** 500 → 배포가 원인임을 찾아 롤백, 코드 수정 PR |
| **준비** | `demo-control start` (k6 평시 트래픽: 분당 30회, 5명) | `demo-control coupon` (평시 + 주문 절반 쿠폰) → `demo-deploy 1.0.0` |
| **장애 주입** | `demo-control inject`: 트래픽 spike(분당 240회, 40명) + 인기상품 위젯 ON(기능 플래그 → backend 재시작) + 3분 뒤 `inventory-batch` Job 시작. Job은 상품 1,200개를 **트랜잭션 하나**로 개당 1.5초씩 갱신하고 마지막에 한 번 커밋 → 약 30분 동안 결제가 같은 상품 행 락을 기다림 | `demo-deploy 1.1.0`: `demo/bad-deploy` 브랜치로 빌드한 이미지로 backend-api만 교체. `couponCode.trim()`이 쿠폰 없는 요청에서 TypeError |
| **탐지 (Slack)** | 약 4분 뒤 Composite `결제 장애`(RUM [결제하기] 5분 평균 1.5초 초과 AND APM checkout p95 3초 초과). 별도로 `인기상품 API 지연 지속`(p95 1초, 3분), `DB 블로킹 세션 지속`(5분) | 약 5~6분 뒤 `checkout 에러율 > 5%` (실측 40~65%) |
| **분석** | Bits AI SRE 자동 조사(Composite에만 켬), DBM 블로킹·쿼리, APM 트레이스, RUM 세션 | Bits가 에러 시작 시각과 배포 이벤트(`deploy_tool:demo-deploy`)·`version` 태그를 비교해 "v1.1.0 배포가 원인" |
| **조치** | Datadog Workflow가 Slack에 승인 요청 → `위젯 OFF` → (MCP 인덱스 PR 시연) → `인덱스 적용 후 위젯 ON` → `블로킹 세션 종료`. 승인하면 Workflow가 GitHub Actions `demo-control`을 실행하고 약 3분 뒤 지표와 함께 Slack에 보고 | Bits가 Slack에 롤백 승인 요청 → Approve → 내 클러스터의 Private Action Runner(`ringdog-<env_id>`)가 `rollbackDeployment`(직전 revision = 1.0.0) → Verify Resolution. 코드 수정은 MCP 또는 Bits 제안 PR, **머지하지 않음** |
| **수동 대안** | `demo-control mitigate widget` / `mitigate session` / `fix-index` | 예비 Workflow `ringdog-share backend-api 롤백 (예비)` 또는 `demo-deploy 1.0.0` |
| **리셋** | `demo-control reset` (배치 Job 삭제, 인덱스 삭제·세일가 원복, 위젯 OFF, 시연 PR 닫기, 평시 트래픽) | `demo-deploy 1.0.0` → `demo-control start` |

각 단계의 대본·멘트·화면 경로는 시나리오 README에, Datadog 화면 설정은 같은 폴더의 `datadog-setup.md`(①은 Workflow 설정 `datadog-workflow.md`도)에 있습니다.

## 새 시나리오 만들기

같은 틀(준비 → 주입 → 탐지 → 조치 → 리셋)에 조각을 더하는 방법은 [새 데모 시나리오 추가하기](./adding-a-scenario.md)에 체크리스트로 정리했습니다.

### 후보 시나리오 (미착수)

| 후보 | 주요 기능 | 장애 주입 방법 (아이디어) |
|---|---|---|
| CI/CD Optimization | CI Visibility, Test Optimization, Quality Gates, DORA | flaky 테스트, 느린 빌드 단계 |
| 주문 처리 지연 | DSM, APM | order-consumer 지연/중지 → consumer lag |
| 정산 배치 지연 | Jobs Monitoring (Airflow, Spark) | 대량 데이터로 Spark 잡 지연/OOM |
| 응답은 정상인데 실제로는 장애 | Logs, APM | OpenSearch 연결 차단 → DB fallback |
| 트래픽 급증 / Pod OOM | Infra, APM, Workflow(스케일 아웃) | k6 부하, Chaos Mesh |
| 보안 공격 탐지 (별도 진행 중) | App and API Protection | 공유 repo 브랜치 `demo/ws1-aap`(PR #1) |

## 공통 규칙
- 환경은 사람마다 `env_id`로 따로 올립니다(동시 최대 4개). 누가 떠 있는지는 Actions **env** `list`(CLI: `bash scripts/demo-list.sh`)로 확인합니다.
- 시연이 끝나면 각 시나리오의 **리셋 절차**를 반드시 수행해 다음 사람이 같은 상태에서 시작하게 합니다. 다 쓰면 **env** `down`.
- 시연 중에는 `cd`를 다시 실행하지 않습니다(기능 플래그·트래픽·backend-api 버전이 기본값으로 돌아감).
- 시연용 PR(인덱스 PR, 수정 PR)은 머지하지 않고 닫습니다.
