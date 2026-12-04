#!/usr/bin/env bash
# 시나리오 ② backend-api 버전 교체. .github/workflows/demo-deploy.yml·demo-build.yml이 실행한다.
# 사용: demo-deploy.sh deploy <1.0.0|1.1.0>   — ECR 이미지 확인 → helm으로 backend-api만 교체 → rollout 대기 → 현재·직전 revision 출력
#       demo-deploy.sh image-exists <version> — ECR에 태그가 있으면 1, 없으면 0 출력 (demo-build가 씀)
# 1.0.0 = main 빌드(정상), 1.1.0 = demo/bad-deploy 빌드(문제 버전). 리셋·예비 롤백도 deploy 1.0.0.
# Bits 롤백은 Kubernetes "직전 revision"으로 돌아간다 → 시연 직전에 deploy 1.0.0을 해 두고 그 뒤로 backend-api를 재시작하지 않는다.
set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# helm_set, NS, CHART 재사용 (demo-control.sh는 source만으로는 main을 실행하지 않는다)
# shellcheck source=demo-control.sh
source "$DEPLOY_DIR/demo-control.sh"

ECR_REPO="ringdog-backend-api"

# valid_version <v> — 허용 목록(1.0.0, 1.1.0)만 0
valid_version() {
  case "${1-}" in
    1.0.0 | 1.1.0) return 0 ;;
    *) return 1 ;;
  esac
}

# source_ref <v> → 빌드할 git ref (고정 매핑: 잘못된 조합을 만들 수 없게)
source_ref() {
  case "$1" in
    1.0.0) echo main ;;
    1.1.0) echo demo/bad-deploy ;;
    *) return 1 ;;
  esac
}

# check_image_args <v> → aws ecr describe-images 인자 (한 줄에 하나)
check_image_args() {
  printf '%s\n' --repository-name "$ECR_REPO" --image-ids "imageTag=$1"
}

# build_decision <exists:0|1> <force:true|false> → build | skip
build_decision() {
  if [ "$1" = 1 ] && [ "$2" != true ]; then echo skip; else echo build; fi
}

# deploy_args <v> → helm --set 인자
deploy_args() {
  echo "--set=backendApi.imageTag=$1"
  echo "--set=backendApi.version=$1"
}

# event_payload <v> <dd_env> <actor> → Datadog 이벤트 JSON (배포 마커)
event_payload() {
  local v="$1" env="$2" actor="$3"
  cat <<EOF
{"title": "ringdog-backend-api ${v} 배포 (demo-deploy)", "text": "demo-deploy by ${actor} — ${env} backend-api version ${v}", "tags": ["project:ringdog", "env:${env}", "service:ringdog-backend-api", "version:${v}", "deploy_tool:demo-deploy"], "alert_type": "info", "source_type_name": "github"}
EOF
}

# parse_revisions — stdin 줄마다 "<revision> <image>" → "현재: <img> / 직전: <img|없음>"
parse_revisions() {
  local lines cur prev
  lines=$(sort -k1,1nr)
  cur=$(sed -n 1p <<<"$lines" | cut -d' ' -f2)
  prev=$(sed -n 2p <<<"$lines" | cut -d' ' -f2)
  echo "현재: ${cur} / 직전: ${prev:-없음}"
}

# revision_report — backend-api ReplicaSet들의 revision과 이미지로 현재·직전 출력
revision_report() {
  kubectl -n "$NS" get rs -l app=backend-api \
    -o jsonpath='{range .items[*]}{.metadata.annotations.deployment\.kubernetes\.io/revision}{" "}{.spec.template.spec.containers[0].image}{"\n"}{end}' |
    grep . | parse_revisions
}

# image_exists <v> → 1 | 0 (그 밖의 AWS 오류는 실패로 끝냄)
# describe-images를 쓴다: batch-get-image는 buildx provenance로 OCI index가 된 태그를 못 찾는다.
image_exists() {
  local -a args
  mapfile -t args < <(check_image_args "$1")
  local err
  if err=$(aws ecr describe-images "${args[@]}" 2>&1 >/dev/null); then
    echo 1
  elif grep -q ImageNotFoundException <<<"$err"; then
    echo 0
  else
    echo "::error::ECR 조회 실패: $err" >&2
    return 1
  fi
}

deploy_main() {
  local v="${1-}"
  valid_version "$v" || { echo "::error::version은 1.0.0 또는 1.1.0이어야 합니다: '$v'" >&2; exit 1; }
  local exists
  exists=$(image_exists "$v")
  if [ "$exists" != 1 ]; then
    echo "::error::${ECR_REPO}:${v} 이미지가 ECR에 없습니다. demo-build를 먼저 실행하세요." >&2
    exit 1
  fi
  local -a args
  mapfile -t args < <(deploy_args "$v")
  helm_set "${args[@]}"
  kubectl -n "$NS" rollout status deployment/backend-api --timeout=180s
  echo "backend-api ${v} 배포 완료. $(revision_report)"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  case "${1-}" in
    deploy) deploy_main "${2-}" ;;
    image-exists) image_exists "${2:?version required}" ;;
    *) echo "사용: demo-deploy.sh deploy <1.0.0|1.1.0> | image-exists <version>" >&2; exit 1 ;;
  esac
fi
