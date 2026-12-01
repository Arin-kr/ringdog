# RingDog — Terraform 인프라

AWS(`ap-northeast-2`)에 RingDog 데모 환경을 만드는 Terraform입니다. 스택은 세 개입니다.

| 스택 | 적용 시점 | 내용 | 비용 |
|---|---|---|---|
| `bootstrap/` | 계정당 1회 | state용 S3 버킷 + DynamoDB 락 테이블 (로컬 state) | 거의 없음, 유지 |
| `team/` | 계정당 1회 (관리자) | 팀 IAM 그룹, EKS 관리자 Role, repo별 GitHub 배포 Role, 공용 ECR(`ringdog-<service>`), Datadog 연동 Role | 거의 없음, 유지 |
| `envs/demo/` | 환경마다 | VPC, EKS, RDS, MSK, OpenSearch, IRSA (이름 `ringdog-<env_id>`) | **과금** — 쓰고 나면 바로 destroy |

## 사용법 (팀원)

환경은 `env_id`(소문자로 시작하는 2~12자 소문자·숫자)로 구분합니다. 직접 `terraform`을 치지 말고 스크립트를 씁니다(WSL).

```bash
bash scripts/demo-up.sh <env_id>      # apply → cd 배포 → 확인 (약 30~40분)
bash scripts/demo-down.sh <env_id>    # ALB 정리 → destroy → 확인
bash scripts/demo-list.sh             # 떠 있는 환경 목록 (동시 최대 4개, VPC 한도)
```

state key는 환경별로 `envs/<env_id>/terraform.tfstate`입니다. 자세한 절차는 [`docs/setup/02-infra.md`](../../docs/setup/02-infra.md)를 보세요.

## 적용 순서 (관리자, 계정당 1회)

1. **`bootstrap/`** — S3 버킷 이름은 전 세계에서 유일해야 합니다. 이미 사용 중이면 `state_bucket_name`을 바꿔 다시 apply합니다.
   ```bash
   cd bootstrap && terraform init && terraform apply
   ```
2. 버킷·테이블 이름이 기본값(`ringdog-tfstate-demo` / `ringdog-tfstate-lock`)과 다르면 `envs/demo/backend.tf`를 같이 고칩니다(backend 블록은 변수를 못 씀).
3. **`team/`** — `terraform.tfvars`에 `github_repos`(key = Role 이름 접미사, value = `owner/repo`)를 적고 apply합니다.
   ```bash
   cd team && terraform init && terraform apply
   terraform output github_deploy_role_arns
   ```
   output의 repo별 Role ARN을 각 repo의 GitHub Secret `AWS_ROLE_ARN`에 등록합니다(값은 문서·커밋에 적지 않음). 이 Role은 해당 repo의 `main` 브랜치만 신뢰합니다. 다른 output: `team_group_name`, `eks_admin_role_name`, `datadog_integration_role_name`, `ecr_repository_urls`.

`cd.yml`이 배포할 때 필요한 환경별 값(RDS·JWT 접속 정보, MSK 브로커, OpenSearch 주소, IRSA Role ARN, ALB 주소)은 Secret으로 저장하지 않고 **배포 때마다 리소스 이름(`ringdog-<env_id>`)으로 AWS에서 조회**합니다. 조회 권한은 team 스택의 배포 Role 정책에 있습니다.

## 비용 주의

`envs/demo/`는 EKS + 노드 그룹, NAT Gateway, RDS, MSK, OpenSearch를 만듭니다. 프리 티어가 아니며 떠 있는 동안 계속 과금됩니다. 모듈 주석의 "demo cost tradeoff"는 비용을 줄이려고 운영 수준보다 낮춘 부분입니다(단일 NAT, Single-AZ RDS, 작은 인스턴스, 2 AZ 등).

**데모가 끝나면 바로 `demo-down.sh <env_id>`로 내립니다.** bootstrap과 team 스택은 유지해도 됩니다.
