# 시나리오 ① 자동 대처 Workflow — 정의 파일 + 반영 스크립트 설계

작성 2026-12-03 KST. 대상: 개발 repo(`arin-kr/ringdog`) 전용. 기존 화면 설계는 [`docs/demo/01-flash-sale-db/datadog-workflow.md`](../../demo/01-flash-sale-db/datadog-workflow.md), 계획은 [`2026-10-16-demo-flash-sale-db.md`](../plans/2026-10-16-demo-flash-sale-db.md) Task 18.

## 1. 목적

시나리오 ①(타임세일 DB 병목)에서 원인별 모니터가 울리면 **Slack 승인 → GitHub Actions `demo-control` 실행 → 지표로 회복 확인 → Slack 보고**까지 Datadog Workflow Automation이 이어서 처리하는 장면을 만든다. "사람은 승인만, 실행과 확인은 자동"을 보여 주는 것이 목적이다.

원래 계획(Task 18)은 사용자가 Datadog 화면에서 Workflow를 손으로 만들고 JSON을 내보내 커밋하는 방식이었다. 이번에는 **Workflow를 repo의 JSON 정의 파일로 작성하고, 로컬 스크립트가 Datadog API로 만들거나 갱신**한다(사용자 결정, 2026-12-03). 다시 만들기가 명령 한 줄이 되고, 공개 repo에 비밀 값이 남지 않게 하기 위해서다.

## 2. 목표 / 비목표 / 실패 조건

**목표**
- Workflow 2개를 정의 파일로 관리하고 `bash scripts/datadog-workflows.sh apply`로 반영한다.
  - 1차 `ringdog 인기상품 장애 대응`: 승인 → `mitigate widget` → 보고 → 두 번째 승인 → `fix-index` → 보고
  - 2차 `ringdog 배치 세션 종료`: 승인(대기 30분) → `mitigate session` → 보고
- Workflow 1개가 모든 사용자 환경(`env_id`)을 처리한다. 어느 환경의 알림인지는 모니터가 넘겨 준다.
- 원인별 트리거 모니터 2개(`인기상품 API 지연 지속`, `DB 블로킹 세션 지속`)가 해당 Workflow를 호출한다.

**비목표**
- 팀 공유 repo(`mzc-isv-group/ringdog-demo`) 지원. 공유 쪽 시연은 수동 `demo-control.sh` 흐름 그대로다(2026-11-05 결정).
- Composite 모니터(사람 알림 + Bits AI SRE)는 바꾸지 않는다. Workflow를 붙이지 않는다.
- Slack 연동, GitHub 연결(Connection) 자체를 스크립트로 만들지 않는다. 사용자가 화면에서 한 번 만든다(토큰을 다루기 때문).

**실패 조건 (동작해도 실패로 본다)**
- Connection ID, Slack 워크스페이스·채널 ID, org ID, 토큰이 커밋되거나 공유 repo로 내보내진다.
- 공유 repo의 모니터가 개발 repo의 Workflow를 호출한다(팀원 환경의 알림이 내 Slack 승인으로 오거나, 내 GitHub Actions를 실행).
- 다른 환경의 알림이 엉뚱한 `env_id`로 `demo-control`을 실행한다.
- 승인 없이 대처가 실행된다.

## 3. 제약과 확인된 사실

- **Datadog org는 다른 데모와 공유**한다(Workflow 28개가 이미 있음). 이름 앞에 `ringdog`를 붙여 구분하고, 스크립트는 이름이 정확히 일치하는 것만 건드린다.
- **API:** `GET/POST /api/v2/workflows`, `GET/PATCH/DELETE /api/v2/workflows/{id}`. 생성에 `workflows_write` 권한이 필요하다. 목록 API에 이름 필터가 있는지는 미확인 → 전체 목록을 받아 이름으로 고른다.
- **actionId와 파라미터** (같은 org의 기존 Workflow에서 확인):

| 용도 | actionId | 파라미터 / 분기 |
|---|---|---|
| Slack 승인 버튼 | `com.datadoghq.slack.send_interactive_message` | `teamId`, `channel`, `promptText`, `actionChoices[{displayName, outboundBranch}]`, `timeoutHours`, `mentionTargets` / 분기 이름 = `outboundBranch` |
| Slack 메시지 | `com.datadoghq.slack.send_simple_message` | `teamId`, `channel`, `text` |
| GitHub Actions 실행 | `com.datadoghq.github.actions.triggerWorkflowRun` | `repository`(`owner/repo`), `workflowId`(파일명), `ref` / 입력값 파라미터 이름은 미확인 |
| 대기 | `com.datadoghq.core.sleep` | `durationSeconds` |
| 지표 조회 | `com.datadoghq.dd.metrics.queryTimeseriesData` | `range`(예 `5m`), `queries[{data_source:"metrics", name, query}]` |
| 값 가공 | `com.datadoghq.datatransformation.func` | `script` (`$.Trigger...`, `$.Steps...`로 읽고 `return`) |
| 조건 분기 | `com.datadoghq.core.if` | `conditions[{comparisonOperator, leftValue, rightValue}]`, `joinOperator` / 분기 `true`·`false` |

- **모니터 트리거:** spec의 `triggers: [{monitorTrigger: {}, startStepNames: [...]}]`, 호출 핸들은 `spec.handle`. 모니터 메시지에 `@workflow-<handle>(파라미터="값")`을 쓰면 입력값을 넘길 수 있고, 값에 모니터 템플릿 변수(`{{env.name}}`)를 쓸 수 있다(Datadog 문서). 트리거 변수 `Source.monitor.*`에는 multi-alert 그룹 값이 문서화되어 있지 않으므로 **환경은 입력 파라미터로 받는다.**
- **Datadog에 반영된 모니터는 아직 옛 정의**다(쿼리 `env:demo`, 그룹 없음). 12/1 사용자별 환경 작업에서 repo JSON은 `env:demo-*` + `by {env}`로 바뀌었지만 화면 반영 전이다. Workflow가 환경을 받으려면 **새 정의가 먼저 반영되어야 한다.**
- **`datadog/` 폴더는 공유 repo로 통째로 내보내진다**(`scripts/share-manifest.txt`). 그래서 모니터 JSON에 `@workflow-...`를 넣으면 공유 쪽에도 퍼진다.
- `demo-control.yml` 입력: `env_id`(필수, `^[a-z][a-z0-9]{1,11}$`, `demo` 금지), `action`, `target`(`widget`/`session`). 환경별 직렬 실행(concurrency)이다.
- 동작 확인에는 실제 환경이 필요하다(`demo-up`, 약 40분, AWS 비용). 12/1 작업의 실환경 검증(env 2개 격리 확인)도 아직 남아 있어 같이 하면 좋다.

## 4. 접근 방법

| 방법 | 내용 | 장단점 |
|---|---|---|
| A. 화면에서 직접 (원래 계획) | 사용자가 단계별로 만들고 JSON export | 쉽지만 반복 작업, 재생성 비용 큼 |
| **B. 정의 파일 + 로컬 스크립트 (선택)** | repo JSON → `scripts/datadog-workflows.sh apply`가 API로 생성·갱신, 비밀 값은 실행 시 환경변수 | 재현 쉬움, 비밀 값 분리. API·APP Key가 로컬에 필요 |
| C. 정의 파일 + Claude MCP 반영 | 반영 때마다 Claude가 MCP 쓰기 도구로 생성 | 스크립트 불필요. 매번 세션·승인 필요, auto mode에 막힌 전례 |

사용자가 B를 골랐다(2026-12-03).

## 5. 설계

### 5.1 파일 구성

```
datadog/workflows/
  mitigate-widget.json      # 1차 Workflow spec (자리표시 포함)
  mitigate-session.json     # 2차 Workflow spec
scripts/datadog-workflows.sh  # apply / check / delete
scripts/tests/datadog-workflows-test.sh
```

- 정의 파일은 API 생성 요청의 `data.attributes`(이름, 설명, `published`, `spec`)를 그대로 담는다. Datadog이 붙이는 `id`·타임스탬프·화면 좌표(`display`)는 넣지 않는다.
- 자리표시: `<SLACK_TEAM_ID>`, `<SLACK_CHANNEL>`, `<GITHUB_CONNECTION_ID>`, `<GITHUB_REPO>`(기본값 `arin-kr/ringdog`이라 파일에 그대로 둬도 되지만 통일을 위해 자리표시). 스크립트가 환경변수로 치환한다.
- `scripts/share-manifest.txt`에 `!datadog/workflows/`, `!scripts/datadog-workflows.sh`, `!scripts/tests/datadog-workflows-test.sh`를 추가해 공유 repo로 나가지 않게 한다.

### 5.2 환경(env_id) 전달

- 두 Workflow는 입력 파라미터 `env_name`(STRING)을 받는다.
- 첫 단계 `Resolve_env`(JS)가 `env_name`에서 `demo-` 접두어를 떼어 `env_id`를 만들고, `^[a-z][a-z0-9]{1,11}$`·`demo` 금지를 검사한 뒤 **허용 목록(5.2.1)에 있는지** 확인한다. 하나라도 실패하면 Slack에 "자동 대처 대상 아님: `<원래 값>`"을 보내고 종료한다(대처 실행 안 함).

#### 5.2.1 허용 환경 (사용자 결정 2026-12-03)

Datadog org와 트리거 모니터는 팀원과 함께 쓰고, 모니터는 `env:demo-*` 전체를 본다. 그래서 **Workflow는 허용한 환경의 알림에만 반응한다.** 팀원 환경의 알림은 Workflow를 부르지 않는다.

- 허용 목록은 `apply` 실행 때 환경변수 `WORKFLOW_ENVS`(쉼표로 구분한 `env_id`, 예 `arin` 또는 `arin,arin2`)로 받는다. 각 값은 `env_id` 형식 검사를 통과해야 하고, 비어 있으면 `apply`를 중단한다. 개인 환경 이름이라 파일에는 자리표시 `<WORKFLOW_ENVS>`로만 둔다.
- 막는 곳은 두 군데다(이중 방어).
  1. **모니터 메시지:** 호출 줄을 허용 환경일 때만 렌더링되게 감싼다.
     `{{#is_alert}}{{#is_exact_match "env.name" "demo-arin" "demo-arin2"}}@workflow-ringdog-mitigate-widget(env_name="{{env.name}}"){{/is_exact_match}}{{/is_alert}}`
     → 팀원 환경 알림에서는 이 줄이 비어 Workflow가 시작되지 않는다.
  2. **Workflow `Resolve_env`:** 정의 파일의 `<WORKFLOW_ENVS>`가 치환된 목록과 비교한다. 누가 Workflow 화면에서 직접 다른 `env_name`으로 실행해도 대처가 실행되지 않는다.
- `apply`는 모니터에서 이전에 붙인 호출 줄(형식이 같은 줄)을 찾아 **새 허용 목록으로 교체**한다. 허용 환경이 바뀌면 `apply`를 다시 실행한다.
- 이후 모든 단계는 `{{ Steps.Resolve_env.data.env_id }}`를 쓴다. Slack 메시지에도 환경을 표시한다(`[demo-<id>]`).

### 5.3 모니터 연결 — 공유 repo에 퍼지지 않게

- **repo의 모니터 JSON은 바꾸지 않는다.** 공유 repo로 내보내지는 파일이기 때문이다.
- 대신 `datadog-workflows.sh apply`가 Workflow를 반영한 뒤, Datadog에 있는 두 트리거 모니터(이름이 정확히 같은 것, 둘 이상이면 중단)의 **메시지 끝에 호출 줄 하나를 붙인다**(형식은 5.2.1). 같은 형식의 줄이 이미 있으면 새 줄로 교체한다. 다른 부분(쿼리, 임계값)은 건드리지 않는다.
- 호출 줄은 `{{#is_alert}} ... {{/is_alert}}`로 감싼다. 감싸지 않으면 회복(Recovered) 알림에도 Workflow가 시작되어, 대처 후 모니터가 회복되는 순간 승인 요청이 또 온다(설계자 판단). 모니터에 재알림(renotify) 설정은 없으므로 Alert 한 번에 Workflow도 한 번 시작된다.
- 호출 줄은 `{{#is_alert}}{{#is_exact_match "env.name" `로 시작하고 `@workflow-ringdog-mitigate-` 를 포함하는 줄로 식별한다. `apply`·`delete`·테스트가 같은 규칙을 쓴다.
- `delete`는 Workflow를 지우고 이 줄도 모니터에서 뺀다.
- 모니터를 repo JSON으로 다시 import하면 이 줄이 사라지므로 `apply`를 다시 실행해야 한다. README에 적는다.

### 5.4 1차 Workflow `ringdog 인기상품 장애 대응` (handle `ringdog-mitigate-widget`)

기존 화면 설계(`datadog-workflow.md` 2절)와 같은 흐름이다.

1. `Resolve_env` (5.2)
2. 승인 ① (Slack 버튼 `위젯 OFF` → `approve` / `무시` → `ignore`, 대기 10분): "[demo-<id>] 인기상품 API 지연 — 인기상품 위젯을 끌까요? 코드 버전은 그대로이고 기능 플래그만 끕니다."
3. `ignore` 또는 시간 초과 → Slack "수동 대응 필요" → 종료
4. GitHub `demo-control.yml` 실행 (`env_id`, `action=mitigate`, `target=widget`, ref `main`)
5. 대기 180초
6. 지표 조회: RDS CPU `avg:aws.rds.cpuutilization{dbinstanceidentifier:ringdog-<id>}`, 인기상품 p95 `p95:trace.express.request{env:demo-<id>,service:ringdog-backend-api,resource_name:get_/api/products/trending}` (최근 5분)
7. 값 가공(JS): 각 시계열의 마지막 값을 사람이 읽을 숫자로(CPU %, p95 초). 데이터가 없으면 "데이터 없음"
8. Slack 보고: "위젯 OFF 완료. RDS CPU N%, 인기상품 p95 N초. 근본 수정(인덱스) PR을 준비하세요"
9. 승인 ② (버튼 `인덱스 적용 후 위젯 ON` / `나중에`, 대기 15분): PR은 머지하지 않는다는 문구 포함
10. `나중에` 또는 시간 초과 → Slack "위젯 OFF 상태 유지" → 종료
11. GitHub `demo-control.yml` (`action=fix-index`)
12. 대기 180초 → 지표 조회(6과 같음) → 값 가공 → Slack 보고 "원인 ① 해결: 인덱스 적용 + 위젯 ON. 인기상품 p95 N초, RDS CPU N%"

GitHub 실행 단계가 실패하면(오류 처리 `errorHandlers`) Slack "demo-control 실행 실패 — Actions 화면 확인" 후 종료한다.

`triggerWorkflowRun`은 실행을 **요청**만 하고 결과를 기다리지 않는다. Actions 실행 결과를 따로 확인하지 않고, 보고 문구는 "실행 요청 후 3분 지표"로 쓴다. 회복 여부는 지표 숫자로 보여 준다. 실행 결과 확인(실행 찾기·상태 폴링)은 단계가 크게 늘어나고, 같은 환경의 실행이 직렬 대기하면 3분 안에 끝나지 않을 수 있어 넣지 않는다(설계자 판단). 지표가 회복되지 않았으면 Slack 보고 끝에 "Actions 실행 상태 확인" 링크(`https://github.com/<GITHUB_REPO>/actions/workflows/demo-control.yml`)를 붙인다.

### 5.5 2차 Workflow `ringdog 배치 세션 종료` (handle `ringdog-mitigate-session`)

1. `Resolve_env`
2. 승인 (버튼 `블로킹 세션 종료` / `무시`, **대기 30분** — 알림이 주입 후 약 11분에 오고 시연자는 약 27분에 처리하므로)
3. `무시`·시간 초과 → Slack "수동 대응 필요" → 종료
4. GitHub `demo-control.yml` (`action=mitigate`, `target=session`)
5. 대기 180초
6. 지표 조회: checkout p95 `p95:trace.express.request{env:demo-<id>,service:ringdog-backend-api,resource_name:post_/api/orders/checkout}`, 블로킹 세션 `max:ringdog.db.blocking_sessions{env:demo-<id>}`
7. 값 가공 → Slack 보고 "결제 회복: checkout p95 N초, 블로킹 세션 N개"

배치 완료 로그 수(기존 화면 설계 5단계)는 뺀다. 로그 조회 단계가 늘고, 안전 모드 배치는 약 17초면 끝나 180초 뒤에는 checkout p95와 블로킹 세션 수로 회복이 충분히 보인다(설계자 판단).

### 5.6 `scripts/datadog-workflows.sh`

```
bash scripts/datadog-workflows.sh apply    # 생성 또는 갱신 + 모니터 연결
bash scripts/datadog-workflows.sh check    # 정의 파일 검사만 (API 호출 없음)
bash scripts/datadog-workflows.sh delete   # Workflow 삭제 + 모니터 연결 해제
```

- 필요한 환경변수: `DD_API_KEY`, `DD_APP_KEY`(`workflows_write`, `workflows_read`, `monitors_read`, `monitors_write`), `DD_SITE`(기본 `datadoghq.com`), `SLACK_TEAM_ID`, `SLACK_CHANNEL`, `GITHUB_CONNECTION_ID`, `WORKFLOW_ENVS`(5.2.1). 하나라도 없으면 무엇이 빠졌는지 말하고 아무것도 바꾸지 않고 끝낸다. 값은 화면에 출력하지 않는다.
- `apply`: 목록에서 이름이 정확히 같은 Workflow를 찾는다 → 없으면 `POST`, 하나면 `PATCH`, 둘 이상이면 중단(사람이 정리). `published: true`로 둔다(모니터 자동 실행 조건).
- 치환 후 남은 `<...>` 자리표시가 있으면 중단한다.
- 실행 위치: WSL bash(다른 스크립트와 같음). JSON 처리와 API 호출은 Python 3 표준 라이브러리(`scripts/datadog_workflows.py`)로 한다. WSL에 `jq`·`node`가 없고 `python3`은 있기 때문이다(2026-12-04 확인, 계획 단계 결정).
- `check`는 정의 파일만 본다: JSON 파싱, 모든 `nextStepName`·`startStepNames`·`fallbackStepName`이 있는 단계를 가리키는지, 자리표시 외 비밀 값 패턴(`xoxb-`, `ghp_`, `github_pat_`, 12자리 숫자, UUID 형태 Connection ID)이 없는지. 테스트(`scripts/tests/datadog-workflows-test.sh`)가 이것과 치환 로직을 검사한다.

### 5.7 사전 준비 (사용자, 한 번)

1. Datadog Application Key 발급(위 권한), 로컬 셸에만 둔다(커밋 금지).
2. GitHub Connection 생성: fine-grained PAT, `arin-kr/ringdog` 하나만, Actions read/write + Contents read (`datadog-workflow.md` 1절 그대로). Connection ID를 `GITHUB_CONNECTION_ID`로.
3. Slack 워크스페이스 ID·채널(`#새-채널`)을 `SLACK_TEAM_ID`·`SLACK_CHANNEL`로.
4. Datadog 모니터를 12/1 정의(`env:demo-*` + `by {env}`)로 반영 (`datadog/README.md` UI 반영 방법).
5. Slack에서 버튼을 누를 사람의 Slack 계정을 Datadog 계정과 연결(첫 클릭 때 안내됨).

### 5.8 검증

1. 오프라인: `check` + 테스트 통과.
2. 반영: `apply` → Datadog 화면에서 두 Workflow가 그래프로 정상 표시되는지, 모니터 메시지에 `@workflow-...` 줄이 붙었는지 확인.
3. 평시 수동 실행(환경 UP 필요): Workflow 화면에서 `env_name=demo-<id>`로 직접 실행 → 승인 → `demo-control` 실행 확인 → 보고 메시지. 1차의 두 번째 승인에서 `나중에`로 종료 분기도 확인. 2차는 블로커가 없을 때 아무것도 끊지 않고 안전 모드 배치만 도는지 확인. 끝나면 `reset`.
4. 실제 장애: `inject` → 원인별 모니터 Alert → Workflow 자동 시작 → 승인 → 회복 보고까지. 끝나면 `reset`.
5. 허용 밖 환경: Workflow 화면에서 `env_name=demo-<허용 안 된 id>`로 직접 실행 → "자동 대처 대상 아님" 메시지만 오고 `demo-control`이 실행되지 않는지 확인. 가능하면 허용 안 된 두 번째 환경에서 `inject`해 모니터 Alert에도 Workflow가 시작되지 않는지 확인(12/1 작업의 env 2개 격리 검증과 함께).
6. 공유 repo 내보내기(`export-share.sh`) 결과에 `datadog/workflows/`·스크립트가 없는지 확인.

## 6. 남은 것 (구현하며 정함)

- GitHub 실행 단계의 입력값 파라미터 이름(`inputs` 추정)과 Connection 지정 방식(`connectionLabel` + `connectionEnvs`). 같은 org 기존 Workflow에는 Connection 없이 쓰는 예도 있다. 첫 `apply` 후 화면과 `GET` 결과로 확인하고 정의를 맞춘다.
- `timeoutHours`가 소수(10분 = `0.17`)를 받는지, 시간 초과 시 어느 분기로 가는지. 소수를 안 받으면 대기 시간을 1시간으로 하고 문서에 적는다.
- 지표 조회 응답의 정확한 모양(값 가공 스크립트가 읽을 경로).
- `is_exact_match`가 비교 문자열 여러 개를 받는지. 받지 않으면 허용 환경마다 `{{#is_exact_match}}` 블록을 따로 만든다(동작은 같음).
- 모니터 메시지 수정은 `PUT /api/v1/monitor/{id}`(또는 MCP와 같은 v1 API)로 메시지만 바꾼다.
