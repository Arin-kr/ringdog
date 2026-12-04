#!/usr/bin/env bash
# 시나리오 ② 버전 교체: GitHub Actions의 demo-deploy.yml을 내 환경(env_id)에 대해 실행하고 끝까지 지켜본다.
# 사용 (WSL): bash scripts/demo-deploy.sh <env_id> <1.0.0|1.1.0>
#   1.0.0 = 정상(시연 직전·리셋·예비 롤백), 1.1.0 = 문제 버전
set -euo pipefail
# shellcheck source=scripts/lib-demo-env.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib-demo-env.sh"
# valid_version (버전 허용 목록은 한 곳에만 둔다)
# shellcheck source=deploy/demo/demo-deploy.sh
source "$(dirname "${BASH_SOURCE[0]}")/../deploy/demo/demo-deploy.sh"

usage() {
  echo "사용: bash scripts/demo-deploy.sh <env_id> <1.0.0|1.1.0>" >&2
  exit 1
}

main() {
  [ $# -eq 2 ] || usage
  set_env_id "$1"
  local version="$2"
  valid_version "$version" || fail "version은 1.0.0 또는 1.1.0이어야 합니다: $version"
  require_tools
  dispatch_and_watch demo-deploy.yml "demo-deploy $ENV_ID $version" -f "env_id=$ENV_ID" -f "version=$version"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
