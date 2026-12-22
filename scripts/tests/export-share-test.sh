#!/usr/bin/env bash
# export-share.sh 테스트. 실행 (WSL): bash scripts/tests/export-share-test.sh
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS="$(cd "$HERE/.." && pwd)"
EXPORT="$SCRIPTS/export-share.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
PASS=0; FAILED=0
ok() { PASS=$((PASS + 1)); echo "  ok: $1"; }
ko() { FAILED=$((FAILED + 1)); echo "  FAIL: $1"; }
check() { local d=$1; shift; if "$@"; then ok "$d"; else ko "$d"; fi; }
check_fail() { local d=$1; shift; if "$@"; then ko "$d"; else ok "$d"; fi; }
absent() { [ -z "$(find "$OUT" -path "$OUT/.git" -prune -o -name "$1" -print -quit)" ]; }

echo "== 실제 개발 repo dry-run 결과 =="
OUT="$WORK/out"; mkdir -p "$OUT"
if bash "$EXPORT" "$OUT" --dry-run >"$WORK/run.log" 2>&1; then ok "dry-run 성공"; else ko "dry-run 성공"; cat "$WORK/run.log"; fi
for p in docs/design docs/worklog .claude .superpowers apps/android-app PRD_v1.yaml node_modules; do
  check "없음: $p" test ! -e "$OUT/$p"
done
check "있음: datadog-workflow.md(시나리오 ① 자동 대처 문서)" test -f "$OUT/docs/demo/01-flash-sale-db/datadog-workflow.md"
check "없음: node_modules(하위)" absent node_modules
check "없음: *.tfvars" test -z "$(find "$OUT" -name '*.tfvars' -print -quit)"
for p in scripts/demo-up.sh infra/terraform/team/github.tf docs/demo/01-flash-sale-db/README.md infra/terraform/team/terraform.tfvars.example; do
  check "있음: $p" test -f "$OUT/$p"
done
check "없음: 내보내기 도구" test ! -e "$OUT/scripts/export-share.sh" -a ! -e "$OUT/scripts/share-manifest.txt" -a ! -e "$OUT/scripts/tests/export-share-test.sh"
for p in datadog/workflows/mitigate-widget.json datadog/workflows/mitigate-session.json scripts/datadog_apply.py scripts/datadog_profile.py scripts/datadog_workflows.py scripts/datadog-apply.sh scripts/tests/datadog-apply-test.sh scripts/tests/test_datadog_apply.py scripts/tests/test_datadog_profile.py scripts/tests/test_datadog_workflows.py .github/workflows/datadog-apply.yml .github/workflows/env.yml; do
  check "있음(시나리오 ① 자동 대처·env): $p" test -f "$OUT/$p"
done
check "있음(시나리오 ② 예비 롤백): rollback-backend-api.json·rollback-summarize-test.js" test -f "$OUT/datadog/workflows/rollback-backend-api.json" -a -f "$OUT/scripts/tests/rollback-summarize-test.js"
for p in .github/workflows/demo-deploy.yml .github/workflows/demo-build.yml deploy/demo/demo-deploy.sh deploy/demo/tests/demo-deploy-test.sh scripts/demo-deploy.sh datadog/monitors/checkout-error-rate.json datadog/monitors/watchdog-backend-api.json datadog/dashboards/demo-bad-deploy.json docs/demo/02-bad-deploy/README.md docs/demo/02-bad-deploy/datadog-setup.md; do
  check "있음(시나리오 ②): $p" test -f "$OUT/$p"
done
check "있음(공통): bits-actions-values.yaml" test -f "$OUT/deploy/helm/datadog-agent/bits-actions-values.yaml"
check "있음: docs/HANDOFF.md(인수인계)" test -f "$OUT/docs/HANDOFF.md"
check "있음: .npmrc(Docker 빌드에 필요)" test -f "$OUT/.npmrc"
check "있음: .eslintrc.cjs·.prettierrc(ci lint)" test -f "$OUT/.eslintrc.cjs" -a -f "$OUT/.prettierrc"
check "내보낸 트리에서 datadog-apply check 통과" bash -c 'cd "$1" && python3 scripts/datadog_apply.py check >/dev/null' _ "$OUT"
check "내보낸 트리에서 datadog-apply 테스트 통과" bash -c 'cd "$1" && bash scripts/tests/datadog-apply-test.sh >/dev/null 2>&1' _ "$OUT"
check "md에 제외 경로 링크 없음" test -z "$(grep -rEl --include='*.md' '\]\([^)]*(docs/(design|worklog)/|(\.\.?/)+(design|worklog)/)[^)]*\)' "$OUT")"
check "버그 브랜치 변경분 확인 통과(실제 demo/bad-deploy)" grep -q '버그 브랜치 변경분 확인 통과' "$WORK/run.log"

echo "== 민감값 검사 (픽스처 repo) =="
# 작은 git repo를 원본으로 삼고 manifest를 따로 지정한다.
FIX="$WORK/fix"; mkdir -p "$FIX"
git -C "$FIX" init -q
printf 'README.md\n' >"$WORK/m.txt"
fixture_run() { # fixture_run <README 내용> — 내보내기 종료 코드를 그대로 반환
  printf '%s\n' "$1" >"$FIX/README.md"
  git -C "$FIX" add README.md
  rm -rf "$WORK/o2"; mkdir -p "$WORK/o2"
  SRC_ROOT="$FIX" SHARE_MANIFEST="$WORK/m.txt" bash "$EXPORT" "$WORK/o2" --dry-run >"$WORK/f.log" 2>&1
}
check "깨끗한 내용은 통과" fixture_run 'hello'
check_fail "12자리 숫자는 실패" fixture_run 'id 123456789012'
check_fail "ARN은 실패" fixture_run 'arn:aws:iam::210987654321:role/x'
check_fail "AKIA 키는 실패" fixture_run "key AKIA$(printf 'A%.0s' {1..16})"
check_fail "xoxb-는 실패" fixture_run 'tok xoxb-abc'
check_fail "ghp_는 실패" fixture_run "tok ghp_$(printf 'a%.0s' {1..24})"
check_fail "github_pat_는 실패" fixture_run 'github_pat_abc'
check "설계 링크 줄만 삭제, ② 링크는 유지(픽스처)" bash -c '
  printf "keep\n[x](./02-bad-deploy/README.md)\n[y](../docs/design/a.md)\n[w](./design/b.md)\n[v](../worklog/c.md)\n[z](datadog-workflow.md)\nend\n" >"$1/README.md"
  git -C "$1" add README.md; rm -rf "$2/o3"; mkdir -p "$2/o3"
  SRC_ROOT="$1" SHARE_MANIFEST="$2/m.txt" bash "$3" "$2/o3" --dry-run >/dev/null 2>&1 &&
  [ "$(cat "$2/o3/README.md")" = "$(printf "keep\n[x](./02-bad-deploy/README.md)\n[z](datadog-workflow.md)\nend")" ]' _ "$FIX" "$WORK" "$EXPORT"

echo "== 대상 검증 (비 dry-run) =="
FIXOK="$WORK/fixok"; mkdir -p "$FIXOK"; git -C "$FIXOK" init -q
printf 'hello\n' >"$FIX/README.md"; git -C "$FIX" add README.md
git -C "$FIX" -c user.name=t -c user.email=t@example.com commit -q -m init
run_real() { SRC_ROOT="$FIX" SHARE_MANIFEST="$WORK/m.txt" GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com bash "$EXPORT" "$1" >"$WORK/r.log" 2>&1; }
BAD="$WORK/bad"; mkdir -p "$BAD"; git -C "$BAD" init -q; git -C "$BAD" remote add origin https://github.com/someone/else.git
check_fail "origin이 다른 repo는 실패" run_real "$BAD"
NOGIT="$WORK/nogit"; mkdir -p "$NOGIT"
check_fail "git repo가 아니면 실패" run_real "$NOGIT"
git -C "$FIXOK" remote add origin git@github.com:mzc-isv-group/ringdog-demo.git
printf 'old\n' >"$FIXOK/stale.txt"
check "origin 일치(ssh)면 성공" run_real "$FIXOK"
EXPECT="release: $(git -C "$FIX" rev-parse --short HEAD)"
check "기존 파일 교체 + 커밋 생성" test ! -e "$FIXOK/stale.txt" -a -f "$FIXOK/README.md" -a "$(git -C "$FIXOK" log --format=%s -1 2>/dev/null)" = "$EXPECT"

echo "== 버그 브랜치 (픽스처) =="
# 원본: main(src.txt, README.md) + demo/bad-deploy(src.txt 한 줄 변경). 대상: origin이 공유 repo인 빈 git repo.
gc() { local d=$1; shift; git -C "$d" -c user.name=t -c user.email=t@example.com commit -q "$@"; }
BS="$WORK/bsrc"; mkdir -p "$BS"; git -C "$BS" init -q -b main
printf 'src.txt\nREADME.md\n' >"$WORK/mb.txt"
printf 'a\n' >"$BS/src.txt"; printf 'r\n' >"$BS/README.md"; git -C "$BS" add -A; gc "$BS" -m init
git -C "$BS" checkout -q -b demo/bad-deploy; printf 'a bug\n' >"$BS/src.txt"; gc "$BS" -am bug
BUG7="$(git -C "$BS" rev-parse --short HEAD)"; git -C "$BS" checkout -q main
new_target() { mkdir -p "$1"; git -C "$1" init -q -b main; git -C "$1" remote add origin https://github.com/mzc-isv-group/ringdog-demo.git; }
run_b() { # run_b <대상> [VAR=값...]
  local t=$1; shift
  env "$@" SRC_ROOT="$BS" SHARE_MANIFEST="$WORK/mb.txt" GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com \
    GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com bash "$EXPORT" "$t" >"$WORK/b.log" 2>&1
}
parent_is_main() { [ "$(git -C "$1" rev-parse -q --verify demo/bad-deploy^)" = "$(git -C "$1" rev-parse main)" ]; }
BT="$WORK/bt"; new_target "$BT"
check "버그 브랜치와 함께 내보내기 성공" run_b "$BT"
check "브랜치 커밋 생성" test "$(git -C "$BT" log -1 --format=%s demo/bad-deploy 2>/dev/null)" = "release(bad-deploy): $BUG7"
check "브랜치 부모 = 대상 main" parent_is_main "$BT"
check "브랜치 변경은 src.txt만" test "$(git -C "$BT" diff --name-only main demo/bad-deploy 2>/dev/null)" = src.txt
check "원래 브랜치로 복귀" test "$(git -C "$BT" branch --show-current)" = main
check "push 안내 출력" grep -q 'push --force-with-lease origin demo/bad-deploy' "$WORK/b.log"
printf 'r2\n' >"$BS/README.md"; gc "$BS" -am more
check "두 번째 실행 성공" run_b "$BT"
check "두 번째 실행도 main+1" test "$(git -C "$BT" rev-list --count main..demo/bad-deploy 2>/dev/null)" = 1
check "두 번째 실행 브랜치 부모 = 새 main" parent_is_main "$BT"
check "두 번째 실행 main에 새 내용" test "$(cat "$BT/README.md")" = r2

# manifest 밖 파일을 바꾸는 버그 변경분: 아무것도 커밋하지 않는다
git -C "$BS" checkout -q demo/bad-deploy; printf 's\n' >"$BS/secret.txt"; git -C "$BS" add secret.txt; gc "$BS" -m outside
git -C "$BS" checkout -q main; printf 'r3\n' >"$BS/README.md"; gc "$BS" -am more2
MAIN_N="$(git -C "$BT" rev-list --count main)"; BR="$(git -C "$BT" rev-parse demo/bad-deploy)"
check_fail "manifest 밖 변경분이면 실패" run_b "$BT"
check "manifest 밖 실패 시 커밋 없음" test "$(git -C "$BT" rev-list --count main)" = "$MAIN_N" -a "$(git -C "$BT" rev-parse demo/bad-deploy)" = "$BR"
git -C "$BT" reset -q --hard; git -C "$BT" clean -fdq
git -C "$BS" branch -q -f demo/bad-deploy demo/bad-deploy~1

# 민감값이 든 버그 변경분: 아무것도 커밋하지 않고 원래 브랜치에 남는다
git -C "$BS" checkout -q demo/bad-deploy; printf 'id 123456789012\n' >>"$BS/src.txt"; gc "$BS" -am leak
git -C "$BS" checkout -q main; printf 'r4\n' >"$BS/README.md"; gc "$BS" -am more3
MAIN_N="$(git -C "$BT" rev-list --count main)"; BR="$(git -C "$BT" rev-parse demo/bad-deploy)"
check_fail "버그 변경분 민감값이면 실패" run_b "$BT"
check "민감값 실패 시 커밋 없음" test "$(git -C "$BT" rev-list --count main)" = "$MAIN_N" -a "$(git -C "$BT" rev-parse demo/bad-deploy)" = "$BR"
check "민감값 실패 시 원래 브랜치" test "$(git -C "$BT" branch --show-current)" = main
git -C "$BT" reset -q --hard; git -C "$BT" clean -fdq
git -C "$BS" branch -q -f demo/bad-deploy demo/bad-deploy~1

# 대상 clone이 demo/bad-deploy나 detached HEAD에 있으면 아무것도 바꾸지 않고 실패한다
printf 'r5\n' >"$BS/README.md"; gc "$BS" -am more4
MAIN_SHA="$(git -C "$BT" rev-parse main)"; BR="$(git -C "$BT" rev-parse demo/bad-deploy)"
git -C "$BT" checkout -q demo/bad-deploy
check_fail "대상이 demo/bad-deploy에 있으면 실패" run_b "$BT"
check "demo/bad-deploy에서 실패 시 그대로" test "$(git -C "$BT" rev-parse main)" = "$MAIN_SHA" -a "$(git -C "$BT" rev-parse demo/bad-deploy)" = "$BR" -a -z "$(git -C "$BT" status --porcelain)"
git -C "$BT" checkout -q --detach main
check_fail "대상이 detached HEAD면 실패" run_b "$BT"
check "detached에서 실패 시 그대로" test "$(git -C "$BT" rev-parse main)" = "$MAIN_SHA" -a "$(git -C "$BT" rev-parse demo/bad-deploy)" = "$BR" -a -z "$(git -C "$BT" status --porcelain)"
git -C "$BT" checkout -q main

BT2="$WORK/bt2"; new_target "$BT2"
check "버그 브랜치 없으면 성공" run_b "$BT2" BAD_DEPLOY_REF=no/such
check "버그 브랜치 없으면 경고" grep -q '경고' "$WORK/b.log"
check "버그 브랜치 없으면 main만" test -z "$(git -C "$BT2" branch --list demo/bad-deploy)" -a -n "$(git -C "$BT2" log -1 --format=%s 2>/dev/null)"

echo "== 대상 경로 보호 =="
# 비어 있지 않은 non-git 디렉터리는 dry-run이어도 거부하고 내용을 건드리지 않는다.
NE="$WORK/nonempty"; mkdir -p "$NE"; printf 'keep\n' >"$NE/precious.txt"
dry() { SRC_ROOT="$FIX" SHARE_MANIFEST="$WORK/m.txt" bash "$EXPORT" "$@" >"$WORK/d.log" 2>&1; }
check_fail "비어 있지 않은 non-git 대상은 dry-run도 거부" dry "$NE" --dry-run
check "거부된 대상은 그대로" test -f "$NE/precious.txt"
# 상위/하위/동일/심볼릭 링크 대상은 거부하고 원본이 남는다.
PARENT="$WORK/parent"; mkdir -p "$PARENT"; git -C "$PARENT" init -q; mkdir -p "$PARENT/dev"
git -C "$PARENT/dev" init -q; printf 'x\n' >"$PARENT/dev/README.md"; git -C "$PARENT/dev" add README.md
dev_dry() { SRC_ROOT="$PARENT/dev" SHARE_MANIFEST="$WORK/m.txt" bash "$EXPORT" "$@" >"$WORK/d.log" 2>&1; }
check_fail "원본의 상위 디렉터리는 거부" dev_dry "$PARENT" --dry-run
mkdir -p "$PARENT/dev/sub"
check_fail "원본의 하위 디렉터리는 거부" dev_dry "$PARENT/dev/sub" --dry-run
check_fail "원본 자신은 거부" dev_dry "$PARENT/dev" --dry-run
ln -s "$PARENT/dev" "$WORK/link-to-dev"
check_fail "원본을 가리키는 심볼릭 링크는 거부" dev_dry "$WORK/link-to-dev" --dry-run
check "거부 후 원본 보존" test -f "$PARENT/dev/README.md" -a -d "$PARENT/dev/.git"

echo "== 민감값 예외 고정 =="
# 실제 main.tf의 예외 두 줄(주석, trust policy)을 픽스처 위치에 그대로 옮겨 검사한다.
REALTF="$SCRIPTS/../infra/terraform/team/main.tf"
printf 'infra/terraform/team/main.tf\n' >"$WORK/m2.txt"
tf_run() { # tf_run <변환 sed 식> — 두 줄을 변환해 내보낸다
  mkdir -p "$FIX/infra/terraform/team"
  { sed -n 38p "$REALTF"; sed -n 48p "$REALTF"; } | sed -E "$1" >"$FIX/infra/terraform/team/main.tf"
  git -C "$FIX" add infra/terraform/team/main.tf
  rm -rf "$WORK/o4"; mkdir -p "$WORK/o4"
  SRC_ROOT="$FIX" SHARE_MANIFEST="$WORK/m2.txt" bash "$EXPORT" "$WORK/o4" --dry-run >"$WORK/t.log" 2>&1
}
check "예외 줄 원문은 통과" tf_run 's/$//'
check_fail "main.tf의 다른 12자리 ID(같은 모양)는 실패" tf_run 's/[0-9]{12}/111111111111/g'
check_fail "main.tf 줄 뒤에 내용을 덧붙이면 실패" tf_run 's/$/ extra/'
# 예외는 main.tf에 한정된다. (ARN 규칙은 항상 12자리 규칙에도 걸리므로 두 규칙을 따로 떼어 낼 수는 없다.)
printf 'infra/terraform/team/other.tf\n' >"$WORK/m3.txt"
tf_run 's/$//'; cp "$FIX/infra/terraform/team/main.tf" "$FIX/infra/terraform/team/other.tf"
git -C "$FIX" add infra/terraform/team/other.tf
other_run() { rm -rf "$WORK/o5"; mkdir -p "$WORK/o5"; SRC_ROOT="$FIX" SHARE_MANIFEST="$WORK/m3.txt" bash "$EXPORT" "$WORK/o5" --dry-run >"$WORK/t.log" 2>&1; }
check_fail "다른 파일에 같은 줄이 있으면 실패" other_run

echo
echo "결과: 통과 $PASS, 실패 $FAILED"
[ "$FAILED" -eq 0 ]
