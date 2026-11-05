#!/usr/bin/env bash
# 떠 있는 데모 환경(EKS ringdog-*) 목록: 이름, 소유자(Owner 태그), 생성 시각, 상태.
# 사용 (WSL): bash scripts/demo-list.sh
set -euo pipefail
# shellcheck source=scripts/lib-demo-env.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib-demo-env.sh"

main() {
  local names name owner created status
  names=$(list_clusters) || fail "클러스터 목록을 조회하지 못했습니다 (자격 증명 확인)"
  if [ -z "$names" ]; then
    echo "떠 있는 데모 환경이 없습니다"
    return 0
  fi
  printf '%-22s %-20s %-30s %s\n' 환경 소유자 생성시각 상태
  for name in $names; do
    read -r owner created status < <(aws eks describe-cluster --name "$name" --region "$REGION" \
      --query "cluster.[tags.Owner || '-', createdAt, status]" --output text) || fail "$name 조회에 실패했습니다"
    printf '%-22s %-20s %-30s %s\n' "$name" "$owner" "$created" "$status"
  done
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
