#!/usr/bin/env bash
# deploy/demo 렌더링 테스트. 사용: bash deploy/demo/tests/render-test.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck source=../demo-control.sh
source "$DIR/demo-control.sh"
fail() { echo "FAIL: $*"; exit 1; }

export DD_ENV=demo-arin
out=$(render_batch_job fault reg.example/ringdog-backend-api:abc123)
echo "$out" | grep -qx '  name: inventory-batch' || fail "fault job name must be exactly inventory-batch"
echo "$out" | grep -q 'backoffLimit: 0' || fail "no retry after session kill"
echo "$out" | grep -q 'activeDeadlineSeconds: 2580' || fail "fault deadline = 180s delay + 40min"
echo "$out" | grep -q 'sleep 180 ' || fail "fault starts 3 min after inject"
echo "$out" | grep -q 'value: "fault"' || fail "BATCH_MODE fault"
echo "$out" | grep -q 'batch-mode: fault' || fail "batch-mode label fault"
echo "$out" | grep -q 'application_name=inventory-batch' || fail "application_name"
echo "$out" | grep -q 'tags.datadoghq.com/version: "abc123"' || fail "UST version from image tag"
echo "$out" | grep -q 'image: reg.example/ringdog-backend-api:abc123' || fail "image"

out=$(render_batch_job safe reg.example/ringdog-backend-api:abc123)
echo "$out" | grep -qx '  name: inventory-batch-safe' || fail "safe job name"
echo "$out" | grep -q 'batch-mode: safe' || fail "batch-mode label safe"
echo "$out" | grep -q 'activeDeadlineSeconds: 600' || fail "safe deadline"
echo "$out" | grep -q 'sleep 0 ' || fail "safe starts immediately"
echo "$out" | grep -q '__' && fail "unreplaced placeholder"
echo "$out" | grep -q 'terminationGracePeriodSeconds: 5' || fail "fast pod deletion (sh PID 1 ignores SIGTERM)"

# helm 인자 조합 (실제 helm 실행 없이 함수 출력만 검사)
targs=$(traffic_args spike http://alb.example)
echo "$targs" | grep -q 'trafficGen.apiRatePerMin=240' || fail "spike rate"
echo "$targs" | grep -q 'trafficGen.checkoutRatio=0.25' || fail "spike checkout ratio"
echo "$targs" | grep -q 'trafficGen.trendingRatio=0.35' || fail "spike trending ratio"
echo "$targs" | grep -q 'trafficGen.ordersRatio=0.1' || fail "spike orders ratio"
targs=$(traffic_args normal http://alb.example)
echo "$targs" | grep -q 'trafficGen.apiRatePerMin=30' || fail "normal rate"
echo "$targs" | grep -q 'trafficGen.trendingRatio=1' || fail "normal trending ratio"
echo "$targs" | grep -q 'trafficGen.ordersRatio=1' || fail "normal orders ratio"
echo "$targs" | grep -q 'trafficGen.targetUrl=http://alb.example' || fail "target url"
traffic_args coupon http://alb.example | grep -qx -- '--set=trafficGen.couponRatio=0.5' || fail "coupon profile ratio"
traffic_args coupon http://alb.example | grep -qx -- '--set=trafficGen.apiRatePerMin=30' || fail "coupon profile uses normal rate"
traffic_args normal http://alb.example | grep -qx -- '--set=trafficGen.couponRatio=0' || fail "normal resets coupon"
traffic_args spike http://alb.example | grep -qx -- '--set=trafficGen.couponRatio=0' || fail "spike resets coupon"
grep -q "pg_terminate_backend" "$DIR/sql/terminate-batch-blockers.sql" || fail "kill sql"
grep -q "application_name = 'inventory-batch'" "$DIR/sql/terminate-batch-blockers.sql" || fail "kill only the batch"
grep -q "to_regclass('public.demo_price_backup')" "$DIR/sql/reset.sql" || fail "reset guard for fresh env"
grep -q 'ORDER BY p.created_at DESC, p.id COLLATE "C"' "$DIR/sql/reset.sql" || fail "reset locks in checkout lock order"
grep -qi "create index concurrently" "$DIR/sql/apply-index.sql" && fail "fix-index must not use CONCURRENTLY (hangs behind the batch transaction)"
grep -q "orders_created_at_idx" "$DIR/sql/apply-index.sql" || fail "fix-index creates the same index reset drops"
grep -q "orders_created_at_idx" "$DIR/sql/reset.sql" || fail "reset drops fix-index index"

# 이미지 가드: 다이제스트(@sha256:...)는 version 라벨이 될 수 없으므로 거부
check_batch_image reg.example/ringdog-backend-api:abc123 >/dev/null || fail "tag image accepted"
( check_batch_image reg.example/ringdog-backend-api@sha256:deadbeef >/dev/null 2>&1 ) && fail "digest image must be rejected"
( check_batch_image reg.example/ringdog-backend-api >/dev/null 2>&1 ) && fail "untagged image must be rejected"
( check_batch_image reg.example:5000/ringdog-backend-api >/dev/null 2>&1 ) && fail "registry port is not a tag"
# fault/safe Job 삭제는 서로를 건드리지 않는다 (이름이 정확히 지정됨)
[ "$(batch_job_name fault)" = "inventory-batch" ] || fail "fault job name helper"
[ "$(batch_job_name safe)" = "inventory-batch-safe" ] || fail "safe job name helper"

# ALB 주소가 없으면 helm을 아예 실행하지 않는다 (빈 targetUrl로 트래픽이 조용히 꺼지는 것 방지).
# kubectl/helm은 가짜 함수, 별도 bash에서 set -e 그대로 실행한다.
run_stubbed() {
  local host="$1"
  shift
  bash -c 'source "$1"; STUB_HOST="$2"; shift 2
    kubectl() { echo "$STUB_HOST"; }
    helm() { echo "HELM $*"; }
    "$@"' _ "$DIR/demo-control.sh" "$host" "$@" 2>&1
}
rc=0; out=$(run_stubbed "" helm_traffic normal) || rc=$?
[ "$rc" -ne 0 ] || fail "helm_traffic must fail without ALB url"
echo "$out" | grep -q '^HELM' && fail "helm must not run without ALB url"
out=$(run_stubbed alb.example helm_traffic spike --set=featureFlags.trendingWidget=true)
echo "$out" | grep -q 'trafficGen.targetUrl=http://alb.example' || fail "helm gets ALB url"
echo "$out" | grep -q 'trafficGen.apiRatePerMin=240' || fail "helm gets spike profile"
echo "$out" | grep -q 'featureFlags.trendingWidget=true' || fail "extra helm args passed through"


# env 하드코딩 제거: Helm 차트·Agent 값에 ringdog-demo / env:demo 태그가 남으면 안 된다.
# (차트 로컬 기본값 `env: demo` YAML 키는 대상이 아니다. 태그 문자열 `env:demo"`만 본다.)
ROOT="$(cd "$DIR/../.." && pwd)"
if grep -rn --exclude-dir=tests 'ringdog-demo\|env:demo"' "$ROOT/deploy/helm/charts/ringdog/templates" "$ROOT/deploy/helm/datadog-agent" >/dev/null; then
  fail "env 하드코딩 남음"
fi
# kafka_cluster_name 태그는 --set datadog.kafkaClusterName 값에서 와야 한다 (helm 없으면 건너뜀)
if command -v helm >/dev/null 2>&1; then
  # pipefail + grep -q 의 SIGPIPE를 피하려고 출력을 변수로 받는다.
  rendered=$(helm template ringdog "$ROOT/deploy/helm/charts/ringdog" --set datadog.kafkaClusterName=ringdog-x     --set image.registry=reg.example --set secrets.databaseUrl=x --set secrets.jwtSecret=x 2>&1) || fail "helm template 실패: $rendered"
  echo "$rendered" | grep -q 'kafka_cluster_name:ringdog-x' || fail "kafka_cluster_name이 values에서 오지 않음"
else
  echo "SKIP: helm 없음, helm template 검사 건너뜀"
fi

# 배치 Job의 Datadog env는 DD_ENV 환경변수에서 온다 (하드코딩 demo 금지)
out=$(render_batch_job fault reg.example/ringdog-backend-api:abc123)
[ "$(echo "$out" | grep -c 'tags.datadoghq.com/env: "demo-arin"')" -eq 2 ] || fail "UST env 라벨 2곳이 DD_ENV여야 함"
echo "$out" | grep -A1 'name: DD_ENV' | grep -q 'value: "demo-arin"' || fail "DD_ENV 컨테이너 env가 DD_ENV여야 함"
echo "$out" | grep -q '__' && fail "unreplaced placeholder (DD_ENV)"
( unset DD_ENV; render_batch_job fault reg.example/ringdog-backend-api:abc123 >/dev/null 2>&1 ) && fail "DD_ENV 비면 렌더 실패해야 함"

# 시연 PR 정리는 자기 env_id 접두어만 닫는다
[ "$(demo_pr_prefix arin)" = "demo/fix-index-arin-" ] || fail "demo_pr_prefix"
calls=$(bash -c 'source "$1"; export GH_TOKEN=x ENV_ID=arin
  gh() {
    if [ "$1 $2" = "pr list" ]; then
      printf "1 demo/fix-index-arin-1
2 demo/fix-index-minsu-1
3 demo/fix-index-arin2-1
"
    else echo "gh $*"; fi
  }
  close_demo_prs' _ "$DIR/demo-control.sh" 2>&1) || fail "close_demo_prs 실패: $calls"
[ "$(echo "$calls" | grep -c '^gh pr close')" -eq 1 ] || fail "arin PR 1건만 닫아야 함: $calls"
echo "$calls" | grep -q '^gh pr close 1 ' || fail "닫는 PR은 #1"
rc=0; out=$(bash -c 'source "$1"; export GH_TOKEN=x; unset ENV_ID; gh() { echo "gh $*"; }; close_demo_prs' _ "$DIR/demo-control.sh" 2>&1) || rc=$?
[ "$rc" -ne 0 ] || fail "ENV_ID 없으면 PR 정리 실패해야 함"
echo "$out" | grep -q '^gh pr close' && fail "ENV_ID 없으면 아무것도 닫으면 안 됨"

# 워크플로 정적 검사 (저장소 리터럴 mzc-isv-group/ringdog-demo와 ringdog-demo-eks-admin은 제외)
WF="$ROOT/.github/workflows"
if grep -hE 'ringdog-demo|ringdog-products|env:demo"' "$WF"/*.yml | sed -e 's|mzc-isv-group/ringdog-demo||g' -e 's|ringdog-demo-eks-admin||g' | grep -qE 'ringdog-demo|ringdog-products|env:demo"'; then
  fail "워크플로에 환경 하드코딩 남음"
fi
grep -qE '^  push:' "$WF/cd.yml" && fail "cd.yml에 push 트리거 있음"
grep -q ':latest' "$WF/cd.yml" && fail "cd.yml에 latest 태그"
for w in cd demo-control; do
  grep -q 'env_id:' "$WF/$w.yml" || fail "$w.yml에 env_id 입력 없음"
  grep -q '^run-name:.*inputs.env_id' "$WF/$w.yml" || fail "$w.yml run-name에 env_id 없음"
  grep -qF -e '-${{ inputs.env_id }}' "$WF/$w.yml" || fail "$w.yml concurrency에 env_id 없음"
done
grep -qxF 'run-name: cd ${{ inputs.env_id }}' "$WF/cd.yml" || fail "cd run-name 계약"
grep -qxF 'run-name: demo-control ${{ inputs.env_id }} ${{ inputs.action }}' "$WF/demo-control.yml" || fail "demo-control run-name 계약"
grep -q "github.repository == 'mzc-isv-group/ringdog-demo'" "$WF/env-report.yml" || fail "env-report 저장소 가드"

# env_id 'demo'는 예약어 (옛 state key envs/demo/ · ringdog-demo* 팀 이름과 충돌): 세 검증기 모두 거부해야 한다
for w in cd demo-control; do
  grep -qE '"\$ENV_ID" *== *demo|\$ENV_ID" = demo' "$WF/$w.yml" || fail "$w.yml validate에 demo 예약어 거부 없음"
done
grep -q 'var.env_id != "demo"' "$ROOT/infra/terraform/envs/demo/variables.tf" || fail "envs/demo/variables.tf에 demo 예약어 검증 없음"
# run 블록 안에서는 ${{ env.EKS_CLUSTER_NAME }} 대신 셸 변수를 쓴다 (expression 주입 방어)
for w in cd demo-control; do
  grep -q '\${{ env.EKS_CLUSTER_NAME }}' "$WF/$w.yml" && fail "$w.yml에 \${{ env.EKS_CLUSTER_NAME }} 남음 (\$EKS_CLUSTER_NAME 사용)"
done
grep -q 'limit 100' "$DIR/demo-control.sh" || fail "gh pr list에 --limit 100 없음"

echo "ALL PASS"
