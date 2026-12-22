# 새 데모 시나리오 추가하기

RingDog 쇼핑몰 위에 새 장애 시나리오를 얹는 방법입니다. 시나리오 ①·②가 같은 틀을 따르므로, 그 틀에 맞춰 조각만 추가하면 환경 올리기·배포·Datadog 반영·팀원 시연 흐름을 그대로 재사용할 수 있습니다.

> **코드는 개발 repo에서 고치고 공유 repo로 내보냅니다.** 공유 repo(`mzc-isv-group/ringdog-demo`)는 스냅샷이라 직접 고치면 다음 내보내기에서 덮어씌워집니다. 개발 repo와 내보내기 절차는 [MAINTAINER-HANDOFF 2절](../MAINTAINER-HANDOFF.md#2-저장소-두-개).

## 1. 시나리오의 공통 틀

모든 시나리오는 다섯 조각으로 이뤄집니다.

| 조각 | 하는 일 | ①에서는 | ②에서는 |
|---|---|---|---|
| **준비 상태** | 시연 전 평시 상태를 만든다 | `demo-control start` (평시 트래픽) | `demo-control coupon` → `demo-deploy 1.0.0` |
| **장애 주입** | 버튼 하나로 문제를 일으킨다 | `demo-control inject` (트래픽 급증 + 위젯 ON + 락 배치 Job) | `demo-deploy 1.1.0` (버그 버전 배포) |
| **탐지** | Datadog 모니터가 울려 Slack으로 알린다 | Composite(RUM 결제 지연 AND APM p95), 인기상품 p95, DB 블로킹 세션 | checkout 에러율 > 5% |
| **조치** | 사람 승인 → 자동 실행, 또는 수동 버튼 | Datadog Workflow + Slack 승인 → `demo-control mitigate` | Bits Autonomous Ops 승인 → runner가 `rollbackDeployment` |
| **리셋** | 다음 사람이 같은 상태에서 시작하게 되돌린다 | `demo-control reset` | `demo-deploy 1.0.0` → `demo-control start` |

장애를 넣는 방법은 지금까지 세 가지입니다. 새 시나리오도 이 중 하나로 만드는 것이 가장 쉽습니다.

| 방법 | 언제 | 예 |
|---|---|---|
| **트래픽 프로필** (helm 값만 바꿈) | 부하·호출 비율로 문제가 드러날 때 | ① spike, ② coupon |
| **기능 플래그 / k8s Job / SQL** (`demo-control` 액션) | 같은 버전에서 설정·배치·DB 상태로 문제를 만들 때 | ① 위젯 플래그, `inventory-batch` Job, 인덱스 SQL |
| **버전 배포** (버그 브랜치 이미지) | "배포 후 장애" 이야기일 때 | ② `demo/bad-deploy` → 1.1.0 |

## 2. 어디를 고치나 (체크리스트)

시나리오 번호를 `NN`, 이름을 `<slug>`라 합니다(예: `03-order-lag`).

### 2.1 앱 (필요할 때만)

- [ ] 장애를 재현할 코드 경로를 `apps/<service>`에 추가합니다. **평시에는 꺼져 있어야** 합니다.
  - 켜고 끄는 값은 기능 플래그로: `deploy/helm/charts/ringdog/values.yaml`의 `featureFlags`에 키 추가 → `templates/feature-flags.yaml`(ConfigMap `ringdog-feature-flags`)에 env로 노출 → 앱 `src/config/env.ts`에서 읽기. 예: `featureFlags.trendingWidget` → `FEATURE_TRENDING_WIDGET`. 플래그를 바꾸면 Pod 재시작이 필요합니다(`demo-control.sh`의 `restart_backend`).
  - "배포 후 장애"면 코드 대신 버그 브랜치를 씁니다(2.4).
- [ ] 단위 테스트: `apps/backend-api`·`apps/frontend`는 vitest(`pnpm --filter <앱> test`).

### 2.2 트래픽 (필요할 때만)

- [ ] k6 트래픽 생성기는 `deploy/helm/charts/ringdog/templates/traffic-gen.yaml`(k6 스크립트는 `deploy/helm/charts/ringdog/files/traffic/`)이며, 값은 `values.yaml`의 `trafficGen.*`입니다: `apiRatePerMin`, `apiUsers`, `checkoutRatio`, `couponRatio`, `trendingRatio`, `ordersRatio`, `browserRatePerMin`.
- [ ] 새 비율이 필요하면 `values.yaml` 기본값(평시에 영향 없는 값) + 템플릿 env + k6 스크립트에 추가합니다.
- [ ] 새 프로필은 `deploy/demo/demo-control.sh`의 `traffic_args()`에 분기로 추가합니다. **다른 프로필로 바꿀 때 내 값이 0으로 돌아가게** 합니다(② `couponRatio`가 ① 시연에 남지 않게 한 방식).

### 2.3 조작 버튼 (`demo-control` 액션)

새 액션 하나를 추가할 때 네 곳을 함께 고칩니다.

- [ ] `deploy/demo/demo-control.sh` `main()`의 `case`에 액션 추가 (helm 값은 `helm_set`·`helm_traffic`, SQL은 `psql_run deploy/demo/sql/<file>.sql`, Job은 `render_batch_job` 참고)
- [ ] `.github/workflows/demo-control.yml`의 `action` `options`에 추가
- [ ] `scripts/demo-control.sh`의 `ACTIONS`에 추가 (CLI 경로)
- [ ] `reset`이 이 액션의 흔적(Job, 플래그, DB 변경, 시연 PR)을 지우는지 확인
- [ ] 테스트: `deploy/demo/tests/render-test.sh`에 렌더 결과 검사 추가

### 2.4 버전 배포형이라면

- [ ] 버그 변경은 개발 repo 브랜치(②는 `demo/bad-deploy`, `main` + 커밋 1개)에 둡니다. 내보내기 도구가 공유 `main` 위에 이 변경분을 다시 얹습니다(`scripts/export-share.sh`).
- [ ] 버전 → 브랜치 매핑과 허용 버전은 `deploy/demo/demo-deploy.sh`(`valid_version`, `source_ref`)와 `.github/workflows/demo-build.yml`·`demo-deploy.yml`의 `options`에 있습니다. 새 버전을 쓰면 세 곳을 함께 바꿉니다.
- [ ] 이미지는 ECR `ringdog-<service>:<버전>` 공용입니다. 다시 빌드(`force`)는 다른 사람이 시연 중이 아닐 때만 합니다.
- [ ] 버그 브랜치가 하나 더 필요하면 `export-share.sh`의 `BAD_DEPLOY_REF` 처리와 `scripts/tests/export-share-test.sh`를 함께 고칩니다.

### 2.5 Datadog 정의 (모니터·대시보드·Workflow)

정의는 JSON 파일로 두고 반영 도구가 개발(`dev`)·공유(`share`) 프로필로 각각 만듭니다. 화면에서 만들면 다음 `apply`가 덮어쓰거나 관리하지 못합니다. 규칙 전체는 [datadog/README.md](../../datadog/README.md).

- [ ] **모니터** `datadog/monitors/<name>.json`
  - 이름은 `[<NAME_PREFIX> {{env.name}}] …`로 시작
  - 쿼리의 env 범위는 `<ENV_METRIC_FILTER>`(메트릭) / `<ENV_SEARCH_FILTER>`(이벤트·로그·RUM 검색)로, **`by {env}` multi-alert**
  - 태그 `ringdog_profile:<PROFILE>`, `ringdog_def:<파일 이름>`, `scenario:NN-<slug>`
  - Slack 알림은 메시지에 `<SLACK_MENTION>`
- [ ] **대시보드** `datadog/dashboards/<name>.json`: 제목 `[<NAME_PREFIX>] …`, 템플릿 변수 `env`(prefix `env`, 기본 `demo-*`), 위젯마다 `layout`(x·y·width·height)
- [ ] **Workflow** `datadog/workflows/<name>.json`: 이름·handle은 `<HANDLE_PREFIX>`, 조치는 GitHub Actions `demo-control`을 `<GITHUB_REPO>`로 호출, 허용 env는 `<WORKFLOW_ENVS>`. 모니터에 연결하려면 모니터 메시지에 `@workflow-<HANDLE_PREFIX>-<suffix>(env_name="{{env.name}}")`
- [ ] **등록**: 반영 도구는 목록에 있는 파일만 다룹니다.
  - 모니터·대시보드 → `scripts/datadog_apply.py`의 `MONITORS` / `DASHBOARDS`에 `{"def": "<파일 이름>", "scenario": N}` 추가 (Composite는 자식 다음 순서)
  - Workflow → `scripts/datadog_workflows.py`의 `WORKFLOWS`에 `file`·`suffix`·`monitor_def`·`scenario` 추가
- [ ] **검사**: `bash datadog/tests/check-env.sh`(자리표시·태그·env 규약), `python3 -m unittest discover -s scripts/tests`, `bash scripts/tests/datadog-apply-test.sh`
- [ ] **반영**: 개발 repo `bash scripts/datadog-apply.sh check` → `apply` (dev 프로필). 공유 repo는 내보낸 뒤 Actions **datadog-apply** `check` → `apply`.
- [ ] **화면에서만 되는 설정**(API 없음)은 시나리오 문서에 절차로 남깁니다: Bits AI SRE 자동 조사 켜기(모니터 하나에만), Bits Autonomous Ops scope·guardrail(개발·공유 한 벌씩, `ringdog_profile` 태그로 분리).

### 2.6 문서와 공유

- [ ] `docs/demo/NN-<slug>/README.md`: 한 줄 요약, 줄거리, 시연 진행(분 단위), 대처 방법, 환경 구조, 데모 전 체크리스트, 리셋 절차, 팀원 준비, 작업 로그 — ①·② README와 같은 장 구성
- [ ] 화면 설정이 있으면 `docs/demo/NN-<slug>/datadog-setup.md`
- [ ] [docs/demo/README.md](./README.md) 시나리오 표, [HANDOFF.md](../HANDOFF.md) 2절 표에 한 줄씩
- [ ] 공유 repo로 보내려면 `scripts/share-manifest.txt`에 `docs/demo/NN-<slug>/` 추가 (코드 디렉터리는 이미 포함). 설계·계획 문서는 `docs/design/`에 두며 내보내지 않습니다.
- [ ] 공유 repo 팀원에게 새로 필요한 권한·Variables가 있으면 [00 팀원 세팅](../setup/00-team-onboarding.md) A표와 [HANDOFF 3절](../HANDOFF.md#3-관리자-일)에 추가

## 3. 검증 순서

1. 로컬(WSL): `pnpm lint && pnpm test`, 셸·파이썬 테스트 전체 — [MAINTAINER-HANDOFF 5.1](../MAINTAINER-HANDOFF.md#51-로컬-단위-테스트)
2. 개발 repo에서 내 env로: `env up` → 준비 → 주입 → 모니터 알림 시간 측정 → 조치 → 리셋 → 리셋 후 모니터 OK → `env down`. 임계값·대기 시간은 실측으로 맞추고 문서에 남깁니다.
3. 내보내기 → 공유 repo `datadog-apply` → 팀원 계정으로 같은 흐름 1회 (공유 쪽 Slack 채널·승인자·runner 확인)
4. 다른 시나리오가 깨지지 않았는지: 같은 환경에서 ① `inject`→`reset`, ② `1.1.0`→`1.0.0`이 여전히 동작

## 4. 하지 말 것

- 평시 기본값을 바꿔 다른 시나리오의 기준선을 흔들지 않습니다(트래픽 비율, 기능 플래그 기본값).
- 모니터 쿼리에 env를 고정(`env:demo-arin` 등)하지 않습니다. 자리표시만 씁니다.
- 공유 repo에서 직접 코드를 고치거나, 시연 PR을 머지하지 않습니다.
- 시연 중 `cd`를 다시 실행하지 않습니다(helm 값이 기본값으로 돌아감). 새 시나리오가 `cd` 재실행을 요구하면 설계를 다시 봅니다.
