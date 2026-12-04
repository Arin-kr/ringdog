# 시나리오 ① 자동 대처 (Datadog Workflow Automation)

> **개발 repo 전용(개발 중).** 공유 repo(`ringdog-demo`)에는 포함하지 않습니다. 공유 repo의 시연은 사람이 `demo-control.sh`로 대처하는 수동 흐름입니다([README](./README.md)).
> 모니터 알림 → Slack 승인 버튼 → GitHub Actions `demo-control`을 자동으로 잇는 설정입니다. Workflow는 화면에서 만들지 않고 **정의 파일(`datadog/workflows/*.json`)을 `scripts/datadog-workflows.sh`로 반영**합니다.
> **public repo 주의:** Connection ID, Slack 채널 ID, org ID, 토큰 값은 문서와 커밋에 남기지 않습니다. `<...>` 자리표시는 본인 환경 값으로 바꿔 쓰고 값 자체는 저장하지 않습니다.
> Slack 연동과 Bits AI SRE는 [datadog-setup.md](./datadog-setup.md)를 먼저 끝냅니다.

## 환경(env_id) 주의

Workflow는 GitHub Actions의 `demo-control.yml`을 호출하므로 **필수 입력 `env_id`를 함께 넘겨야** 합니다. 모니터는 환경별 multi-alert이고, 모니터 메시지의 호출 줄이 `{{env.name}}`(`demo-<id>`)을 Workflow 입력 `env_name`으로 넘깁니다. 첫 단계 `Resolve_env`가 여기서 `<id>`를 꺼내 이후 단계의 `env_id`와 쿼리에 씁니다.

**허용 환경만 반응합니다 (공용 org 보호).** 같은 org의 다른 사람 환경(`demo-<다른 id>`)에서 Alert가 나도 Workflow가 돌지 않도록 두 겹으로 막습니다.
- 모니터 호출 줄: `{{#is_alert}}{{#is_exact_match "env.name" "demo-<허용 id>"}}@workflow-...{{/is_exact_match}}{{/is_alert}}` — 허용 환경의 Alert일 때만 호출.
- Workflow 안 `Resolve_env`/`Check_env`: 허용 목록 밖이면 Slack에 "자동 대처 대상 아님" 한 줄만 보내고 끝. 화면에서 직접 실행했거나 모니터 줄이 잘못 고쳐졌을 때만 보이는 안전장치입니다.

Workflow는 반영에 쓴 **Application Key 주인 계정 권한으로 실행**됩니다(Slack·GitHub 실행 기록에 그 계정이 남음).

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

정의: `datadog/workflows/mitigate-widget.json` (handle `ringdog-mitigate-widget`). 트리거 모니터 `[RingDog demo {{env.name}}] 인기상품 API 지연 지속`.
완화(위젯 OFF) + 근본 수정(인덱스 적용 + 위젯 ON), 사람 승인 2번.

| 단계 | 하는 일 |
|---|---|
| `Resolve_env` → `Check_env` | `env_name`에서 `env_id`를 꺼내고 허용 목록 확인. 밖이면 `Notify_not_allowed` 후 종료 |
| `Approve_widget_off` | Slack 승인 "인기상품 위젯을 끌까요? 코드 버전은 그대로이고 기능 플래그만 끕니다." `위젯 OFF` / `무시`, 대기 10분. `무시`·시간 초과 → `Notify_manual` |
| `Trigger_mitigate_widget` | `demo-control.yml` (ref `main`) inputs `{env_id, action: mitigate, target: widget}`. 실패 → `Notify_dispatch_failed` |
| `Wait_after_widget` → `Query_after_widget` → `Summarize_after_widget` → `Report_widget_off` | 180초 뒤 RDS CPU(`aws.rds.cpuutilization`)·인기상품 p95(`trace.express.request`, `get_/api/products/trending`)를 조회해 "실행 요청 후 3분 지표"로 보고. 회복 기준을 못 넘으면 Actions 링크를 함께 보냄 |
| `Approve_fix_index` | Slack 승인 "인덱스 PR과 같은 인덱스(`orders_created_at_idx`, `order_items_order_id_idx`)를 적용하고 위젯을 다시 켤까요?" `인덱스 적용 후 위젯 ON` / `나중에`, 대기 15분. `나중에`·시간 초과 → `Notify_keep_widget_off` |
| `Trigger_fix_index` | inputs `{env_id, action: fix-index}` |
| `Wait_after_fix` → … → `Report_fixed` | 180초 뒤 같은 쿼리로 "원인 ① 인덱스 적용 + 위젯 ON 실행 요청 후 3분 지표" 보고 |

주의: 두 번째 승인 문구의 PR(브랜치 `demo/fix-index-<env_id>-<날짜>`)은 시연 중 MCP가 만드는 것이며 **절대 main에 머지하지 않습니다**. 머지하면 cd.yml이 실행됩니다. DB에는 `fix-index`가 같은 인덱스를 직접 만들고, `reset`이 지우고 PR을 닫습니다.

## 3. 2차 Workflow `ringdog 배치 세션 종료`

정의: `datadog/workflows/mitigate-session.json` (handle `ringdog-mitigate-session`). 트리거 모니터 `[RingDog demo {{env.name}}] DB 블로킹 세션 지속`.

| 단계 | 하는 일 |
|---|---|
| `Resolve_env` → `Check_env` | 1차와 같음 |
| `Approve_kill_session` | Slack 승인 "세일가 반영 배치 세션을 끊을까요? 진행 중이던 세일가 반영은 롤백되고, 안전 모드(50개씩 커밋)로 자동 재실행합니다." `블로킹 세션 종료` / `무시`, **대기 30분** |
| `Trigger_mitigate_session` | inputs `{env_id, action: mitigate, target: session}` |
| `Wait_after_kill` → … → `Report_recovered` | 180초 뒤 checkout p95(`post_/api/orders/checkout`)·`ringdog.db.blocking_sessions`를 "실행 요청 후 3분 지표"로 보고 |

대기를 30분으로 두는 이유: 알림이 장애 주입 후 11분 무렵 먼저 도착하고 시연자는 27분 무렵에 처리하므로, 그동안 승인 대기가 만료되면 안 됩니다.

**블로킹 세션 지표와 세션 종료 범위가 다릅니다.**
- Agent 메트릭 `ringdog.db.blocking_sessions`는 "다른 세션을 막고 있고 트랜잭션이 30초 넘게 열려 있는" **모든** 세션을 셉니다 (일부러 넓게 잡음).
- `demo-control mitigate session`은 그중 `application_name`이 `inventory-batch`인 세션만 끊습니다.
- 따라서 배치가 아닌 다른 세션이 막고 있으면 알림은 오지만 종료는 아무것도 끊지 않을 수 있습니다. 이때는 DBM Blocking 트리로 원인을 직접 확인합니다.

배치 Job 이름은 장애 모드 `inventory-batch`, 안전 모드 `inventory-batch-safe`이고, 모드는 라벨 `batch-mode: fault|safe`로 구분합니다. 장애 모드 시작 로그는 "세일가 반영 시작: 대상 1,200개"이며 모드를 암시하는 문구가 없습니다 (관객이 로그에서 배치를 직접 발견하는 장면).

## 4. 반영

### 준비 (한 번)

1. Datadog Application Key 발급. 로컬 WSL에만 둡니다(커밋 금지).
2. 1절 GitHub Connection을 만들고 Connection ID를 확인합니다.
3. Slack 워크스페이스 ID와 데모 채널 이름을 확인합니다.
4. 모니터가 `env:demo-*` + `by {env}` 정의로 반영되어 있어야 합니다([datadog/README.md](../../../datadog/README.md)).
5. 승인 버튼을 누를 사람의 Slack 계정을 Datadog 계정과 연결합니다(첫 클릭 때 안내됨).

값은 WSL의 `~/.ringdog-workflows.env`에만 넣고 `chmod 600` 합니다. 이름만 적으면 아래와 같습니다(값은 문서·채팅·커밋에 남기지 않음).

```bash
DD_API_KEY=
DD_APP_KEY=
DD_SITE=datadoghq.com
GITHUB_CONNECTION_ID=
SLACK_TEAM_ID=
SLACK_CHANNEL=
WORKFLOW_ENVS=        # 자동 대처를 허용할 env_id, 쉼표 구분 (예: arin 또는 arin,arin2)
# GITHUB_REPO=        # 생략 시 arin-kr/ringdog
```

### 명령 (WSL, repo 루트)

```bash
bash scripts/datadog-workflows.sh check                                        # 정의 파일 검사 (키 불필요)
set -a; source ~/.ringdog-workflows.env; set +a
bash scripts/datadog-workflows.sh apply                                        # Workflow 생성·갱신 + 모니터에 호출 줄 연결
bash scripts/datadog-workflows.sh delete                                       # 호출 줄 제거 + Workflow 삭제
```

- `apply`는 몇 번을 실행해도 같은 결과입니다. 같은 이름의 Workflow가 있으면 갱신하고, 모니터 호출 줄은 항상 1줄로 맞춥니다.
- 같은 이름의 Workflow나 모니터가 2개 이상이면 아무것도 바꾸지 않고 멈춥니다. 화면에서 정리한 뒤 다시 실행합니다.
- **허용 환경을 바꿀 때:** `WORKFLOW_ENVS`를 고치고 `apply`를 다시 실행합니다(모니터 줄과 Workflow 허용 목록이 함께 바뀜).
- **모니터를 repo JSON(`datadog/monitors`)으로 다시 import했을 때:** repo JSON에는 호출 줄이 없으므로 `apply`를 다시 실행해 붙입니다.
- 정의를 고칠 때는 `datadog/workflows/*.json`을 고친 뒤 `check` → `bash scripts/tests/datadog-workflows-test.sh` → `apply` 순서로 반영합니다. 화면에서 고친 내용은 다음 `apply` 때 덮어써집니다.
