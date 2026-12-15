#!/usr/bin/env bash
# lib-demo-env.sh와 entry 스크립트의 단위 테스트. aws/gh/terraform 등은 가짜로 대체하며 실제 호출은 없다.
# shellcheck disable=SC2016  # 단일 따옴표 안의 $LOG는 하위 bash가 확장한다
# 실행 (WSL): bash scripts/tests/lib-demo-env-test.sh
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS="$(cd "$HERE/.." && pwd)"
LOG="$(mktemp)"
STUBS="$(mktemp -d)"
DISPATCHED="$STUBS/dispatched"
trap 'rm -rf "$LOG" "$STUBS"' EXIT
PASS=0
FAILED=0

ok() { PASS=$((PASS + 1)); echo "  ok: $1"; }
ko() { FAILED=$((FAILED + 1)); echo "  FAIL: $1"; }
check() { # check <설명> <명령...> — 명령이 0으로 끝나야 통과
  local d=$1; shift
  if "$@"; then ok "$d"; else ko "$d"; fi
}
calls() { wc -l <"$LOG" | tr -d ' '; }
logged() { grep -q -- "$1" "$LOG"; }

# 가짜 명령: 호출 인자를 LOG에 기록한다.
AWS_DESCRIBE_ERR=""
aws() {
  echo "aws $*" >>"$LOG"
  case "$*" in
    *"elbv2 describe-"*)
      if [ -n "${AWS_DESCRIBE_ERR:-}" ]; then echo "$AWS_DESCRIBE_ERR" >&2; return 255; fi ;;
    *resourcegroupstaggingapi*)
      if [[ "$*" == *"Values=ringdog-minsu"* ]]; then
        echo "arn:aws:elasticloadbalancing:r:0:loadbalancer/app/k8s-minsu-abc/111 arn:aws:elasticloadbalancing:r:0:targetgroup/k8s-minsu-tg/222"
      fi ;;
  esac
  return 0
}
gh() {
  echo "gh $*" >>"$LOG"
  if [ "$1 $2" = "workflow run" ]; then
    touch "$DISPATCHED"
  elif [ "$1 $2" = "run list" ]; then
    # --jq ".[] | select(.displayTitle==\"<제목>\") | .databaseId" 를 흉내: 제목이 같은 id만 출력한다.
    # 디스패치 전에는 FAKE_BEFORE, 후에는 FAKE_AFTER("id|제목" 줄들)를 본다.
    local t src="$FAKE_BEFORE"
    [ -e "$DISPATCHED" ] && src="$FAKE_AFTER"
    [[ "$*" == *"--jq"* ]] || { echo "gh run list는 --jq를 써야 한다" >&2; return 1; }
    t=$(sed -n 's/.*displayTitle=="\([^"]*\)".*/\1/p' <<<"$*")
    awk -F'|' -v t="$t" '$2==t {print $1}' <<<"$src"
  elif [ "$1 $2" = "run view" ]; then
    echo "https://example.invalid/run"
  fi
  return 0
}
terraform() { echo "terraform $*" >>"$LOG"; }
kubectl() { echo "kubectl $*" >>"$LOG"; }
helm() { echo "helm $*" >>"$LOG"; }
rsync() { echo "rsync $*" >>"$LOG"; }
export -f aws gh terraform kubectl helm rsync
export LOG DISPATCHED
export DISPATCH_POLL_SLEEP=0

# shellcheck source=scripts/lib-demo-env.sh
source "$SCRIPTS/lib-demo-env.sh"

echo "== set_env_id"
( set_env_id arin; [ "$ENV_ID" = arin ] && [ "$CLUSTER" = ringdog-arin ] && [ "$RDS_ID" = ringdog-arin ] \
  && [ "$DD_ENV" = demo-arin ] && [ "$WORK" = "$HOME/tf-work-ringdog/arin" ] \
  && [ "$TF_DIR" = "$WORK/infra/terraform/envs/demo" ] )
check "set_env_id arin 변수" test $? -eq 0

: >"$LOG"
for bad in "" Arin a abcdefghijklm ar-in 1abc; do
  (set_env_id "$bad") >/dev/null 2>&1
  check "set_env_id '$bad' 실패" test $? -ne 0
done
check "잘못된 id에서 aws/gh 호출 0건" test "$(calls)" -eq 0
(set_env_id abcdefghijkl) >/dev/null 2>&1
check "12자 id 허용" test $? -eq 0

echo "== entry 스크립트 인자 없이 실행"
for s in demo-up demo-down demo-control; do
  for c in aws gh terraform kubectl helm rsync; do
    printf '#!/usr/bin/env bash\necho "%s $*" >>"$LOG"\n' "$c" >"$STUBS/$c"
    chmod +x "$STUBS/$c"
  done
  : >"$LOG"
  out=$(PATH="$STUBS:$PATH" bash "$SCRIPTS/$s.sh" 2>&1); rc=$?
  check "$s 인자 없음 종료코드 1" test "$rc" -eq 1
  check "$s 사용법 출력" grep -q "사용" <<<"$out"
  check "$s 호출 0건" test "$(calls)" -eq 0
done
for s in demo-up demo-down; do
  : >"$LOG"
  out=$(PATH="$STUBS:$PATH" bash "$SCRIPTS/$s.sh" Arin --yes 2>&1); rc=$?
  check "$s 잘못된 id(Arin) 실패" test "$rc" -ne 0
  check "$s 잘못된 id에서 aws/gh/terraform 호출 0건" test "$(calls)" -eq 0
done
: >"$LOG"
out=$(PATH="$STUBS:$PATH" bash "$SCRIPTS/demo-control.sh" arin bogus 2>&1); rc=$?
check "demo-control 잘못된 action 실패" test "$rc" -ne 0
check "잘못된 action에서 gh 호출 0건" test "$(calls)" -eq 0
out=$(PATH="$STUBS:$PATH" bash "$SCRIPTS/demo-control.sh" arin inject widget 2>&1); rc=$?
check "inject에 target 거부" test "$rc" -ne 0
out=$(PATH="$STUBS:$PATH" bash "$SCRIPTS/demo-control.sh" arin mitigate foo 2>&1); rc=$?
check "mitigate 잘못된 target 거부" test "$rc" -ne 0
check "거부된 입력에서 호출 0건" test "$(calls)" -eq 0

echo "== dispatch_and_watch"
# 시계와 무관해야 하므로 createdAt은 쓰지 않는다. 디스패치 전에 같은 제목(cd arin) run 1, 5가 이미 있다.
export FAKE_BEFORE=$'5|cd arin\n1|cd arin\n2|cd minsu'
export FAKE_AFTER=$'7|cd minsu\n6|cd arin\n5|cd arin\n1|cd arin\n2|cd minsu'
rm -f "$DISPATCHED"; : >"$LOG"
( dispatch_and_watch cd.yml "cd arin" -f env_id=arin ) >/dev/null 2>&1
check "dispatch 성공 종료" test $? -eq 0
check "gh workflow run --ref main + 입력" logged "gh workflow run cd.yml --ref main -f env_id=arin"
check "새 run 6을 watch" logged "gh run watch 6 "
check "기존 run 5(같은 제목)·다른 env run 7은 watch 안 함" bash -c '! grep -qE "gh run watch (5|1|7|2) " "$LOG"'
# 새 run이 안 보이면(기존 5뿐) 실패해야 한다
export FAKE_AFTER=$'5|cd arin\n1|cd arin'
rm -f "$DISPATCHED"; : >"$LOG"
( DISPATCH_TRIES=2 dispatch_and_watch cd.yml "cd arin" ) >/dev/null 2>&1
check "새 run 없으면 실패" test $? -ne 0
check "실패 시 watch 안 함" bash -c '! grep -q "gh run watch" "$LOG"'
# 같은 제목 run이 처음 없으면 기준선 0
export FAKE_BEFORE="" FAKE_AFTER=$'3|cd arin'
rm -f "$DISPATCHED"; : >"$LOG"
( dispatch_and_watch cd.yml "cd arin" ) >/dev/null 2>&1
check "기존 run이 없으면 기준선 0, run 3 watch" logged "gh run watch 3 "
# 로컬 시계가 크게 어긋나도 결과가 같다
export FAKE_BEFORE=$'5|cd arin' FAKE_AFTER=$'6|cd arin\n5|cd arin'
rm -f "$DISPATCHED"; : >"$LOG"
# shellcheck disable=SC2317  # dispatch_and_watch가 간접 호출
( date() { echo "1999-01-01T00:00:00Z"; }; dispatch_and_watch cd.yml "cd arin" ) >/dev/null 2>&1
check "시계 어긋남과 무관하게 run 6 watch" logged "gh run watch 6 "

echo "== lb_leftovers"
CLUSTER=ringdog-arin
: >"$LOG"
res=$(lb_leftovers)
check "arin: 빈 문자열" test -z "$res"
check "tag 필터 elbv2.k8s.aws/cluster" logged "elbv2.k8s.aws/cluster"
check "tag 필터 값 ringdog-arin" logged "get-resources.*Values=ringdog-arin"
check "ec2 SG 필터 값 ringdog-arin" logged "describe-security-groups.*Values=ringdog-arin"
CLUSTER=ringdog-minsu
res=$(lb_leftovers)
check "minsu: 남은 리소스 이름 출력" test "$res" = "k8s-minsu-abc k8s-minsu-tg"
AWS_DESCRIBE_ERR="An error occurred (LoadBalancerNotFound) / (TargetGroupNotFound)"
res=$(lb_leftovers)
check "describe가 NotFound면 삭제된 것으로 보고 빈 문자열" test -z "$res"
AWS_DESCRIBE_ERR="An error occurred (AccessDenied) when calling DescribeLoadBalancers"
lb_leftovers >/dev/null 2>&1
check "describe가 AccessDenied면 return 1" test $? -eq 1
AWS_DESCRIBE_ERR="An error occurred (Throttling) Rate exceeded"
lb_leftovers >/dev/null 2>&1
check "describe가 throttling이면 return 1" test $? -eq 1
AWS_DESCRIBE_ERR=""
aws() { echo "aws $*" >>"$LOG"; return 1; }
lb_leftovers >/dev/null 2>&1
check "aws 실패는 return 1" test $? -eq 1


echo "== 예약어 demo"
: >"$LOG"
(set_env_id demo) >/dev/null 2>&1
check "set_env_id demo 거부(예약어)" test $? -ne 0
(set_env_id demo1) >/dev/null 2>&1
check "demo1은 허용" test $? -eq 0
for s in demo-up demo-down demo-control; do
  out=$(PATH="$STUBS:$PATH" bash "$SCRIPTS/$s.sh" demo --yes 2>&1); rc=$?
  check "$s demo 거부" test "$rc" -ne 0
done
check "예약어 거부 시 호출 0건" test "$(calls)" -eq 0

echo "== env별 kubeconfig"
FAKE_HOME_KUBE="$STUBS/home-kube-config"
unset -f aws
aws() {
  echo "aws KUBECONFIG=${KUBECONFIG:-} $*" >>"$LOG"
  case "$*" in
    *"iam get-role"*) echo "arn:aws:iam::0:role/x" ;;
    *"eks describe-cluster"*) echo "arin" ;;
  esac
  return 0
}
( set_env_id arin; : >"$LOG"; update_kubeconfig )
check "KUBECONFIG가 env별 파일($HOME/tf-work-ringdog/arin/kubeconfig)" logged "aws KUBECONFIG=$HOME/tf-work-ringdog/arin/kubeconfig eks update-kubeconfig"
check "--kubeconfig 인자도 per-env 경로" logged "update-kubeconfig .*--kubeconfig $HOME/tf-work-ringdog/arin/kubeconfig"
check "전역 ~/.kube/config를 가리키지 않음" bash -c '! grep -q "\.kube/config" "$LOG"'
( set_env_id minsu; [ "$KUBECONFIG" = "$HOME/tf-work-ringdog/minsu/kubeconfig" ] )
check "env마다 다른 KUBECONFIG" test $? -eq 0

echo "== 환경 ID 출력"
out=$( set_env_id arin; print_env_banner )
check "환경 ID: arin 출력" grep -q "^환경 ID: arin$" <<<"$out"
check "Owner 태그 출력" grep -q "Owner.*arin" <<<"$out"
check "Owner 조회는 읽기 전용 describe-cluster" logged "eks describe-cluster --name ringdog-arin"
for s in demo-up demo-down; do
  check "$s가 확인 질문 전에 print_env_banner 호출" bash -c '
    f="$1/$2.sh"; b=$(grep -n "^  print_env_banner" "$f" | head -1 | cut -d: -f1)
    c=$(grep -n "^  confirm \|^  check_capacity" "$f" | head -1 | cut -d: -f1)
    [ -n "$b" ] && [ "$b" -lt "$c" ]' _ "$SCRIPTS" "$s"
done

echo "== sync_tf"
unset -f aws
aws() { echo "aws $*" >>"$LOG"; }
( set_env_id arin; : >"$LOG"; sync_tf )
check "init에 backend key" logged "terraform -chdir=$HOME/tf-work-ringdog/arin/infra/terraform/envs/demo init -input=false -reconfigure -backend-config=key=envs/arin/terraform.tfstate"

echo "== require_tools (GitHub Actions env 워크플로)"
gh() { echo "gh $*" >>"$LOG"; [ "$1 $2" = "auth status" ] && return 1; return 0; }
( unset GITHUB_ACTIONS; require_tools ) >/dev/null 2>&1
check "로컬: gh 로그인 안 됐으면 실패" test $? -ne 0
( GITHUB_ACTIONS=true GH_TOKEN=x require_tools ) >/dev/null 2>&1
check "Actions: GH_TOKEN 있으면 gh auth status 없이 통과" test $? -eq 0
( GITHUB_ACTIONS=true; unset GH_TOKEN; require_tools ) >/dev/null 2>&1
check "Actions: GH_TOKEN 없으면 실패" test $? -ne 0

echo
echo "통과 $PASS, 실패 $FAILED"
[ "$FAILED" -eq 0 ]
