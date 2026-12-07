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
echo "$p" | grep -q '"deploy_tool:demo-deploy"' || fail "event deploy_tool tag"
echo "$p" | grep -q '"source:' && fail "source: is reserved in event search; use deploy_tool:"
echo "$p" | grep -q '"service:ringdog-backend-api"' || fail "event service tag"
# 2026-12-07 실측: source_type_name "github"인 이벤트는 202로 받고도 저장되지 않는다(조회·Event Explorer 모두 없음)
echo "$p" | grep -q 'source_type_name' && fail "source_type_name drops the event; omit it"
command -v node >/dev/null && { echo "$p" | node -e 'JSON.parse(require("fs").readFileSync(0,"utf8"))' || fail "event payload is valid JSON"; }
# parse_revisions: 줄마다 "<revision> <image>" (kubectl get rs 출력 가공본)에서 최신 두 개
out=$(printf '3 r/ringdog-backend-api:1.1.0\n1 r/ringdog-backend-api:abc\n2 r/ringdog-backend-api:1.0.0\n' | parse_revisions)
[ "$out" = "현재: r/ringdog-backend-api:1.1.0 / 직전: r/ringdog-backend-api:1.0.0" ] || fail "revision report: $out"
out=$(printf '10 r/x:1.1.0\n9 r/x:1.0.0\n' | parse_revisions)
[ "$out" = "현재: r/x:1.1.0 / 직전: r/x:1.0.0" ] || fail "numeric sort of revisions: $out"
out=$(printf '1 r/x:abc\n' | parse_revisions)
[ "$out" = "현재: r/x:abc / 직전: 없음" ] || fail "single revision: $out"
# image_exists: describe-images 사용(buildx provenance로 태그가 OCI index여도 찾음), 없음/AWS 오류 구분
aws() { echo "$*" >"$TMPDIR_T/aws-args"; echo '{"imageDetails":[{}]}'; }
TMPDIR_T=$(mktemp -d)
[ "$(image_exists 1.0.0)" = 1 ] || fail "existing image -> 1"
grep -q '^ecr describe-images ' "$TMPDIR_T/aws-args" || fail "uses describe-images: $(cat "$TMPDIR_T/aws-args")"
aws() { echo "An error occurred (ImageNotFoundException) when calling the DescribeImages operation" >&2; return 254; }
[ "$(image_exists 1.0.0)" = 0 ] || fail "missing image -> 0"
aws() { echo "An error occurred (AccessDeniedException) when calling the DescribeImages operation" >&2; return 254; }
( image_exists 1.0.0 >/dev/null 2>&1 ) && fail "other AWS errors must fail, not report missing"
rm -rf "$TMPDIR_T"; unset -f aws
# 대시보드 배포 마커는 이벤트 태그 deploy_tool:demo-deploy로 찾는다 (source:는 예약 속성)
DASH="$DIR/../../datadog/dashboards/demo-bad-deploy.json"
grep -q "source:demo-deploy" "$DASH" && fail "dashboard still queries reserved source:"
grep -qF '"q": "deploy_tool:demo-deploy $env"' "$DASH" || fail "dashboard event overlay uses deploy_tool"
echo "ALL PASS"
