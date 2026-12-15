# 시나리오 ② Datadog 설정 — Bits 자동 대처 + 예비 롤백

시나리오 ② 롤백은 **Bits Autonomous Ops**(Detection → Investigation → Remediation)가 맡습니다. checkout 에러율 모니터가 울리면 Bits가 조사하고, 원인이 배포면 backend-api 롤백을 제안합니다. Slack에서 **Approve**를 누르면 내 클러스터의 Private Action Runner가 Kubernetes 롤백(`rollbackDeployment`)을 실행합니다. Bits가 롤백을 제안하지 않을 때는 **예비 롤백 Workflow**를 화면에서 직접 실행합니다.

설계: [`docs/design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md`](../../design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md)

| 절 | 언제 | 누가 |
|---|---|---|
| 1. org·repo 1회 설정 | 처음 한 번 | Datadog Admin + repo 관리자 |
| 2. runner 확인·정리 | 환경을 띄울 때마다 / 내린 뒤 | 시연자 |
| 3. Bits scope | 처음 한 번 | Datadog Admin |
| 4. 승인 규칙(guardrail)·승인자 | 처음 한 번 / 승인자 추가 때 | Datadog Admin |
| 5. 승인할 때 확인할 것 | 시연마다 | 승인자 |
| 6. 예비 롤백 Workflow | 처음 한 번 + 정의를 고칠 때 | repo 관리자 |
| 7. 모니터·대시보드 | 처음 한 번 + 정의를 고칠 때 | 시연자 |

## 1. org·repo 1회 설정

| 항목 | 위치 | 값 |
|---|---|---|
| Remote Configuration | Datadog → Organization Settings → Remote Configuration | 켜기 |
| Agent API key 권한 | Organization Settings → API Keys → GitHub Secret `DD_API_KEY`로 쓰는 키 | **Remote Configuration**, **Private Action Runner** 권한 켜기 (키 값은 바꾸지 않음) |
| repo 변수 | GitHub → Settings → Secrets and variables → Actions → **Variables** | `BITS_ACTIONS_ENABLED` = `true` |

`BITS_ACTIONS_ENABLED=true`이면 `cd.yml`이 Agent를 올릴 때 [`deploy/helm/datadog-agent/bits-actions-values.yaml`](../../../deploy/helm/datadog-agent/bits-actions-values.yaml)을 더합니다. Cluster Agent에 Kubernetes 액션이 켜지고, 클러스터마다 runner 하나가 API key만으로 등록됩니다(ownerless). 허용 액션은 `com.datadoghq.kubernetes.apps.rollbackDeployment` 하나입니다. 변수가 없으면 Agent는 시나리오 ①과 똑같이 동작합니다.

변수를 나중에 켰다면 이미 떠 있는 환경은 `cd`를 다시 실행해야 적용됩니다(Actions → **cd** → Run workflow, `env_id`). `cd`는 backend-api 이미지를 커밋 sha로 되돌리므로, 그 뒤 `demo-deploy 1.0.0`을 다시 실행합니다.

## 2. runner 확인·정리

- 환경을 띄운 뒤(`demo-up`): Datadog → **Actions → Action Catalog → Private Action Runners**에 이 환경의 runner가 **Active**인지 확인합니다. 클러스터 안에서는 Secret `datadog-private-action-runner-identity`(namespace `ringdog`)가 생깁니다.
  - 안 보이면: `kubectl -n ringdog logs deploy/datadog-agent-cluster-agent | grep -i "private action"`으로 등록 오류 확인 → 1절 Remote Configuration·API key 권한 확인
- 환경을 내린 뒤(`demo-down`): runner 기록은 org에 남습니다(Cluster Agent runner는 자동 삭제되지 않고, 삭제 API도 문서에 없음). 같은 목록에서 비활성 runner를 지웁니다. 남아 있어도 비용은 없고, 액션이 실행될 클러스터가 없으니 동작하지 않습니다.

## 3. Bits scope (감시 범위)

Datadog → **Bits AI → Autonomous Ops → Create scope**

| 항목 | 값 |
|---|---|
| 이름 | `[RingDog demo] 02 배포 후 결제 에러` |
| 유형 | **Watch monitor alerts** (만든 뒤 바꿀 수 없음) |
| 모니터 | 태그 `scenario:02-bad-deploy` |
| AI Credits 한도 | 두지 않음(2026-12-04 결정). 리허설 때 1회 사용량을 기록 |

이 태그는 `[RingDog demo {{env.name}}] checkout 에러율 > 5%` 모니터에만 있습니다. Watchdog 보조 모니터는 `scenario:02-bad-deploy-aux`라 대상이 아니고, 시나리오 ① 모니터도 대상이 아닙니다.

**Give Bits any extra guidance** (선택 항목이지만 넣습니다). 아래를 그대로 붙여 넣습니다. Slack 채널 이름은 org에 맞게 바꿉니다.

```
This scope covers the RingDog demo. Each alert group is one environment: env:demo-<id> runs on EKS cluster ringdog-<id>, namespace ringdog.
To find the cause, compare the alert start with deployment events (deploy_tool:demo-deploy) and the version tag on ringdog-backend-api spans and error logs.
If errors started right after a backend-api version change, remediate with the Kubernetes "Rollback deployment" action (rollbackDeployment) on deployment backend-api, namespace ringdog, cluster ringdog-<id>, for the alerting env only. It returns to the previous revision.
Never patch or update the deployment image or spec directly, and do not propose other remediation actions (restart, scale, config changes).
For Slack notifications use channel #<데모 채널> in the <Slack 워크스페이스> workspace.
Write everything for humans in Korean: Slack messages, investigation summaries, conclusions, remediation descriptions and reports. Keep code, commands, metric names and IDs as they are.
```

왜 필요한가 (2026-12-07 리허설 1회차):
- guidance 없이 돌렸더니 Bits가 원인은 정확히 찾았지만, 대처로 `rollbackDeployment`가 아니라 **이미지 `kubectl patch`**를 제안했습니다. patch에는 guardrail이 없어 "Create Guardrail"만 뜨고 실행되지 않습니다. runner 허용 목록에도 rollback 하나뿐이라 patch용 guardrail을 만들어도 실행이 거부됩니다. **patch guardrail은 만들지 않습니다**(Deployment 아무 필드나 바꿀 수 있는 넓은 권한).
- Bits가 모니터 메시지의 `@slack-<계정>-<채널>`을 채널 이름 `<계정>-<채널>`로 잘못 읽어 Slack 알림 액션이 실패했습니다. 채널을 guidance에 직접 적습니다.

## 4. 승인 규칙(guardrail)·승인자

Datadog → **Bits AI → Settings → Guardrails**(Autonomous Ops 설정 안) → New guardrail

| 항목 | 값 |
|---|---|
| 이름 | `[RingDog demo] backend-api 롤백 승인` |
| 모드 | **Ask** (항상 사람 승인) |
| 액션 | `com.datadoghq.kubernetes.apps.rollbackDeployment` |
| 리소스 태그 | `service:ringdog-backend-api` (태그는 정확히 일치해야 하고 와일드카드 불가 → 데모 환경 전체에 한 규칙) |
| 승인자 | repo 관리자 본인 |
| Notify when approval is needed | 켬 (Slack으로 승인 요청) |

- 저장하면 `[Bits Guardrail] ...` execution policy가 자동으로 생깁니다. Actions → Execution Policies에서 보이는지 확인합니다.
- 승인자 조건: Datadog 계정과 **Slack 계정 연결**(Slack에서 Datadog 앱 → 계정 연결), 권한 `bits_investigations_write`·`guardrails_read`, guardrail 승인자 목록에 이름.
- **팀원이 시연할 때:** 위 조건을 갖춘 뒤 guardrail 승인자에 추가합니다. 지금은 repo 관리자 한 명만 승인자입니다.

## 5. 승인할 때 확인할 것

guardrail은 모든 데모 환경의 backend-api에 걸립니다. Approve 전에 Slack 메시지(또는 Bits 조사 화면)에서 대상을 확인합니다.

- 대상 클러스터가 **`ringdog-<내 env_id>`** 이고, 알림의 env(`demo-<내 env_id>`)와 같은지
- 액션이 `rollbackDeployment`, 대상이 Deployment `backend-api`(namespace `ringdog`)인지

다른 사람 환경이면 승인하지 않습니다. 승인 뒤에는 Bits 조사 화면의 **Verify Resolution**으로 회복을 확인합니다(바로 누르면 "Not resolved yet"일 수 있음 → 모니터가 OK가 된 뒤 **Check Again**). 기록은 Bits AI → Settings → **Action History**에 남습니다.

Bits 롤백은 Kubernetes의 "직전 revision"으로 돌아갑니다. 그래서 시연 직전에 `demo-deploy 1.0.0`을 실행해 두고, 그 뒤에는 `cd`를 다시 실행하지 않습니다(`cd`가 이미지를 커밋 sha로 되돌림, README 당일 체크리스트). `demo-deploy 1.1.0` 출력의 "직전"이 1.0.0인지 확인합니다. 롤백 뒤 Helm 값은 여전히 1.1.0이므로 리셋 때 `demo-deploy 1.0.0`으로 맞춥니다.

## 6. 예비 롤백 Workflow

Bits가 롤백을 제안하지 않을 때 씁니다. 시나리오 ① 자동 대처 Workflow와 같은 도구로 반영합니다([① Workflow 문서](../01-flash-sale-db/datadog-workflow.md) 4절의 키 파일·환경변수를 그대로 사용).

```bash
# WSL
set -a; source ~/.ringdog-datadog.dev.env; set +a && bash scripts/datadog-apply.sh apply
# 출력에 "모니터 연결 없음(수동 실행): ringdog backend-api 롤백 (예비)"
```

실행: Datadog → Workflow Automation → **ringdog backend-api 롤백 (예비)** → Run → `env_name` = `demo-<id>`.

| 단계 | 내용 |
|---|---|
| 허용 환경 검사 | 개발 프로필 `ENV_INCLUDE`에 없는 env면 "롤백 대상 아님"만 보내고 끝 |
| 현재 상태 → 승인 | "현재 checkout 에러율 N%(최근 5분), checkout p95 …. backend-api를 1.0.0으로 롤백할까요?" [1.0.0으로 롤백] [무시], 30분 |
| 롤백 | GitHub Actions `demo-deploy`(env_id, version=1.0.0) |
| 보고 | 3분 뒤 에러율·p95(최근 2분) + Bits AI 조사 링크 |

모니터에 연결하지 않으므로 Bits 승인 요청과 동시에 오지 않습니다.

## 7. 모니터·대시보드

[`datadog/README.md`](../../../datadog/README.md)의 UI 반영 방법대로 `monitors/checkout-error-rate.json`, `monitors/watchdog-backend-api.json`, `dashboards/demo-bad-deploy.json`을 import합니다. 모니터 메시지의 `@slack-<SLACK_ACCOUNT>-<CHANNEL>`은 데모 채널 핸들로 바꿉니다.
