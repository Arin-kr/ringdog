# 2. 인프라 구축 (Terraform)

`infra/terraform/envs/demo`가 데모 환경 전체(VPC, EKS, RDS, MSK, OpenSearch, IAM)를 만듭니다.
**팀원마다 본인 `env_id`로 자기 환경을 따로** 올립니다(한 계정 안에서 이름 `ringdog-<env_id>`로 분리). 사양은 [루트 README의 인프라 구성](../../README.md#13-인프라-infraterraformenvsdemo-환경-하나)을 참고하세요.

> 💰 **과금 리소스**입니다. 데모 직전에 만들고, 끝나면 바로 [삭제](#2-6-환경-삭제-데모-종료-후-필수)합니다.
> 환경은 사람마다 따로라서 서로 방해하지 않지만, **동시에 최대 4개**(VPC 한도)입니다. 올리기 전에 `bash scripts/demo-list.sh`로 확인하세요.

## 역할 구분

| 누가 | 언제 | 무엇을 |
|---|---|---|
| repo 관리자 | 계정당 1회 | bootstrap, team 스택(`github_repos` 지정), 각 repo에 Secret 등록 → [2-1](#2-1-bootstrap-계정당-최초-1회), [2-2](#2-2-team-스택-계정당-최초-1회-repo-관리자) |
| 팀원 | 데모 때마다 | GitHub Actions **env**(`up`) → 시연 → **env**(`down`). CLI(`demo-up.sh`·`demo-down.sh`)는 대체 경로 |

## 한 번에 올리기 / 내리기 (팀원, bootstrap·team 스택이 이미 있을 때)

### GitHub Actions (권장, 브라우저만)

공유 repo → **Actions → env → Run workflow** (브랜치 `main`).

| action | env_id | 하는 일 | 소요 |
|---|---|---|---|
| `up` | 본인 환경 이름 | 아래 `demo-up.sh`와 같음. 끝나면 실행 화면 Summary에 쇼핑몰 주소 | 약 40분 |
| `down` | 본인 환경 이름 | 아래 `demo-down.sh`와 같음. 끝나면 남은 환경 목록 | 약 20분 |
| `list` | 비움 | 떠 있는 환경과 Owner(올린 사람, `gha-<GitHub 사용자>`) | 수 초 |

- 같은 `env_id`는 한 번에 하나만 실행됩니다. 실행 화면을 닫아도 계속 돕니다.
- AWS 접근은 repo Secret `AWS_INFRA_ROLE_ARN`(team 스택의 인프라 Role, `main`만 신뢰)으로 합니다. 팀원 AWS 계정은 필요 없습니다.
- CLI로 올린 환경을 Actions로 내리거나 그 반대도 됩니다(같은 state·같은 스크립트).

### CLI (대체 경로, WSL)

WSL에서 repo 폴더로 이동한 뒤 실행합니다. `<env_id>`는 본인 환경 이름입니다([규칙](./01-prerequisites.md#1-3-1-환경-이름env_id과-동시-환경-수)). 둘 다 시작 전에 확인을 묻습니다.

| 명령 | 하는 일 | 소요 |
|---|---|---|
| `bash scripts/demo-up.sh <env_id>` | terraform apply → cd 실행(대량 시드·평시 트래픽 포함) → 노드·HPA·트래픽 확인 → ALB 주소 출력 | 약 30~40분 |
| `bash scripts/demo-down.sh <env_id>` | 트래픽 끄기 → Ingress 삭제(ALB 정리) → terraform destroy → 삭제 확인 | 약 20분 |
| `bash scripts/demo-list.sh` | 지금 떠 있는 환경 목록 | 수 초 |
| `bash scripts/demo-control.sh <env_id> <action> [target]` | 장애 주입·대처·리셋 ([시나리오 ①](../demo/01-flash-sale-db/README.md)) | 수 분 |

자동화 세션(에이전트 등)에서 시작할 때는 세션이 끊겨도 살도록 로그 파일과 함께 백그라운드로 실행합니다. 확인 질문은 `--yes`로 건너뜁니다.
```bash
setsid nohup bash scripts/demo-up.sh <env_id> --yes > ~/demo-up.log 2>&1 &
tail -f ~/demo-up.log
```

kubeconfig는 팀 공용 역할(team 스택 output `eks_admin_role_name`)이 있으면 그 역할로, 없으면 현재 자격 증명으로 만듭니다(후자는 클러스터 생성자만 접근 가능).

**state 위치:** 환경마다 S3 state key가 `envs/<env_id>/terraform.tfstate`로 갈라지므로 서로의 state를 건드리지 않습니다. 락 테이블은 공용입니다.

아래 절은 같은 내용을 단계별로 직접 할 때의 설명입니다.

## 2-1. bootstrap (계정당 최초 1회)

Terraform state를 저장할 S3 버킷(`ringdog-tfstate-demo`)과 락 테이블(`ringdog-tfstate-lock`)입니다.
**이미 생성되어 있으므로 팀원은 건너뜁니다.** 무료 수준이라 삭제하지 않고 유지합니다.

새 계정에서만:
```bash
cd infra/terraform/bootstrap
terraform init && terraform apply
```
버킷 이름이 이미 사용 중이라 이름을 바꿨다면 `envs/demo/backend.tf`의 `bucket`도 같이 바꿔야 합니다.

## 2-2. team 스택 (계정당 최초 1회, repo 관리자)

팀원 권한 IAM 그룹, EKS 관리자 Role, GitHub Actions 배포 Role, 공용 ECR 저장소(`ringdog-<service>`)를 만듭니다.
비용이 거의 없으므로 **삭제하지 않고 유지**합니다. 팀원은 건너뜁니다.

1. `infra/terraform/team/terraform.tfvars`(git에 올라가지 않음)에 `github_repos`를 적습니다. key는 Role 이름 접미사, value는 `owner/repo`입니다.
   **value는 GitHub가 표시하는 대소문자 그대로** 적습니다(`gh api repos/<owner>/<repo> --jq .full_name`으로 확인). Role 신뢰 조건이 대소문자를 구분해서, 다르면 cd가 `Not authorized to perform sts:AssumeRoleWithWebIdentity`로 실패합니다.
   ```hcl
   github_repos = {
     dev   = "<owner>/ringdog"
     share = "mzc-isv-group/ringdog-demo"
   }
   ```
2. apply합니다.
   ```bash
   (cd infra/terraform/team && terraform init && terraform apply)
   ```
3. output `github_deploy_role_arns`에서 repo별 Role ARN을 확인해 **각 repo의 GitHub Secret `AWS_ROLE_ARN`**에, output `github_infra_role_arns`(Actions `env`용 인프라 Role `ringdog-gha-infra-<key>`)는 **`AWS_INFRA_ROLE_ARN`**에 등록합니다(repo → Settings → Secrets and variables → Actions). ARN은 문서·채팅에 적지 않습니다. 두 Role 모두 해당 repo의 `main` 브랜치만 신뢰합니다. 인프라 Role은 환경 전체를 만들고 지우므로 팀 IAM 그룹과 같은 AdministratorAccess입니다 — **공유 repo Write 권한자는 데모 팀으로 한정**합니다. 조직이 GitHub Free면 private repo에 브랜치 보호를 켤 수 없으므로, 점검 방법은 [HANDOFF §3](../HANDOFF.md#3-관리자-일)을 따릅니다.
4. 나머지 Secret(`DD_API_KEY` 등)은 [3-1](./03-deploy.md#3-1-github-secrets와-variables-최초-1회-repo-관리자)을 따릅니다.

다른 output: `team_group_name`(팀 IAM 그룹), `eks_admin_role_name`(kubectl 접속 Role, Actions `env`도 이 Role로 클러스터에 접근), `datadog_integration_role_name`, `ecr_repository_urls`.

apply한 관리자 본인도 `aws iam add-user-to-group --user-name <본인> --group-name <team_group_name 값>`으로 그룹에 넣습니다.

**Datadog AWS 연동 Role (선택, 최초 1회):** Datadog → Integrations → AWS → Add AWS Account → Manually에서
External ID를 받아 `terraform.tfvars`에 `datadog_external_id = "<값>"`으로 적고
team 스택을 다시 apply합니다. 그 다음 Datadog 화면에 계정 ID와 Role 이름(output `datadog_integration_role_name`)을 입력합니다.
팀원 추가·제거는 [사전 준비 1-1](./01-prerequisites.md#팀원-추가제거-repo-관리자용)을 참고하세요.

## 2-3. 변수 파일 (선택)

필수 값은 없습니다. `env_id`는 파일이 아니라 스크립트가 `-var env_id=<id>`로 넘깁니다. 기본값을 바꿀 때만:
```bash
cd infra/terraform/envs/demo
cp terraform.tfvars.example terraform.tfvars   # 바꿀 값만 주석을 풀어 수정 (gitignore 대상)
```
GitHub Actions 배포 Role은 환경이 아니라 team 스택([2-2](#2-2-team-스택-계정당-최초-1회-repo-관리자))이 만듭니다.

## 2-4. 환경 생성 (직접 실행할 때만)

권장은 `demo-up.sh <env_id>`입니다. 직접 할 때는 state key를 env별로 지정해 `init`합니다.
```bash
cd infra/terraform/envs/demo
terraform init -reconfigure -backend-config="key=envs/<env_id>/terraform.tfstate"
terraform plan -var env_id=<env_id>
terraform apply -var env_id=<env_id>     # 약 25분 (MSK가 가장 오래 걸림)
```

## 2-5. kubectl 접속

`ringdog-demo-team` 그룹 멤버라면 공용 EKS 관리자 Role로 접속할 수 있습니다. 클러스터 이름은 `ringdog-<env_id>`입니다.

```bash
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
aws eks update-kubeconfig --name ringdog-<env_id> --region ap-northeast-2 \
  --role-arn arn:aws:iam::${ACCOUNT_ID}:role/<eks_admin_role_name 값>
kubectl get nodes   # 노드 3대 Ready
```

`demo-up.sh`가 kubeconfig를 이미 만들어 주므로 보통은 필요 없습니다.

다음 단계: [3. 서비스 배포](./03-deploy.md)

## 2-6. 환경 삭제 (데모 종료 후 필수)

```bash
bash scripts/demo-down.sh <env_id>
bash scripts/demo-list.sh        # 내 환경이 목록에서 사라졌는지 확인
```

`demo-down.sh`가 Ingress(ALB)를 먼저 지운 뒤 destroy합니다. ALB는 Terraform이 관리하지 않아 남으면 VPC 삭제가 막히기 때문입니다.
삭제 후 확인 (내 환경 것이 없어야 정상):
```bash
aws eks list-clusters --region ap-northeast-2
aws rds describe-db-instances --region ap-northeast-2 --query 'DBInstances[].DBInstanceIdentifier'
aws kafka list-clusters-v2 --region ap-northeast-2 --query 'ClusterInfoList[].ClusterName'
aws opensearch list-domain-names --region ap-northeast-2
```

ECR 저장소는 team 스택의 공용 자원이라 환경을 지워도 남습니다.

## 2-7. 격리 확인 (최초 검증·인수인계 시)

env 두 개를 동시에 올려 서로 영향이 없는지 확인합니다. 순서: team apply(2-2) → Secret 등록 → env 2개 up → 격리 확인 → down.

1. Secret 등록은 repo마다 한 번입니다(ARN은 화면·채팅에 붙이지 않음).
   ```bash
   (cd infra/terraform/team && terraform output -json github_deploy_role_arns)   # repo key별 Role 확인 (계정 ID가 들어 있으므로 gh secret set에만 쓰고 채팅·문서에 붙이지 않음)
   gh secret set AWS_ROLE_ARN --repo <owner>/<repo>  # 프롬프트에 해당 repo용 값을 붙여넣기
   ```
2. 두 환경을 올립니다(각각 약 30~40분. 명령은 순서대로 실행됨).
   ```bash
   bash scripts/demo-up.sh <env_id_A>
   bash scripts/demo-up.sh <env_id_B>
   bash scripts/demo-list.sh        # 두 환경이 모두 보여야 함
   ```
3. A에만 장애를 주입하고 B는 그대로인지 봅니다(Datadog에서 A의 `env` 태그 모니터만 알림, B는 무반응).
   ```bash
   bash scripts/demo-control.sh <env_id_A> inject
   bash scripts/demo-control.sh <env_id_A> reset
   ```
4. 한쪽을 내린 뒤 `bash scripts/demo-list.sh`에 다른 쪽이 남아 있고 그 env의 ALB 주소(해당 env `demo-up.sh` 마지막의 `준비 완료: http://<ALB>` 출력)가 열리는지 확인하고, 나머지도 내립니다.
   ```bash
   bash scripts/demo-down.sh <env_id_A>
   bash scripts/demo-list.sh        # B만 남아 있어야 함
   bash scripts/demo-down.sh <env_id_B>
   bash scripts/demo-list.sh        # 비어 있어야 함
   ```

## 트러블슈팅

| 증상 | 원인 / 해결 |
|---|---|
| `Error acquiring the state lock` | 이전 실행이 비정상 종료되어 락이 남음. **다른 사람이 실행 중이 아닌지 먼저 확인**한 뒤 `terraform force-unlock <LOCK_ID>` |
| `timeout while waiting for plugin to start` | WSL에서 `/mnt/c`·`/mnt/d` 경로로 실행. WSL 내부 경로로 clone해서 실행 |
| `x509: certificate signed by unknown authority` | 사내 TLS 검사. [사전 준비 1-4](./01-prerequisites.md#1-4-사내망tls-검사-환경인-경우) 참고 |
| destroy가 VPC/서브넷에서 멈춤 | Ingress(ALB)를 먼저 지우지 않음. `bash scripts/demo-down.sh <env_id>`를 다시 실행(ALB 정리 포함). 콘솔에서 직접 지울 때는 모든 환경의 ALB 이름이 `k8s-ringdog-*`로 같아 팀원 ALB까지 지울 수 있으니, 태그 `elbv2.k8s.aws/cluster=ringdog-<env_id>`가 붙은 리소스만 삭제 |
| `no IAM Role found` (`data.aws_iam_role.team_eks_admin`) | team 스택이 아직 없음. 2-2절 team 스택 apply 후 다시 실행 |
| 실행이 중간에 끊김 | 출력이 없어도 리소스는 생성/삭제되고 있었을 수 있음. 위 "삭제 후 확인" 명령으로 실제 상태 확인 후 다시 실행 |
