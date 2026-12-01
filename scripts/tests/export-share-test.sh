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
for p in docs/design docs/worklog .claude .superpowers apps/android-app PRD_v1.yaml docs/demo/02-bad-deploy node_modules; do
  check "없음: $p" test ! -e "$OUT/$p"
done
check "없음: datadog-workflow.md" absent 'datadog-workflow.md'
check "없음: node_modules(하위)" absent node_modules
check "없음: *.tfvars" test -z "$(find "$OUT" -name '*.tfvars' -print -quit)"
for p in scripts/demo-up.sh infra/terraform/team/github.tf docs/demo/01-flash-sale-db/README.md infra/terraform/team/terraform.tfvars.example; do
  check "있음: $p" test -f "$OUT/$p"
done
check "없음: 내보내기 도구" test ! -e "$OUT/scripts/export-share.sh" -a ! -e "$OUT/scripts/share-manifest.txt" -a ! -e "$OUT/scripts/tests/export-share-test.sh"
check "md에 제외 경로 링크 없음" test -z "$(grep -rEl --include='*.md' '\]\([^)]*(02-bad-deploy|datadog-workflow\.md|docs/design|(\.\./)+design/)[^)]*\)' "$OUT")"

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
check "링크 줄 삭제(픽스처)" bash -c '
  printf "keep\n[x](./02-bad-deploy/README.md)\n[y](../docs/design/a.md)\n[z](datadog-workflow.md)\nend\n" >"$1/README.md"
  git -C "$1" add README.md; rm -rf "$2/o3"; mkdir -p "$2/o3"
  SRC_ROOT="$1" SHARE_MANIFEST="$2/m.txt" bash "$3" "$2/o3" --dry-run >/dev/null 2>&1 &&
  [ "$(cat "$2/o3/README.md")" = "$(printf "keep\nend")" ]' _ "$FIX" "$WORK" "$EXPORT"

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
echo
echo "결과: 통과 $PASS, 실패 $FAILED"
[ "$FAILED" -eq 0 ]
