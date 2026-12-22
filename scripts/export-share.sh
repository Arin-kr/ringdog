#!/usr/bin/env bash
# 개발 repo 스냅샷을 공유 repo(mzc-isv-group/ringdog-demo) 로컬 clone으로 내보낸다.
# 사용: bash scripts/export-share.sh <공유 repo 로컬 clone 경로> [--dry-run]
# 처리: allowlist 복사 -> 제외 경로 링크 줄 정리 -> 민감값 검사 -> 버그 브랜치 변경분 검사 -> 커밋 1개
#       -> 그 커밋 위에 demo/bad-deploy(버그 변경분 한 커밋)를 새로 만든다. push는 하지 않는다.
# 테스트용 환경변수: SRC_ROOT(원본 git repo), SHARE_MANIFEST(manifest 경로),
#   BAD_DEPLOY_REF(원본의 버그 브랜치 ref, 기본 demo/bad-deploy. 없으면 경고 후 main만 내보낸다)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="${SRC_ROOT:-$(cd "$HERE/.." && pwd)}"
MANIFEST="${SHARE_MANIFEST:-$HERE/share-manifest.txt}"
SHARE_REPO_RE='(^|[/:])mzc-isv-group/ringdog-demo(\.git)?/?$'

die() { echo "오류: $*" >&2; exit 1; }

TARGET=""
DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    -*) die "알 수 없는 옵션: $arg" ;;
    *) [ -z "$TARGET" ] || die "대상 경로는 하나만 지정할 수 있습니다"; TARGET="$arg" ;;
  esac
done
[ -n "$TARGET" ] || die "사용법: export-share.sh <공유 repo 로컬 clone 경로> [--dry-run]"
[ -d "$TARGET" ] || die "대상 디렉터리가 없습니다: $TARGET"
TARGET="$(cd "$TARGET" && pwd -P)"
SRC="$(cd "$SRC" && pwd -P)"
# 대상 삭제가 개발 repo나 그 상위/하위, 루트로 번지지 않도록 물리 경로로 비교한다.
if [ "$TARGET" = "/" ] || [ "$TARGET" = "$SRC" ] || [[ "$SRC/" == "$TARGET/"* ]] || [[ "$TARGET/" == "$SRC/"* ]]; then
  die "대상 경로가 개발 repo와 겹치거나 상위/하위 경로입니다: $TARGET"
fi
[ -f "$MANIFEST" ] || die "manifest가 없습니다: $MANIFEST"

# 1) 대상 검증: origin이 공유 repo인 git repo여야 한다. dry-run은 빈 디렉터리도 허용한다.
#    비어 있지 않은 non-git 디렉터리는 (dry-run이어도) 내용을 지우기 때문에 거부한다.
is_share_repo() {
  git -C "$TARGET" rev-parse --git-dir >/dev/null 2>&1 || return 1
  [ "$(git -C "$TARGET" rev-parse --show-toplevel)" = "$TARGET" ] || return 1
  ORIGIN="$(git -C "$TARGET" remote get-url origin 2>/dev/null || true)"
  echo "$ORIGIN" | grep -Eq "$SHARE_REPO_RE"
}
if [ "$DRY_RUN" -eq 1 ] && [ -z "$(find "$TARGET" -mindepth 1 -maxdepth 1 -print -quit)" ]; then
  :  # 빈 디렉터리: dry-run 허용
else
  git -C "$TARGET" rev-parse --git-dir >/dev/null 2>&1 || die "대상이 git repo가 아니거나 비어 있지 않습니다: $TARGET"
  is_share_repo || die "대상이 git repo 최상위가 아니거나 origin이 mzc-isv-group/ringdog-demo가 아닙니다: ${ORIGIN:-<없음>}"
  # main 커밋은 대상의 현재 브랜치에 만들고, 버그 브랜치는 그 위에 다시 만든다 → 현재 브랜치가 있어야 하고 버그 브랜치이면 안 된다
  TARGET_BRANCH="$(git -C "$TARGET" symbolic-ref -q --short HEAD || true)"
  [ -n "$TARGET_BRANCH" ] && [ "$TARGET_BRANCH" != demo/bad-deploy ] \
    || die "대상 clone이 ${TARGET_BRANCH:-detached HEAD}에 있습니다. 공유 main 브랜치로 checkout한 뒤 다시 실행하세요"
fi
# 2) manifest 적용: git ls-files 기준으로 포함/제외 경로 선택
INC=(); EXC=()
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%%#*}"; line="$(echo "$line" | tr -d '\r' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
  [ -n "$line" ] || continue
  if [[ "$line" == '!'* ]]; then EXC+=("${line#!}"); else INC+=("$line"); fi
done <"$MANIFEST"

matches() { # matches <경로> <패턴...> — 디렉터리 접두사('/' 끝) 또는 정확 일치
  local f=$1 p; shift
  for p in "$@"; do
    if [[ "$p" == */ ]]; then [[ "$f" == "$p"* ]] && return 0; else [[ "$f" == "$p" ]] && return 0; fi
  done
  return 1
}
always_excluded() { # 항상 제외 경로
  local f=$1
  case "/$f" in
    */node_modules/*|*/dist/*|*/.next/*|*/.terraform/*|*.tfstate|*.tfstate.*) return 0 ;;
    */tfplan.out|/packages/db/generated/*) return 0 ;;
  esac
  case "$f" in *.tfvars) return 0 ;; esac
  return 1
}

LIST="$(mktemp)"; trap 'rm -f "$LIST"' EXIT
while IFS= read -r -d '' f; do
  [ -f "$SRC/$f" ] || continue                 # 삭제 예정(작업 트리에 없음) 파일 건너뜀
  matches "$f" "${INC[@]}" || continue
  if [ "${#EXC[@]}" -gt 0 ] && matches "$f" "${EXC[@]}"; then continue; fi
  always_excluded "$f" && continue
  printf '%s\n' "$f" >>"$LIST"
done < <(git -C "$SRC" ls-files -z)
[ -s "$LIST" ] || die "내보낼 파일이 없습니다"

# 3) 복사: 대상의 기존 파일은 .git만 남기고 전체 교체
find "$TARGET" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
rsync -a --files-from="$LIST" "$SRC/" "$TARGET/"
echo "복사 완료: $(wc -l <"$LIST" | tr -d ' ')개 파일 -> $TARGET"

# 4) 제외 경로를 가리키는 md 링크가 있는 줄 삭제 (안전망)
LINK_RE='\]\([^)]*(docs/(design|worklog)/|(\.\.?/)+(design|worklog)/)[^)]*\)'
while IFS= read -r -d '' md; do
  if grep -Eq "$LINK_RE" "$md"; then
    sed -i -E "\#$LINK_RE#d" "$md"
    echo "링크 줄 삭제: ${md#"$TARGET"/}"
  fi
done < <(find "$TARGET" -name .git -prune -o -type f -name '*.md' -print0)

# 5) 민감값 검사 (.git 제외). 걸리면 파일:줄만 출력하고 커밋 없이 종료한다.
HITS=0
# 예외(정당한 값): infra/terraform/team/main.tf의 Datadog AWS integration 신뢰 정책.
# 거기 적힌 12자리 계정 ID는 우리 계정이 아니라 Datadog US1이 공개한 AWS 계정이며(교차 계정 assume 대상),
# External ID로 우리 org만 접근하도록 막혀 있다. 계정 ID 값을 스크립트에 쓰지 않도록,
# 해당 파일의 해당 두 줄 전체(CR 제거)의 sha256으로 고정한다. 줄 내용이 조금이라도 바뀌면 검사에 걸린다.
ALLOW_FILE='infra/terraform/team/main.tf'
ALLOW_SHA=(
  fecec7407daad0d5daf9d0c7acb70212034ff361847e073704a4b80e530bb992  # Datadog 계정 설명 주석 줄
  c62e44881e1950ea3561f9712218a979e368f297f34affc975718171fedfae11  # trust policy identifiers 줄
)
is_allowed() { # is_allowed <파일> <줄 내용>
  [ "$1" = "$ALLOW_FILE" ] || return 1
  local h s; h="$(printf '%s\n' "$2" | tr -d '\r' | sha256sum | cut -d' ' -f1)"
  for s in "${ALLOW_SHA[@]}"; do [ "$h" = "$s" ] && return 0; done
  return 1
}
scan() { # scan <설명> <grep 정규식> [제외 glob...]  (grep 종료 코드 1=무일치는 정상, 2 이상은 오류로 실패)
  local desc=$1 re=$2; shift 2
  local ex=() g raw rc=0 out="" file rest ln content
  for g in "$@"; do ex+=("--exclude=$g"); done
  cd "$TARGET" || die "대상 디렉터리로 이동하지 못했습니다: $TARGET"
  raw="$(grep -rInE --exclude-dir=.git "${ex[@]}" -e "$re" . )" || rc=$?
  cd "$HERE"
  [ "$rc" -le 1 ] || die "민감값 검사 중 grep 오류(종료 코드 $rc): $desc"
  while IFS= read -r hit; do
    [ -n "$hit" ] || continue
    hit="${hit#./}"; file="${hit%%:*}"; rest="${hit#*:}"; ln="${rest%%:*}"; content="${rest#*:}"
    is_allowed "$file" "$content" && continue
    out+="$file:$ln"$'\n'
  done <<<"$raw"
  if [ -n "$out" ]; then
    echo "민감값 의심($desc):" >&2
    printf '%s' "$out" | sed 's/^/  /' >&2
    HITS=1
  fi
}
scan_all() {
  # 12자리 숫자(AWS 계정 ID 의심): 락파일과 SQL의 숫자 상수는 제외
  scan "12자리 숫자" '\b[0-9]{12}\b' 'pnpm-lock.yaml' '*.sql'
  scan "AWS ARN" 'arn:aws:[a-z0-9-]+:[a-z0-9-]*:[0-9]{12}'
  scan "AWS 액세스 키" 'AKIA[0-9A-Z]{16}'
  scan "Slack 토큰" 'xox[bp]-'
  scan "GitHub 토큰" 'gh[po]_[A-Za-z0-9]{20,}'
  scan "GitHub PAT" 'github_pat_'
}
scan_all
if [ "$HITS" -ne 0 ]; then
  die "민감값 검사 실패 - 커밋하지 않고 종료합니다"
fi
echo "민감값 검사 통과"

# 5b) 버그 브랜치 변경분: 원본 demo/bad-deploy의 main 대비 변경분을 커밋 전에 모두 검사한다.
#     (manifest 안 파일만, 내보낸 트리에 적용 가능, 적용한 트리도 민감값 검사 통과) — 실패하면 아무것도 커밋하지 않는다.
BAD_DEPLOY_REF="${BAD_DEPLOY_REF:-demo/bad-deploy}"
PATCH=""
if git -C "$SRC" rev-parse --verify -q "$BAD_DEPLOY_REF^{commit}" >/dev/null; then
  BUG_SHA="$(git -C "$SRC" rev-parse --short "$BAD_DEPLOY_REF")"
  BUG_BASE="$(git -C "$SRC" merge-base HEAD "$BAD_DEPLOY_REF")" || die "버그 브랜치와 공통 조상이 없습니다: $BAD_DEPLOY_REF"
  OUTSIDE="$(git -C "$SRC" diff --name-only "$BUG_BASE" "$BAD_DEPLOY_REF" | grep -vxFf "$LIST" || true)"
  [ -z "$OUTSIDE" ] || die "버그 브랜치 변경분이 내보내기 목록 밖 파일을 건드립니다:"$'\n'"$OUTSIDE"
  PATCH="$(mktemp)"; trap 'rm -f "$LIST" "$PATCH"' EXIT
  git -C "$SRC" diff --binary "$BUG_BASE" "$BAD_DEPLOY_REF" >"$PATCH"
  (cd "$TARGET" && git apply --check "$PATCH") || die "버그 브랜치 변경분을 내보낸 트리에 적용할 수 없습니다 ($BAD_DEPLOY_REF)"
  (cd "$TARGET" && git apply "$PATCH")
  scan_all
  (cd "$TARGET" && git apply -R "$PATCH")
  [ "$HITS" -eq 0 ] || die "버그 브랜치 변경분 민감값 검사 실패 - 커밋하지 않고 종료합니다"
  echo "버그 브랜치 변경분 확인 통과: $BAD_DEPLOY_REF ($BUG_SHA)"
else
  echo "경고: 원본에 $BAD_DEPLOY_REF가 없어 버그 브랜치 없이 main만 내보냅니다" >&2
fi

# 6) 커밋 (dry-run이면 건너뜀)
if [ "$DRY_RUN" -eq 1 ]; then
  echo "--dry-run: 커밋하지 않았습니다"
  exit 0
fi
SHA="$(git -C "$SRC" rev-parse --short HEAD)"
if [ -n "$(git -C "$SRC" status --porcelain --untracked-files=no)" ]; then
  echo "경고: 개발 repo에 커밋되지 않은 변경이 있습니다. 스냅샷에는 작업 트리 상태가 포함됩니다." >&2
fi
git -C "$TARGET" add -A
if git -C "$TARGET" diff --cached --quiet; then
  echo "변경 사항이 없어 커밋하지 않았습니다"
else
  git -C "$TARGET" commit -q -m "release: $SHA"
  echo "커밋 완료: release: $SHA"
fi
PUSH="git push origin $TARGET_BRANCH"

# 7) 버그 브랜치: 방금 커밋 위에 변경분 한 커밋으로 demo/bad-deploy를 새로 만든다(매번 다시 만듦).
if [ -n "$PATCH" ]; then
  ORIG_BRANCH="$TARGET_BRANCH"
  git -C "$TARGET" checkout -q -B demo/bad-deploy
  (cd "$TARGET" && git apply "$PATCH")
  git -C "$TARGET" add -A
  git -C "$TARGET" commit -q -m "release(bad-deploy): $BUG_SHA"
  git -C "$TARGET" checkout -q "$ORIG_BRANCH"
  echo "버그 브랜치 커밋 완료: demo/bad-deploy = release + release(bad-deploy): $BUG_SHA"
  PUSH="$PUSH && git push --force-with-lease origin demo/bad-deploy"
fi
echo "push는 직접 하세요: $PUSH"
