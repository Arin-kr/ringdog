# 시나리오 ① 자동 대처 (Datadog Workflow Automation)

> **개발 repo 전용(개발 중).** 공유 repo(`ringdog-demo`)에는 포함하지 않습니다. 공유 repo의 시연은 사람이 `demo-control.sh`로 대처하는 수동 흐름입니다([README](./README.md)).
> 모니터 알림 → Slack 승인 버튼 → GitHub Actions `demo-control`을 자동으로 잇는 설정입니다 (최초 1회, repo 관리자).
> **public repo 주의:** Connection ID, Slack 채널 ID, org ID, 토큰 값은 문서와 커밋에 남기지 않습니다. `<...>` 자리표시는 본인 환경 값으로 바꿔 쓰고 값 자체는 저장하지 않습니다.
> Slack 연동과 Bits AI SRE는 [datadog-setup.md](./datadog-setup.md)를 먼저 끝냅니다.

## 환경(env_id) 주의

Workflow는 GitHub Actions의 `demo-control.yml`을 호출하므로 **필수 입력 `env_id`를 함께 넘겨야** 합니다. 모니터는 환경별 multi-alert이므로 트리거 알림의 `{{env.name}}`(`demo-<id>`)에서 `<id>`를 얻어 `env_id`로 넣습니다. 아래 표의 inputs와 쿼리는 이 전제로 읽습니다.

Workflow의 "Make a decision" 버튼을 누르는 사람은 Slack 계정이 Datadog 계정과 연결되어 있어야 합니다 (첫 클릭 때 안내됨).

## 1. GitHub Connection

경로: Datadog → **Actions** → **Workflow Automation** → **Connections** → **New Connection** → **GitHub**

| 항목 | 값 |
|---|---|
| Connection 이름 | `ringdog-github` (Connection ID는 `<CONNECTION_ID>`로만 취급) |
| 인증 방식 | Personal Access Token (fine-grained) |
| Repository access | **`ringdog` 하나만** (Only select repositories) |
| 권한 | Actions: **Read and write**, Contents: **Read** (그 외 없음) |
| 만료 | 데모 기간에 맞춰 짧게 |

토큰 값은 Datadog에 붙여 넣고 끝냅니다. 문서·채팅·커밋에 남기지 않습니다.

## 2. 1차 Workflow `ringdog 인기상품 장애 대응`

완화(위젯 OFF) + 근본 수정(인덱스 적용 + 위젯 ON), 사람 승인 2번.

경로: **Workflow Automation** → **New Workflow**. 이름 `ringdog 인기상품 장애 대응`, 트리거 **Monitor**(모니터 `인기상품 API 지연 지속`).
GitHub 액션은 1절 Connection `<CONNECTION_ID>`를 선택합니다. Slack 액션의 채널은 `#<데모 채널>`입니다.

| # | 액션 | 설정 |
|---|---|---|
| 1 | Slack: Make a decision | 메시지 "`{{ Source.monitor.name }}` — 인기상품 위젯을 끌까요? 코드 버전은 그대로이고 기능 플래그만 끕니다.", 버튼 `위젯 OFF` / `무시`, timeout 10분 |
| 2 | 분기 | `무시` 또는 timeout → Slack "수동 대응 필요" 후 종료 |
| 3 | GitHub: Trigger workflow run | workflow `demo-control.yml`, ref `main`, inputs `{"env_id":"<id>","action":"mitigate","target":"widget"}` |
| 4 | Sleep | 180초 |
| 5 | Datadog: Query metric | RDS CPU `aws.rds.cpuutilization{dbinstanceidentifier:ringdog-<id>}`, 인기상품 p95 `<TRENDING_P95_QUERY>` (실환경 Task 17에서 확정) |
| 6 | Slack: Send message | "위젯 OFF 완료. RDS CPU `{{...}}`%, 인기상품 p95 `{{...}}`s. 근본 수정(인덱스) PR을 준비하세요" |
| 7 | Slack: Make a decision | 메시지 "인덱스 PR과 같은 인덱스(`orders_created_at_idx`, `order_items_order_id_idx`)를 적용하고 위젯을 다시 켤까요? PR은 머지하지 않습니다.", 버튼 `인덱스 적용 후 위젯 ON` / `나중에`, timeout 15분 |
| 8 | 분기 | `나중에` 또는 timeout → Slack "위젯 OFF 상태 유지" 후 종료 |
| 9 | GitHub: Trigger workflow run | workflow `demo-control.yml`, ref `main`, inputs `{"env_id":"<id>","action":"fix-index"}` |
| 10 | Sleep | 180초 |
| 11 | Datadog: Query metric | 5단계와 같은 쿼리 |
| 12 | Slack: Send message | "원인 ① 해결: 인덱스 적용 + 위젯 ON. 인기상품 p95 `{{...}}`s, RDS CPU `{{...}}`%" |

`{{...}}`는 5·11단계 Query metric 단계의 출력 변수로, 편집기의 변수 선택기에서 고릅니다.

주의: 7단계의 PR(브랜치 `demo/fix-index-<env_id>-<날짜>`)은 시연 중 MCP가 만드는 것이며 **절대 main에 머지하지 않습니다**. 머지하면 cd.yml이 실행됩니다. DB에는 9단계의 `fix-index`가 같은 인덱스를 직접 만들고, `reset`이 지우고 PR을 닫습니다.

## 3. 2차 Workflow `ringdog 배치 세션 종료`

2절의 1~6단계와 같은 구조입니다. 트리거 모니터는 `DB 블로킹 세션 지속`입니다.

| # | 액션 | 설정 |
|---|---|---|
| 1 | Slack: Make a decision | 메시지 "`{{ Source.monitor.name }}` — 세일가 반영 배치 세션을 끊을까요? 진행 중이던 세일가 반영은 롤백되고, 안전 모드(50개씩 커밋)로 자동 재실행합니다.", 버튼 `블로킹 세션 종료` / `무시`, **timeout 30분** |
| 2 | 분기 | `무시` 또는 timeout → Slack "수동 대응 필요" 후 종료 |
| 3 | GitHub: Trigger workflow run | workflow `demo-control.yml`, ref `main`, inputs `{"env_id":"<id>","action":"mitigate","target":"session"}` |
| 4 | Sleep | 180초 |
| 5 | Datadog: Query metric | checkout p95 `<CHECKOUT_P95_QUERY>`, `ringdog.db.blocking_sessions`, 배치 완료 로그 수 `service:inventory-batch "세일가 반영 완료"` |
| 6 | Slack: Send message | "결제 회복: checkout p95 `{{...}}`s, 블로킹 세션 `{{...}}`, 세일가 반영 완료" |

timeout을 30분으로 두는 이유: 알림이 장애 주입 후 11분 무렵 먼저 도착하고 시연자는 27분 무렵에 처리하므로, 그동안 승인 대기가 만료되면 안 됩니다.

**블로킹 세션 지표와 세션 종료 범위가 다릅니다.**
- Agent 메트릭 `ringdog.db.blocking_sessions`는 "다른 세션을 막고 있고 트랜잭션이 30초 넘게 열려 있는" **모든** 세션을 셉니다 (일부러 넓게 잡음).
- `demo-control mitigate session`은 그중 `application_name`이 `inventory-batch`인 세션만 끊습니다.
- 따라서 배치가 아닌 다른 세션이 막고 있으면 알림은 오지만 종료는 아무것도 끊지 않을 수 있습니다. 이때는 DBM Blocking 트리로 원인을 직접 확인합니다.

배치 Job 이름은 장애 모드 `inventory-batch`, 안전 모드 `inventory-batch-safe`이고, 모드는 라벨 `batch-mode: fault|safe`로 구분합니다. 장애 모드 시작 로그는 "세일가 반영 시작: 대상 1,200개"이며 모드를 암시하는 문구가 없습니다 (관객이 로그에서 배치를 직접 발견하는 장면).

## 4. Workflow 내보내기

각 Workflow 편집 화면 → **Export JSON**. 내려받은 JSON에서 Connection ID, Slack 채널 ID, org ID를 자리표시(`<CONNECTION_ID>`, `<SLACK_CHANNEL_ID>`, `<ORG_ID>`)로 바꾼 뒤 커밋합니다.

| Workflow | 저장 위치 |
|---|---|
| `ringdog 인기상품 장애 대응` | `datadog/workflows/mitigate-widget.json` |
| `ringdog 배치 세션 종료` | `datadog/workflows/mitigate-session.json` |

커밋 전 `grep -nE '[0-9]{12}|xoxb-|ghp_|github_pat_'`로 남은 값이 없는지 확인합니다.

