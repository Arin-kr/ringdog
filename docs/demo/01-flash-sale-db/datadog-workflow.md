# 시나리오 ① 자동 대처 (Datadog Workflow Automation)

> 모니터 알림 → Slack 승인 버튼 → GitHub Actions `demo-control`을 자동으로 잇는 설정입니다. **개발 repo와 공유 repo(`mzc-isv-group/ringdog-demo`) 모두** 씁니다. 버튼이 안 오거나 시간이 지나면 사람이 `demo-control`(Actions 화면 또는 `demo-control.sh`)로 같은 조치를 합니다([README](./README.md)).
> Workflow는 화면에서 만들지 않고 **정의 파일(`datadog/workflows/*.json`)을 반영 도구(`scripts/datadog-apply.sh`, 공유 repo는 Actions `datadog-apply`)로 반영**합니다. 개발/공유 프로필 구분은 [datadog/README.md](../../../datadog/README.md).
> **public repo 주의:** Slack 워크스페이스·채널 ID, org ID, 토큰 값은 문서와 커밋에 남기지 않습니다. 값은 개발은 로컬 파일, 공유는 repo Secrets·Variables에만 둡니다.
> Slack 연동과 Bits AI SRE는 [datadog-setup.md](./datadog-setup.md)를 먼저 끝냅니다.

## 환경(env_id) 주의

Workflow는 GitHub Actions의 `demo-control.yml`을 호출하므로 **필수 입력 `env_id`를 함께 넘겨야** 합니다. 모니터는 환경별 multi-alert이고, 모니터 메시지의 호출 줄이 `{{env.name}}`(`demo-<id>`)을 Workflow 입력 `env_name`으로 넘깁니다. 첫 단계 `Resolve_env`가 여기서 `<id>`를 꺼내 이후 단계의 `env_id`와 쿼리에 씁니다.

**자기 프로필 환경만 반응합니다 (공용 org 보호).** 같은 org의 다른 repo·다른 사람 환경에서 Alert가 나도 엉뚱한 repo의 `demo-control`이 돌지 않도록 막습니다.

| | 개발(dev) | 공유(share) |
|---|---|---|
| 모니터가 보는 환경 | `ENV_INCLUDE` 목록만 (쿼리 자체가 그 env만 봄) | `demo-*`에서 `ENV_EXCLUDE`(개발 env)를 뺀 나머지 |
| 모니터 호출 줄 | `{{#is_alert}}{{#is_exact_match "env.name" "demo-<id>" …}}@workflow-ringdog-mitigate-…{{/is_exact_match}}{{/is_alert}}` | `{{#is_alert}}@workflow-ringdog-share-mitigate-…{{/is_alert}}` |
| Workflow `Resolve_env`/`Check_env` 허용 목록 | `ENV_INCLUDE` 목록 | `*` (형식이 `demo-<id>`이기만 하면 허용) |
| `demo-control`을 실행하는 repo | 개발 repo | `mzc-isv-group/ringdog-demo` |

- 개발 쪽 env를 늘리면 공유 쪽 `ENV_EXCLUDE`에도 같은 env를 넣고 **공유 쪽을 먼저** 다시 반영합니다. 겹치면 반영 도구가 멈춥니다.
- Workflow 안 `Check_env`는 허용 밖이면 Slack에 "자동 대처 대상 아님" 한 줄만 보내고 끝납니다. 화면에서 직접 실행했을 때만 보이는 안전장치입니다.

Workflow는 반영에 쓴 **Application Key 주인 계정 권한으로 실행**됩니다(Slack·GitHub 실행 기록에 그 계정이 남음). 공유 쪽은 `mzc_tech` 소유 키를 씁니다.

Workflow의 "Make a decision" 버튼을 누르는 사람은 Slack 계정이 Datadog 계정과 연결되어 있어야 합니다 (첫 클릭 때 안내됨).

## 1. GitHub 연동 (Datadog GitHub App)

GitHub Actions 실행 단계(`triggerWorkflowRun`)는 Workflow **Connection을 쓰지 않고** Datadog의 GitHub 연동(GitHub App)으로 인증합니다. 편집 화면의 이 단계에도 Connection 칸이 없습니다. Connection을 정의에 붙이면 실행할 때 `CONNECTION_INTEGRATION_NOT_ALLOWED_BY_BUNDLE`로 실패합니다(2026-12-04 실측).

경로: Datadog → **Integrations** → **GitHub**. Datadog GitHub App이 대상 repo에 설치되어 있고 Actions 쓰기 권한이 있어야 합니다.
- 개발 repo: 2026-12-04 기준 이미 접근 가능.
- 공유 repo: GitHub org `mzc-isv-group` 관리자가 Datadog GitHub App을 `ringdog-demo` repo에 설치합니다(최초 1회). 설치 전에는 승인 후 `Trigger_*` 단계가 실패하고 `Notify_dispatch_failed`가 옵니다.

## 2. 1차 Workflow `<HANDLE_PREFIX> 인기상품 장애 대응`

정의: `datadog/workflows/mitigate-widget.json` (handle `<HANDLE_PREFIX>-mitigate-widget`: 개발 `ringdog-…`, 공유 `ringdog-share-…`). 트리거 모니터 `[<NAME_PREFIX> {{env.name}}] 인기상품 API 지연 지속`.
완화(위젯 OFF) + 근본 수정(인덱스 적용 + 위젯 ON), 사람 승인 2번.

| 단계 | 하는 일 |
|---|---|
| `Resolve_env` → `Check_env` | `env_name`에서 `env_id`를 꺼내고 허용 목록 확인. 밖이면 `Notify_not_allowed` 후 종료 |
| `Query_before_widget` → `Summarize_before_widget` | 승인 전에 현재 상태 조회: RDS CPU(20분 범위의 마지막 값, "약 10분 전 값"으로 표시)·인기상품 p95. 조회 실패 시에도 "데이터 없음"으로 승인 단계로 넘어감 |
| `Approve_widget_off` | Slack 승인 "현재 RDS CPU …, 인기상품 p95 …. 인기상품 위젯을 끌까요? 코드 버전은 그대로이고 기능 플래그만 끕니다." `위젯 OFF` / `무시`, 대기 10분. `무시`·시간 초과 → `Notify_manual` |
| `Trigger_mitigate_widget` | `demo-control.yml` (ref `main`) inputs `{env_id, action: mitigate, target: widget}`. 실패 → `Notify_dispatch_failed` |
| `Wait_after_widget` → `Query_after_widget` → `Summarize_after_widget` → `Report_widget_off` | 180초 뒤 인기상품 p95(`trace.express.request`, `get_/api/products/trending`)를 "실행 요청 후 3분 지표"로 보고 (RDS CPU는 CloudWatch 경유로 5~10분 늦어 3분 뒤 보고에서는 뺌). 회복 기준을 못 넘으면 Actions 링크를 함께 보냄 |
| `Approve_fix_index` | Slack 승인 "인덱스 PR과 같은 인덱스(`orders_created_at_idx`, `order_items_order_id_idx`)를 적용하고 위젯을 다시 켤까요?" `인덱스 적용 후 위젯 ON` / `나중에`, 대기 15분. `나중에`·시간 초과 → `Notify_keep_widget_off` |
| `Trigger_fix_index` | inputs `{env_id, action: fix-index}` |
| `Wait_after_fix` → … → `Report_fixed` | 180초 뒤 "원인 ① 인덱스 적용 + 위젯 ON 실행 요청 후 3분 지표" 보고 + Bits AI 조사 링크(`https://app.datadoghq.com/bits-ai/investigations`, 시연 뒤 자동 분석 결과 보여 주기용) |

주의: 두 번째 승인 문구의 PR(브랜치 `demo/fix-index-<env_id>-<날짜>`)은 시연 중 MCP가 만드는 것이며 **절대 main에 머지하지 않습니다**. 머지하면 cd.yml이 실행됩니다. DB에는 `fix-index`가 같은 인덱스를 직접 만들고, `reset`이 지우고 PR을 닫습니다.

## 3. 2차 Workflow `<HANDLE_PREFIX> 배치 세션 종료`

정의: `datadog/workflows/mitigate-session.json` (handle `<HANDLE_PREFIX>-mitigate-session`). 트리거 모니터 `[<NAME_PREFIX> {{env.name}}] DB 블로킹 세션 지속`.

| 단계 | 하는 일 |
|---|---|
| `Resolve_env` → `Check_env` | 1차와 같음 |
| `Query_before_session` → `Summarize_before_session` | 승인 전에 현재 checkout p95, 블로킹 세션 수, 가장 오래 막은 트랜잭션 경과 시간(`ringdog.db.blocking_age_seconds`) 조회 |
| `Approve_kill_session` | Slack 승인 "현재 checkout p95 …, 블로킹 세션 N개(가장 오래 막은 트랜잭션 M분 S초). 세일가 반영 배치 세션을 끊을까요? 진행 중이던 세일가 반영은 롤백되고, 안전 모드(50개씩 커밋)로 자동 재실행합니다." `블로킹 세션 종료` / `무시`, **대기 30분** |
| `Trigger_mitigate_session` | inputs `{env_id, action: mitigate, target: session}` |
| `Wait_after_kill` → … → `Report_recovered` | 180초 뒤 checkout p95(`post_/api/orders/checkout`)·`ringdog.db.blocking_sessions`를 "실행 요청 후 3분 지표"로 보고 + Bits AI 조사 링크 |

대기를 30분으로 두는 이유: 알림이 장애 주입 후 11분 무렵 먼저 도착하고 시연자는 27분 무렵에 처리하므로, 그동안 승인 대기가 만료되면 안 됩니다.

**세션 종료 방법:** Workflow는 PID를 넘기지 않습니다. `demo-control mitigate session`이 그 시점에 `deploy/demo/sql/terminate-batch-blockers.sql`로 `pg_blocking_pids()`가 가리키는 세션 중 `application_name = 'inventory-batch'`이고 트랜잭션이 30초 넘게 열린 세션만 `pg_terminate_backend()`로 끊고, 끊은 PID·경과 시간을 Actions 로그에 남깁니다.

**블로킹 세션 지표와 세션 종료 범위가 다릅니다.**
- Agent 메트릭 `ringdog.db.blocking_sessions`는 "다른 세션을 막고 있고 트랜잭션이 30초 넘게 열려 있는" **모든** 세션을 셉니다 (일부러 넓게 잡음).
- `demo-control mitigate session`은 그중 `application_name`이 `inventory-batch`인 세션만 끊습니다.
- 따라서 배치가 아닌 다른 세션이 막고 있으면 알림은 오지만 종료는 아무것도 끊지 않을 수 있습니다. 이때는 DBM Blocking 트리로 원인을 직접 확인합니다.

배치 Job 이름은 장애 모드 `inventory-batch`, 안전 모드 `inventory-batch-safe`이고, 모드는 라벨 `batch-mode: fault|safe`로 구분합니다. 장애 모드 시작 로그는 "세일가 반영 시작: 대상 1,200개"이며 모드를 암시하는 문구가 없습니다 (관객이 로그에서 배치를 직접 발견하는 장면).

## 4. 반영

모니터·대시보드와 함께 같은 도구가 반영합니다. 명령과 값 위치는 [datadog/README.md 반영](../../../datadog/README.md#반영)에 있습니다. Workflow 관련으로 알아 둘 것:

- `apply` 순서는 Workflow → 트리거 모니터(메시지 끝에 호출 줄 1줄) → Composite → 대시보드입니다. 몇 번 실행해도 같은 결과이고, 호출 줄은 항상 1줄로 맞춰집니다.
- 같은 이름의 Workflow가 2개 이상이면 아무것도 바꾸지 않고 멈춥니다. 화면에서 정리한 뒤 다시 실행합니다.
- 시나리오 ② 예비 롤백(`rollback-backend-api.json`)은 개발 프로필에서만 반영되고 **모니터에 연결하지 않습니다**(출력 "모니터 연결 없음(수동 실행)"). 화면에서 `env_name=demo-<id>`로 직접 실행합니다.
- 정의를 고칠 때: `datadog/workflows/*.json` 수정 → `bash scripts/datadog-apply.sh check` → `bash scripts/tests/datadog-apply-test.sh` → 개발 `apply`, 공유는 export 후 Actions `datadog-apply`. 화면에서 고친 내용은 다음 `apply` 때 덮어써집니다.
- 승인 버튼을 누를 사람은 Slack 계정을 Datadog 계정과 연결해야 합니다(첫 클릭 때 안내됨). 공유 쪽 Slack 워크스페이스는 `[mzc]_internal ws`입니다.

### 개발 repo 첫 전환 (2026-12-15 이후 한 번)

예전 도구(`datadog-workflows.sh`)로 만든 개발 쪽 모니터·Workflow는 이름이 그대로라 새로 만들지 않고 이어받습니다. **공유 쪽을 켜기 전에** 합니다.

1. `~/.ringdog-datadog.dev.env`를 만듭니다(`chmod 600`). 변수 이름: `DD_API_KEY`, `DD_APP_KEY`, `DD_SITE`, `RINGDOG_PROFILE=dev`, `NAME_PREFIX=RingDog demo`, `HANDLE_PREFIX=ringdog`, `ENV_INCLUDE=<개발 env, 쉼표 구분>`, `ENV_EXCLUDE=`(빈 값), `SLACK_MENTION`, `SLACK_TEAM_ID`, `SLACK_CHANNEL`, `GITHUB_REPO`. 예전 `~/.ringdog-workflows.env`의 값을 옮기고 `WORKFLOW_ENVS`는 `ENV_INCLUDE`가 됩니다.
2. `check --live` → `adopt`(기존 모니터 7개에 태그만, 백업 파일 경로 출력) → `apply`.
3. 개발 모니터 쿼리가 개발 env만 보는지, Composite의 Bits AI SRE 토글과 Bits Autonomous Ops scope(`scenario:02-bad-deploy`)가 그대로인지 화면에서 확인합니다.

## 5. 검증 기록 (2026-12-04, `demo-arin`)

| 확인 | 결과 |
|---|---|
| 허용 밖 실행(`env_name=demo-zz`) | 두 Workflow 모두 Slack "자동 대처 대상 아님" 1건만, `demo-control` 실행 없음 |
| 1차 평시 수동 실행 | 승인 → `mitigate widget` 성공 → 3분 보고 → `나중에` → "위젯 OFF 상태 유지" |
| 2차 평시 수동 실행 | 승인 → `mitigate session`(종료 대상 0 rows) + 안전 모드 배치 → 보고 "checkout p95 26ms, 블로킹 세션 0개" |
| 실제 장애 (KST) | 14:46 `inject` → 14:49 인기상품 Alert, 1차 자동 시작(p95 2.83초) → 14:51 위젯 OFF → 14:56 인덱스 + 위젯 ON, 인기상품 OK → 14:56 DB 블로킹 Alert, 2차 자동 시작(checkout p95 9.47초, 블로킹 1개, 6분 39초) → 14:58 배치 세션 1개 종료(xact 8분 27초) + 안전 모드 → 14:59 DB 블로킹 OK → 15:00 보고 "checkout p95 30ms, 블로킹 세션 0개" → 15:05 모든 모니터 OK |

**`reset` 직후 승인 메시지가 한 번 더 올 수 있습니다.** `reset`이 인덱스를 지우고 위젯을 켜며 백엔드를 재시작하는 동안 인기상품 API가 잠깐 느려져 모니터가 다시 Alert가 되고 1차 Workflow가 시작됩니다(15:07 실측, 이후 p95 정상). 이때는 `무시`를 누릅니다.

정의를 만들면서 확인한 Datadog Workflow 동작:
- 들어오는 연결(분기 + 오류 처리)이 2개 이상인 단계는 `readinessGate`가 있어야 저장됩니다.
- 메트릭 쿼리의 태그 중괄호 안 `{{ }}` 템플릿은 치환되지 않습니다. 쿼리는 `Resolve_env`에서 완성하고 쿼리 칸에는 템플릿 하나만 씁니다.
- 위 두 가지와 GitHub 단계 Connection 금지는 `datadog-apply.sh check`가 검사합니다.
