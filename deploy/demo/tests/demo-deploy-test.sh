#!/usr/bin/env bash
# deploy/demo/demo-deploy.sh 함수 테스트. 사용: bash deploy/demo/tests/demo-deploy-test.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=../demo-deploy.sh
source "$DIR/demo-deploy.sh"
fail() { echo "FAIL: $*"; exit 1; }

valid_version 1.0.0 && valid_version 1.1.0 || fail "allowed versions"
valid_version 1.2.0 && fail "1.2.0 must be rejected"
valid_version "" && fail "empty version must be rejected"
valid_version "1.0.0 " && fail "trailing space must be rejected"
[ "$(source_ref 1.0.0)" = main ] || fail "1.0.0 -> main"
[ "$(source_ref 1.1.0)" = demo/bad-deploy ] || fail "1.1.0 -> demo/bad-deploy"
check_image_args 1.1.0 | grep -q 'imageTag=1.1.0' || fail "ecr check uses tag"
check_image_args 1.1.0 | grep -qx 'ringdog-backend-api' || fail "ecr check uses backend-api repo"
[ "$(build_decision 0 false)" = build ] || fail "missing tag builds"
[ "$(build_decision 1 false)" = skip ] || fail "existing tag skipped without force"
[ "$(build_decision 1 true)" = build ] || fail "force rebuilds"
deploy_args 1.1.0 | grep -qx -- '--set=backendApi.imageTag=1.1.0' || fail "imageTag"
deploy_args 1.1.0 | grep -qx -- '--set=backendApi.version=1.1.0' || fail "version"
p=$(event_payload 1.1.0 demo-arin someone)
echo "$p" | grep -q '"env:demo-arin"' || fail "event env tag"
echo "$p" | grep -q '"version:1.1.0"' || fail "event version tag"
echo "$p" | grep -q '"source:demo-deploy"' || fail "event source tag"
echo "$p" | grep -q '"service:ringdog-backend-api"' || fail "event service tag"
command -v node >/dev/null && { echo "$p" | node -e 'JSON.parse(require("fs").readFileSync(0,"utf8"))' || fail "event payload is valid JSON"; }
# parse_revisions: 줄마다 "<revision> <image>" (kubectl get rs 출력 가공본)에서 최신 두 개
out=$(printf '3 r/ringdog-backend-api:1.1.0\n1 r/ringdog-backend-api:abc\n2 r/ringdog-backend-api:1.0.0\n' | parse_revisions)
[ "$out" = "현재: r/ringdog-backend-api:1.1.0 / 직전: r/ringdog-backend-api:1.0.0" ] || fail "revision report: $out"
out=$(printf '10 r/x:1.1.0\n9 r/x:1.0.0\n' | parse_revisions)
[ "$out" = "현재: r/x:1.1.0 / 직전: r/x:1.0.0" ] || fail "numeric sort of revisions: $out"
out=$(printf '1 r/x:abc\n' | parse_revisions)
[ "$out" = "현재: r/x:abc / 직전: 없음" ] || fail "single revision: $out"
echo "ALL PASS"
