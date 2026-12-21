# 데모 시나리오

환경 준비가 끝났다면([setup](../README.md#시작하기-순서대로)) 시나리오를 골라 진행합니다.
시나리오마다 폴더 하나에 **대본, 체크리스트, 리셋 절차, 진행 현황**을 함께 둡니다.

| # | 시나리오 | 주요 기능 | 상태 |
|---|---|---|---|
| 01 | [타임세일 트래픽 폭주 → DB 병목](./01-flash-sale-db/README.md) | Infra, APM, Logs, RUM, DBM, Bits AI SRE/Chat, Workflow Automation, MCP | ✅ 공유 repo 실검증 2026-12-16 — 공통 기반 포함 |
| 02 | [배포 후 결제 에러 급증](./02-bad-deploy/README.md) | APM, RUM, Logs, Bits Autonomous Ops(Detection·Investigation·Remediation), Workflow Automation(예비), MCP | 🔄 개발 repo 리허설 2026-12-14, 공유 repo 추가 2026-12-21(실검증 대기) — ① 환경 재사용 |

## 후보 시나리오 (미착수)

| 후보 | 주요 기능 | 장애 주입 방법 (예정) |
|---|---|---|
| CI/CD Optimization | CI Visibility, Test Optimization, Quality Gates, DORA | flaky 테스트, 느린 빌드 단계 (① 설계 7.1) |
| 주문 처리 지연 | DSM, APM | order-consumer 지연/중지 → consumer lag (① 설계 7.2) |
| 정산 배치 지연 | Jobs Monitoring (Airflow, Spark) | 대량 데이터로 Spark 잡 지연/OOM (① 설계 7.3) |
| 응답은 정상인데 실제로는 장애 | Logs, APM | OpenSearch 연결 차단 → DB fallback |
| 트래픽 급증 / Pod OOM | Infra, APM, Workflow(스케일 아웃) | k6 부하, Chaos Mesh |

## 공통 규칙
- 환경은 사람마다 `env_id`로 따로 올립니다(동시 최대 4개). 누가 떠 있는지는 `bash scripts/demo-list.sh`로 확인합니다.
- 시연이 끝나면 각 시나리오 문서의 **리셋 절차**를 반드시 수행해서 다음 사람이 같은 상태에서 시작할 수 있게 합니다.
