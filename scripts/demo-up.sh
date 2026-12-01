#!/usr/bin/env bash
# 시나리오 ① 환경 올리기: terraform apply → cd 배포(마이그레이션·대량 시드·DBM·Agent·앱·평시 트래픽) → 확인.
# 사용 (WSL): bash scripts/demo-up.sh <env_id> [--yes]   약 30~40분. 세션이 끊겨도 살도록 setsid nohup 권장.
set -euo pipefail
# shellcheck source=scripts/lib-demo-env.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib-demo-env.sh"

# 한 계정·리전의 VPC 한도(10개, 다른 팀이 6개 사용) 때문에 동시에 4개까지만 권장한다
MAX_ENVS=4

usage() {
  echo "사용: bash scripts/demo-up.sh <env_id> [--yes]" >&2
  echo "  env_id: 소문자로 시작하는 2~12자의 소문자·숫자 (예: arin)" >&2
  exit 1
}

run_cd() {
  dispatch_and_watch cd.yml "cd $ENV_ID" -f "env_id=$ENV_ID"
}

# 떠 있는 환경을 보여 주고, 내 환경이 아닌 것이 MAX_ENVS개 이상이면 VPC 한도 경고와 함께 확인을 받는다.
check_capacity() {
  local names count=0 name
  bash "$REPO/scripts/demo-list.sh"
  names=$(list_clusters) || fail "클러스터 목록을 조회하지 못했습니다 (자격 증명 확인)"
  for name in $names; do
    [ "$name" = "$CLUSTER" ] || count=$((count + 1))
  done
  if [ "$count" -ge "$MAX_ENVS" ]; then
    echo "경고: 이미 ${count}개 환경이 떠 있습니다. VPC 한도(리전당 10개, 다른 팀 사용분 포함)에 걸려 apply가 실패할 수 있습니다."
    confirm "계속할까요?"
  fi
}

verify() {
  local ready host
  ready=$(kubectl get nodes --no-headers | grep -c ' Ready ' || true)
  [ "$ready" -ge 3 ] || fail "Ready 노드가 ${ready}대 (3대 필요)"
  kubectl -n kube-system rollout status deployment/metrics-server --timeout=60s
  kubectl -n "$NS" get hpa backend-api
  kubectl -n "$NS" rollout status deployment/traffic-api --timeout=120s
  kubectl -n "$NS" rollout status deployment/traffic-browser --timeout=300s
  host=""
  for _ in $(seq 1 30); do
    host=$(kubectl -n "$NS" get ingress ringdog -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || true)
    [ -n "$host" ] && break
    sleep 10
  done
  [ -n "$host" ] || fail "ALB 주소가 없습니다"
  echo "준비 완료: http://${host}"
}

main() {
  [ $# -ge 1 ] || usage
  [ $# -le 2 ] || usage
  set_env_id "$1"
  # shellcheck disable=SC2034  # confirm()이 lib에서 읽는다
  YES="${2:-}"
  cd "$REPO"
  require_tools
  print_env_banner
  check_capacity
  sync_tf
  terraform -chdir="$TF_DIR" plan -input=false -var "env_id=$ENV_ID" -out=tfplan.out
  confirm "위 계획대로 환경 ${ENV_ID}(${CLUSTER})를 만들까요? (EKS·RDS·MSK·OpenSearch 비용 발생)"
  terraform -chdir="$TF_DIR" apply -input=false tfplan.out
  update_kubeconfig
  run_cd
  verify
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
