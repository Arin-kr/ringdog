# 사용자별 데모 환경 + 팀 공유 repo 설계

작성: 2026-11-05 · 상태: 초안(사용자 확인 전)

## 1. 왜 하나

지금 RingDog 데모(시나리오 ① 반짝 세일 DB 장애)는 repo 관리자(Arin) 한 명이 `scripts/demo-up.sh` → 시연 → `scripts/demo-down.sh`로 돌린다.
팀원들도 **자기 PC에서, 자기 IAM 사용자로, 자기 전용 EKS 환경**을 띄워 같은 시연(앱 + 자동 트래픽 + 장애 주입·대처)을 할 수 있게 한다.

- 개발은 계속 `arin-kr/ringdog`(public, 개발용)에서 한다.
- 팀원에게는 회사 GitHub org `mzc-isv-group`에 **private 공유 repo**를 새로 만들어 준다. 개발이 끝난 시점에 간헐적으로 스냅샷을 옮긴다(옮길 때는 사용자가 미리 알려 줌).
- AWS 계정은 기존 공용 계정 1개(계정 ID는 문서·커밋에 쓰지 않음). 팀원은 이미 각자 IAM 사용자가 있고 대부분 admin이다. **IAM 사용자·키를 공유하지 않는다.**

## 2. 목표 / 비목표 / 안티목표

**목표**
- 팀원 여러 명이 동시에 각자 환경을 띄우고 내려도 서로 간섭하지 않는다(Terraform state, AWS 리소스, k8s, Datadog 데이터, GitHub Actions 실행).
- 팀원 조작은 지금과 같은 수준으로 단순하다: `demo-up <id>` / `demo-control <id> <action>` / `demo-down <id>`.
- 개발 repo와 공유 repo 둘 다에서 배포가 된다.
- 공유 repo에는 시나리오 ①에 필요한 것만, 히스토리 없이, 민감값 검사를 거쳐 들어간다.

**비목표**
- 시나리오 ②(bad deploy), 안드로이드 앱, 설계 문서(`docs/design`), `docs/worklog` 공유.
- 사람마다 다른 AWS 계정 지원.
- 환경 자동 삭제(이번 범위는 "남아 있는 환경 알림"까지만, 7절).

**안티목표 (기술적으로 돌아가도 실패)**
- 한 사람의 `demo-down`/`reset`/`mitigate`가 다른 사람 환경을 건드림.
- 공유 repo나 개발 repo에 계정 ID·ARN·키·Slack/Datadog ID가 들어감.
- 누군가 띄워 놓고 잊은 환경이 며칠씩 과금됨을 아무도 모름.

## 3. 제약

- 리전 `ap-northeast-2`. **VPC 한도 10, 현재 사용 6(다른 팀 포함) → 동시 환경 최대 4개.** EIP 한도 22(사용 1), vCPU 512로 여유. 4개 넘게 필요하면 VPC 한도 증가 요청(이번 범위 밖, 문서에 안내).
- 환경 하나 올리기 약 40분, 내리기 약 20분(최근 실측).
- Terraform은 WSL 내부 경로에서 실행(`/mnt/d` provider timeout), 사내망은 `SSL_CERT_FILE` 필요 — 기존 문서 유지.
- GitHub OIDC provider는 계정에 1개만 존재 가능(현재 0개 — 지난 destroy에서 같이 삭제됨).
- OpenSearch 도메인 이름 3~28자.

## 4. 핵심 결정

### 4.1 환경 ID (`env_id`)
- 규칙: 소문자로 시작, 소문자·숫자만, 2~12자 (`^[a-z][a-z0-9]{1,11}$`). 리소스 이름 길이 제한(OpenSearch 28자, ALB 32자 등)을 넘지 않게. *(내 결정)*
- **필수 입력**(사용자 결정): 스크립트 첫 인자로 직접 준다(`demo-up.sh arin`). 없으면 사용법을 보여 주고 종료한다. IAM 이름에서 자동으로 만들지 않는다. 실행 시작 시 "환경 ID: xxx" 확인을 출력한다.
- 리소스 이름 접두어: `ringdog-<id>` (예: EKS `ringdog-arin`, RDS `ringdog-arin`, MSK `ringdog-arin`, OpenSearch `ringdog-arin`, Secret `ringdog-arin/rds/credentials`, IRSA `ringdog-arin-backend-api-irsa`).
- 모든 리소스에 태그 `owner=<IAM 사용자 이름>`, `demo-env=<id>` 추가.

### 4.2 Terraform 구조
| 스택 | 범위 | 누가 / 언제 |
|---|---|---|
| `bootstrap/` (기존) | S3 state 버킷 + DynamoDB 잠금 | 이미 있음, 유지 |
| `team/` (기존 + 확장) | 팀 IAM 그룹·EKS 관리자 Role·Datadog 통합 Role **+ GitHub OIDC provider + GitHub Actions 배포 Role + 공용 ECR** | 관리자가 1회 apply, 상시 유지 |
| `envs/demo/` (기존, 사용자별로) | VPC·EKS·RDS·MSK·OpenSearch·Secrets·IRSA | 사용자마다 `demo-up`/`demo-down` |

- `envs/demo`는 같은 S3 버킷에 **key를 env별로** 둔다: `terraform init -backend-config="key=envs/<id>/terraform.tfstate"`. 잠금도 key별이라 동시 실행 가능.
- `envs/demo`의 이름 변수(`cluster_name`, `opensearch_domain_name` 등)는 `env_id` 하나에서 만든다(`locals`). 기존 기본값 `ringdog-demo`/`ringdog-products`는 없앤다(지금 환경이 모두 내려가 있어 이전 불필요).
- **GitHub OIDC provider는 `team/`으로 옮긴다(계정에 1개).** 배포 Role은 **repo마다 따로** 만든다(사용자 결정: 개발 repo와 공유 repo를 완전히 분리). 이름은 `ringdog-gha-deploy-ringdog`(개발 repo), `ringdog-gha-deploy-ringdog-demo`(공유 repo) 식으로 한다(빌더가 확정). 각 Role은 자기 repo의 `main` + `pull_request`만 신뢰한다. 권한은 `ringdog-*` 리소스에 대해 지금 정책과 같은 범위. 한쪽 repo를 없앨 때는 그 Role만 지우면 된다. `create_github_oidc_provider` 토글(현재 미커밋 변경)은 필요 없어지므로 정리한다. **[갱신] 보안 판단으로 `main`만 신뢰한다 (`ci.yml`에 AWS 단계 없음). 이 문단과 §9의 "main + pull_request"는 이력이다.**
- **ECR을 `team/`으로 옮겨 공용**으로 둔다. 같은 커밋이면 이미지가 같으므로 env별 ECR 불필요. 이미지 태그는 지금처럼 커밋 SHA. lifecycle 정책으로 최근 N개(예: 30개)만 유지. *(내 결정)*
- VPC CIDR: env마다 같아도 서로 연결하지 않으므로 문제없다. 기본 `10.60.0.0/16` 유지. *(내 결정)*

### 4.3 GitHub Actions
- `cd.yml`, `demo-control.yml`에 입력 `env_id`(필수) 추가. 하드코딩된 `ringdog-demo`, `ringdog-products`, IRSA·Secret 이름은 모두 `env_id`로 만든다.
- `concurrency` 그룹을 `cd-<env_id>`, `demo-control-<env_id>`로 바꿔 env별로 직렬화(다른 env끼리는 병렬).
- `cd.yml`의 main push 자동 배포: **개발 repo와 공유 repo 모두 제거하고 `workflow_dispatch`만 남긴다** — push 시점엔 어느 env로 갈지 모른다. 이미지 빌드는 dispatch 안에서 한다(이미 같은 SHA 이미지가 ECR에 있으면 빌드 건너뜀). *(내 결정)*
- 배포 이벤트(`env:demo` 태그로 보내는 Datadog 이벤트)도 env별 태그로.
- `reset`이 닫는 "시연 PR"·브랜치 이름에 env_id를 넣어 다른 사람 PR을 닫지 않게 한다.
- GitHub Secrets(`AWS_ROLE_ARN`, `DD_API_KEY`, `DD_APP_KEY`, `DD_RUM_*`)는 env와 무관하게 repo당 한 벌. 공유 repo에도 관리자가 같은 값을 한 번 등록.

### 4.4 로컬 스크립트
- `scripts/lib-demo-env.sh`: `env_id` 결정·검증, 이름 계산(`CLUSTER=ringdog-<id>` 등), 작업 디렉터리 `~/tf-work-ringdog/<id>`, backend key 지정 init.
- `demo-up.sh <id>`: terraform apply → `gh workflow run cd.yml -f env_id=<id>` → 실행 대기 → 노드·HPA·트래픽 Pod·ALB 확인 → URL 출력. 실행 ID를 찾을 때 다른 사람 실행과 섞이지 않게 한다(지금은 "가장 최근 실행"을 집음).
- `demo-down.sh <id>`: 지금 순서 그대로(트래픽 끄기 → Ingress 삭제 → destroy → 확인). **남은 ALB/target group 조회를 `k8s-ringdog` 접두어가 아니라 클러스터 태그(`elbv2.k8s.aws/cluster=ringdog-<id>`)로** 바꾼다 — 접두어로 찾으면 남의 ALB가 걸린다.
- 신규 `demo-control.sh <id> <action> [target]`: `gh workflow run demo-control.yml -f env_id=... -f action=...` 후 결과 대기. Actions 화면에서 직접 실행하는 방법도 문서에 남긴다.
- 신규 `demo-list.sh`: 계정에 떠 있는 `ringdog-*` 환경(EKS 기준)과 owner, 생성 시각 출력.

### 4.5 Kubernetes / Helm
- 클러스터가 env별로 따로이므로 namespace(`ringdog`)·릴리스 이름은 그대로. *(내 결정)*
- 트래픽 생성기(k6 API + 브라우저)는 지금처럼 cd 마지막 단계에서 자동 시작. 변경 없음.

### 4.6 Datadog (같은 org 공용)
- 태그 `env:demo-<id>` (APM·RUM·로그·인프라·DBM 전부). Datadog Agent `clusterName`도 `ringdog-<id>`. *(내 결정 — `env:demo` + 별도 owner 태그보다 화면 필터가 단순)*
- 대시보드(`datadog/dashboards/*.json`): `env` 템플릿 변수 추가, 쿼리의 `env:demo`를 `$env`로.
- 모니터(`datadog/monitors/*.json`): `env:demo` 고정 → `env:demo-*` 범위 + `by {env}` multi-alert. 알림 제목·메시지에 `{{env.name}}` 표시. Composite는 같은 env 그룹끼리 묶이게.
- Datadog Workflow(자동 대처, 시나리오 ① Task 18): **이번 공유 범위에서 뺀다**(사용자 결정 2026-11-05: 아직 테스트 전이라 동작 보장 불가). 공유 repo에는 Workflow JSON·GitHub Connection 설정 문서·모니터의 `@workflow-...` 호출을 넣지 않는다. 대처는 팀원이 `demo-control.sh <id> mitigate|fix-index`로 직접 실행한다(Actions 수동 실행은 리허설에서 동작 확인됨). 나중에 개발 repo에서 Workflow를 완성·검증하면 repo별로 따로 만든다(공유 repo용 Workflow·Connection 별도, 개발 repo와 통일하지 않음).
- 모니터·대시보드 JSON은 repo에 있으므로 반영은 지금처럼 Datadog MCP/UI로(관리자). 쓰기 권한이 막혀 있으면 UI에서 JSON 가져오기.

## 5. 공유 repo로 내보내기

- 대상: `mzc-isv-group/ringdog-demo`(private, 사용자 결정).
- 신규 `scripts/export-share.sh <공유 repo 로컬 경로>`: **포함 목록**(allowlist) 파일만 복사 → 민감값 검사 → 공유 repo에 커밋 1개(메시지에 개발 repo 커밋 SHA). push는 사람이 직접(사용자가 시점을 알려 줌).
- 포함: `apps/`(android-app 제외), `packages/`, `infra/`(`*.tfvars`, `.terraform`, state 제외), `deploy/`(시나리오 ② 전용 파일 제외), `scripts/`(export 스크립트 자신 제외), `datadog/`, `.github/workflows/`(시나리오 ② 전용 제외), `docs/README.md`, `docs/architecture.md`, `docs/setup/`, `docs/demo/README.md`, `docs/demo/01-flash-sale-db/`, 루트 설정 파일(`package.json`, `pnpm-*`, `tsconfig.base.json`, `docker-compose.yml`, `.gitignore`, `README.md`).
- 제외: `.claude/`, `.superpowers/`, `.vscode/`, `docs/design/`, `docs/worklog/`, `docs/demo/02-*`, `PRD_v1.yaml`, `apps/android-app/`, `node_modules`, 빌드 산출물.
- 시나리오 ② 전용 파일 목록은 구현 때 코드에서 확인해 정한다(빌더 몫). 공유 repo의 문서 목차·README에서 ② 링크는 내보낼 때 빼거나, 공유용 README를 따로 둔다(빌더 몫).
- 민감값 검사: 12자리 숫자(계정 ID), `arn:aws:`, `xoxb-`, `ghp_`, `github_pat_`, `AKIA`, Datadog 키 형태(32/40자 hex) — 걸리면 실패.

## 6. 팀원 흐름 (공유 repo `docs/setup` 갱신)

1. 관리자에게: 공유 repo Write 권한, Datadog org 초대, Slack 채널 초대. (IAM은 본인 것 사용. admin이 아니면 `ringdog-demo-team` 그룹 추가 요청)
2. 도구 설치(WSL), `aws configure`(본인 키), `gh auth login`, 사내망 인증서.
3. WSL 내부 경로에 clone.
4. `bash scripts/demo-list.sh`로 떠 있는 환경 수 확인(4개면 대기).
5. `bash scripts/demo-up.sh <id>` → 약 40분 → URL. 트래픽 자동.
6. `bash scripts/demo-control.sh <id> inject` → Datadog 알람·Bits AI 조사 시연 → `demo-control.sh <id> mitigate` / `fix-index`로 직접 대처 → `reset`.
7. `bash scripts/demo-down.sh <id>`.

관리자 1회 작업(문서화): `team/` 스택 apply(OIDC provider, 배포 Role, ECR), 공유 repo Secrets 등록.

## 7. 잊힌 환경 알림

- 매일 18:00 KST에 떠 있는 `ringdog-*` EKS 클러스터와 owner를 Slack 데모 채널로 알리는 GitHub Actions 스케줄 워크플로(`env-report.yml`, 공유 repo에서 실행). 삭제는 하지 않는다. *(내 결정)*

## 8. 검증 (실제 리소스는 2026-11-06 이후)

- 정적: `terraform validate`, `bash -n`/shellcheck, `actionlint`(있으면), 렌더 테스트, export 스크립트 dry-run + 민감값 검사.
- 실환경: env 두 개(`arin`, 테스트용 하나)를 동시에 up → 둘 다 앱·트래픽 정상 → 한쪽만 inject → 다른 쪽 Datadog 모니터 무반응 확인 → 한쪽 down이 다른 쪽에 영향 없음 → 나머지 down → `demo-list` 비어 있음.
- 공유 repo: 개발 repo가 아닌 공유 repo의 Actions로 cd 1회 성공.

## 9. 리뷰 반영 — 내 결정 (사용자 검토용)

- **배포 Role 신뢰**: 각 repo Role이 자기 repo의 `main` + `pull_request`를 허용한다. 지금 `ci.yml`이 PR에서 `AWS_ROLE_ARN`을 쓰므로 `main`만 허용하면 CI가 깨진다. **[갱신] 보안 판단으로 `main`만 신뢰하도록 확정했다 (`ci.yml`에는 AWS 단계가 없음).**
- **권한 격리 수준**: 실수 방지만 한다. 팀원 대부분이 AWS admin이라 Role을 env별로 나눠도 실제 격리 효과가 없다. repo별 배포 Role이 각각 `ringdog-*` 리소스 전체를 다룬다. 남의 env를 건드리지 않는 장치는 env_id 입력·확인 출력·이름 규칙이다.
- **tfvars**: 팀원 PC에는 `terraform.tfvars`가 없어도 동작해야 한다. `github_repo`는 `team/` 스택으로 옮기고(`github_repos` 목록), `envs/demo`에는 필수 변수를 남기지 않는다. 나머지는 기본값으로 둔다.
- **EKS access entry**: 배포 Role과 팀 EKS 관리자 Role의 access entry는 `envs/demo`에 남긴다. Role 자체는 `team/`의 것을 이름으로 조회한다.
- **ECR `latest` 태그**: push하지 않는다. 커밋 SHA 태그만 쓴다. 여러 env가 공용 ECR을 쓰기 때문이다.
- **공유 repo 운영**: 팀원은 공유 repo에서 개발하지 않는다. 시연 중 생기는 `demo/*` 브랜치·PR은 `reset`이 지운다. 이름에 env_id가 들어간다. `export-share.sh`는 allowlist로 전체를 교체하고 커밋 1개를 만든다. `main`에는 브랜치 보호를 걸어 직접 push는 관리자만 한다.
- **`env-report.yml`**: 공유 repo에서만 실행한다.
- **하드코딩 추가 위치(리뷰에서 발견)**: 아래도 env_id 기반으로 바꾼다.
  - `deploy/helm/datadog-agent/values.yaml`, `deploy/helm/datadog-agent/postgres-values.tmpl.yaml`, `deploy/helm/charts/ringdog/values.yaml`의 `env: demo`
  - `scripts/demo-down.sh`의 RDS `ringdog-demo`
  - `envs/demo/backend.tf`의 key — `-backend-config`로 덮어쓴다

## 10. 사용자 확인이 필요한 것

- 2026-11-05 답변: repo 이름 `ringdog-demo`, 배포 Role(및 나중의 Workflow·Connection)은 repo별로 완전 분리(Arin 퇴사 후에도 개인 repo와 개인 리소스를 계속 쓰기 때문에 공유 쪽이 개인 쪽에 의존하면 안 됨), env_id는 직접 입력, Datadog Workflow 자동 대처는 미검증이라 공유 범위에서 제외(수동 `demo-control` 대처만).
- **남은 확인(내일)**: 공유 쪽 알림을 받을 Slack 워크스페이스/채널과 Datadog org가 회사 소유인지 확인한다. 지금 모니터 알림은 Arin 개인 Slack 워크스페이스로 간다. 공유 쪽이 개인 리소스에 의존하지 않으려면 회사 Slack 채널이 필요할 수 있다.
