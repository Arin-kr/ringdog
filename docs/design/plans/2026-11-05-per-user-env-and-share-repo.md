# 사용자별 데모 환경 + 공유 repo 내보내기 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 같은 AWS 계정에서 팀원마다 `env_id`로 구분된 RingDog 데모 환경(EKS·RDS·MSK·OpenSearch)을 동시에 띄우고 내릴 수 있게 하고, 시나리오 ①만 담은 공유 repo 스냅샷을 만드는 스크립트를 준비한다.

**Architecture:** 계정 공용 리소스(GitHub OIDC provider, repo별 배포 Role, ECR)는 `infra/terraform/team/`으로 옮겨 상시 유지하고, `envs/demo`는 `env_id` 하나로 모든 이름(`ringdog-<id>`)과 state key(`envs/<id>/terraform.tfstate`)를 만든다. GitHub Actions(`cd.yml`, `demo-control.yml`)와 로컬 스크립트는 `env_id`를 필수 입력으로 받는다. Datadog은 `env:demo-<id>` 태그로 구분한다.

**Tech Stack:** Terraform(AWS provider), GitHub Actions, bash(WSL), Helm, Datadog JSON 정의

**Spec:** `docs/design/specs/2026-11-05-per-user-env-and-share-repo-design.md`

## Global Constraints

- **실제 AWS 리소스 생성·변경 금지**: `terraform apply`, `demo-up`, `demo-down` 실행 금지. `terraform plan`(읽기 전용)은 허용. `git push` 금지. 실환경 검증은 2026-11-06 이후 사용자와 함께 한다.
- 작업 브랜치: `feat/per-user-env` (현재 `feat/demo-01-flash-sale`에서 분기). 로컬 커밋만 한다.
- 계정 ID, ARN, 키, Slack/Datadog ID를 코드·문서·커밋에 쓰지 않는다(계정 ID는 매번 `aws sts get-caller-identity`로 조회).
- 문서·주석·스크립트 메시지는 한국어로 쓴다.
- env_id 규칙: `^[a-z][a-z0-9]{1,11}$`(2~12자). 필수 입력이며 IAM 이름에서 자동 생성하지 않는다.
- 리소스 이름: `ringdog-<id>`(EKS·RDS·MSK·OpenSearch 공통), 그 외는 모듈의 `${project_name}-${environment}` 규칙에 `environment = env_id`를 넣어 만든다(예: `ringdog-<id>-backend-api-irsa`, Secret `ringdog-<id>/rds/credentials`).
- Datadog 태그: `env:demo-<id>`. Agent `clusterName`: `ringdog-<id>`.
- 배포 Role: repo마다 하나, 이름 `ringdog-gha-deploy-<key>`(key 예: `dev`, `share`). 각 Role은 자기 repo의 `ref:refs/heads/main`과 `pull_request`만 신뢰한다. (보안 판단으로 변경됨: 신뢰 sub는 main만 허용하고 ci.yml에는 AWS 단계가 없다 — 아래 이력은 그대로 둔다.)
- Datadog Workflow 자동 대처는 범위 밖이다(공유 repo에 넣지 않음). 수동 `demo-control` 대처만 다룬다.
- Terraform은 WSL 내부 경로에서 실행하고, 사내망 때문에 `export SSL_CERT_FILE=~/certs/ca-bundle.pem`을 쓴다. WSL 명령에 `$`가 들어가면 스크립트 파일로 써서 `MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- bash -l <파일>`로 실행한다.

## Review Focus

1. **환경 두 개가 동시에 떠 있을 때 한쪽 `demo-down`이 다른 쪽 ALB·target group·보안 그룹을 기다리거나 지우려 하면 안 된다.** Task 4의 `lb_leftovers` 테스트로 고정한다.
2. **env_id가 없거나 규칙에 어긋나면 AWS·gh 호출 전에 멈춰야 한다.** 스크립트와 워크플로 모두 해당한다. Task 4·5 테스트로 고정한다.
3. **두 사람이 거의 동시에 `demo-up`을 하면 자기 cd 실행을 집어야 한다.** 남의 실행을 기다리면 안 된다. `run-name` + 시작 시각으로 거른다(Task 4 테스트).
4. **`reset`이 다른 env의 시연 PR을 닫으면 안 된다.** Task 5 테스트로 고정한다.
5. **한 env의 장애 알람 메시지·그룹에 그 env 이름이 보여야 한다.** Composite 모니터가 다른 env 그룹끼리 섞이면 안 된다(Task 6 검사).

---

### Task 1: team 스택 — GitHub OIDC provider, repo별 배포 Role, 공용 ECR

**Files:**
- Modify: `infra/terraform/team/main.tf`, `infra/terraform/team/variables.tf`, `infra/terraform/team/outputs.tf`
- Create: `infra/terraform/team/github.tf`, `infra/terraform/team/ecr.tf`, `infra/terraform/team/terraform.tfvars.example`
- Modify: `infra/terraform/modules/ecr/main.tf`, `infra/terraform/modules/ecr/variables.tf`

**Interfaces:**
- Produces:
  - IAM Role `ringdog-gha-deploy-<key>`: key마다 1개. Task 2가 정규식 `^ringdog-gha-deploy-`로 조회한다.
  - ECR 저장소 `ringdog-frontend`, `ringdog-backend-api`, `ringdog-chatbot-service`, `ringdog-order-consumer`
  - output `github_deploy_role_arns`(map key → ARN). 관리자가 각 repo의 `AWS_ROLE_ARN` Secret에 넣는다.

- [ ] **Step 1: 변수 추가** — `team/variables.tf`에 `github_repos`(`map(string)`, 기본값 없음 = 필수, 예: `{ dev = "arin-kr/ringdog", share = "mzc-isv-group/ringdog-demo" }`)를 추가한다. validation: key는 `^[a-z][a-z0-9-]{0,20}$`, value는 `owner/name` 형식. `terraform.tfvars.example`에는 위 예시와 기존 `datadog_external_id = ""`를 둔다(실제 `terraform.tfvars`는 gitignore 대상).
- [ ] **Step 2: `team/github.tf` 작성**
  - `aws_iam_openid_connect_provider.github_actions`: 기존 `modules/iam-irsa/main.tf`의 url·client_id·thumbprint를 그대로 옮긴다. count 토글은 없다.
  - `for_each = var.github_repos`로 Role `ringdog-gha-deploy-${each.key}`와 인라인 정책을 만든다.
  - 신뢰 정책 sub: `repo:${each.value}:ref:refs/heads/main`, `repo:${each.value}:pull_request`
  - 권한은 기존 `github_actions_permissions`를 이름 패턴으로 넓힌다.
    - `secretsmanager:GetSecretValue`: `arn:...:secret:ringdog-*`
    - `kafka:GetBootstrapBrokers`: `cluster/ringdog-*/*`
    - `es:DescribeDomain`: `domain/ringdog-*`
    - `eks:DescribeCluster`, `eks:ListClusters`: `*`
    - `ecr:DescribeImages` 추가(cd가 이미지 존재 여부 확인)
    - ECR push 권한은 그대로
- [ ] **Step 3: `team/ecr.tf` 작성** — `module "ecr" { source = "../modules/ecr" }`(경로는 team 기준 `../modules/ecr`). 공용으로 상시 유지하므로 ECR 모듈에 `force_delete` 변수(기본 `true`, team에서는 `false`)를 추가한다. lifecycle 규칙도 추가한다: 태그 있는 이미지는 최근 `var.keep_tagged_images`(기본 30)개만 유지하고, 기존 untagged 14일 규칙은 그대로 둔다.
- [ ] **Step 4: outputs** — `github_deploy_role_arns = { for k, r in aws_iam_role.github_deploy : k => r.arn }`, `ecr_repository_urls`.
- [ ] **Step 5: 검증** — WSL 스크립트로 실행한다. `terraform -chdir=infra/terraform/team fmt -check && terraform -chdir=infra/terraform/team init -backend=false && terraform -chdir=infra/terraform/team validate`
  Expected: `Success! The configuration is valid.`
- [ ] **Step 6: Commit** — `git commit -m "feat(infra): account-wide GitHub OIDC, per-repo deploy roles and shared ECR in team stack"`

### Task 2: envs/demo — env_id 하나로 이름·태그·state 분리

**Files:**
- Modify: `infra/terraform/envs/demo/main.tf`, `variables.tf`, `outputs.tf`, `backend.tf`(주석만), `terraform.tfvars.example`
- Modify: `infra/terraform/modules/iam-irsa/main.tf`, `variables.tf`, `outputs.tf` — GitHub 관련 (b) 섹션 전체 삭제(provider, Role, 정책, access entry)
- 로컬 전용(커밋 안 됨): `infra/terraform/envs/demo/terraform.tfvars`에서 `github_repo`, `create_github_oidc_provider` 줄 삭제

**Interfaces:**
- Consumes: Task 1의 Role 이름 패턴 `^ringdog-gha-deploy-`
- Produces: 필수 변수 `env_id`. 호출은 `terraform plan -var env_id=<id>`, state key는 `envs/<id>/terraform.tfstate`(`-backend-config`로 지정). Task 4가 이 방식으로 init·plan한다.

- [ ] **Step 1: 변수 정리**
  - `env_id`(string, 기본값 없음)를 추가하고 validation을 건다: `can(regex("^[a-z][a-z0-9]{1,11}$", var.env_id))`. 오류 메시지는 한국어로 쓰고 규칙을 보여 준다.
  - 다음 변수를 삭제한다: `environment`, `cluster_name`, `opensearch_domain_name`, `github_repo`, `create_github_oidc_provider`, `ecr_repository_names`
- [ ] **Step 2: locals** — `name = "ringdog-${var.env_id}"`를 정의하고, 모듈에 넘기는 `environment`는 `var.env_id`, `cluster_name`·RDS `identifier`·MSK `cluster_name`·OpenSearch `domain_name`·`msk_cluster_name`·`opensearch_domain_name`은 `local.name`으로 바꾼다. `common_tags`에 `Environment = var.env_id`, `DemoEnv = var.env_id`, `Owner = <호출자 ARN의 마지막 / 뒤 문자열>`(`data.aws_caller_identity`)을 넣는다.
- [ ] **Step 3: ECR 모듈 호출 삭제** — ECR은 이제 Task 1의 team 스택에 있다. `ecr_repository_urls` output도 지운다.
- [ ] **Step 4: 배포 Role access entry** — `data "aws_iam_roles" "github_deploy" { name_regex = "^ringdog-gha-deploy-" }`의 각 ARN에 `aws_eks_access_entry` + `AmazonEKSClusterAdminPolicy` association을 `for_each`로 만든다(Role이 하나도 없어도 plan이 실패하지 않아야 함). `github_actions_role_arn` output은 지운다.
- [ ] **Step 5: 검증 (validate)** — `fmt -check`, `init -backend=false`, `validate`를 실행한다. Expected: valid.
- [ ] **Step 6: 검증 (읽기 전용 plan)** — WSL 복사본에서 `terraform init -reconfigure -backend-config="key=envs/plantest/terraform.tfstate"`를 먼저 실행한다.
  - validation 규칙: `terraform plan -input=false -var env_id=Bad_ID`와 `-var env_id=a`를 실행한다. Expected: 둘 다 한국어 validation 오류로 실패하고, 리소스 조회 전에 멈춘다.
- [ ] **Step 7: 검증 (정상 plan)** — 같은 디렉터리에서 `terraform plan -var env_id=plantest -out=tfplan`을 실행한다. Expected: 모든 리소스 이름이 `ringdog-plantest*`이고, `ringdog-demo`·`ringdog-products` 문자열은 없다(`terraform show -no-color tfplan | grep -c 'ringdog-demo'` = 0). apply는 하지 않는다. 확인 후 그 plan 파일과 작업 디렉터리를 지운다(state는 생기지 않음).
- [ ] **Step 8: Commit** — `git commit -m "feat(infra): name every demo resource from env_id with per-env state key"`

### Task 3: Helm·Datadog Agent 값에서 env 하드코딩 제거

**Files:**
- Modify: `deploy/helm/datadog-agent/values.yaml`(`env:demo` 태그 → cd가 `--set`으로 넣음, 주석으로 명시)
- Modify: `deploy/helm/datadog-agent/postgres-values.tmpl.yaml`: `env:demo` → `env:__DD_ENV__`, `dbinstanceidentifier:ringdog-demo` → `dbinstanceidentifier:__DB_INSTANCE__`
- Modify: `deploy/helm/charts/ringdog/templates/backend-api.yaml:108`: `kafka_cluster_name:ringdog-demo` → `.Values.datadog.kafkaClusterName`
- Modify: `deploy/helm/charts/ringdog/values.yaml`: `datadog.kafkaClusterName: ""` 추가. `datadog.env` 기본값 `demo`는 로컬용으로 유지.

**Interfaces:**
- Produces: 아래 Helm 값과 템플릿 치환자. Task 5의 cd가 채운다.
  - 차트 값: `datadog.env`, `datadog.kafkaClusterName`
  - postgres 템플릿 치환자: `__DD_ENV__`, `__DB_INSTANCE__`(기존 `__DB_HOST__`, `__DB_NAME__`과 함께)

- [ ] **Step 1: 실패 검사 작성** — `deploy/demo/tests/render-test.sh` 끝에 추가한다.
  - `grep -rn 'ringdog-demo\|env:demo"' deploy/helm`의 결과가 비어 있어야 한다(`fail "env 하드코딩 남음"`).
  - `helm template` 실행 결과에 `kafka_cluster_name:ringdog-x`가 있어야 한다(`--set datadog.kafkaClusterName=ringdog-x`). helm이 없으면 이 검사만 건너뛴다.
- [ ] **Step 2: 실행해서 실패 확인** — `bash deploy/demo/tests/render-test.sh` → FAIL "env 하드코딩 남음"
- [ ] **Step 3: 파일 수정** (위 Files 목록대로)
- [ ] **Step 4: 실행해서 통과 확인** — `bash deploy/demo/tests/render-test.sh` → 모든 검사 통과
- [ ] **Step 5: Commit** — `git commit -m "feat(helm): take Datadog env and cluster names from values instead of ringdog-demo"`

### Task 4: 로컬 스크립트 — env_id 필수, env별 작업 디렉터리, 목록·조작 스크립트

**Files:**
- Modify: `scripts/lib-demo-env.sh`, `scripts/demo-up.sh`, `scripts/demo-down.sh`
- Create: `scripts/demo-control.sh`, `scripts/demo-list.sh`, `scripts/tests/lib-demo-env-test.sh`

**Interfaces:**
- Consumes: Task 2의 `-var env_id`·backend key 방식, Task 5의 `cd.yml`/`demo-control.yml` 입력 `env_id`와 `run-name`
- Produces (lib 함수):
  - `set_env_id <id>`: 검증에 실패하면 `fail`, 성공하면 아래 변수를 설정한다.
    - `ENV_ID`
    - `CLUSTER=ringdog-<id>`
    - `RDS_ID=ringdog-<id>`
    - `DD_ENV=demo-<id>`
    - `WORK=$HOME/tf-work-ringdog/<id>`
    - `TF_DIR=$WORK/infra/terraform/envs/demo`
  - `sync_tf`: rsync 후 `terraform init -input=false -reconfigure -backend-config="key=envs/${ENV_ID}/terraform.tfstate"`
  - `dispatch_and_watch <workflow> <run-name> [-f k=v ...]`: 시작 시각을 기록하고 `gh workflow run`을 실행한다. 그 뒤 `gh run list --workflow <workflow> --json databaseId,displayTitle,createdAt` 결과에서 displayTitle이 run-name과 같고 시작 시각 이후에 생성된 실행만 골라 watch한다.
  - `lb_leftovers`: 클러스터 태그 `elbv2.k8s.aws/cluster=$CLUSTER`로만 ALB·target group·보안 그룹을 찾는다. tagging API 결과는 오래된 항목이 남을 수 있으니 describe로 존재 여부를 다시 확인한다.
- 스크립트 사용법:
  - `demo-up.sh <id> [--yes]`
  - `demo-down.sh <id> [--yes]`
  - `demo-control.sh <id> <action> [target]`
  - `demo-list.sh`

- [ ] **Step 1: 실패 테스트 작성** — `scripts/tests/lib-demo-env-test.sh`. `aws`·`gh`·`terraform`·`kubectl`을 가짜 함수로 바꿔 호출을 파일에 기록한다. 다음 검사를 넣는다.
  - `set_env_id arin`이면 `CLUSTER=ringdog-arin`, `DD_ENV=demo-arin`, `WORK`가 `.../tf-work-ringdog/arin`
  - `set_env_id ""`, `Arin`, `a`, `abcdefghijklm`(13자), `ar-in`이면 모두 실패하고, 가짜 aws·gh 호출 기록이 0건
  - `demo-up.sh`를 인자 없이 실행하면 사용법을 출력하고 종료 코드가 1, aws·gh·terraform 호출 0건
  - `dispatch_and_watch`: 가짜 `gh run list`가 `[{"databaseId":2,"displayTitle":"cd minsu","createdAt":<지금>}, {"databaseId":3,"displayTitle":"cd arin","createdAt":<지금>}, {"databaseId":1,"displayTitle":"cd arin","createdAt":<1시간 전>}]`을 반환하면 `cd arin`에 대해 3을 watch
  - `lb_leftovers`: 가짜 aws가 `ringdog-minsu` 태그 리소스만 반환하면 `CLUSTER=ringdog-arin`에서 빈 문자열을 반환하고, `aws` 호출 인자에 `elbv2.k8s.aws/cluster` + `ringdog-arin` 필터가 들어 있다
  - `sync_tf`의 terraform init 인자에 `key=envs/arin/terraform.tfstate`가 있다
- [ ] **Step 2: 실행해서 실패 확인** — `MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- bash /mnt/d/Demo/scripts/tests/lib-demo-env-test.sh` → FAIL(`set_env_id` 없음)
- [ ] **Step 3: 구현**
  - **lib:** 위 Interfaces의 함수를 구현한다. `confirm` 질문에는 env_id를 넣는다(예: "환경 arin(ringdog-arin)을 삭제할까요?").
  - **demo-up:** `terraform plan/apply -var env_id=$ENV_ID`로 환경을 만들고, `dispatch_and_watch cd.yml "cd $ENV_ID" -f env_id=$ENV_ID`로 배포한다. 시작할 때 `demo-list` 결과를 보여 주고, 이미 4개가 떠 있으면 VPC 한도 경고와 함께 확인을 받는다.
  - **demo-down:** `rds_exists`가 `$RDS_ID`를 쓰고, destroy에 `-var env_id=$ENV_ID`를 넘긴다.
  - **demo-control:** `dispatch_and_watch demo-control.yml "demo-control $ENV_ID <action>" -f env_id=... -f action=... [-f target=...]`. action 목록은 `demo-control.yml`과 같은 8개이며, 벗어나면 즉시 실패한다.
  - **demo-list:** `aws eks list-clusters`에서 `ringdog-*`만 골라, 각각의 `Owner` 태그·생성 시각·상태를 표로 출력한다.
- [ ] **Step 4: 실행해서 통과 확인** — 같은 명령 → 모든 검사 통과. `bash -n scripts/*.sh`도 함께 실행. shellcheck가 있으면 `shellcheck -x scripts/*.sh` 경고 0
- [ ] **Step 5: Commit** — `git commit -m "feat(scripts): require env_id for demo-up/down/control and add demo-list"`

### Task 5: GitHub Actions — env_id 입력, env별 동시 실행 제한, 시연 PR 구분, 환경 알림

**Files:**
- Modify: `.github/workflows/cd.yml`, `.github/workflows/demo-control.yml`
- Modify: `deploy/demo/demo-control.sh`(PR 접두어), `deploy/demo/tests/render-test.sh`
- Create: `.github/workflows/env-report.yml`

**Interfaces:**
- Consumes: Task 3의 Helm 값·치환자, Task 1의 Role 권한
- Produces: 두 워크플로의 공통 계약. Task 4 스크립트가 이 값에 의존한다.
  - 입력: `workflow_dispatch` input `env_id`(필수 string)
  - `run-name`: `cd <env_id>`, `demo-control <env_id> <action>`
  - 시연 PR 브랜치 접두어: `demo/fix-index-<env_id>-`

- [ ] **Step 1: 실패 테스트 작성** — `render-test.sh`에 추가한다.
  - `demo_pr_prefix arin` = `demo/fix-index-arin-`
  - 가짜 `gh pr list`가 `demo/fix-index-arin-1`, `demo/fix-index-minsu-1`을 반환할 때 `ENV_ID=arin`으로 PR 정리 함수를 실행하면 `gh pr close` 호출은 arin 것 1건뿐이다
  - `ENV_ID`가 비어 있으면 PR 정리를 하지 않고 실패한다
  - 워크플로 정적 검사:
    - `grep -n 'ringdog-demo\|ringdog-products\|env:demo"' .github/workflows/*.yml` 결과 없음
    - `cd.yml`에 `push:` 트리거 없음
    - 두 워크플로에 `env_id`, `run-name`, `concurrency` 그룹 `-${{ inputs.env_id }}`가 있음
- [ ] **Step 2: 실행해서 실패 확인** — `bash deploy/demo/tests/render-test.sh` → FAIL
- [ ] **Step 3: cd.yml 수정**
  - **트리거:** `push` 트리거를 지우고 `workflow_dispatch.inputs.env_id`를 추가한다. `run-name: cd ${{ inputs.env_id }}`, `concurrency.group: cd-${{ inputs.env_id }}`.
  - **env_id 검증:** 첫 job으로 `validate`(정규식 `^[a-z][a-z0-9]{1,11}$`, `${{ }}`를 run에 직접 넣지 말고 env로 넘김)를 두고, 나머지 job은 `needs`로 이어 붙인다.
  - **env 값:**
    - `EKS_CLUSTER_NAME: ringdog-${{ inputs.env_id }}`
    - `ENV_NAME: ringdog-${{ inputs.env_id }}`
    - `DD_ENV: demo-${{ inputs.env_id }}`
  - **이름 치환:** IRSA ARN·Secret id·MSK filter·OpenSearch domain에 들어 있는 `ringdog-demo`/`ringdog-products`를 `${ENV_NAME}`으로 바꾼다.
  - **빌드:** `:latest` 태그를 지운다. 빌드 전에 `aws ecr describe-images --repository-name ringdog-<service> --image-ids imageTag=${{ github.sha }}`로 이미지가 이미 있는지 확인하고, 있으면 빌드·push 단계를 건너뛴다.
  - **Helm·Agent:**
    - ringdog 릴리스: `--set datadog.env=$DD_ENV --set datadog.kafkaClusterName=$ENV_NAME`
    - Datadog Agent: `--set datadog.clusterName=$ENV_NAME --set 'datadog.tags={project:ringdog,env:'$DD_ENV'}'`
    - postgres 템플릿 sed: `__DD_ENV__` → `$DD_ENV`, `__DB_INSTANCE__` → `$ENV_NAME`
  - **배포 이벤트:** 태그를 `env:$DD_ENV`, `demo_env:<id>`로 바꾼다.
- [ ] **Step 4: demo-control.yml 수정** — `env_id` 입력을 추가하고 검증한다. run-name과 concurrency는 env별로 둔다. 클러스터 이름과 Secret id는 `ringdog-<id>`로 만든다. `ENV_ID`는 env로 `demo-control.sh`에 넘긴다.
- [ ] **Step 5: demo-control.sh 수정** — `demo_pr_prefix <id>`를 추가한다. PR 정리는 이 접두어로만 거르고, `ENV_ID`가 비어 있으면 실패한다. 스크립트 상단 주석과 `docs/demo/01-flash-sale-db/README.md`의 MCP 인덱스 PR 안내에 "브랜치 이름은 `demo/fix-index-<env_id>-...`"를 적는다.
- [ ] **Step 6: env-report.yml 작성**
  - **실행 조건:** `schedule: cron "0 9 * * 1-5"`(평일 18:00 KST)와 `workflow_dispatch`. job 조건은 `if: github.repository == 'mzc-isv-group/ringdog-demo'`.
  - **처리:** `aws eks list-clusters` 중 `ringdog-*`마다 이름·`Owner` 태그·생성 후 경과 시간을 모은다.
  - **알림:** `secrets.SLACK_WEBHOOK_URL`이 있으면 Slack으로 보내고, 없으면 job summary에만 쓴다. 삭제는 하지 않는다.
  - **권한:** `eks:ListClusters`·`DescribeCluster`는 Task 1 Role에 이미 있다.
- [ ] **Step 7: 실행해서 통과 확인**
  - `bash deploy/demo/tests/render-test.sh` → 통과
  - 워크플로 문법 검사: `MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- bash -lc "cd /mnt/d/Demo && docker run --rm -v \"\$PWD:/repo\" -w /repo rhysd/actionlint:1.7.7 -color"` → 오류 0. 이미지를 받을 수 없으면 건너뛰고 그 사실을 보고한다.
- [ ] **Step 8: Commit** — `git commit -m "feat(ci): env_id input for cd and demo-control, per-env concurrency and demo PR prefix, daily env report"`

### Task 6: Datadog 대시보드·모니터 — env 템플릿 변수와 env별 multi-alert

**Files:**
- Modify: `datadog/dashboards/demo-flash-sale-db.json`, `datadog/dashboards/rum-visitors.json`, `datadog/monitors/*.json`(5개), `datadog/README.md`
- Create: `datadog/tests/check-env.sh`

**Interfaces:**
- Consumes: Task 5가 붙이는 태그 `env:demo-<id>`, 클러스터 이름 `ringdog-<id>`
- Produces: `datadog/*.json`. 반영은 사용자가 Datadog UI에서 한다. MCP 쓰기 권한이 꺼져 있으므로 이 Task는 JSON만 바꾼다.

- [ ] **Step 1: 실패 검사 작성** — `datadog/tests/check-env.sh`(WSL의 jq 대신 Windows `node`로 JSON 파싱).
  - 모든 JSON 파일이 파싱돼야 한다.
  - `env:demo[,})" ]`와 `ringdog-demo` 문자열이 없어야 한다.
  - 대시보드 2개 모두 `template_variables`에 `name: "env"`, `prefix: "env"`, `default: "demo-*"`가 있어야 한다.
  - 모니터 4개(composite 제외)의 query에 `env:demo-*`와 `by {env}`가 있어야 한다. RUM 모니터는 RUM 쿼리 문법의 group-by를 쓴다.
  - 모니터 message 또는 name에 `{{env.name}}`이 있어야 한다.
- [ ] **Step 2: 실행해서 실패 확인** — `bash datadog/tests/check-env.sh` → FAIL
- [ ] **Step 3: JSON 수정**
  - **대시보드:** `ringdog-demo`(클러스터·RDS·MSK 이름)는 `$env` 템플릿 변수와 짝을 이루는 태그 필터로 바꾼다. RDS는 `dbinstanceidentifier`, 클러스터는 `kube_cluster_name` 템플릿 변수를 추가하고 기본값은 `*`로 한다.
  - **Composite:** 자식 모니터가 둘 다 `by {env}`면 env 그룹끼리만 묶인다. README에 그 전제를 적는다.
  - **README:** "UI 반영 방법(대시보드 Import JSON, 모니터 Edit → JSON)"을 추가한다.
- [ ] **Step 4: 실행해서 통과 확인** — `bash datadog/tests/check-env.sh` → 통과
- [ ] **Step 5: Commit** — `git commit -m "feat(datadog): env template variable on dashboards and per-env multi-alert monitors"`

### Task 7: 문서 — 사용자별 환경 흐름, 수동 대처, 자동 대처 문서 분리

**Files:**
- Modify: `docs/setup/01-prerequisites.md`, `02-infra.md`, `03-deploy.md`, `04-datadog.md`, `docs/demo/01-flash-sale-db/README.md`, `docs/demo/01-flash-sale-db/datadog-setup.md`, `docs/README.md`, `README.md`, `infra/terraform/README.md`
- Create: `docs/demo/01-flash-sale-db/datadog-workflow.md`(자동 대처 내용만 이동. 개발 repo 전용이고 공유 repo에서는 빠짐)

**Interfaces:**
- Consumes: Task 4의 스크립트 사용법, Task 1의 output, Task 5의 입력 이름

- [ ] **Step 1: 01-prerequisites**
  - "공용 계정 1개 + 본인 IAM 사용자(공유 금지)" 원칙을 유지한다. admin이 아니면 `ringdog-demo-team` 그룹에 추가해 달라고 요청하도록 안내한다.
  - 공유 repo Write 권한과 `gh auth login`을 추가한다.
  - "동시 환경 최대 4개(VPC 한도)" 안내와 env_id 규칙을 적는다.
- [ ] **Step 2: 02-infra** — 관리자 1회 작업을 정리한다.
  - team 스택에 `github_repos` 지정 → apply → output `github_deploy_role_arns`를 각 repo Secret `AWS_ROLE_ARN`에 등록
  - 팀원 작업: `demo-up.sh <id>`
  - state key 구조(`envs/<id>/...`)
- [ ] **Step 3: 03-deploy·04-datadog**
  - cd는 `demo-up`이 env_id로 실행한다. 수동 실행은 Actions 화면에서 `env_id`를 입력한다.
  - Secrets 목록: `AWS_ROLE_ARN`, `DD_API_KEY`, `DD_APP_KEY`, `DD_RUM_*`, 선택 `SLACK_WEBHOOK_URL`
  - Datadog 화면에서는 `env:demo-<id>`로 거른다.
- [ ] **Step 4: 시나리오 ① README**
  - 시연 흐름을 "inject → 알람·Bits AI 조사 → `demo-control.sh <id> mitigate widget` → `fix-index` → `mitigate session` → `reset`"으로 쓴다.
  - Workflow 자동 대처 설명은 `datadog-workflow.md`로 옮기고, README에는 "자동 대처(개발 중)는 개발 repo 문서 참고" 한 줄만 둔다.
  - `datadog-setup.md`의 2~5절(GitHub Connection, Workflow 1·2, 내보내기)도 같은 파일로 옮긴다.
- [ ] **Step 5: 검사** — `grep -rn 'ringdog-demo\b\|demo-up.sh *$\|demo-up.sh \[--yes\]' docs README.md infra/terraform/README.md`로 옛 사용법이 남았는지 본다. 리소스 이름으로 남은 `ringdog-demo`만 문제다. 공유 repo 이름 `mzc-isv-group/ringdog-demo`는 정상이므로 제외한다. 모든 상대 링크가 실제 파일을 가리켜야 한다(`grep -o '](\./[^)]*)'`로 뽑아 존재 확인).
- [ ] **Step 6: Commit** — `git commit -m "docs: per-user demo environments and manual mitigation; move auto-mitigation to its own page"`

### Task 8: 공유 repo 내보내기 스크립트

**Files:**
- Create: `scripts/export-share.sh`, `scripts/share-manifest.txt`, `scripts/tests/export-share-test.sh`

**Interfaces:**
- Consumes: Task 7의 문서 구조(`datadog-workflow.md`는 제외 대상)
- Produces: `bash scripts/export-share.sh <공유 repo 로컬 clone 경로> [--dry-run]`
  - 처리: allowlist 복사 → 제외 경로 링크 정리 → 민감값 검사 → 커밋 1개(`release: <개발 repo 짧은 SHA>`). push는 하지 않는다.
  - 대상 경로가 git repo가 아니거나 origin이 `mzc-isv-group/ringdog-demo`가 아니면 실패한다(`--dry-run`은 빈 디렉터리를 허용).

- [ ] **Step 1: manifest 작성** — `share-manifest.txt`에 포함 경로를 한 줄에 하나씩 적고, `!`로 시작하는 줄은 제외 경로로 쓴다.
  - **포함:** `apps/`, `packages/`, `infra/`, `deploy/`, `scripts/`, `datadog/`, `.github/workflows/`, `docs/README.md`, `docs/architecture.md`, `docs/setup/`, `docs/demo/README.md`, `docs/demo/01-flash-sale-db/`, `package.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, `tsconfig.base.json`, `docker-compose.yml`, `.gitignore`, `README.md`
  - **제외:** `!apps/android-app/`, `!docs/demo/01-flash-sale-db/datadog-workflow.md`, `!scripts/export-share.sh`, `!scripts/share-manifest.txt`, `!scripts/tests/export-share-test.sh`
  - **항상 제외:** `node_modules`, `dist`, `.next`, `.terraform`, `*.tfstate*`, `*.tfvars`(`*.tfvars.example`은 포함), `tfplan.out`, `packages/db/generated`
  - 시나리오 ② 전용 파일이 있는지 `grep -rln 'bad-deploy\|시나리오 ②'`로 확인한다. 전용 파일이면 제외하고, 공용 파일 안의 언급이면 그대로 둔다. 판단 결과는 manifest 주석에 남긴다.
- [ ] **Step 2: 실패 테스트 작성** — `export-share-test.sh`. 임시 디렉터리에 `--dry-run`으로 내보낸 결과를 검사한다.
  - 결과에 `docs/design`, `docs/worklog`, `.claude`, `.superpowers`, `apps/android-app`, `PRD_v1.yaml`, `docs/demo/02-bad-deploy`, `datadog-workflow.md`, `*.tfvars`(example 제외), `node_modules`가 없다
  - `scripts/demo-up.sh`, `infra/terraform/team/github.tf`, `docs/demo/01-flash-sale-db/README.md`가 있다
  - 복사된 md 파일에 제외 경로(`02-bad-deploy`, `datadog-workflow.md`, `docs/design`)를 가리키는 링크가 없다
  - 민감값 검사가 걸러 내는지: 임시 복사본에 `123456789012`를 넣으면 실패하고, `arn:aws:iam::`, `AKIA`로 시작하는 20자, `xoxb-`, `ghp_`도 각각 실패한다
  - 대상이 origin이 다른 git repo면 실패한다
- [ ] **Step 3: 실행해서 실패 확인** — `MSYS_NO_PATHCONV=1 wsl.exe -d Ubuntu -- bash /mnt/d/Demo/scripts/tests/export-share-test.sh` → FAIL(스크립트 없음)
- [ ] **Step 4: 구현** — `git ls-files` 기준으로 대상을 고른다(추적되지 않거나 gitignore된 파일은 자동 제외). manifest를 적용해 rsync로 복사하고, 대상의 기존 파일은 `.git`만 남기고 전체 교체한다. md 안의 제외 경로 링크는 그 링크가 있는 줄을 지운다. 민감값 정규식에 맞는 것이 있으면 파일:줄을 출력하고 커밋 없이 종료 코드 1로 끝낸다. 정규식은 다음과 같다.
  - `\b[0-9]{12}\b`: 단, `pnpm-lock.yaml`과 `*.sql`의 숫자 상수는 제외
  - `arn:aws:[a-z0-9-]+:[a-z0-9-]*:[0-9]{12}`
  - `AKIA[0-9A-Z]{16}`
  - `xox[bp]-`
  - `gh[po]_[A-Za-z0-9]{20,}`
  - `github_pat_`
- [ ] **Step 5: 실행해서 통과 확인** — 같은 테스트 → 통과. 실제 개발 repo 전체를 `--dry-run`으로 내보내 민감값 검사를 통과하는지도 확인한다. 걸리면 해당 파일을 고치거나, 정당한 값이면 예외 목록에 근거와 함께 추가한다.
- [ ] **Step 6: Commit** — `git commit -m "feat(scripts): export a scenario-01 snapshot to the shared team repo"`

### Task 9: 전체 정적 검증과 메모 정리

- [ ] **Step 1** — 전체 검사를 실행한다: Task 1·2의 terraform validate, `render-test.sh`, `lib-demo-env-test.sh`, `check-env.sh`, `export-share-test.sh`, actionlint. 결과를 그대로 기록한다.
- [ ] **Step 2** — `git grep -n 'ringdog-demo\b' -- ':!docs/design' ':!*.md'`로 리소스 이름 하드코딩이 남았는지 본다. 정당한 남은 항목은 이유와 함께 보고한다. 예: `ringdog-demo-eks-admin`, `ringdog-demo-team`(team 스택 이름, 계정 공용), `ringdog-tfstate-demo`(bootstrap 버킷).
- [ ] **Step 3** — 내일 실환경 검증 순서를 spec 8절대로 확인한다: team apply → Secret 등록 → env 2개 up → 격리 확인 → down. 이 순서에 필요한 관리자 명령을 `docs/setup/02-infra.md`에 그대로 쓸 수 있는지 확인한다.
