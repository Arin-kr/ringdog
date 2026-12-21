# Datadog 정의 (시나리오 ①·②)

Datadog 모니터·대시보드·Workflow를 JSON으로 보관하고, **반영 도구 `scripts/datadog-apply.sh`로 Datadog에 만듭니다**(화면 import 아님). `id`·`creator`·`org_id`·타임스탬프는 없고, repo마다 다른 값은 `<...>` 자리표시입니다(public repo — Slack 워크스페이스·채널 ID, org ID, 키는 넣지 않습니다).

## 프로필: 같은 Datadog org를 두 repo가 나눠 씀

개발 repo와 공유 repo(`mzc-isv-group/ringdog-demo`)가 **같은 Datadog org**를 씁니다. 반영 도구는 "프로필" 값으로 자리표시를 채우고, 자기 프로필 태그가 붙은 것만 만들고 고칩니다.

| 자리표시 | 개발(dev) | 공유(share) |
|---|---|---|
| `<NAME_PREFIX>` (모니터·대시보드 이름) | `RingDog demo` | `RingDog share` |
| `<HANDLE_PREFIX>` (Workflow 이름·handle) | `ringdog` | `ringdog-share` |
| `<ENV_METRIC_FILTER>` / `<ENV_SEARCH_FILTER>` (모니터가 보는 환경) | 포함 목록만 (`ENV_INCLUDE`, 예 `env:demo-arin`) | `demo-*`에서 제외 목록을 뺀 나머지 (`ENV_EXCLUDE`, 예 `env:demo-*,!env:demo-arin`) |
| `<SLACK_MENTION>`, `<SLACK_TEAM_ID>`, `<SLACK_CHANNEL>` | 개발 채널 | `[mzc]_internal ws` `#mzc_kisv_datadog_dev` |
| `<GITHUB_REPO>` | 개발 repo | `mzc-isv-group/ringdog-demo` |
| `<WORKFLOW_ENVS>` (Workflow가 받아들이는 환경) | 포함 목록 | `*` (모니터가 이미 걸렀으므로 모든 `demo-<id>`) |
| 태그 `ringdog_profile:<PROFILE>` | `dev` | `share` |

- **한 환경이 두 프로필 모니터에 동시에 잡히면 안 됩니다.** 개발 쪽 `ENV_INCLUDE`에 넣은 env는 공유 쪽 `ENV_EXCLUDE`에도 넣어야 합니다. `check --live`와 `apply`가 반대쪽 모니터 태그(`ringdog_env_include:*`, `ringdog_env_exclude:*`)를 읽어 겹치면 멈춥니다.
- 모니터는 이름이 아니라 태그 `ringdog_profile:<프로필>` + `ringdog_def:<파일 이름>`으로 찾습니다. 다른 사람이 화면에서 붙인 태그와 화면에서만 켜는 설정(Composite의 Bits AI SRE 자동 조사)은 `apply`가 지우지 않습니다.
- 시나리오 ② 파일(아래 표의 ② 표시)도 두 프로필이 각자 반영합니다(2026-12-21부터 공유 repo로 내보냄). Bits scope는 `scenario:02-bad-deploy` + `ringdog_profile:<프로필>` 모니터를 고릅니다 — 화면 설정은 [② datadog-setup.md](../docs/demo/02-bad-deploy/datadog-setup.md).

## 파일

| 파일 | Datadog 이름 (`…` = `<NAME_PREFIX>`·`<HANDLE_PREFIX>`) | 용도 |
|---|---|---|
| `monitors/rum-checkout-slow.json` | `[… {{env.name}}] RUM 결제 지연` | [결제하기] 클릭 처리 시간 5분 평균 > 1.5초 (사용자 체감) |
| `monitors/apm-checkout-p95.json` | `[… {{env.name}}] APM checkout p95` | checkout p95 > 3초 (서버) |
| `monitors/composite-checkout.json` | `[… {{env.name}}] 결제 장애 (Composite)` | 위 두 모니터 AND → Slack 사람 알림 + Bits AI SRE 자동 조사 |
| `monitors/trending-p95.json` | `[… {{env.name}}] 인기상품 API 지연 지속` | 원인 ① 트리거 → Workflow `… 인기상품 장애 대응` |
| `monitors/db-blocking-sessions.json` | `[… {{env.name}}] DB 블로킹 세션 지속` | 원인 ② 트리거 → Workflow `… 배치 세션 종료` |
| `dashboards/demo-flash-sale-db.json` | `[…] 01 타임세일 DB 병목` | 시연 대시보드 |
| `dashboards/rum-visitors.json` | `[…] RUM 대고객 서비스 방문자` | RUM 방문자 수(UV·방문·PV, k6 봇 제외). 기준은 대시보드 맨 아래 노트 |
| `workflows/mitigate-widget.json`, `mitigate-session.json` | `… 인기상품 장애 대응`, `… 배치 세션 종료` | 시나리오 ① Slack 승인 자동 대처 ([datadog-workflow.md](../docs/demo/01-flash-sale-db/datadog-workflow.md)) |
| ② `monitors/checkout-error-rate.json` | `[… {{env.name}}] checkout 에러율 > 5%` | 시나리오 ② 트리거. 태그 `scenario:02-bad-deploy` + `ringdog_profile:<프로필>` → 그 쪽 Bits Autonomous Ops scope |
| ② `monitors/watchdog-backend-api.json` | `[… {{env.name}}] Watchdog backend-api 이상` | 시나리오 ② 보조. 태그 `scenario:02-bad-deploy-aux`라 Bits scope 대상 아님 |
| ② `dashboards/demo-bad-deploy.json` | `[…] 02 배포 후 결제 에러` | 시나리오 ② 대시보드 |
| ② `workflows/rollback-backend-api.json` | `… backend-api 롤백 (예비)` | 시나리오 ② 예비 롤백. 모니터에 연결하지 않음(수동 실행) |

## 반영

| | 공유 repo | 개발 repo |
|---|---|---|
| 어디서 | GitHub Actions → **datadog-apply** (`check` → `apply`) | WSL: `set -a; source ~/.ringdog-datadog.dev.env; set +a` 후 `bash scripts/datadog-apply.sh check --live` → `apply` |
| 값 | repo Secrets `DD_API_KEY`·`DD_APP_KEY`(`mzc_tech` 소유 키), Variables `NAME_PREFIX`·`HANDLE_PREFIX`·`ENV_EXCLUDE`·`SLACK_MENTION`·`SLACK_TEAM_ID`·`SLACK_CHANNEL` | `~/.ringdog-datadog.dev.env`(`chmod 600`, 커밋 금지) |

```bash
bash scripts/datadog-apply.sh check          # 정의 파일 검사 (키 불필요)
bash scripts/datadog-apply.sh check --live   # + 겹침 검사 + Datadog 모니터 쿼리 검증 (쓰기 없음)
bash scripts/datadog-apply.sh adopt          # 개발 쪽 첫 전환 때 한 번: 기존 모니터에 태그만 (ID 유지, 원본은 ~/ringdog-datadog-backup-*.json)
bash scripts/datadog-apply.sh apply          # Workflow → 모니터(트리거 줄 포함) → Composite → 대시보드
bash scripts/datadog-apply.sh delete         # 자기 프로필 것만 삭제 (dev는 --yes 필요)
bash scripts/tests/datadog-apply-test.sh     # 도구 테스트 (네트워크 없음)
```

- `apply`는 몇 번을 실행해도 같은 결과입니다. Composite의 자식 모니터 ID는 도구가 채웁니다.
- 처음 만든 뒤 한 번만 화면에서: Composite 모니터 편집 → **Configure notifications & automations** → **Investigate with Bits AI SRE** 켜기(API로는 못 켬. [datadog-setup.md](../docs/demo/01-flash-sale-db/datadog-setup.md) 3절). 공유 쪽은 `mzc_tech`로 로그인해 켭니다.
- **화면에서 정의를 고치지 마세요.** 다음 `apply`가 덮어씁니다. JSON을 고치고 다시 반영합니다.

## 환경(env)별 구성

데모 환경은 `env_id`마다 따로 뜨고, Datadog 태그는 `env:demo-<id>`입니다.

- **모니터:** 프로필 env 범위를 `by {env}`(RUM·이벤트는 `.by("env")`)로 묶는 multi-alert입니다. 환경마다 알림이 따로 울리고 이름·메시지의 `{{env.name}}`에 환경이 표시됩니다.
- **Composite 전제:** 자식 두 모니터가 모두 `by {env}`여야 같은 env끼리만 AND가 평가됩니다. 둘 중 하나라도 그룹을 바꾸면 환경 간에 섞여 오탐할 수 있습니다.
- **대시보드:** 템플릿 변수 `env`(기본 `demo-*`)로 환경을 고릅니다. `dbinstanceidentifier`(RDS)·`kube_cluster_name`(EKS, 둘 다 `ringdog-<id>`)도 템플릿 변수입니다.
- 정의 규칙(자리표시·태그·group-by)은 `bash datadog/tests/check-env.sh`로 확인합니다(Windows `node` 필요).
