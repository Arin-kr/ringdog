#!/usr/bin/env bash
# 시나리오 ① 시연 조작: GitHub Actions의 demo-control.yml을 내 환경(env_id)에 대해 실행하고 끝까지 지켜본다.
# 사용 (WSL): bash scripts/demo-control.sh <env_id> <action> [target]
#   action: inject | mitigate | fix-index | reset | seed | start | spike | coupon | stop
#   target: widget | session (mitigate에서만, 생략하면 widget)
set -euo pipefail
# shellcheck source=scripts/lib-demo-env.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib-demo-env.sh"

ACTIONS="inject mitigate fix-index reset seed start spike coupon stop"

usage() {
  echo "사용: bash scripts/demo-control.sh <env_id> <action> [target]" >&2
  echo "  action: ${ACTIONS// / | }" >&2
  echo "  target: widget | session (mitigate에서만)" >&2
  exit 1
}

main() {
  [ $# -ge 2 ] || usage
  [ $# -le 3 ] || usage
  set_env_id "$1"
  local action="$2" target="${3:-}" a found=""
  for a in $ACTIONS; do [ "$a" = "$action" ] && found=1; done
  [ -n "$found" ] || fail "알 수 없는 action: $action (사용 가능: ${ACTIONS// /, })"
  if [ -n "$target" ]; then
    [ "$action" = mitigate ] || fail "target은 mitigate에서만 쓸 수 있습니다"
    case "$target" in widget | session) ;; *) fail "target은 widget 또는 session이어야 합니다: $target" ;; esac
  fi
  require_tools
  local args=(-f "env_id=$ENV_ID" -f "action=$action")
  [ -n "$target" ] && args+=(-f "target=$target")
  dispatch_and_watch demo-control.yml "demo-control $ENV_ID $action" "${args[@]}"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
