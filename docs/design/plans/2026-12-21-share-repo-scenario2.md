# 공유 repo 시나리오 ② 추가 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 팀원이 공유 repo `mzc-isv-group/ringdog-demo`에서 시나리오 ②(v1.1.0 배포 → Bits 조사 → 공유 채널 승인 롤백 → MCP 수정 PR)를 혼자 시연할 수 있게 한다. Bits scope·guardrail은 개발·공유 두 벌로 나눈다.

**Architecture:** ①에서 만든 프로필 반영 도구(`scripts/datadog_apply.py`)가 share 프로필에서도 ② 모니터·대시보드·예비 Workflow를 만든다. `cd.yml`이 Agent 전역 태그에 `ringdog_profile:<dev|share>`를 붙여 Bits guardrail이 쪽별로 리소스를 고르게 한다. 내보내기(`scripts/export-share.sh`)는 ② 파일을 포함하고, 공유 main 커밋 위에 버그 변경분 한 커밋을 얹은 `demo/bad-deploy` 브랜치를 만든다. scope·guardrail은 화면 절차 문서.

**Tech Stack:** Python 3 표준 라이브러리(unittest), Bash, GitHub Actions, Helm(Datadog 차트 3.279.1), Datadog Bits Autonomous Ops(화면 설정).

**Spec:** `docs/design/specs/2026-12-21-share-repo-scenario2-design.md` (이어받음: `2026-12-15-share-repo-scenario1-design.md`, `2026-12-04-demo-bad-deploy-bits-remediation-design.md`)

## Global Constraints

- 문서·주석·출력 메시지는 한국어. 시각은 KST.
- 개발 repo는 **public**: 계정 ID·ARN·Slack/Datadog ID·키를 repo에 넣지 않는다. repo에 쓰는 repo 이름 문자열은 공유 repo `mzc-isv-group/ringdog-demo`뿐(이미 `env-report.yml`·`datadog-apply.yml`에 있음).
- 프로필 태그 이름·값: `ringdog_profile:dev`, `ringdog_profile:share` (①에서 모니터에 쓰는 것과 같은 키).
- 공유 쪽 이름: 모니터 `[RingDog share {{env.name}}] …`, Workflow handle `ringdog-share-rollback-backend-api`, Bits scope `[RingDog share] 02 배포 후 결제 에러`, guardrail `[RingDog share] backend-api 롤백 승인`. 알림·Bits 조사·승인 요청은 Slack `[mzc]_internal ws` `#mzc_kisv_datadog_dev`.
- 개발 쪽 이름·동작은 바꾸지 않는다. 개발 쪽 변경은 scope·guardrail에 `ringdog_profile:dev` 추가(화면)와 `cd.yml` 태그뿐. **개발 env는 올리지 않는다**(범위 밖, 사용자 결정 2026-12-21).
- guardrail: Ask 모드, 액션 `com.datadoghq.kubernetes.apps.rollbackDeployment`만, 태그 `service:ringdog-backend-api` + `ringdog_profile:<p>`. 공유 승인자 = Datadog Team(팀원), 이번 검증은 Arin이 팀에 들어가 승인.
- 버전 `1.0.0` ← main, `1.1.0` ← `demo/bad-deploy`(기존 고정 매핑). ECR은 두 repo 공용, 이미 있으면 건너뜀.
- **멈추고 사용자에게 묻는 지점**: (a) guardrail 분리용 태그가 Deployment에 끝내 안 붙을 때, (b) Bits 롤백이 대상 클러스터가 아닌 runner로 갈 때. 확인 없이 guardrail 하나로 합치지 않는다.
- main에 직접 push하지 않는다. 공유 repo push·화면 설정·AWS 비용이 드는 단계는 사용자 확인.
- 테스트 실행은 WSL(`wsl.exe -d Ubuntu -- bash -lc '…'`). 이 worktree의 `.git`은 Windows 경로라 WSL git이 못 읽는다 → git이 필요한 테스트는 아래 **WSL 복사본**에서 돌린다.

**WSL 복사본 명령** (이하 `$S2TEST <명령>`으로 표기):
```bash
wsl.exe -d Ubuntu -- bash -lc 'rm -rf /tmp/s2 && git clone -q /mnt/d/Demo /tmp/s2 -b design/share-repo-scenario2 \
 && git -C /tmp/s2 branch -q demo/bad-deploy origin/demo/bad-deploy \
 && rsync -a --exclude .git --exclude node_modules /mnt/d/Demo/.claude/worktrees/share-scenario2/ /tmp/s2/ \
 && cd /tmp/s2 && git add -A && <명령>'
```

## Review Focus

1. **개발 env가 공유 scope·guardrail에 잡히지 않는다** — 공유 ② 모니터 쿼리는 `demo-*` − `ENV_EXCLUDE`, 태그 `ringdog_profile:share`. (Task 1 `test_apply_share_handles_scenario2`가 쿼리에 제외 필터와 태그를 단언)
2. **버그 변경분이 manifest 밖 파일을 건드리면 내보내기가 아무것도 커밋하지 않고 멈춘다** — 공유 main 커밋도 만들지 않는다(반쯤 된 상태 금지). (Task 3 "manifest 밖 변경분이면 실패 + 커밋 없음")
3. **개발 repo에 `demo/bad-deploy`가 없으면(픽스처·다른 clone) 내보내기는 main만 만들고 경고한다** — 실패하지 않는다. (Task 3 "버그 브랜치 없으면 경고 후 main만")
4. **반복 내보내기**: 두 번째 실행에서도 `demo/bad-deploy`가 새 main 위 한 커밋으로 다시 만들어지고, 대상 repo는 원래 브랜치(main)로 돌아와 있다. (Task 3 "두 번째 실행도 main+1, 원래 브랜치 복귀")
5. **옛 공유 트리 호환**: ② 파일이 없는 트리에서 share `check`/`apply`는 ①만 다룬다(기존 `test_check_and_apply_without_scenario2_files` 유지).

---

## 파일 구조

| 파일 | 책임 | 작업 |
|---|---|---|
| `scripts/datadog_apply.py` | 프로필별 반영 | `_active()`에서 share의 ② 제외 규칙 삭제 |
| `scripts/tests/test_datadog_apply.py` | 반영 도구 테스트 | share+② 테스트로 교체 |
| `.github/workflows/cd.yml` | Agent 설치 | `datadog.tags`에 `ringdog_profile` 추가 |
| `deploy/helm/datadog-agent/tests/bits-actions-test.sh` | Agent values 정적 검사 | `cd.yml` 태그 단언 추가 |
| `scripts/share-manifest.txt` | 내보내기 목록 | ② 제외 줄 삭제 |
| `scripts/export-share.sh` | 내보내기 | 02-bad-deploy 링크 삭제 규칙 제거, 버그 브랜치 생성 |
| `scripts/tests/export-share-test.sh` | 내보내기 테스트 | ② 있음, 브랜치 테스트 |
| `docs/demo/02-bad-deploy/datadog-setup.md`, `README.md` | ② 운영 문서 | 개발·공유 공통, Actions 우선 |
| `docs/HANDOFF.md`, `docs/demo/README.md`, `docs/demo/01-flash-sale-db/README.md` | 인수인계·목차 | ② 추가, 링크 복원 |

---

### Task 1: share 프로필이 시나리오 ②를 반영

**Files:**
- Modify: `scripts/datadog_apply.py` (`_active`, 약 52-63줄)
- Test: `scripts/tests/test_datadog_apply.py` (`test_apply_share_skips_scenario2` 교체, 166줄)

**Interfaces:**
- Produces: share `apply` 결과 = 모니터 7·대시보드 3·Workflow 3(①2 + `ringdog-share backend-api 롤백 (예비)`). 다른 Task는 함수 시그니처를 쓰지 않는다.

- [ ] **Step 1: 테스트 교체** — `test_apply_share_skips_scenario2`를 지우고 `@NEEDS_SCEN2 test_apply_share_handles_scenario2` 추가:
```python
f = FakeDatadog()
da.apply(client(f), SHARE, DEFS)
self.assertEqual(len(f.monitors), 7)
self.assertEqual(len(f.dashboards), 3)
self.assertIn("ringdog-share backend-api 롤백 (예비)", [w["name"] for w in f.workflows.values()])
err = f.by_def("checkout-error-rate")
self.assertIn("ringdog_profile:share", err["tags"])
self.assertIn("scenario:02-bad-deploy", err["tags"])
self.assertIn("!env:demo-arin", err["query"])          # SHARE 픽스처의 ENV_EXCLUDE
self.assertTrue(err["name"].startswith("[RingDog share {{env.name}}]"))
# 예비 Workflow는 모니터에 연결하지 않는다
self.assertFalse(any("rollback-backend-api" in m["message"] for m in f.monitors.values()))
```
그리고 `test_share_overlap_ok_after_dev_apply_with_scenario2`: DEV apply → SHARE apply 후 `da.overlap_problems(client(f), SHARE) == []`.
(픽스처의 제외 env 값이 `arin`이 아니면 그 값으로 맞춘다.)

- [ ] **Step 2: 실패 확인** — `wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/Demo/.claude/worktrees/share-scenario2 && python3 -m unittest scripts/tests/test_datadog_apply.py -k scenario2'` → FAIL(모니터 5개).

- [ ] **Step 3: 구현** — `_active()`에서 `if p.name != "dev" and x["scenario"] != 1: continue` 삭제. ② 파일 없으면 건너뛰는 규칙과 docstring은 "② 파일이 없는 트리(옛 공유 트리)면 건너뛴다"로 고친다. 모듈 docstring·`datadog-apply.yml` 주석에 "share는 ①만" 문구가 있으면 함께 고친다.

- [ ] **Step 4: 전체 통과** — `wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/Demo/.claude/worktrees/share-scenario2 && bash scripts/tests/datadog-apply-test.sh'` → OK (기존 `test_check_and_apply_without_scenario2_files`의 5개 단언 포함).

- [ ] **Step 5: 커밋** — `feat(datadog): share profile applies scenario 2 monitors, dashboard and fallback workflow`

### Task 2: Agent 전역 태그 `ringdog_profile`

**Files:**
- Modify: `.github/workflows/cd.yml` (Agent 설치 step, 약 255-285줄)
- Test: `deploy/helm/datadog-agent/tests/bits-actions-test.sh`

**Interfaces:**
- Produces: Agent가 보내는 모든 데이터에 `ringdog_profile:dev|share`. Task 5의 guardrail 태그가 이것에 기댄다.

- [ ] **Step 1: 실패하는 단언 추가** — `bits-actions-test.sh`에: `cd.yml`의 `datadog.tags` 줄이 `ringdog_profile:${RINGDOG_PROFILE}`을 포함하고, step env에 `RINGDOG_PROFILE: ${{ github.repository == 'mzc-isv-group/ringdog-demo' && 'share' || 'dev' }}`가 있는지 grep.
- [ ] **Step 2: 실패 확인** — `wsl.exe -d Ubuntu -- bash -lc 'cd /mnt/d/Demo/.claude/worktrees/share-scenario2 && bash deploy/helm/datadog-agent/tests/bits-actions-test.sh'` → FAIL.
- [ ] **Step 3: 구현** — 위 env 추가, `--set "datadog.tags={project:ringdog,env:${DD_ENV},ringdog_profile:${RINGDOG_PROFILE}}"`. 주석 한 줄: "Bits guardrail을 개발·공유로 나누는 태그(시나리오 ② 공유 설계 5.1)".
- [ ] **Step 4: 통과 + actionlint** — 같은 명령 → 통과, `actionlint .github/workflows/cd.yml` → 출력 없음.
- [ ] **Step 5: 커밋** — `feat(ci): tag agent data with ringdog_profile for per-side Bits guardrails`

### Task 3: 내보내기에 ② 파일과 버그 브랜치

**Files:**
- Modify: `scripts/share-manifest.txt`, `scripts/export-share.sh`
- Test: `scripts/tests/export-share-test.sh`

**Interfaces:**
- Produces: `export-share.sh` 새 환경변수 `BAD_DEPLOY_REF`(기본 `demo/bad-deploy`, 원본 repo의 ref). 비 dry-run 결과: 대상 repo 원래 브랜치에 `release: <sha>`, 브랜치 `demo/bad-deploy` = 그 커밋 + `release(bad-deploy): <bug sha>` 한 커밋, 끝나면 원래 브랜치로 checkout. 마지막 출력에 push 안내 `git push origin main && git push --force-with-lease origin demo/bad-deploy`.

- [ ] **Step 1: 테스트 수정·추가** (`export-share-test.sh`)
  - 19줄 없음 목록에서 `docs/demo/02-bad-deploy` 제거. 32-35줄 "없음(②)"을 "있음"으로 뒤집고 `docs/demo/02-bad-deploy/README.md` 있음 추가.
  - 42줄 링크 검사 정규식에서 `02-bad-deploy|` 제거. 62-66줄 픽스처 기대값: `[x](./02-bad-deploy/README.md)` 줄이 **남는다**.
  - 새 절 `== 버그 브랜치 (픽스처) ==`: 픽스처 원본에 `src.txt`(manifest 포함) 커밋 → 브랜치 `demo/bad-deploy`에서 `src.txt` 한 줄 변경 커밋 → 원본은 main으로 복귀. 단언:
    - `check "브랜치 커밋 생성"`: 대상의 `demo/bad-deploy` 최신 메시지 = `release(bad-deploy): <bug sha 7자>`, 부모 = 대상 main 최신.
    - `check "브랜치 변경은 src.txt만"`: `git diff --name-only main demo/bad-deploy` = `src.txt`.
    - `check "원래 브랜치로 복귀"`: 대상 `git branch --show-current` = 실행 전 브랜치.
    - `check "두 번째 실행도 main+1"`: 원본 main에 커밋 하나 더 → 재실행 → `git rev-list --count main..demo/bad-deploy` = 1, 부모 = 새 main.
    - `check_fail "manifest 밖 변경분이면 실패"` + `check "실패 시 커밋 없음"`: 버그 브랜치가 manifest 밖 `secret.txt`를 바꾸면 종료 코드≠0, 대상 main 커밋 수 그대로, `demo/bad-deploy` 그대로.
    - `check "버그 브랜치 없으면 경고 후 main만"`: `BAD_DEPLOY_REF=no/such` → 성공, 로그에 `경고`, 대상에 브랜치 없음.
    - `check_fail "버그 변경분 민감값이면 실패"`: 버그 커밋이 `src.txt`에 `id 123456789012` 추가 → 실패, `demo/bad-deploy` 없음/그대로, 원래 브랜치 복귀.
- [ ] **Step 2: 실패 확인** — `$S2TEST 'bash scripts/tests/export-share-test.sh'` → 새 단언 FAIL.
- [ ] **Step 3: manifest** — ② 제외 줄(`rollback-backend-api.json`, `rollback-summarize-test.js`, `demo-deploy.yml`, `demo-build.yml`, `deploy/demo/demo-deploy.sh`, `deploy/demo/tests/demo-deploy-test.sh`, `scripts/demo-deploy.sh`, ② 모니터 2·대시보드)을 지우고 포함에 `docs/demo/02-bad-deploy/` 추가. 판단 기록 주석을 "2026-12-21 ② 공유 — 전부 포함, 버그 브랜치는 export-share.sh가 만든다"로 갱신.
- [ ] **Step 4: export-share.sh** — `LINK_RE`에서 `02-bad-deploy|` 제거. 6) 커밋 **전에** 버그 변경분 준비·검증:
  1. `git -C "$SRC" rev-parse --verify -q "$BAD_DEPLOY_REF^{commit}"` 실패 → `경고: … 버그 브랜치 없이 main만 내보냅니다` 후 기존 흐름.
  2. `base=$(git merge-base HEAD "$BAD_DEPLOY_REF")`, 변경 파일 `git diff --name-only $base $BAD_DEPLOY_REF`가 모두 `$LIST`(복사 목록)에 있어야 함 → 아니면 die(파일 이름 출력).
  3. 패치를 `$WORK` 임시 파일로 저장, `(cd "$TARGET" && git apply --check "$PATCH")` → 실패면 die.
  4. dry-run이면 "버그 브랜치 변경분 확인 통과"만 출력하고 종료.
  
  main 커밋 뒤: 원래 브랜치 기억 → `git checkout -q -B demo/bad-deploy` → `git apply` → 민감값 검사(기존 scan 재사용, 대상 트리 전체) → 걸리면 원래 브랜치로 checkout, 이번에 만든 브랜치는 이전 ref로 되돌리거나(있었으면) 삭제(없었으면) 후 die → 통과면 `git add -A; git commit -m "release(bad-deploy): $(git -C "$SRC" rev-parse --short "$BAD_DEPLOY_REF")"` → 원래 브랜치 checkout → push 안내 출력.
  (main 변경이 없어 "변경 사항이 없어 커밋하지 않았습니다"인 경우에도 브랜치는 현재 main 위로 다시 만든다.)
- [ ] **Step 5: 통과** — `$S2TEST 'bash scripts/tests/export-share-test.sh'` → `결과: 통과 N, 실패 0`. 실제 dev repo dry-run 절에 "버그 브랜치 변경분 확인 통과"가 로그에 있는지 단언 하나 추가해 함께 통과.
- [ ] **Step 6: 커밋** — `feat(share): export scenario 2 and rebuild demo/bad-deploy on the share main`

### Task 4: 문서

**Files:**
- Modify: `docs/demo/02-bad-deploy/datadog-setup.md`, `docs/demo/02-bad-deploy/README.md`, `docs/HANDOFF.md`, `docs/demo/README.md`, `docs/demo/01-flash-sale-db/README.md`

- [ ] **Step 1: `datadog-setup.md`** — 개발·공유 공통으로. 1절에 공유 repo 값(`BITS_ACTIONS_ENABLED=true`, `mzc_tech` API key에 Remote Configuration·Private Action Runner 권한). 3·4절을 설계 5.5 표 그대로 두 열(개발/공유)로: scope 이름·모니터 태그(두 태그)·guidance 채널, guardrail 이름·태그·승인자·승인 요청 채널·만드는 계정. "**개발 쪽 먼저 좁히고 공유 쪽을 만든다**"와 그 이유 한 줄. 승인자 준비물(`bits_investigations_write`·`guardrails_read`, Slack 계정 연결, Datadog Team 가입). Triage가 `watch`일 때 모니터 알림 화면 **Investigate with Bits AI**로 수동 시작. 5절에 "Action History에서 실행 runner가 내 클러스터인지". 6절 예비 Workflow: 공유는 Actions `datadog-apply`가 만든다, 이름 `ringdog-share backend-api 롤백 (예비)`. 7절: UI import 문구를 `datadog-apply`로 교체.
- [ ] **Step 2: `README.md`(②)** — 명령을 Actions 우선(`demo-build`/`demo-deploy`/`demo-control` Run workflow), CLI는 괄호 대체. 대시보드 이름 `[RingDog <앞머리>] …`. 6절 진행 현황 표 삭제(개발 이력 — 설계 문서 링크는 내보내기가 지움). MCP 프롬프트의 PR 대상 = 이 repo의 `demo/bad-deploy`, 준비물 Claude Code + Datadog MCP. 당일 체크리스트에 "(개발 repo) `cd` 뒤 backend-api에 `ringdog_profile:dev` 태그 확인" 한 줄. `demo-build force`는 관리자와 상의 후.
- [ ] **Step 3: HANDOFF·목차** — HANDOFF 2절 "② 없음" 줄 삭제, ② 준비물(승인자 조건, Claude Code + MCP)과 1회 설정(5.6) 추가. `docs/demo/README.md`·①README의 ② 링크·문구를 공유 repo 기준으로.
- [ ] **Step 4: 확인** — `$S2TEST 'bash scripts/tests/export-share-test.sh'` → 실패 0 (md 링크 검사·민감값 포함). `grep -rn "개발 repo 전용\|공유하지 않" docs/demo docs/HANDOFF.md` → ② 관련 결과 0.
- [ ] **Step 5: 커밋** — `docs(share): scenario 2 setup for dev and share sides`

### Task 5: 실환경 반영·검증 (사용자와 함께, 순서 고정)

자동 테스트가 아닌 체크리스트. 결과(시각 KST, 링크, 실패 원인)를 `docs/HANDOFF.md` 6절에 남긴다. AWS 비용·공유 repo push·화면 설정 전에는 사용자 확인.

- [ ] **Step 1: 머지** — 사용자가 PR #7과 이 브랜치를 개발 repo main에 머지.
- [ ] **Step 2: 개발 쪽 좁히기(Arin, 화면)** — 개발 scope 모니터 선택을 `scenario:02-bad-deploy` + `ringdog_profile:dev`로, 개발 guardrail 태그에 `ringdog_profile:dev` 추가. scope 화면이 태그 두 개를 "모두"로 고르는지 미리보기로 확인 → **안 되면** 공유 모니터용 대체 태그 방식으로 Task 1을 고치는 안을 사용자에게 제시하고 멈춤.
- [ ] **Step 3: 공유 repo 설정(사용자)** — 변수 `BITS_ACTIONS_ENABLED=true`, `mzc_tech` API key 권한 2개, Datadog Team `ringdog-demo`(Arin 포함) 생성.
- [ ] **Step 4: 내보내기·push** — `export-share.sh <공유 clone>` → 결과 확인 → 사용자 확인 후 `git push origin main && git push --force-with-lease origin demo/bad-deploy`. 공유 repo에서 `demo/bad-deploy` = main + 1 커밋 확인.
- [ ] **Step 5: 공유 쪽 반영** — Actions `datadog-apply` `check` → `apply` → `[RingDog share …]` 모니터 7·대시보드 3·Workflow 3, 겹침 검사 통과.
- [ ] **Step 6: env up + 태그 확인(AWS 비용)** — `env up kisv1` → `demo-build` 1.0.0/1.1.0(있음 → 건너뜀) → Datadog에서 backend-api Deployment(Kubernetes Explorer)에 `ringdog_profile:share` 태그 확인, runner Active. **안 붙으면** 설계 4.2 후퇴 ②(라벨→태그 매핑)를 시도, 그래도 안 되면 **멈추고 사용자에게 묻는다**.
- [x] **Step 7: 공유 scope·guardrail 생성(`mzc_tech`, 화면)** — Task 4 문서 그대로. — 2026-12-22 공유 승인 흐름으로 확인(runner `ringdog-kisv1`).
- [x] **Step 8: 시연 흐름** — `demo-deploy kisv1 1.0.0` → `demo-control coupon` → `demo-deploy kisv1 1.1.0` → `#mzc_kisv_datadog_dev`에만 모니터 알림·Bits 조사·승인 요청(`#mzc-datadog` 무반응, Autonomous Ops Runs에 조사 1건) → Arin 승인 → Action History에서 실행 runner가 `ringdog-kisv1` 것인지(**아니면 멈춤**) → Verify Resolution → 리셋 `demo-deploy 1.0.0` → 예비 Workflow Run(`demo-kisv1`) → 승인 → 보고. — 2026-12-22 통과(env 재구동 후 진행, 예비 Workflow는 Bits 롤백이 성공해 생략).
- [x] **Step 9: MCP 수정 PR 1회** — 프롬프트로 공유 repo `demo/bad-deploy` 대상 PR 생성 확인 → 닫고 브랜치 삭제. — MCP 대신 Bits 조사 화면의 코드 수정 PR(#2)로 확인. base가 `main`이라 닫고 브랜치 삭제.
- [x] **Step 10: 정리·기록** — `env down kisv1`, runner 정리, AI Credits 사용량, HANDOFF 6절 기록, 남은 문제는 "다음 단계"에. — 2026-12-22 env down kisv1, HANDOFF 5·6절, `docs/MAINTAINER-HANDOFF.md`.
