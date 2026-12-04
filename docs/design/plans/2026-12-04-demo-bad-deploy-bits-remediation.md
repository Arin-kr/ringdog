# 데모 시나리오 ② "배포 후 결제 에러 급증" (Bits 자동 대처) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** backend-api v1.1.0 배포 → 모니터 Alert → Bits 조사·롤백 제안 → Slack Approve로 Kubernetes 롤백 → 회복 확인, 예비 롤백 Workflow, MCP 수정 PR까지 내 환경(`demo-<id>`)에서 시연 가능하게 만든다.

**Architecture:** 버전 교체는 `deploy/demo/demo-deploy.sh`(테스트 가능한 함수) + GitHub Actions `demo-deploy.yml`/`demo-build.yml`. Bits 실행 경로는 Datadog Agent 차트 업그레이드 + 별도 values 파일(`bits-actions-values.yaml`)을 repo 변수로만 켜는 스위치. Datadog 모니터·대시보드는 repo JSON(① 방식), 예비 롤백은 `datadog/workflows/rollback-backend-api.json`을 ① 도구(`datadog_workflows.py`)로 반영하되 모니터에 연결하지 않는다. Bits scope·guardrail은 UI 절차 문서.

**Tech Stack:** Bash, GitHub Actions, Helm 3 (Datadog chart ≥3.265.0), Python 3 unittest, Node/vitest(backend-api), Datadog Workflow API, Bits Autonomous Ops

**Spec:** [`docs/design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md`](../specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md) — 10월 계획 [`2026-10-13-demo-bad-deploy.md`](./2026-10-13-demo-bad-deploy.md)를 대체한다(버그 브랜치 Task 5는 그대로 가져온다).

## Global Constraints

- 버전: 정상 `1.0.0`(main 빌드), 문제 `1.1.0`(`demo/bad-deploy` 빌드). `demo-build`/`demo-deploy` 입력은 이 두 값만
- env_id: `^[a-z][a-z0-9]{1,11}$`, `demo` 예약어 거부. 클러스터 `ringdog-<id>`, namespace `ringdog`, Datadog env `demo-<id>`
- 서비스 `ringdog-backend-api`, 데모 쿠폰 `RINGDOG100`
- 버그 브랜치 `demo/bad-deploy`·fix PR(`demo/fix-coupon-<날짜>`)은 **main에 머지하지 않음**
- 모든 데모 워크플로는 **main에서 실행**(OIDC `sub`는 `repo:Arin-kr/ringdog:ref:refs/heads/main`, 대소문자 구분)
- Bits 허용 액션은 `com.datadoghq.kubernetes.apps.rollbackDeployment` 하나, guardrail Ask, 태그 `service:ringdog-backend-api`, 승인자 repo 관리자 한 명, AI Credits 한도 없음
- Bits 액션 values는 repo 변수 `BITS_ACTIONS_ENABLED=true`일 때만 적용(기본 끔, 공유 repo 영향 없음)
- 예비 롤백 Workflow는 모니터에 연결하지 않는다
- public repo: AWS 계정 ID, ARN, org ID, Slack 팀·채널 ID, 이메일, 토큰, runner ID 커밋 금지
- 문서·커밋 설명은 한국어, 시각은 KST
- Windows PC: `aws`/`terraform`/`helm`/`git push`/셸 테스트는 WSL(셸 테스트는 CRLF 문제로 WSL clean clone에서), Git Bash에서 `wsl.exe`에 `$` 인라인 금지 → 스크립트 파일로
- AWS 비용·push·Datadog org 설정 변경 전에는 사용자 확인

## Review Focus

1. **Bits 롤백이 sha 이미지로 돌아감** — 시연 직전 `demo-deploy 1.0.0`을 빼먹거나, 1.0.0 배포 뒤 backend-api를 재시작하면 직전 revision이 1.0.0이 아니다 → 체크리스트 순서 고정 + `demo-deploy`가 끝에 현재·직전 revision 이미지를 출력 (Task 1 테스트 `revision_report`)
2. **ECR에 없는 버전·이미 있는 태그** — 없는 버전은 helm 전에 실패, 있는 태그는 `force` 없이는 다시 빌드하지 않음 (Task 1 `check_image_args`, `build_decision`)
3. **쿠폰 비율이 ① 시연에 남음** — ② 뒤 ① `start`/`reset`이 `couponRatio=0`으로 되돌려야 함 (Task 3 `traffic_args` 테스트)
4. **공유 repo/스위치 끔에서 Agent 동작 변화** — `BITS_ACTIONS_ENABLED`가 없으면 Agent values는 지금과 같아야 함 (Task 4 `bits-actions-test.sh`)
5. **예비 Workflow가 모니터에 붙음 / `delete`가 연결 안 된 Workflow에서 모니터를 찾다 실패** (Task 6 테스트)

---

## 파일 구조

| 파일 | 상태 | 책임 |
|---|---|---|
| `deploy/demo/demo-deploy.sh` | 생성 | 버전 교체 함수(검증·이미지 확인·helm·배포 이벤트·revision 출력). `demo-control.sh`의 `helm_set` 재사용 |
| `deploy/demo/tests/demo-deploy-test.sh` | 생성 | 위 함수 단위 테스트 |
| `.github/workflows/demo-deploy.yml`, `demo-build.yml` | 생성 | 워크플로 |
| `scripts/demo-deploy.sh` | 생성 | 로컬(WSL) 래퍼, `dispatch_and_watch` 사용 |
| `deploy/demo/demo-control.sh`, `.github/workflows/demo-control.yml`, `scripts/demo-control.sh` | 수정 | 쿠폰 프로필 `coupon` action |
| `deploy/helm/datadog-agent/bits-actions-values.yaml` | 생성 | Kubernetes 액션 + Private Action Runner |
| `deploy/helm/datadog-agent/tests/bits-actions-test.sh` | 생성 | 스위치·허용 목록 검사 |
| `.github/workflows/cd.yml` | 수정 | 차트 버전, 스위치 |
| `apps/backend-api/src/...` | 수정(브랜치 `demo/bad-deploy`에서만) | 버그 |
| `datadog/monitors/checkout-error-rate.json`, `watchdog-backend-api.json`, `datadog/dashboards/demo-bad-deploy.json` | 생성 | ② Datadog 정의 |
| `datadog/workflows/rollback-backend-api.json` | 생성 | 예비 롤백 |
| `scripts/datadog_workflows.py`, `scripts/tests/test_datadog_workflows.py` | 수정 | 모니터 미연결 Workflow |
| `scripts/share-manifest.txt`, `scripts/tests/export-share-test.sh` | 수정 | ② 전용 파일 내보내기 제외 |
| `docs/demo/02-bad-deploy/README.md`, `datadog-setup.md`(생성), `datadog/README.md`, `docs/demo/README.md`, 옛 spec/plan 머리말 | 수정 | 문서 |

---

### Task 1: `demo-deploy` / `demo-build`

**Files:**
- Create: `deploy/demo/demo-deploy.sh`, `deploy/demo/tests/demo-deploy-test.sh`, `.github/workflows/demo-deploy.yml`, `.github/workflows/demo-build.yml`, `scripts/demo-deploy.sh`

**Interfaces:**
- Consumes: `deploy/demo/demo-control.sh`의 `helm_set`, `NS`, `CHART`(source해서 사용 — 파일 끝 `main` 가드 덕분에 source만으로는 실행되지 않음). `scripts/lib-demo-env.sh`의 `set_env_id`, `require_tools`, `dispatch_and_watch`
- Produces:
  - `deploy/demo/demo-deploy.sh` 함수: `valid_version <v>`(0/1), `source_ref <v>` → `main` | `demo/bad-deploy`, `check_image_args <v>` → `aws ecr batch-get-image` 인자, `build_decision <exists:0|1> <force:true|false>` → `build` | `skip`, `deploy_args <v>` → `--set=backendApi.imageTag=<v>` `--set=backendApi.version=<v>`, `event_payload <v> <dd_env> <actor>` → JSON, `revision_report` → "현재: <image> / 직전: <image>"(kubectl 출력 파싱 함수는 `parse_revisions`로 분리해 테스트)
  - 워크플로 run-name `demo-deploy <env_id> <version>`, `demo-build <version>`; Task 6 Workflow가 `demo-deploy.yml`을 `ref=main`, inputs `{"env_id": "<id>", "version": "1.0.0"}`로 호출

- [ ] **Step 1: 실패하는 테스트 작성** — `deploy/demo/tests/demo-deploy-test.sh` (render-test.sh와 같은 `fail()` 형식):

```bash
valid_version 1.0.0 && valid_version 1.1.0 || fail "allowed versions"
valid_version 1.2.0 && fail "1.2.0 must be rejected"
valid_version "" && fail "empty version must be rejected"
[ "$(source_ref 1.0.0)" = main ] || fail "1.0.0 -> main"
[ "$(source_ref 1.1.0)" = demo/bad-deploy ] || fail "1.1.0 -> demo/bad-deploy"
check_image_args 1.1.0 | grep -q 'imageTag=1.1.0' || fail "ecr check uses tag"
[ "$(build_decision 0 false)" = build ] || fail "missing tag builds"
[ "$(build_decision 1 false)" = skip ] || fail "existing tag skipped without force"
[ "$(build_decision 1 true)" = build ] || fail "force rebuilds"
deploy_args 1.1.0 | grep -qx -- '--set=backendApi.imageTag=1.1.0' || fail "imageTag"
deploy_args 1.1.0 | grep -qx -- '--set=backendApi.version=1.1.0' || fail "version"
p=$(event_payload 1.1.0 demo-arin someone)
echo "$p" | grep -q '"env:demo-arin"' || fail "event env tag"
echo "$p" | grep -q '"version:1.1.0"' || fail "event version tag"
echo "$p" | grep -q '"source:demo-deploy"' || fail "event source tag"
# parse_revisions: kubectl get rs -o jsonpath 출력(줄마다 "<revision> <image>")에서 최신 두 개
out=$(printf '3 r/ringdog-backend-api:1.1.0\n1 r/ringdog-backend-api:abc\n2 r/ringdog-backend-api:1.0.0\n' | parse_revisions)
[ "$out" = "현재: r/ringdog-backend-api:1.1.0 / 직전: r/ringdog-backend-api:1.0.0" ] || fail "revision report: $out"
echo "ALL PASS"
```

- [ ] **Step 2: 실패 확인** — Run (WSL clean clone): `bash deploy/demo/tests/demo-deploy-test.sh` → Expected: `demo-deploy.sh` 없음으로 실패

- [ ] **Step 3: `deploy/demo/demo-deploy.sh` 구현** — 위 함수 + `main <deploy|build-check> ...`. `deploy`: `valid_version` → ECR 확인(없으면 `::error::... demo-build를 먼저 실행하세요` + exit 1) → `helm_set $(deploy_args)` → `kubectl rollout status deployment/backend-api --timeout=180s` → `revision_report`. 배포 이벤트 전송은 워크플로 단계에서 `event_payload` 출력을 curl로 보낸다(`DD_API_KEY`가 있을 때만)

- [ ] **Step 4: 통과 확인** — Run: `bash deploy/demo/tests/demo-deploy-test.sh` → Expected: `ALL PASS`

- [ ] **Step 5: 워크플로 작성**
  - `demo-deploy.yml`: `demo-control.yml`의 `validate` job(형식·`demo` 예약어)을 그대로, inputs `env_id`(string), `version`(choice `1.0.0`/`1.1.0`), concurrency `demo-deploy-${{ inputs.env_id }}`, env `EKS_CLUSTER_NAME: ringdog-<id>`, `DD_ENV: demo-<id>`, 단계: checkout → AWS 자격 → kubeconfig → setup-helm → `bash deploy/demo/demo-deploy.sh deploy "$VERSION"` → 배포 이벤트(curl, `vars.DD_SITE || 'datadoghq.com'`). permissions `id-token: write`, `contents: read`
  - `demo-build.yml`: input `version`(choice), `force`(boolean, 기본 false). `source_ref`로 checkout ref, ECR 존재 확인 + `build_decision` → skip이면 "이미 있음(소스 커밋 <라벨값>), main 최신 <sha>" 출력 후 종료. build면 `docker/build-push-action`으로 `ringdog-backend-api:<v>` push, 라벨 `org.opencontainers.image.revision=<체크아웃한 커밋 sha>`. skip일 때 기존 이미지 라벨은 `aws ecr batch-get-image`의 manifest에서 읽는다(못 읽으면 "알 수 없음")
  - `scripts/demo-deploy.sh <env_id> <version>`: `scripts/demo-control.sh`와 같은 구조로 `dispatch_and_watch demo-deploy.yml "demo-deploy $ENV_ID $version" -f env_id=... -f version=...`. 버전 검사는 `deploy/demo/demo-deploy.sh`의 `valid_version`을 source해서 사용

- [ ] **Step 6: actionlint** — Run (WSL, 스크립트 파일로): `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.3 -color` → Expected: 새 파일에서 출력 없음(Docker가 없으면 Ruling으로 기록하고 Task 8 실행으로 대신 검증)

- [ ] **Step 7: Commit**
```bash
git add deploy/demo/demo-deploy.sh deploy/demo/tests/demo-deploy-test.sh .github/workflows/demo-deploy.yml .github/workflows/demo-build.yml scripts/demo-deploy.sh
git commit -m "feat(demo-02): per-env demo-deploy and demo-build workflows"
```

---

### Task 2: 버그 브랜치 `demo/bad-deploy`

10월 계획 Task 5를 그대로 수행한다([`2026-10-13-demo-bad-deploy.md`](./2026-10-13-demo-bad-deploy.md) Task 5 Step 1~6: 기능 테스트 추가 → `couponCode.trim().toUpperCase()` + 시그니처 `string` + 기존 테스트 쿠폰 인자 `undefined`→`""` → 테스트·typecheck 통과 → tsx로 TypeError 재현 → 브랜치에만 커밋). 바뀐 점:
- 브랜치는 이 계획의 Task 1~7 커밋이 들어간 main 최신에서 만든다(Task 7 뒤에 실행해도 된다 — 코드는 backend-api 두 파일뿐)
- Expected 테스트 수는 "기존 + 1개 통과"로 본다(10월의 "7 passed"는 그때 수)
- push는 Task 8에서 main과 함께

---

### Task 3: 쿠폰 트래픽 프로필

**Files:**
- Modify: `deploy/demo/demo-control.sh` (`traffic_args`, `main`), `deploy/demo/tests/render-test.sh`, `.github/workflows/demo-control.yml`(action 목록), `scripts/demo-control.sh`(`ACTIONS`)

**Interfaces:**
- Produces: `traffic_args coupon <url>` = 평시 값 + `--set=trafficGen.couponRatio=0.5`; `normal`·`spike`는 `--set=trafficGen.couponRatio=0`. 새 action `coupon` = `helm_traffic coupon`

- [ ] **Step 1: 실패하는 테스트** — `render-test.sh`의 helm 인자 검사 부분에 추가:
```bash
traffic_args coupon http://alb.example | grep -qx -- '--set=trafficGen.couponRatio=0.5' || fail "coupon profile ratio"
traffic_args coupon http://alb.example | grep -qx -- '--set=trafficGen.apiRatePerMin=30' || fail "coupon profile uses normal rate"
traffic_args normal http://alb.example | grep -qx -- '--set=trafficGen.couponRatio=0' || fail "normal resets coupon"
traffic_args spike http://alb.example | grep -qx -- '--set=trafficGen.couponRatio=0' || fail "spike resets coupon"
```
- [ ] **Step 2: 실패 확인** — Run: `bash deploy/demo/tests/render-test.sh` → Expected: `FAIL: coupon profile ratio`
- [ ] **Step 3: 구현** — `traffic_args`에 `coupon` 분기, `main`에 `coupon)` action, 워크플로 choice와 래퍼 `ACTIONS`에 `coupon` 추가(설명 "② 쿠폰 50% 혼합 평시 트래픽")
- [ ] **Step 4: 통과 확인** — Run: `bash deploy/demo/tests/render-test.sh` → Expected: `ALL PASS`. `bash scripts/tests/lib-demo-env-test.sh`도 통과
- [ ] **Step 5: Commit** — `git commit -m "feat(demo): coupon traffic profile for scenario 02"`

---

### Task 4: Datadog Agent 업그레이드 + Bits 액션 스위치

**Files:**
- Create: `deploy/helm/datadog-agent/bits-actions-values.yaml`, `deploy/helm/datadog-agent/tests/bits-actions-test.sh`
- Modify: `.github/workflows/cd.yml` (Datadog Agent 단계)

**Interfaces:**
- Produces: repo 변수 `BITS_ACTIONS_ENABLED`(값 `true`일 때만 `-f deploy/helm/datadog-agent/bits-actions-values.yaml` 추가). 차트 버전 상수 1곳

- [ ] **Step 1: values 키 확정** — [Agent 기반 Private Action Runner](https://docs.datadoghq.com/actions/private_actions/set_up_agent_based/)와 [Bits 인프라 액션](https://docs.datadoghq.com/bits_ai/bits_remediation/infrastructure_actions/)을 읽고 정한다: 차트 버전(3.265.0 이상 최신 안정판), Cluster Agent 이미지 7.84 이상 보장 방법, `kubernetesActions` 켜는 키, runner 활성·ownerless(API key enrollment) 키, `actions_allowlist` 키, 롤백용 RBAC. 결정을 ledger에 `Ruling:`으로 남긴다
- [ ] **Step 2: 실패하는 테스트** — `bits-actions-test.sh`:
```bash
f=deploy/helm/datadog-agent/bits-actions-values.yaml
[ -f "$f" ] || fail "bits values missing"
grep -c 'com\.datadoghq\.' "$f" | grep -qx 1 || fail "allowlist must hold exactly one action"
grep -q 'com.datadoghq.kubernetes.apps.rollbackDeployment' "$f" || fail "rollbackDeployment allowed"
grep -q 'bits-actions-values.yaml' .github/workflows/cd.yml || fail "cd.yml wires bits values"
grep -q "vars.BITS_ACTIONS_ENABLED == 'true'" .github/workflows/cd.yml || fail "switch is the repo variable"
! grep -qi 'privateAction\|kubernetesActions' deploy/helm/datadog-agent/values.yaml || fail "base values stay unchanged (switch off = today)"
grep -q -- "--version 3.230.0" .github/workflows/cd.yml && fail "chart still 3.230.0"
echo "ALL PASS"
```
- [ ] **Step 3: 실패 확인** — Run: `bash deploy/helm/datadog-agent/tests/bits-actions-test.sh` → Expected: `FAIL: bits values missing`
- [ ] **Step 4: 구현** — values 파일 작성(주석에 "BITS_ACTIONS_ENABLED=true일 때만 cd.yml이 적용"), `cd.yml`: 차트 버전 교체 + 주석의 "verified on 3.230.0" 갱신, `BITS_VALUES` 변수로 조건부 `-f`
- [ ] **Step 5: 통과 확인 + 렌더 검증** — Run: `bash deploy/helm/datadog-agent/tests/bits-actions-test.sh` → `ALL PASS`. WSL에서 `helm template datadog/datadog --version <새 버전> -f values.yaml -f postgres 렌더본 -f bits-actions-values.yaml` 성공, 스위치 없이 렌더한 결과에 runner·actions 설정이 없음
- [ ] **Step 6: Commit** — `git commit -m "feat(datadog): upgrade agent chart, opt-in Bits Kubernetes actions"`

---

### Task 5: ② Datadog 정의 + 공유 repo 제외

**Files:**
- Create: `datadog/monitors/checkout-error-rate.json`, `datadog/monitors/watchdog-backend-api.json`, `datadog/dashboards/demo-bad-deploy.json`
- Modify: `datadog/README.md`, `datadog/tests/check-env.sh`(필요한 경우만), `scripts/share-manifest.txt`, `scripts/tests/export-share-test.sh`

**Interfaces:**
- Produces: 모니터 이름 `[RingDog demo {{env.name}}] checkout 에러율 > 5%`, 태그 `project:ringdog`, `scenario:02-bad-deploy`(Bits scope가 이 태그를 본다). 에러율 쿼리의 메트릭 이름·`resource_name`은 Task 8에서 확정 — 이 Task에서는 `trace.express.request.errors`/`hits`, `resource_name:post_/api/orders/checkout`로 쓰고 README에 "실환경 확정 전" 표시

- [ ] **Step 1: 실패하는 테스트** — `export-share-test.sh`에 ② 전용 파일이 내보내기 결과에 없어야 한다는 검사 추가: `.github/workflows/demo-deploy.yml`, `.github/workflows/demo-build.yml`, `deploy/demo/demo-deploy.sh`, `deploy/demo/tests/demo-deploy-test.sh`, `scripts/demo-deploy.sh`, `datadog/monitors/checkout-error-rate.json`, `datadog/monitors/watchdog-backend-api.json`, `datadog/dashboards/demo-bad-deploy.json`. 그리고 `deploy/helm/datadog-agent/bits-actions-values.yaml`은 **있어야** 함(공통)
- [ ] **Step 2: 실패 확인** — Run: `bash scripts/tests/export-share-test.sh` → Expected: 새 검사 FAIL
- [ ] **Step 3: 구현** — share-manifest `# --- 제외 ---`에 위 파일들(주석 "시나리오 ② 전용"), 아래 "시나리오 ② 판단 기록" 주석 갱신. `demo-control`의 `coupon` action은 공용 파일 안의 기능이라 둔다
- [ ] **Step 4: 정의 작성**
  - 에러율 모니터: `query alert`, `sum(last_5m):(sum:<errors>{env:demo-*,service:ringdog-backend-api,resource_name:<R>} by {env}.as_count() / sum:<hits>{...} by {env}.as_count()) > 0.05`, warning 0.02, 메시지 `{{env.name}}` + `@slack-<SLACK_ACCOUNT>-<CHANNEL>` 자리표시, tags 위 값
  - Watchdog 모니터: 문서 형식대로 `service:ringdog-backend-api env:demo-*`, 가능하면 `by {env}`. env 그룹이 안 되는 형식이면 `check-env.sh`에 Watchdog 유형 예외(사유 주석)
  - 대시보드 `[RingDog demo] 02 배포 후 결제 에러`: 템플릿 변수 `env`(default `demo-*`), 위젯 = version별 요청 수, checkout 에러율, checkout p95, RUM 에러 수(`service:ringdog-frontend`), 이벤트 오버레이 `source:demo-deploy`
  - `datadog/README.md` 표에 3개 추가(용도·"개발 repo 전용")
- [ ] **Step 5: 통과 확인** — Run: `bash scripts/tests/export-share-test.sh` → 전부 통과, `bash datadog/tests/check-env.sh` → PASS
- [ ] **Step 6: Commit** — `git commit -m "feat(datadog): scenario 02 monitors and dashboard, excluded from share export"`

---

### Task 6: 예비 롤백 Workflow + 모니터 미연결 지원

**Files:**
- Create: `datadog/workflows/rollback-backend-api.json`
- Modify: `scripts/datadog_workflows.py` (`WORKFLOWS`, `apply`, `delete`), `scripts/tests/test_datadog_workflows.py`, `docs/demo/01-flash-sale-db/datadog-workflow.md`(도구 설명에 "모니터 미연결 항목" 한 줄)

**Interfaces:**
- Consumes: Task 1의 `demo-deploy.yml` 입력(`env_id`, `version`)
- Produces: `WORKFLOWS` 항목 `{"file": "rollback-backend-api.json", "handle": "ringdog-rollback-backend-api", "monitor": None}`. `monitor`가 `None`이면 `apply`·`delete`가 모니터를 찾거나 고치지 않는다. Workflow 이름 `ringdog backend-api 롤백 (예비)`, 트리거 `apiTrigger`(화면 수동 실행 + API 실행 가능), 입력 `env_name`

- [ ] **Step 1: 실패하는 테스트** (`test_datadog_workflows.py`):
  - `test_rollback_definition_has_no_monitor_trigger`: 정의의 triggers에 `monitorTrigger` 없음, `apiTrigger` 있음
  - `test_apply_skips_monitor_for_unlinked_workflow`: 가짜 transport에서 `apply` 후 rollback Workflow는 POST/PATCH되고, 모니터 GET/PUT 호출 중 rollback 관련 이름이 없음. 출력 줄에 "모니터 연결 없음(수동 실행): ringdog backend-api 롤백 (예비)"
  - `test_delete_skips_monitor_for_unlinked_workflow`: `delete`가 rollback에 대해 모니터 조회 없이 Workflow만 삭제
  - `test_rollback_flow`: Resolve_env → Check_env(false → Notify_not_allowed) → Query_before_rollback(fallback) → Summarize_before_rollback(readinessGate) → Approve_rollback(prompt에 "현재 checkout 에러율"과 "1.0.0으로 롤백할까요" 포함) → Trigger_rollback(`workflow: demo-deploy.yml`, `ref: main`, inputs `env_id`·`version: "1.0.0"`, Connection 없음) → Wait(180s) → Query_after_rollback(fallback) → Summarize_after_rollback(gate) → Report_rollback(Bits AI 링크 포함)
  - 기존 공통 테스트(`test_definitions_pass_check`, `test_graph_is_closed`, `test_every_trigger_step_is_behind_approval`, `test_handles_and_names`)가 새 파일도 돌도록 목록 기반인지 확인, 아니면 목록에 추가
- [ ] **Step 2: 실패 확인** — Run: `bash scripts/tests/datadog-workflows-test.sh` → Expected: 새 테스트 FAIL
- [ ] **Step 3: 구현** — 정의 JSON은 `mitigate-session.json` 구조를 따른다(Resolve_env가 `q_error_rate`를 완성한 쿼리로 만들고 쿼리 칸은 템플릿 하나, 쿼리는 Task 5 모니터와 같은 메트릭·`env:demo-<id>`). `apply`/`delete`에서 `wf["monitor"] is None`이면 모니터 단계 건너뜀
- [ ] **Step 4: 통과 확인** — Run: `bash scripts/tests/datadog-workflows-test.sh` → Expected: 전부 OK, `bash scripts/datadog-workflows.sh check` → 문제 없음
- [ ] **Step 5: Commit** — `git commit -m "feat(datadog): manual-only backend-api rollback workflow"`

---

### Task 7: 문서

**Files:**
- Create: `docs/demo/02-bad-deploy/datadog-setup.md`
- Modify: `docs/demo/02-bad-deploy/README.md`, `docs/demo/README.md`, `docs/design/specs/2026-10-13-demo-bad-deploy-design.md`·`docs/design/plans/2026-10-13-demo-bad-deploy.md`(머리말에 "2026-12-04 개정 설계/계획으로 대체" 한 줄), 새 spec 상태 "승인됨 2026-12-04"

- [ ] **Step 1: `datadog-setup.md`** — 절마다 클릭 경로 + 입력값 표:
  1. org 1회: Remote Configuration 켜기, Agent API key에 Remote Configuration·Private Action Runner 권한, repo 변수 `BITS_ACTIONS_ENABLED=true`
  2. runner 확인: Automation → Action Catalog → Private Action Runners에 env별 runner Active. 환경을 내린 뒤 남은 runner 삭제 방법
  3. Bits scope: Bits AI → Autonomous Ops → Create scope → "Watch monitor alerts", 태그 `scenario:02-bad-deploy`
  4. guardrail: Ask, 액션 `rollbackDeployment`, 리소스 태그 `service:ringdog-backend-api`, 승인자(본인), "Notify when approval is needed" 켬, 자동 생성되는 `[Bits Guardrail]` execution policy 확인. 승인자 조건(Slack 계정 연결, `bits_investigations_write`, `guardrails_read`) — 팀원 추가 절차도 이 절에
  5. 승인 시 확인: 대상 클러스터 `ringdog-<id>`가 Alert env와 같은지
  6. 예비 롤백 Workflow: `bash scripts/datadog-workflows.sh apply`(모니터 연결 없음), 화면에서 `env_name=demo-<id>`로 실행
  7. 모니터·대시보드 반영(`datadog/README.md` 방법)
- [ ] **Step 2: README** — 1~5·7·8절을 새 흐름으로: 사용 제품에 "Bits Autonomous Ops(Detection·Investigation·Remediation)", 대본 4:00~10:00을 "Alert → Bits 조사 → Slack Approve → Verify Resolution"으로, 예비 경로 한 줄, 당일 체크리스트 순서 고정(`demo-control coupon` → `demo-deploy 1.0.0` → 이후 backend-api 재시작 금지 → 시연에서 `1.1.0`), 리셋에 `demo-deploy 1.0.0`·`demo-control start`(쿠폰 0), 6절 진행 현황을 이 계획 Task로 교체. `docs/demo/README.md` 02 행 상태 갱신
- [ ] **Step 3: Commit** — `git commit -m "docs(demo-02): Bits remediation setup guide and updated scenario doc"`

---

### Task 8 (실환경, 사용자 확인 필요): 환경 + 배포 검증 + 메트릭 확정 + ① 회귀

> 💰 AWS 비용. 시작 전 사용자에게 `demo-up arin`·push 확인.

- [ ] **Step 1:** 사용자 확인 후 repo 변수 `BITS_ACTIONS_ENABLED=true`(`gh variable set`, WSL) → WSL에서 `git push origin main demo/bad-deploy` → `bash scripts/demo-up.sh arin`(cd 포함). 끝나면 `kubectl -n ringdog get pods`로 Agent·Cluster Agent Running
- [ ] **Step 2: runner 등록** — Cluster Agent 로그에 runner enrollment 성공, Action Catalog → Private Action Runners에 Active(사용자 화면 확인). 실패하면 `datadog-setup.md` 1절 org 설정(Remote Configuration·API key 권한)을 사용자와 확인
- [ ] **Step 3: 이미지** — `demo-build 1.0.0`, `demo-build 1.1.0` → `aws ecr describe-images --repository-name ringdog-backend-api`에 두 태그. 다시 `demo-build 1.0.0` → "이미 있음" skip
- [ ] **Step 4: 버전 교체** — `demo-control coupon` → `scripts/demo-deploy.sh arin 1.0.0` → 10분 뒤 MCP로 span `version:1.0.0`, RUM 세션 확인. `demo-deploy arin 1.2.0`은 입력 단계에서 거부
- [ ] **Step 5: 장애 재현 + 메트릭 확정** — `demo-deploy arin 1.1.0` → 5분 뒤 MCP로 `env:demo-arin service:ringdog-backend-api status:error` 로그 `error.kind:TypeError`, stack에 `orderTotal`. `search_datadog_metrics`로 에러·요청 메트릭 이름과 `resource_name` 확정 → Task 5 모니터·대시보드·Task 6 Workflow 쿼리 수정, 테스트 재실행, 커밋 `fix(datadog): confirm scenario 02 metric names on live env`. 그다음 `demo-deploy arin 1.0.0`
- [ ] **Step 6: ① 회귀** — MCP로 `ringdog.db.blocking_count`·`blocking_age_seconds`, APM `ringdog-backend-api` 수집이 Agent 업그레이드 뒤에도 들어오는지 확인
- [ ] **Step 7:** 사용자가 `datadog/README.md` 방법으로 ② 모니터·대시보드 반영. 모니터 상태 OK 확인

---

### Task 9 (실환경, 사용자 UI 작업): Bits 설정 + 예비 Workflow

- [ ] **Step 1:** 사용자가 `datadog-setup.md` 3~4절대로 scope·guardrail 생성(Claude는 화면 안내·검토). Slack 계정 연결 확인
- [ ] **Step 2:** `source ~/.ringdog-workflows.env && bash scripts/datadog-workflows.sh apply` → 출력에 "모니터 연결 없음(수동 실행): ringdog backend-api 롤백 (예비)", 기존 ① Workflow 두 개는 갱신만
- [ ] **Step 3:** 예비 Workflow를 화면에서 `env_name=demo-zz`로 실행 → "자동 대처 대상 아님"만. `env_name=demo-arin`(현재 1.0.0) → Slack 승인 → `demo-deploy arin 1.0.0` 실행 → 3분 뒤 보고(Bits AI 링크). apiTrigger로 화면 수동 실행이 안 되면 Ruling 기록 후 트리거 방식 수정·테스트 갱신

---

### Task 10 (실환경): 전체 리허설

- [ ] **Step 1:** README 당일 체크리스트(쿠폰 트래픽 → `demo-deploy 1.0.0` → 재시작 금지) 수행, `revision_report`가 "직전: …:1.0.0"을 보여주는지
- [ ] **Step 2:** `demo-deploy arin 1.1.0` → 시각 기록(KST): 배포 완료, Alert, Bits 조사 시작, 롤백 제안, Approve, 롤백 완료, Verify Resolution. 승인 화면의 대상 클러스터가 `ringdog-arin`인지. Bits가 롤백을 제안하지 않으면 예비 Workflow로 진행하고 기록
- [ ] **Step 3:** MCP 시연(새 Claude Code 세션, README 프롬프트) → `demo/fix-coupon-<날짜>` → `demo/bad-deploy` 대상 PR
- [ ] **Step 4:** 리셋: `demo-deploy arin 1.0.0`(Helm 값 맞춤), PR 닫기·브랜치 삭제, `demo-control start`. Bits Action History와 AI Credits 사용량 확인
- [ ] **Step 5:** 결과(소요 시간, Bits 실제 결론, 제안 여부, Credits)를 README 대본·작업 로그와 `datadog-setup.md`에 반영, 진행 현황 ✅, 커밋 `docs(demo-02): rehearsal results`. 사용자에게 push·`demo-down` 여부 확인
