#!/usr/bin/env bash
# shellcheck disable=SC2034  # 변수는 source하는 스크립트에서 사용
# demo-up / demo-down / demo-control / demo-list 공통. WSL에서 실행한다 (aws/terraform/kubectl/gh/helm 필요).
# Terraform은 /mnt/d가 아닌 WSL 내부 복사본(env별 디렉터리)에서 실행 (provider 로딩 timeout 회피).
# source해도 부작용이 없다: 환경별 변수는 set_env_id를 호출해야 설정된다.

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK_BASE="${TF_WORK_DIR:-$HOME/tf-work-ringdog}"
REGION=ap-northeast-2
NS=ringdog
EKS_ADMIN_ROLE=ringdog-demo-eks-admin

fail() {
  echo "실패: $*" >&2
  exit 1
}

# set_env_id <id> — env_id(2~12자, 소문자로 시작, 소문자·숫자)를 검증하고 환경별 변수를 설정한다.
set_env_id() {
  local id="${1:-}"
  [[ "$id" =~ ^[a-z][a-z0-9]{1,11}$ ]] || fail "env_id는 소문자로 시작하는 2~12자의 소문자·숫자여야 합니다: '${id}'"
  ENV_ID="$id"
  CLUSTER="ringdog-$id"
  RDS_ID="ringdog-$id"
  DD_ENV="demo-$id"
  WORK="$WORK_BASE/$id"
  TF_DIR="$WORK/infra/terraform/envs/demo"
}

require_tools() {
  local cmd
  for cmd in aws terraform kubectl helm gh rsync; do
    command -v "$cmd" >/dev/null || fail "필요한 명령이 없습니다: $cmd"
  done
  gh auth status >/dev/null 2>&1 || fail "gh 로그인 필요: gh auth login"
}

# confirm <질문> — YES 변수가 --yes면 묻지 않는다 (호출 쪽에서 YES 변수 설정)
confirm() {
  [ "${YES:-}" = "--yes" ] && return 0
  local answer
  read -r -p "$1 [y/N] " answer
  [ "$answer" = "y" ] || fail "취소했습니다"
}

# 소스(.tf, 잠금 파일, gitignore된 tfvars)만 복사. .terraform(provider 캐시)과 state는 그대로 둔다.
# state는 env별 key(envs/<id>/terraform.tfstate)를 쓰므로 init은 항상 -reconfigure.
sync_tf() {
  mkdir -p "$WORK/infra/terraform"
  rsync -a --delete --exclude .terraform --exclude '*.tfstate*' --exclude 'tfplan.out' \
    "$REPO/infra/terraform/" "$WORK/infra/terraform/"
  terraform -chdir="$TF_DIR" init -input=false -reconfigure \
    -backend-config="key=envs/${ENV_ID}/terraform.tfstate" >/dev/null
}

# dispatch_and_watch <workflow> <run-name> [-f k=v ...]
# workflow를 main에서 실행하고, displayTitle이 run-name과 같고 실행 직전 이후에 만들어진 run만 watch한다
# (다른 팀원의 동시 실행을 잘못 잡지 않게). 시각은 UTC ISO 문자열이라 사전순 비교가 곧 시간순.
dispatch_and_watch() {
  local workflow="$1" title="$2"
  shift 2
  local since json obj id t c best="" url
  since=$(date -u -d '60 seconds ago' +%Y-%m-%dT%H:%M:%SZ)
  gh workflow run "$workflow" --ref main "$@" || fail "$workflow 실행 요청에 실패했습니다"
  for _ in $(seq 1 "${DISPATCH_TRIES:-30}"); do
    sleep "${DISPATCH_POLL_SLEEP:-5}"
    json=$(gh run list --workflow "$workflow" --limit 30 --json databaseId,displayTitle,createdAt) || json=""
    best=""
    while IFS= read -r obj; do
      id=$(sed -n 's/.*"databaseId":\([0-9]*\).*/\1/p' <<<"$obj")
      t=$(sed -n 's/.*"displayTitle":"\([^"]*\)".*/\1/p' <<<"$obj")
      c=$(sed -n 's/.*"createdAt":"\([^"]*\)".*/\1/p' <<<"$obj")
      [ -n "$id" ] || continue
      [ "$t" = "$title" ] || continue
      [[ "$c" < "$since" ]] && continue
      if [ -z "$best" ] || [ "$id" -gt "$best" ]; then best="$id"; fi
    done < <(grep -o '{[^}]*}' <<<"$json" || true)
    [ -n "$best" ] && break
  done
  [ -n "$best" ] || fail "'$title' 실행을 찾지 못했습니다"
  url=$(gh run view "$best" --json url --jq .url 2>/dev/null || true)
  echo "$workflow 실행 중 ($title): $url"
  gh run watch "$best" --exit-status --interval 30 || fail "$workflow ($title) 실패 — 위 링크에서 로그 확인"
}

# 클러스터 태그(elbv2.k8s.aws/cluster=$CLUSTER)가 붙은 ALB·target group·보안 그룹 중 남은 것을 출력한다 (없으면 빈 문자열).
# tagging API는 지워진 리소스를 한동안 돌려줄 수 있어 elbv2 describe로 존재를 다시 확인한다.
# $(...) 안에서는 errexit가 꺼지므로 aws 실패를 return 1로 넘기고, 호출부가 fail한다
# (실패를 빈 문자열 = "다 지워짐"으로 오판하지 않게).
lb_leftovers() {
  local arns arn err names="" sgs
  arns=$(aws resourcegroupstaggingapi get-resources --region "$REGION" \
    --tag-filters "Key=elbv2.k8s.aws/cluster,Values=$CLUSTER" \
    --resource-type-filters elasticloadbalancing:loadbalancer elasticloadbalancing:targetgroup \
    --query "ResourceTagMappingList[].ResourceARN" --output text) || return 1
  for arn in $arns; do
    case "$arn" in
      *:loadbalancer/*)
        if err=$(aws elbv2 describe-load-balancers --region "$REGION" --load-balancer-arns "$arn" 2>&1 >/dev/null); then
          names="$names $(cut -d/ -f3 <<<"$arn")"
        else
          case "$err" in *LoadBalancerNotFound*) ;; *) return 1 ;; esac
        fi
        ;;
      *:targetgroup/*)
        if err=$(aws elbv2 describe-target-groups --region "$REGION" --target-group-arns "$arn" 2>&1 >/dev/null); then
          names="$names $(cut -d/ -f2 <<<"$arn")"
        else
          case "$err" in *TargetGroupNotFound*) ;; *) return 1 ;; esac
        fi
        ;;
    esac
  done
  sgs=$(aws ec2 describe-security-groups --region "$REGION" \
    --filters "Name=tag:elbv2.k8s.aws/cluster,Values=$CLUSTER" \
    --query "SecurityGroups[].GroupId" --output text) || return 1
  echo "${names} ${sgs}" | xargs
}

# 현재 떠 있는 데모 클러스터(ringdog-*) 이름을 공백으로 구분해 출력한다.
list_clusters() {
  aws eks list-clusters --region "$REGION" \
    --query "clusters[?starts_with(@, 'ringdog-')]" --output text
}

# 팀 공용 역할(ringdog-demo-eks-admin)이 있으면 그 역할로, 없으면 현재 자격 증명(클러스터 생성자만 가능)으로 kubeconfig 갱신.
# 계정 ID/ARN은 저장하지 않고 매번 조회한다.
update_kubeconfig() {
  local arn
  arn=$(aws iam get-role --role-name "$EKS_ADMIN_ROLE" --query Role.Arn --output text 2>/dev/null || true)
  if [ -n "$arn" ] && [ "$arn" != "None" ]; then
    aws eks update-kubeconfig --name "$CLUSTER" --region "$REGION" --role-arn "$arn" >/dev/null
  else
    echo "알림: 역할 $EKS_ADMIN_ROLE 이(가) 없어 현재 자격 증명으로 kubeconfig를 만듭니다 (클러스터 생성자만 접근 가능)"
    aws eks update-kubeconfig --name "$CLUSTER" --region "$REGION" >/dev/null
  fi
}
