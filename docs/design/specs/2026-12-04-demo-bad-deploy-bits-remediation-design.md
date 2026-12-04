# 데모 시나리오 ② "배포 후 결제 에러 급증" 설계 (개정: Bits 자동 대처)

- 작성일: 2026-12-04
- 상태: 승인됨 2026-12-04 — 구현 계획 [`docs/design/plans/2026-12-04-demo-bad-deploy-bits-remediation.md`](../plans/2026-12-04-demo-bad-deploy-bits-remediation.md)
- 대체하는 문서: [`2026-10-13-demo-bad-deploy-design.md`](./2026-10-13-demo-bad-deploy-design.md) (줄거리·버그·버전 체계는 그대로 이어받고, 대처 방식과 환경 구조를 바꾼다)
- 시나리오 운영 문서: [`docs/demo/02-bad-deploy/README.md`](../../demo/02-bad-deploy/README.md)

## 1. 목적과 이번 개정의 이유

고객 대상 Datadog 데모에서 **"가장 흔한 장애 = 배포 직후 에러 급증"** 을 재현하고, 탐지 → AI 조사 → 승인 롤백 → 근본 수정 → 영향 확인을 한 번에 보여준다.

10월 설계는 롤백을 **Workflow Automation**(Slack 승인 → GitHub Actions)으로 했다. 시나리오 ①이 같은 방식(자동 대처 Workflow 2개, 2026-12-04 완료)을 이미 보여주므로, ②는 **Bits Autonomous Ops**(Detection · Investigation · Remediation)로 바꾼다. Bits가 알림을 보고 스스로 조사하고, 롤백을 제안하고, Slack 승인 한 번에 실행한 뒤 회복까지 확인하는 흐름이 ②의 새 볼거리가 된다(사용자 결정, 2026-12-04).

| 단계 | 사용 기능 | 보여줄 가치 |
|---|---|---|
| 탐지 | Monitor (+ 표시되면 Watchdog) | 배포와 에러 급증의 연결 |
| 조사 | **Bits Investigation**, APM Deployment Tracking / Error Tracking / Logs | AI가 근거와 함께 "v1.1.0 배포가 원인, 쿠폰 없는 주문만 실패" 결론 |
| 대처 | **Bits Remediation** (Kubernetes 롤백, Slack Approve) | 사람은 승인만, 롤백·회복 확인은 Bits가 |
| 근본 수정 | **Datadog MCP** + Claude Code | IDE에서 원인 조회 → 수정 PR |
| 영향 확인 | RUM Session Replay / Funnel | 고객이 겪은 화면, 전환율 하락 |

### 성공 기준
- 문제 버전 배포 후 **5분 이내** 모니터 Alert, 이어서 Bits 조사 시작
- Bits 조사 결론에 **backend-api 롤백 제안**이 나오고, Slack Approve 1회로 롤백 → 회복 확인까지 **5분 이내**
- Bits가 롤백을 제안하지 않을 때 **예비 Workflow**로 같은 롤백을 수동 실행할 수 있음
- 리셋 후 반복 실행 가능(main 오염 없음). 지금 Bits 승인자는 repo 관리자 한 명 — 팀원이 시연하려면 승인자 추가(Slack 계정 연결 + `bits_investigations_write`) 절차를 문서에 둔다
- 시나리오 ① 동작에 영향 없음(Agent 업그레이드 후 ① 회귀 확인)

### 목표가 아닌 것
- Bits 완전 자동 실행(Allow guardrail, Preview) — 항상 사람 승인(Ask)
- Bits Code로 수정 PR 만들기 — 근본 수정은 10월 대본대로 MCP. Bits Code는 범위 밖(시연 중 화면에 보이면 언급만)
- Watchdog Faulty Deployment를 주 탐지 경로로 쓰기 — 환경을 상시 유지하지 않아 기준 데이터가 없음(10월 판단 유지)

### 실패로 볼 것 (anti-goal)
- 다른 사람의 데모 환경이나 org의 다른 서비스에 Bits가 롤백을 제안·실행하는 것
- Slack에 승인 요청이 두 군데(Bits + Workflow)에서 동시에 오는 것

## 2. 결정 사항

| 항목 | 결정 | 이유 / 출처 |
|---|---|---|
| 줄거리·버그 | 10월 설계 그대로: backend-api v1.1.0 "쿠폰 코드 대소문자 무시" → 쿠폰 미입력 주문만 `TypeError ... (reading 'trim')` 500 | 부분 장애라 AI 조사가 돋보임 |
| 버그 코드 위치 | `demo/bad-deploy` 브랜치에만. fix PR은 머지하지 않음 | 반복 시연 |
| 버전 | 정상 `1.0.0`(main), 문제 `1.1.0`(`demo/bad-deploy`) | |
| 주 롤백 | **Bits Remediation 인프라 액션** `com.datadoghq.kubernetes.apps.rollbackDeployment` (one-click, Slack Approve) | 사용자 결정 2026-12-04 |
| 예비 롤백 | **수동 실행 전용 Workflow** — GitHub Actions `demo-deploy version=1.0.0` 호출. 모니터에 연결하지 않음 | 사용자 결정 2026-12-04. Bits가 롤백을 제안하지 않을 때 대비, 승인 요청 중복 방지 |
| Bits 감시 범위 | Autonomous Ops scope 유형 **"Watch monitor alerts"**, 모니터 태그 `scenario:02-bad-deploy` | 이 시나리오 모니터만 Bits가 다룸(org 공용이라 범위를 좁힘) |
| 승인 규칙 | **Ask guardrail**, 대상 액션 `rollbackDeployment`, 리소스 태그 `service:ringdog-backend-api`, 승인자 = repo 관리자 한 명(사용자 결정 2026-12-04, 팀원은 시연할 때 승인자로 추가), Slack 알림 켬 | guardrail은 태그 완전 일치·와일드카드 불가 → env별이 아닌 서비스 태그 하나로 모든 데모 환경을 덮음. 승인은 항상 사람 |
| 실행 경로 | 각 데모 클러스터의 **Cluster Agent 기반 Private Action Runner**(ownerless, API key enrollment) | Bits 문서 요구 사항. env마다 클러스터가 따로라 runner도 env마다 생김 |
| Agent 버전 | Datadog Helm 차트 `3.230.0` → **3.265.0 이상**, Cluster Agent **7.84 이상** | Kubernetes 액션 요구 사항 |
| 배포 워크플로 | `demo-build`(버전 이미지 빌드), `demo-deploy`(env_id + version) | 10월 설계를 per-user env에 맞게 고침 |
| Datadog 설정 관리 | 모니터·대시보드 = repo JSON(① 방식, `env:demo-*` `by {env}`), 예비 Workflow = `datadog/workflows/*.json` + `scripts/datadog-workflows.sh`(① 도구 재사용). Bits scope·guardrail·runner 설정 = 문서화한 UI 절차(API 지원 범위는 빌더가 확인) | ① 방식과 통일 |
| GitHub 인증 | 예비 Workflow의 GitHub Actions 단계는 Connection 없이 Datadog GitHub App | ① 실검증 결과 |

## 3. 구성 요소

### C1. Datadog Agent 업그레이드 + Private Action Runner (main 반영, 공통)
- `cd.yml`의 `helm upgrade --install datadog-agent datadog/datadog --version 3.230.0` → 3.265.0 이상(정확한 버전은 빌더가 최신 안정판으로)
- `deploy/helm/datadog-agent/values.yaml`에 Cluster Agent Kubernetes 액션과 Private Action Runner 설정 추가:
  - `kubernetesActions` 활성화, 액션 허용 목록에 `com.datadoghq.kubernetes.apps.rollbackDeployment`만
  - runner는 ownerless(API key enrollment). RBAC는 롤백에 필요한 최소 권한(`apps/replicasets` get/list, deployment patch 등 — 문서의 롤백용 RBAC)
  - 정확한 values 키 이름은 Datadog 문서 [Agent 기반 Private Action Runner](https://docs.datadoghq.com/actions/private_actions/set_up_agent_based/)와 [Bits 인프라 액션](https://docs.datadoghq.com/bits_ai/bits_remediation/infrastructure_actions/)에서 빌더가 확정
- 전제(사용자, org 1회): Organization Settings에서 Remote Configuration 켜기, Agent가 쓰는 API key에 Remote Configuration·Private Action Runner 권한. 사용자는 이 org의 Admin이고 Bits AI Autonomous Ops 메뉴가 모두 보임(2026-12-04 확인). Remote Configuration이 이미 켜져 있는지는 빌더가 확인
- **스위치로 켠다(내 판단)**: 같은 `cd.yml`·values가 공유 repo로도 나가는데, 그쪽 org·API key에는 RC·runner 권한이 없을 수 있다. Kubernetes 액션·runner는 values 플래그로 묶고 기본값은 끔. 개발 repo는 repo 변수(예: `BITS_ACTIONS_ENABLED=true`)로 `cd.yml`이 켠다. 꺼져 있으면 Agent는 지금과 같게 동작
- **runner 정리(내 판단)**: `demo-up`마다 env의 runner가 새로 등록된다. `demo-down`에서 API로 runner 등록을 지울 수 있으면 지우고, 없으면 문서에 정리 방법(Action Catalog → Private Action Runners에서 삭제)을 적는다
- **① 회귀 확인**: 업그레이드 후 postgres custom query(`ringdog.db.blocking_*`), DBM, APM, 로그 수집이 그대로인지 확인
- 시나리오 ① 공유 repo에도 들어가는 공통 변경이다(share-manifest 제외 대상 아님). Bits 설정 안내는 ② 문서에만 둔다

### C2. 버그 브랜치 `demo/bad-deploy`
10월 설계·계획 그대로(`orderTotal.ts`의 `couponCode.trim().toUpperCase()`, 시그니처 `string`, 기존 테스트 쿠폰 인자 `undefined` → `""`로 바꿔 테스트가 버그를 놓친 그럴듯한 이유). main 최신에서 만들고, main이 크게 바뀌면 다시 rebase한다.

### C3. `.github/workflows/demo-build.yml`
- 입력 `version` ∈ {`1.0.0`, `1.1.0`}, 소스 ref 고정 매핑(1.0.0→main, 1.1.0→demo/bad-deploy)
- **ECR은 모든 환경이 공유하고 destroy 때 지워지지 않는다**(team 스택, 태그 MUTABLE). 이미 태그가 있으면 기본은 건너뛰고, 입력 `force=true`일 때만 다시 빌드해 덮어쓴다 — 다른 사람 시연 중 이미지가 바뀌는 일을 막는다
- **`1.0.0`의 의미(내 판단)**: "시연용 정상 버전"이며 main 최신과 같을 필요는 없다. 이미지에 소스 커밋 sha를 라벨로 남기고, `demo-build`는 결과에 그 sha와 main 최신 sha를 함께 보여준다 → 오래됐으면 시연자가 `force=true`로 다시 빌드. 시연 뒤 env가 `1.0.0`에 머물러도 ① 시연에는 영향 없음(①은 backend-api 이미지가 아닌 DB·기능 플래그를 다룸). `demo/bad-deploy`는 스키마를 바꾸지 않는다(코드 한 줄 + 테스트) — main에 마이그레이션이 생기면 브랜치를 rebase하고 두 이미지를 다시 빌드
- main에서 실행(OIDC)

### C4. `.github/workflows/demo-deploy.yml`
- 입력 `env_id`(`demo-control`과 같은 형식 검사, `demo` 예약어 거부) + `version` ∈ {`1.0.0`, `1.1.0`}
- run-name `demo-deploy <env_id> <version>`, concurrency `demo-deploy-<env_id>`
- 클러스터 `ringdog-<env_id>`, namespace `ringdog`
- ECR 이미지 존재 확인 → `helm upgrade ringdog ... --reuse-values --set backendApi.imageTag=<v> --set backendApi.version=<v>` → `rollout status`
- Datadog 배포 이벤트: tags `env:demo-<env_id>`, `service:ringdog-backend-api`, `version:<v>`, `source:demo-deploy`
- 같은 버전 재실행은 무해. **리셋과 예비 롤백도 이 워크플로**(`version=1.0.0`)
- Bits 롤백(Kubernetes 수준) 뒤에는 Helm 릴리스 값이 여전히 1.1.0이다 → 리셋 절차에서 `demo-deploy 1.0.0`을 실행해 맞춘다
- `demo-control.sh`처럼 로컬에서 부르는 래퍼(`scripts/demo-deploy.sh <env_id> <version>`)는 빌더 판단(있으면 편함)

### C5. 트래픽
① 생성기 재사용. ② 시연 때 `trafficGen.couponRatio=0.5`(쿠폰 50% 혼합). 켜는 방법은 기존 `demo-control start` 뒤 값 변경 — `demo-control`에 프로필 입력을 더할지 빌더 판단.

### C6. Datadog 설정
| 대상 | 내용 |
|---|---|
| `datadog/monitors/checkout-error-rate.json` | APM backend-api checkout 에러율 > 5%(5분), `env:demo-*` `by {env}`, tags `project:ringdog`, `scenario:02-bad-deploy`. 알림: Slack 채널. 메트릭 이름·resource는 실환경에서 확정 |
| `datadog/monitors/watchdog-backend-api.json` | Watchdog 모니터(보조). 기준 데이터 부족으로 안 울릴 수 있음 |
| `datadog/dashboards/demo-bad-deploy.json` | 버전별 요청·에러율, checkout p95, RUM 에러, 배포 이벤트 오버레이. 템플릿 변수 `env` |
| Bits Autonomous Ops scope | "Watch monitor alerts", 태그 `scenario:02-bad-deploy`. UI 절차를 문서화 |
| Bits guardrail | Ask, `rollbackDeployment`, `service:ringdog-backend-api`, 승인자, Slack 알림. UI 절차 문서화(자동 생성되는 `[Bits Guardrail]` execution policy 포함) |
| `datadog/workflows/rollback-backend-api.json` | **예비 롤백, 수동 트리거만**. 입력 `env_name`. ①과 같은 구조: 허용 env 검사 → 현재 checkout 에러율 조회 → Slack 승인("현재 에러율 N%. backend-api를 1.0.0으로 롤백할까요?") → `demo-deploy` 실행(env_id, version=1.0.0) → 3분 대기 → 에러율 보고 + Bits AI 링크 |

- `scripts/datadog_workflows.py`는 지금 모든 Workflow에 모니터 트리거 줄을 붙인다 → **모니터에 연결하지 않는 Workflow**를 정의할 수 있게 확장(빌더가 방식 결정, 테스트 포함)
- 예비 Workflow가 모니터 트리거 없이 수동 트리거만 가질 때 화면에서 입력을 받아 실행되는지 실환경에서 확인
- 공유 repo: ② 전용 파일(`demo-build`/`demo-deploy`, ② 모니터·대시보드·Workflow, ② 문서)은 계속 내보내지 않는다(11/5 설계). C1 Agent 변경만 공유

### C7. MCP 근본 수정 시연
10월 설계 그대로(고정 프롬프트 → `demo/fix-coupon-<날짜>` → `demo/bad-deploy` 대상 PR, 머지하지 않음).

## 4. 시연 흐름

```mermaid
sequenceDiagram
    participant P as 시연자
    participant GH as GitHub Actions
    participant K as EKS ringdog-<id>
    participant DD as Datadog (Monitor·Bits)
    participant R as Private Action Runner
    participant S as Slack

    Note over K,DD: 트래픽(쿠폰 50%) — v1.0.0 정상
    P->>GH: demo-deploy env_id=<id> version=1.1.0
    GH->>K: helm upgrade (backend-api만)
    GH->>DD: 배포 이벤트
    K-->>DD: 쿠폰 없는 주문 500
    DD->>S: checkout 에러율 Alert (사람 알림)
    DD->>DD: Bits scope가 Alert 감지 → 조사
    DD->>S: 조사 결론 + 롤백 승인 요청 (Ask guardrail)
    P->>S: Approve
    DD->>R: rollbackDeployment backend-api
    R->>K: 이전 ReplicaSet(v1.0.0)으로 롤백
    P->>DD: Verify Resolution (회복 확인)
    Note over P,DD: Bits가 롤백을 제안하지 않으면 → 예비 Workflow 수동 실행 → demo-deploy 1.0.0
    P->>P: Claude Code + MCP로 원인 수정 PR
```

시연 직전 상태: `demo-deploy 1.0.0`을 실행해 둔다. 이렇게 하면 1.1.0 배포 뒤 Kubernetes의 "직전 revision"이 v1.0.0이 되어 Bits 롤백이 정확히 v1.0.0으로 돌아간다(cd.yml이 넣은 sha 태그로 돌아가지 않게).

## 5. 오류 처리 및 안전장치
- Bits는 Ask guardrail로만 실행 → 승인 없이 아무것도 바꾸지 않음. 허용 목록에는 `rollbackDeployment` 하나만
- guardrail 태그 `service:ringdog-backend-api`는 데모 환경 전체에 걸린다. 승인 요청에 env가 보이는지 확인하고, 시연자는 자기 env만 승인한다(문서에 명시). 리허설에서 env 두 개를 띄우지는 않는다(비용) — 대신 Bits가 고른 대상 클러스터(`ringdog-<id>`)가 Alert env와 같은지 승인 화면에서 확인하는 것을 검증 항목에 넣는다
- scope는 `scenario:02-bad-deploy` 태그 모니터만 → org의 다른 모니터·시나리오 ① 모니터는 Bits Autonomous Ops 대상이 아님
- 예비 Workflow는 모니터에 연결하지 않음 → 승인 요청 중복 없음. 허용 env 목록 검사(①과 같음)
- `demo-deploy`는 version 허용 목록, ECR 이미지 존재 확인, env별 직렬화
- AI Credits: 한도는 두지 않는다(사용자 결정 2026-12-04). 리허설 때 1회 사용량을 기록
- 리셋: `demo-deploy 1.0.0` → 모니터 Resolve 확인 → fix PR 닫기·브랜치 삭제 → 트래픽 쿠폰 비율 0

## 6. 검증
| 대상 | 방법 |
|---|---|
| C1 | 업그레이드 후 runner가 Action Catalog → Private Action Runners에 Active. ① 지표(블로킹 세션 custom query, APM, DBM) 정상 |
| C2 | 버그 브랜치 단위 테스트 통과(버그 숨김) + 쿠폰 undefined로 TypeError 재현 |
| C3/C4 | `demo-build` 두 버전, `demo-deploy` 1.0.0↔1.1.0 교체, span `version` 표시, 없는 버전은 helm 전에 실패 |
| C6 모니터 | 1.1.0 배포 후 5분 이내 Alert, env별 그룹 |
| Bits | Alert → 조사 시작 → 롤백 제안 → Slack Approve → 롤백 → Verify Resolution. 소요 시간 기록. 다른 env에 제안이 가지 않는지 확인 |
| 예비 Workflow | 허용 밖 env 거부, 수동 실행 → 승인 → demo-deploy 1.0.0 → 보고 |
| C7 | 리허설 1회 PR 생성 |

## 7. 전제와 리스크
- **Bits 결론은 매번 다르다** — 롤백을 제안하지 않을 수 있음 → 예비 Workflow. 리허설에서 제안 빈도를 기록
- Bits Remediation의 Kubernetes one-click 액션은 문서상 Preview 표시가 없지만, 기능 변화가 빠름 → 구축 시점 문서로 다시 확인
- org 공용 설정(Remote Configuration, scope, guardrail, API key 권한)은 org 전체에 보인다 → 이름에 `[RingDog demo]` 붙이고 문서화
- Agent 차트 업그레이드는 ①에도 영향 → 회귀 확인 필수
- Bits 롤백은 Kubernetes revision 기준 → Helm 상태와 어긋남(리셋으로 맞춤). 시연 직전 `demo-deploy 1.0.0` 필수
- AI Credits 과금 → 한도 없이 운영, 리허설 사용량 기록

## 8. 빌더에게 남긴 것
- Agent 차트 버전, PAR·Kubernetes 액션 values 키, RBAC 정확한 내용
- Bits scope·guardrail을 API/Terraform으로 만들 수 있으면 코드화, 아니면 UI 절차 문서
- `datadog_workflows.py`의 "모니터 미연결 Workflow" 표현 방식
- checkout 에러율 메트릭 이름·resource 확정(실환경)
- `demo-control`에 쿠폰 프로필 입력 추가 여부, `demo-deploy.sh` 래퍼 여부
- 10월 계획(`2026-10-13-demo-bad-deploy.md`)은 이 설계로 새 계획을 쓰면서 대체
