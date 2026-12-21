# 시나리오 ② Datadog 설정 — Bits 자동 대처 + 예비 롤백

시나리오 ② 롤백은 **Bits Autonomous Ops**(Detection → Investigation → Remediation)가 맡습니다. checkout 에러율 모니터가 울리면 Bits가 조사하고, 원인이 배포면 backend-api 롤백을 제안합니다. Slack에서 **Approve**를 누르면 내 클러스터의 Private Action Runner가 Kubernetes 롤백(`rollbackDeployment`)을 실행합니다. Bits가 롤백을 제안하지 않을 때는 **예비 롤백 Workflow**를 화면에서 직접 실행합니다.

설계: [`docs/design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md`](../../design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md), 개발·공유 분리 [`2026-12-21-share-repo-scenario2-design.md`](../../design/specs/2026-12-21-share-repo-scenario2-design.md)

## 개발 쪽과 공유 쪽

같은 Datadog org를 개발 repo(`dev`)와 공유 repo `mzc-isv-group/ringdog-demo`(`share`)가 함께 씁니다. 모니터·Workflow는 시나리오 ①처럼 반영 도구(`datadog-apply`)가 쪽별로 만들고, Bits scope·승인 규칙(guardrail)은 화면에서 **쪽마다 한 벌씩** 만듭니다. 두 쪽은 태그 `ringdog_profile:dev` / `ringdog_profile:share`로 나뉩니다.

- 모니터: 반영 도구가 모든 모니터에 `ringdog_profile:<쪽>`을 붙입니다.
- 클러스터(롤백 대상): `cd`가 Agent 전역 태그로 `ringdog_profile:<쪽>`을 붙입니다(공유 repo에서 실행하면 `share`, 아니면 `dev`).

| 항목 | 개발 쪽 | 공유 쪽 |
|---|---|---|
| Slack | `#mzc-datadog` | `[mzc]_internal ws` / `#mzc_kisv_datadog_dev` |
| 만드는 계정 | 개발 repo 관리자 | `mzc_tech` |
| 승인자 | 개발 repo 관리자 | Datadog Team `ringdog-demo`(팀원) |

**순서: 개발 쪽을 먼저 좁힌 뒤 공유 쪽을 만듭니다.** 개발 scope가 `scenario:02-bad-deploy`만으로 모니터를 고르는 동안 공유 scope를 만들면, 팀원 env 알림을 두 scope가 함께 잡아 Bits 조사가 두 번 돌고 개발 채널에도 승인 요청이 갑니다.

| 절 | 언제 | 누가 |
|---|---|---|
| 1. org·repo 1회 설정 | 처음 한 번 | Datadog Admin + repo 관리자 |
| 2. runner 확인·정리 | 환경을 띄울 때마다 / 내린 뒤 | 시연자 |
| 3. Bits scope | 처음 한 번(쪽마다) | 위 표의 "만드는 계정" |
| 4. 승인 규칙(guardrail)·승인자 | 처음 한 번(쪽마다) / 승인자 추가 때 | 위 표의 "만드는 계정" |
| 5. 승인할 때 확인할 것 | 시연마다 | 승인자 |
| 6. 예비 롤백 Workflow | 처음 한 번 + 정의를 고칠 때 | repo 관리자 |
| 7. 모니터·대시보드 | 처음 한 번 + 정의를 고칠 때 | repo 관리자 |
| 8. Bits가 조사를 시작하지 않을 때 | 시연 중 | 시연자 |

## 1. org·repo 1회 설정

| 항목 | 위치 | 값 |
|---|---|---|
| Remote Configuration | Datadog → Organization Settings → Remote Configuration | 켜기 (org 설정 — 한 번만) |
| Agent API key 권한 | Organization Settings → API Keys → 그 repo의 Secret `DD_API_KEY`로 쓰는 키(공유 쪽은 `mzc_tech` 키) | **Remote Configuration**, **Private Action Runner** 권한 켜기 (키 값은 바꾸지 않음) |
| repo 변수 | GitHub → Settings → Secrets and variables → Actions → **Variables** | `BITS_ACTIONS_ENABLED` = `true` |

`BITS_ACTIONS_ENABLED=true`이면 `cd`가 Agent를 올릴 때 [`deploy/helm/datadog-agent/bits-actions-values.yaml`](../../../deploy/helm/datadog-agent/bits-actions-values.yaml)을 더합니다. Cluster Agent에 Kubernetes 액션이 켜지고, 클러스터마다 runner 하나가 API key만으로 등록됩니다(ownerless). 허용 액션은 `com.datadoghq.kubernetes.apps.rollbackDeployment` 하나입니다. 변수가 없으면 Agent는 시나리오 ①과 똑같이 동작합니다.

변수를 나중에 켰다면 이미 떠 있는 환경은 `cd`를 다시 실행해야 적용됩니다(Actions → **cd** → Run workflow, `env_id`). `cd`는 backend-api 이미지를 커밋 sha로 되돌리므로, 그 뒤 `demo-deploy 1.0.0`을 다시 실행합니다.

## 2. runner 확인·정리

- 환경을 띄운 뒤: Datadog → **Actions → Action Catalog → Private Action Runners**에 이 환경의 runner가 **Active**인지 확인합니다. 클러스터 안에서는 Secret `datadog-private-action-runner-identity`(namespace `ringdog`)가 생깁니다.
  - 안 보이면: `kubectl -n ringdog logs deploy/datadog-agent-cluster-agent | grep -i "private action"`으로 등록 오류 확인 → 1절 Remote Configuration·API key 권한 확인
- Datadog → Infrastructure → **Kubernetes Explorer**에서 Deployment `backend-api`(cluster `ringdog-<env_id>`)에 `ringdog_profile:<쪽>` 태그가 있는지 봅니다. 없으면 승인 규칙이 이 환경을 덮지 않아 Bits가 롤백을 실행하지 못합니다(관리자에게 알림).
- 환경을 내린 뒤: runner 기록은 org에 남습니다(Cluster Agent runner는 자동 삭제되지 않고, 삭제 API도 문서에 없음). 같은 목록에서 비활성 runner를 지웁니다. 남아 있어도 비용은 없고, 액션이 실행될 클러스터가 없으니 동작하지 않습니다.

## 3. Bits scope (감시 범위)

Datadog → **Bits AI → Autonomous Ops → Create scope**. 유형은 **Watch monitor alerts**(만든 뒤 바꿀 수 없음), AI Credits 한도는 두지 않습니다(2026-12-04 결정, 리허설 때 사용량 기록).

| 항목 | 개발 쪽 | 공유 쪽 |
|---|---|---|
| 이름 | `[RingDog demo] 02 배포 후 결제 에러` | `[RingDog share] 02 배포 후 결제 에러` |
| 모니터 | 태그 `scenario:02-bad-deploy` **와** `ringdog_profile:dev` | 태그 `scenario:02-bad-deploy` **와** `ringdog_profile:share` |
| Slack 알림 | `#mzc-datadog` | `[mzc]_internal ws` / `#mzc_kisv_datadog_dev` |

- 모니터는 두 태그를 **모두** 가진 것만 골라야 합니다. 화면 미리보기에 그 쪽 `checkout 에러율 > 5%` 모니터 **하나만** 보이는지 확인합니다. 다른 쪽 모니터가 함께 보이면 저장하지 말고 관리자에게 알립니다.
- 이 태그 조합은 `[<앞머리> {{env.name}}] checkout 에러율 > 5%` 모니터에만 있습니다. Watchdog 보조 모니터는 `scenario:02-bad-deploy-aux`라 대상이 아니고, 시나리오 ① 모니터도 대상이 아닙니다.

**Give Bits any extra guidance** (선택 항목이지만 넣습니다). 아래를 붙여 넣고 마지막 Slack 줄만 쪽에 맞게 바꿉니다.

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

Datadog → **Bits AI → Settings → Guardrails** → Create Guardrail. 모드 **Ask**(항상 사람 승인), 액션 `com.datadoghq.kubernetes.apps.rollbackDeployment` 하나, **Notify when approval is needed** 켬.

| 항목 | 개발 쪽 | 공유 쪽 |
|---|---|---|
| 이름 | `[RingDog demo] backend-api 롤백 승인` | `[RingDog share] backend-api 롤백 승인` |
| 리소스 태그 | `service:ringdog-backend-api` + `ringdog_profile:dev` | `service:ringdog-backend-api` + `ringdog_profile:share` |
| 승인자 | 개발 repo 관리자 | Datadog Team `ringdog-demo` |
| 승인 요청 채널 | `#mzc-datadog` | `[mzc]_internal ws` / `#mzc_kisv_datadog_dev` |

- 태그는 정확히 일치해야 하고 와일드카드는 안 됩니다. 키가 다른 태그 두 개는 **둘 다 가진** 리소스에만 걸립니다 → 개발 쪽 규칙은 개발 클러스터만, 공유 쪽 규칙은 팀원 클러스터만 덮습니다.
- 저장하면 `[Bits Guardrail] ...` execution policy가 자동으로 생깁니다. Actions → Execution Policies에서 보이는지 확인합니다.
- **승인자 조건**: Datadog 역할에 `bits_investigations_write`·`guardrails_read` 권한, Slack에서 Datadog 앱 → **계정 연결**, 승인자 목록(공유 쪽은 Team `ringdog-demo`)에 포함.
- **팀원 추가·제외(공유 쪽)**: Datadog → Teams → `ringdog-demo`에 넣고 빼면 됩니다. guardrail은 고치지 않습니다.

## 5. 승인할 때 확인할 것

공유 쪽 승인 규칙은 모든 팀원 환경에 걸리고, 팀원은 서로의 환경도 승인할 수 있습니다. Approve 전에 Slack 메시지(또는 Bits 조사 화면)에서 대상을 확인합니다.

- 대상 클러스터가 **`ringdog-<내 env_id>`** 이고, 알림의 env(`demo-<내 env_id>`)와 같은지
- 액션이 `rollbackDeployment`, 대상이 Deployment `backend-api`(namespace `ringdog`)인지

다른 사람 환경이면 승인하지 않습니다. 승인 뒤에는 Bits 조사 화면의 **Verify Resolution**으로 회복을 확인합니다(바로 누르면 "Not resolved yet"일 수 있음 → 모니터가 OK가 된 뒤 **Check Again**). 기록은 Bits AI → Settings → **Action History**에 남습니다. 거기서 실행한 runner가 **내 클러스터의 runner**인지 봅니다. 다르면 관리자에게 알립니다.

Bits 롤백은 Kubernetes의 "직전 revision"으로 돌아갑니다. 그래서 시연 직전에 `demo-deploy 1.0.0`을 실행해 두고, 그 뒤에는 `cd`를 다시 실행하지 않습니다(`cd`가 이미지를 커밋 sha로 되돌림, README 당일 체크리스트). `demo-deploy 1.1.0` 출력의 "직전"이 1.0.0인지 확인합니다. 롤백 뒤 Helm 값은 여전히 1.1.0이므로 리셋 때 `demo-deploy 1.0.0`으로 맞춥니다.

## 6. 예비 롤백 Workflow

Bits가 롤백을 제안하지 않을 때 씁니다. 반영 도구가 쪽마다 하나씩 만듭니다(모니터에 연결하지 않음).

| | 개발 쪽 | 공유 쪽 |
|---|---|---|
| 이름 | `ringdog backend-api 롤백 (예비)` | `ringdog-share backend-api 롤백 (예비)` |
| 반영 | WSL: `set -a; source ~/.ringdog-datadog.dev.env; set +a && bash scripts/datadog-apply.sh apply` | Actions **datadog-apply** `apply` |
| 허용 환경 | 개발 프로필 `ENV_INCLUDE` | 공유 쪽 환경 전체(`ENV_EXCLUDE` 제외는 모니터 단계에서) |

실행: Datadog → Workflow Automation → 위 이름 → Run → `env_name` = `demo-<id>`.

| 단계 | 내용 |
|---|---|
| 허용 환경 검사 | 허용 밖 env면 "롤백 대상 아님"만 보내고 끝 |
| 현재 상태 → 승인 | "현재 checkout 에러율 N%(최근 5분), checkout p95 …. backend-api를 1.0.0으로 롤백할까요?" [1.0.0으로 롤백] [무시], 30분 |
| 롤백 | 그 repo의 GitHub Actions `demo-deploy`(env_id, version=1.0.0) |
| 보고 | 3분 뒤 에러율·p95(최근 2분) + Bits AI 조사 링크 |

모니터에 연결하지 않으므로 Bits 승인 요청과 동시에 오지 않습니다.

## 7. 모니터·대시보드

시나리오 ①과 같이 반영 도구가 만듭니다([`datadog/README.md`](../../../datadog/README.md)). 공유 쪽은 Actions **datadog-apply** `check` → `apply`. 결과: `[<앞머리> {{env.name}}] checkout 에러율 > 5%`, Watchdog 보조 모니터, 대시보드 `[<앞머리>] 02 배포 후 결제 에러`. 화면에서 고친 내용은 다음 `apply`가 덮어씁니다.

## 8. Bits가 조사를 시작하지 않을 때

Bits가 알림을 **Triage**에서 `watch`(지켜보기)로 판정하면 조사를 시작하지 않습니다. 모니터 알림 화면(또는 Slack 알림의 링크)에서 **Investigate with Bits AI**를 눌러 직접 조사를 시작합니다. 그래도 롤백을 제안하지 않으면 6절 예비 Workflow를 씁니다.
