# Datadog 정의 (시나리오 ①·②)

Datadog에 만든 모니터·대시보드를 JSON으로 보관합니다. `id`·`creator`·`org_id`·타임스탬프는 지웠고, 환경마다 다른 값은 `<...>` 자리표시로 남겼습니다(public repo — Slack Workspace ID, 채널 ID, org ID는 넣지 않습니다).

| 파일 | Datadog 이름 | 용도 |
|---|---|---|
| `monitors/rum-checkout-slow.json` | `[RingDog demo {{env.name}}] RUM 결제 지연` | [결제하기] 클릭 처리 시간 5분 평균 > 1.5초 (사용자 체감) |
| `monitors/apm-checkout-p95.json` | `[RingDog demo {{env.name}}] APM checkout p95` | checkout p95 > 3초 (서버) |
| `monitors/composite-checkout.json` | `[RingDog demo {{env.name}}] 결제 장애 (Composite)` | 위 두 모니터 AND → Slack 사람 알림 + Bits AI SRE 자동 조사 |
| `monitors/trending-p95.json` | `[RingDog demo {{env.name}}] 인기상품 API 지연 지속` | 원인 ① 트리거 (자동 대처 연결은 선택, 개발 repo) |
| `monitors/db-blocking-sessions.json` | `[RingDog demo {{env.name}}] DB 블로킹 세션 지속` | 원인 ② 트리거 (자동 대처 연결은 선택, 개발 repo) |
| `dashboards/demo-flash-sale-db.json` | `[RingDog demo] 01 타임세일 DB 병목` | 시연 대시보드 |
| `monitors/checkout-error-rate.json` | `[RingDog demo {{env.name}}] checkout 에러율 > 5%` | 시나리오 ② 트리거. 태그 `scenario:02-bad-deploy` → Bits Autonomous Ops scope가 조사·롤백 제안 (개발 repo 전용) |
| `monitors/watchdog-backend-api.json` | `[RingDog demo {{env.name}}] Watchdog backend-api 이상` | 시나리오 ② 보조(Faulty Deployment). 태그 `scenario:02-bad-deploy-aux`라 Bits scope 대상 아님 (개발 repo 전용) |
| `dashboards/demo-bad-deploy.json` | `[RingDog demo] 02 배포 후 결제 에러` | 시나리오 ② 대시보드: 버전별 요청·checkout 에러율·p95·RUM 에러 + 배포 이벤트 (개발 repo 전용) |
| `dashboards/rum-visitors.json` | `[RingDog demo] RUM 대고객 서비스 방문자` | RUM 방문자 수 카운팅(UV·방문·PV, k6 봇 제외). 카운팅 기준은 대시보드 맨 아래 노트 |

## 다시 만들기

1. Datadog → **Monitors → New Monitor → Import from JSON**에 `monitors/*.json`을 하나씩 붙여 넣습니다. Composite는 마지막에 만들고 `query`의 `<RUM_CHECKOUT_SLOW_ID>`·`<APM_CHECKOUT_P95_ID>`를 앞에서 만든 두 모니터의 ID로, 메시지의 `@slack-<SLACK_ACCOUNT>-<CHANNEL>`을 데모 채널 핸들로 바꿉니다.
2. Datadog → **Dashboards → New Dashboard → 설정(톱니) → Import dashboard JSON**에 `dashboards/demo-flash-sale-db.json`을 붙여 넣습니다.
3. Composite 모니터 편집 화면 → **Configure notifications & automations** → **Investigate with Bits AI SRE**를 켭니다(API·Terraform으로는 못 켬. [`docs/demo/01-flash-sale-db/datadog-setup.md`](../docs/demo/01-flash-sale-db/datadog-setup.md) 3절).

Claude Code + Datadog MCP로 만들면 모니터가 **draft**로 생기므로, 알림을 받으려면 UI에서 publish하거나 `draft_status: published`로 바꿔야 합니다.

## 환경(env)별 구성

데모 환경은 `env_id`마다 따로 뜨고, Datadog 태그는 `env:demo-<id>`입니다. 정의 파일은 한 벌로 모든 환경을 다룹니다.

- **대시보드:** 템플릿 변수 `env`(기본 `demo-*`)로 환경을 고릅니다. 위젯 쿼리는 `$env`로 이 변수를 따릅니다. `dbinstanceidentifier`(RDS, `ringdog-<id>`)와 `kube_cluster_name`(EKS, `ringdog-<id>`)도 템플릿 변수이며 기본값은 `*`입니다. 한 환경만 보려면 세 변수를 같은 `<id>`로 맞춥니다.
- **모니터:** query가 `env:demo-*`를 `by {env}`로 묶는 multi-alert입니다(RUM 모니터는 `.by("env")`). 환경마다 알림이 따로 울리고, 이름·메시지의 `{{env.name}}`에 해당 환경이 표시됩니다. 임계값·윈도우·알림 핸들은 그대로입니다.
- **Composite 전제:** 자식 두 모니터(RUM 결제 지연, APM checkout p95)가 모두 `by {env}`여야 같은 env 그룹끼리만 묶여 AND가 평가됩니다. 둘 중 하나라도 그룹을 바꾸면 환경 간에 섞여 오탐할 수 있으니 같이 바꾸세요. Composite의 `query`는 자식 모니터 ID를 그대로 참조합니다.
- 정의가 맞는지는 `bash datadog/tests/check-env.sh`로 확인합니다(Windows `node` 필요).

## UI 반영 방법

MCP 쓰기 권한 없이 사용자가 직접 반영합니다.

1. **대시보드:** 기존 대시보드 → 설정(톱니) → **Import dashboard JSON**에 `dashboards/*.json`을 붙여 넣습니다(기존 대시보드를 덮어쓰거나 새로 만듭니다).
2. **모니터:** 기존 모니터 → **Edit** → 하단 **Export/JSON**(또는 New Monitor → **Import from JSON**)에 `monitors/*.json`을 붙여 넣고 저장합니다. 기존 모니터는 query가 바뀌면 그룹이 `env`별로 나뉩니다.
3. Composite는 자식 모니터를 먼저 반영한 뒤, `<RUM_CHECKOUT_SLOW_ID>`·`<APM_CHECKOUT_P95_ID>`와 Slack 핸들 자리표시를 채워서 반영합니다.
