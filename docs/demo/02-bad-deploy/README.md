# 데모 시나리오 ② 배포 후 결제 에러 급증

> 탐지(Monitor) → AI 조사·대처(**Bits Autonomous Ops**: Detection · Investigation · Remediation) → 근본 수정(MCP)
>
> 설계: [`docs/design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md`](../../design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md) (10월 설계 [`2026-10-13`](../../design/specs/2026-10-13-demo-bad-deploy-design.md)를 대체)
> Datadog 설정: [`datadog-setup.md`](./datadog-setup.md)
> 시나리오 ① [타임세일 DB 병목](../01-flash-sale-db/README.md)과 같은 환경(`demo-<env_id>`)을 씁니다. 한 환경에서는 한 시나리오만 시연합니다.
>
> 명령은 GitHub **Actions → 워크플로 → Run workflow**(브랜치 `main`)가 기본입니다. 괄호 안 `bash scripts/...`는 CLI 대체 경로입니다. 이름의 `<앞머리>`는 공유 repo에서 `RingDog share`, 개발 repo에서 `RingDog demo`입니다.

## 1. 한 줄 요약

backend-api **v1.1.0**("쿠폰 코드 대소문자 무시" 기능 추가)을 배포하자 **쿠폰 없이 주문한 고객만 결제 실패(500)**. 모니터가 울리면 **Bits가 스스로 조사해 "v1.1.0 배포가 원인"이라고 결론 내고 롤백을 제안**하고, Slack에서 Approve 한 번이면 Bits가 롤백하고 회복까지 확인합니다. 개발자는 IDE에서 원인 수정 PR까지 끝냅니다.

| 사용 제품 | APM(Deployment Tracking, Error Tracking) · Log · RUM · Monitor · **Bits Autonomous Ops**(Detection·Investigation·Remediation) · Workflow Automation(예비) · **Datadog MCP** |
|---|---|

시나리오 ①이 Workflow Automation으로 "정해진 대처"를 보여 준다면, ②는 **Bits가 원인을 찾고 대처까지 제안·실행**하는 흐름을 보여 줍니다.

## 2. 시나리오 줄거리

> 개발팀이 "쿠폰 코드를 대소문자 구분 없이 받게 해 달라"는 요청을 반영해 v1.1.0을 배포했다.
> 배포 직후부터 일부 고객의 결제가 실패한다. 쿠폰을 입력한 고객은 문제가 없어서, 처음에는 "일부 고객만 겪는 간헐적 오류"처럼 보인다.

| 원인 | 실제 동작 | Datadog에서 보이는 것 |
|---|---|---|
| null 체크 누락 | `couponCode.trim().toUpperCase()` — 쿠폰을 입력하지 않으면 `couponCode`가 `undefined`라 `TypeError` | checkout 에러율 급증, Error Tracking 신규 이슈(`reading 'trim'`), 에러 로그 `error.stack` |
| 부분 장애 패턴 | 쿠폰 있는 주문은 성공, 없는 주문만 500 | 트레이스·RUM을 쿠폰 유무로 나누면 실패가 한쪽에만 몰림 |
| 배포와 동시 발생 | 버전이 `1.0.0` → `1.1.0`으로 바뀐 시점부터 에러 시작 | Deployment Tracking 버전 비교, 배포 이벤트 오버레이 |
| 테스트가 놓친 이유 | 개발자가 테스트의 쿠폰 인자를 `undefined` → `""`로 바꿈. 프론트는 빈 칸이면 `undefined`를 보냄 | (MCP 수정 단계에서 AI가 짚을 수 있음) |

## 3. 시연 진행 (약 18분)

| 시간 | 단계 | 시연자 행동 | 사용 제품 | 화면 / 멘트 포인트 |
|---|---|---|---|---|
| 0:00 | 평시 | 대시보드 `[<앞머리>] 02 배포 후 결제 에러`(env = 내 환경) | APM, RUM | v1.0.0 정상. "지금은 정상 운영 중입니다" |
| 1:00 | 배포 | Actions **demo-deploy**: env_id, version `1.1.0` (CLI: `bash scripts/demo-deploy.sh <id> 1.1.0`) | APM | 버전별 요청 그래프에 1.1.0 등장, 배포 이벤트. 실행 로그 "직전: …:1.0.0" 확인(아니면 시연 중단 → 체크리스트 4번부터). "쿠폰 기능 개선 버전을 배포합니다" |
| 3:00 | 장애 발생 | 쇼핑몰에서 쿠폰 입력란을 **비우고** 주문 | RUM | 결제 실패 화면. "일부 고객이 결제에 실패합니다" |
| 4:00 | 탐지 | Slack 알림 `checkout 에러율 > 5%` | Monitor | 사람에게 가는 알림. 동시에 Bits가 이 알림을 받아 조사 시작 |
| 5:00 | Bits 조사 | Bits AI → Autonomous Ops / 조사 화면 | **Bits Investigation** | 가설 → 근거(배포 이벤트·Error Tracking·로그) → 결론 "v1.1.0 배포, 쿠폰 없는 주문만 실패". 결론은 매번 다를 수 있음 |
| 7:00 | 배포 영향 확인 | APM → Deployment Tracking `1.0.0` vs `1.1.0` | APM | 새 버전에서만 생긴 에러 유형 |
| 8:00 | 원인 코드 확인 | Error Tracking 이슈 → 스택트레이스 → 같은 trace_id 로그 | APM, Log | `orderTotal.ts`의 `trim` 호출 |
| 10:00 | 대처 승인 | Slack의 Bits 승인 요청에서 대상(`ringdog-<id>` / `backend-api`) 확인 → **Approve** | **Bits Remediation** | "사람은 승인만, 롤백은 Bits가" — Kubernetes 직전 버전(1.0.0)으로 롤백 |
| 12:00 | 회복 확인 | 조사 화면 **Verify Resolution** | Bits | 에러율 0%, 모니터 OK |
| 14:00 | 근본 수정 | Claude Code에 프롬프트 입력 | Datadog MCP | Error Tracking·트레이스 조회 → null-safe 수정 + 테스트 → PR |
| 17:00 | 영향 확인 | RUM Session Replay, Funnel | RUM | 고객이 실제로 겪은 화면, 장애 구간 결제 전환율 하락 |

**Bits가 조사를 시작하지 않으면:** 모니터 알림 화면에서 **Investigate with Bits AI**로 직접 시작합니다([`datadog-setup.md`](./datadog-setup.md) 8절).

**Bits가 롤백을 제안하지 않으면:** Workflow Automation → **ringdog-share backend-api 롤백 (예비)**(개발 repo: `ringdog backend-api 롤백 (예비)`) → Run(`env_name=demo-<id>`) → Slack 승인 → `demo-deploy 1.0.0` → 3분 뒤 보고. 멘트: "Bits가 원인까지 찾았으니, 대처는 미리 만든 승인 Workflow로 실행합니다."

### Bits 예시 결론 (실제 결과는 매번 다를 수 있음)
> v1.1.0 배포 직후 `POST /api/orders/checkout`에서 `TypeError: Cannot read properties of undefined (reading 'trim')` 급증. 쿠폰 코드가 없는 요청에서만 발생. backend-api Deployment를 직전 revision으로 롤백 권장.

### MCP 시연 프롬프트
```
Datadog에서 ringdog-backend-api checkout 에러 원인을 찾아서 고쳐줘.
demo/fix-coupon-<날짜> 브랜치에서 테스트도 추가하고, demo/bad-deploy 대상으로 PR 만들어줘.
```
PR은 시연하는 repo(공유 repo면 `mzc-isv-group/ringdog-demo`)의 `demo/bad-deploy`를 대상으로 만듭니다. 준비물: 이 repo를 clone한 PC의 Claude Code + Datadog MCP(8절).

## 4. 대처 방법

| 구분 | 조치 | 비고 |
|---|---|---|
| 즉시 (완화) | backend-api 직전 버전(1.0.0) 롤백 | Bits Remediation, Slack Approve 1회. 예비: 롤백 Workflow |
| 근본 | `couponCode`가 없을 때 정규화를 건너뛰도록 수정 + 쿠폰 미입력 단위 테스트 | MCP로 PR 생성. **머지하지 않음** (반복 시연용) |
| 재발 방지 | 쿠폰 미입력 테스트를 CI 필수로, 배포 후 에러율 기반 자동 롤백 기준 | CI/CD Optimization(Quality Gates)과 연결 |
| 하지 말아야 할 것 | 에러 로그만 보고 쿠폰 서비스(외부 연동)부터 의심하는 것 | 쿠폰 **있는** 주문은 성공한다는 사실로 반박 |

### 안전장치
- Bits는 **Ask guardrail**로만 실행(항상 사람 승인). 허용 액션은 `rollbackDeployment` 하나
- Bits scope는 `scenario:02-bad-deploy` + `ringdog_profile:<개발|공유>` 태그 모니터만 → 다른 쪽 모니터·시나리오 ①은 대상 아님
- guardrail도 쪽마다 하나(`ringdog_profile` 태그) → 팀원은 개발 환경을 승인할 수 없음. 공유 쪽 guardrail은 팀원 환경 전체에 걸리므로 승인 전에 대상 클러스터가 내 환경인지 확인([`datadog-setup.md`](./datadog-setup.md) 5절)
- 예비 Workflow는 모니터에 연결하지 않음(승인 요청 중복 없음), 허용 환경 목록 검사
- `demo-deploy`는 버전 허용 목록(`1.0.0`, `1.1.0`), ECR 이미지 확인, 환경별 직렬화

## 5. 환경 구조

| 구분 | 시나리오 ①과 공유 | 시나리오 ② 추가 |
|---|---|---|
| 인프라 | EKS · RDS · MSK · OpenSearch, 팀 권한 스택, ECR(모든 환경 공유) | — |
| Datadog Agent | Agent·Cluster Agent(차트 3.279.1) | `BITS_ACTIONS_ENABLED=true`일 때 Kubernetes 액션 + Private Action Runner |
| 트래픽 | k6 API + browser 생성기 | `demo-control coupon` (주문 절반 쿠폰) |
| 코드 | — | 버그 브랜치 `demo/bad-deploy` (main은 항상 정상) |
| 배포 | — | `demo-build`(버전 이미지), `demo-deploy`(env별 backend-api 버전 교체) |
| Datadog 설정 | Slack 연동, Datadog GitHub App | checkout 에러율·Watchdog 모니터, 대시보드, Bits scope·guardrail, 예비 롤백 Workflow |

```mermaid
flowchart LR
    p(["시연자"])
    gha["GitHub Actions<br/>demo-build / demo-deploy"]
    ecr["ECR<br/>backend-api:1.0.0 / 1.1.0"]
    k6["k6 트래픽<br/>쿠폰 50%"]
    api["EKS ringdog-&lt;id&gt;<br/>backend-api"]
    par["Cluster Agent<br/>Private Action Runner"]
    dd[("Datadog<br/>Monitor · Bits")]
    slack["Slack"]
    ide["Claude Code<br/>+ Datadog MCP"]

    p -->|version=1.1.0| gha
    gha --> ecr --> api
    k6 --> api
    api -.->|트레이스·로그| dd
    dd -->|알림 + Bits 승인 요청| slack
    slack -->|Approve| dd
    dd -->|rollbackDeployment| par --> api
    ide <-->|MCP| dd
    ide -->|수정 PR| gha
```

## 6. 데모 전 체크리스트

### 환경 준비 (환경이 없을 때)
- [ ] 환경 올리기: Actions **env** `up`(env_id) — 공유 repo는 [HANDOFF](../../HANDOFF.md) 2절, 개발 repo는 [setup 가이드](../../README.md#시작하기-순서대로) 1~4단계
- [ ] [`datadog-setup.md`](./datadog-setup.md) 1·3·4·6·7절이 끝나 있는지(처음 한 번, 관리자), 2절 runner **Active**·`ringdog_profile` 태그 확인(환경마다)
- [ ] Actions **demo-build** `1.0.0`, `1.1.0` — ECR은 개발·공유 repo가 함께 쓰고 환경을 내려도 남습니다. "이미 있음"이면 건너뜁니다. `force`는 다른 사람 시연 중 이미지를 바꿀 수 있으니 **관리자와 상의한 뒤에만** 씁니다

### 당일 (30분 전) — 순서를 지킵니다
1. [ ] Actions **env** `list`로 내 환경 확인 (CLI: `bash scripts/demo-list.sh`)
2. [ ] 시나리오 ①이 `reset` 상태인지(위젯 OFF, 배치 없음)
3. [ ] Actions **demo-control** `coupon` → APM 요청량·RUM 세션 수신 확인 (CLI: `bash scripts/demo-control.sh <id> coupon`)
4. [ ] Actions **demo-deploy** version `1.0.0` → 로그 "현재: …:1.0.0" 확인 (CLI: `bash scripts/demo-deploy.sh <id> 1.0.0`). **이 뒤로 `cd` 재실행 금지**(`cd`는 backend-api 이미지를 커밋 sha로 되돌려, Bits 롤백이 1.0.0이 아닌 sha 이미지로 감. 다시 실행했다면 이 단계를 반복)
5. [ ] 모니터 상태 OK, 열린 알람 없음
6. [ ] Slack 채널, Datadog 탭(대시보드·APM·Error Tracking·Bits AI Autonomous Ops·RUM), Workflow 화면(예비), GitHub Actions, Claude Code 미리 열기
7. [ ] 이전 데모의 fix PR / 브랜치 정리
8. [ ] (개발 repo만) `cd`를 2026-12-21 이후 처음 실행했다면 2절처럼 backend-api에 `ringdog_profile:dev` 태그가 붙었는지 확인 — 없으면 개발 쪽 Bits 롤백이 실행되지 않음

## 7. 리셋 절차
1. Actions **demo-deploy** version `1.0.0` — Bits 롤백 뒤에도 실행(Helm 값이 1.1.0으로 남아 있음)
2. 모니터 Resolve 확인, Bits 조사 Resolve
3. 시연 중 생성된 PR 닫기 + `demo/fix-coupon-*` 브랜치 삭제
4. 예비 Workflow 실행 중이면 취소
5. Actions **demo-control** `start` (쿠폰 비율 0, 평시 트래픽)
6. 환경을 더 쓰지 않으면 Actions **env** `down` → [`datadog-setup.md`](./datadog-setup.md) 2절 runner 정리
7. Actions **env** `list`로 내 환경이 사라졌는지 확인

> fix PR은 **절대 머지하지 않습니다.** `demo/bad-deploy`가 항상 버그 상태로 남아 있어야 다음 사람이 같은 데모를 할 수 있습니다. 공유 repo의 `demo/bad-deploy`는 관리자가 내보낼 때마다 "main 최신 + 버그 커밋 하나"로 다시 만들어집니다.

## 8. 팀원 준비 (최초 1회)

- 시나리오 ①과 같은 것: 공유 repo Write, Datadog org 계정, Slack `#mzc_kisv_datadog_dev` ([HANDOFF](../../HANDOFF.md)). AWS 계정은 필요 없습니다.
- **Bits 롤백 승인**: [`datadog-setup.md`](./datadog-setup.md) 4절 승인자 조건 — Datadog 역할 권한(`bits_investigations_write`·`guardrails_read`), Slack 계정 연결, Datadog Team `ringdog-demo` 가입(관리자에게 요청).
- **MCP 수정 단계**: 공유 repo를 clone한 PC에 Claude Code + Datadog MCP — [Datadog 설정 4-4](../../setup/04-datadog.md#4-4-claude-code--datadog-mcp-mcp-시연용).

## 9. 작업 로그
| 날짜 | 내용 |
|---|---|
| 2026-10-13 | 시나리오 설계, 설계 문서·본 문서 작성. docs 정리 및 setup 가이드(01~04) 작성, 구현 계획 작성 (Task 1~10) |
| 2026-10-15 | 구축 순서 변경: 타임세일 시나리오를 ①로 먼저 구축, 이 시나리오는 ②로. 공통 기반 항목을 ①로 이관 |
| 2026-12-04 | 설계 개정: 롤백을 Workflow Automation → **Bits Autonomous Ops**(예비 Workflow 유지). per-user 환경(`demo-<id>`)에 맞춰 배포 워크플로 재설계 |
| 2026-12-14 | 개발 repo에서 Bits 롤백 리허설 성공 |
| 2026-12-21 | 공유 repo로 공유: Bits scope·guardrail을 개발·공유 두 벌로(`ringdog_profile` 태그), 공유 쪽 모니터·예비 Workflow는 `datadog-apply`, 버그 브랜치는 내보내기가 생성 |
| 2026-12-22 | 공유 repo 실검증 통과: 모니터 알림 → Bits 조사·승인 → 공유 runner(`ringdog-kisv1`) 롤백 → 에러 0. Bits 코드 수정 PR은 base가 `main`으로 잡혀 닫음 |
