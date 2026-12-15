# 공유 repo 시나리오 ① 개설 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 팀원이 공유 repo `mzc-isv-group/ringdog-demo`에서 브라우저(GitHub Actions)만으로 환경을 올리고·장애를 넣고·Slack 승인으로 조치하고·내릴 수 있게 한다. 개발 repo와 같은 Datadog org에서 모니터·Workflow를 repo별로 분리한다.

**Architecture:** 같은 정의 파일(`datadog/monitors|dashboards|workflows/*.json`)에 자리표시를 두고, "프로필"(dev/share) 값으로 채워 반영하는 도구 하나(`scripts/datadog_apply.py`)가 모니터·Composite·대시보드·Workflow를 upsert한다. 각 프로필은 자기 태그(`ringdog_profile:<p>`)가 붙은 리소스만 다룬다. 환경 up/down/list는 기존 스크립트를 그대로 부르는 새 GitHub Actions 워크플로(`env.yml`)로 감싼다.

**Tech Stack:** Python 3 표준 라이브러리(urllib, unittest), Bash, Node(정적 검사), Terraform(AWS IAM), GitHub Actions, Datadog API v1/v2.

**Spec:** `docs/design/specs/2026-12-15-share-repo-scenario1-design.md` (11/5 설계 `2026-11-05-per-user-env-and-share-repo-design.md`의 4.6·5·6·10절을 대체)

## Global Constraints

- 문서·주석·출력 메시지는 한국어. 시각은 KST.
- 개발 repo(`arin-kr/ringdog`)는 **public**: 계정 ID·ARN·Slack ID·키·이메일을 repo에 넣지 않는다. 값은 로컬 프로필 파일(개발) 또는 공유 repo Secret/Variables(공유)에만.
- 같은 Datadog org. 개발 쪽 이름은 바꾸지 않는다: 모니터 `[RingDog demo {{env.name}}] …`, Workflow handle `ringdog-mitigate-*`, 이름 `ringdog …`.
- 공유 쪽: 모니터 `[RingDog share {{env.name}}] …`, handle `ringdog-share-mitigate-*`, 알림·승인·보고 전부 Slack `[mzc]_internal ws` `#mzc_kisv_datadog_dev`.
- 개발 쪽 env 범위 = 포함 목록(`arin`), 공유 쪽 = `demo-*` − 제외 목록(`arin`). **한 env가 두 프로필 모니터에 동시에 잡히면 안 된다.**
- 공유 쪽 Datadog 소유 계정 = `mzc_tech`(키·Workflow 실행 주체). 공유 쪽 반영은 공유 repo Actions에서만.
- 시나리오 ② 파일(모니터 2개, 대시보드 1개, Workflow `rollback-backend-api`, `demo-deploy/build`)은 개발 프로필에서만 다루고 공유 repo로 내보내지 않는다. 단 ② 개발 모니터 2개도 개발 env 범위로 좁힌다.
- env_id 규칙 `^[a-z][a-z0-9]{1,11}$`, `demo` 금지(기존 `ENV_ID_RE`).
- GitHub OIDC 신뢰는 각 repo `refs/heads/main`만.
- main에 직접 push하지 않는다. 브랜치에서 작업 → 사용자가 머지.
- 기한: 2026-12-18 인수인계.

## Review Focus

1. **기존 개발 모니터를 다시 만들지 않는다** — `adopt`는 정확한 현재 이름으로 찾아 태그만 붙이고, 이후 `apply`는 같은 ID에 PUT한다. 모니터 ID가 바뀌면 Bits 조사 기록·Bits Autonomous Ops scope 연결이 끊긴다. (Task 4 테스트 `test_adopt_tags_existing_without_create`, `test_apply_updates_same_id_after_adopt`)
2. **UI에서만 켜는 설정을 apply가 지우지 않는다** — Composite의 Bits AI SRE 자동 조사 토글 등. 모니터 PUT은 정의의 `options`를 기존 `options`에 **덮어 합치고**(기존 키 유지), 정의에 없는 최상위 필드는 보내지 않는다. 실환경에서는 Task 10에서 토글 유지 확인. (Task 4 `test_apply_merges_existing_options`)
3. **두 프로필 env 범위가 겹치면 apply가 멈춘다** — 개발 모니터의 `ringdog_env_include:<id>`가 공유 쪽 제외 목록에 없으면(또는 반대) `check`/`apply`가 실패해야 한다. (Task 4 `test_overlap_detected_blocks_apply`)
4. **env 필터 문법이 실제 Datadog에서 유효해야 한다** — 메트릭 `{env:demo-*,!env:demo-arin,...}`, 포함 여러 개, RUM·이벤트 검색 제외 구문. 렌더 결과를 `POST /api/v1/monitor/validate`로 검증하는 `check --live`를 두고 Task 10에서 실행. (Task 4 `test_check_live_calls_validate`)
5. **Actions에서 올린 환경을 CLI로(또는 반대로) 내릴 수 있어야 한다** — 같은 state key, `Owner` 태그 `gha-<actor>`, EKS 관리자 Role 신뢰에 인프라 Role 포함. (Task 7 검증 단계, Task 10)

---

## 파일 구조

| 파일 | 책임 | 작업 |
|---|---|---|
| `datadog/monitors/*.json`, `datadog/dashboards/*.json` | 정의(자리표시) | 수정 |
| `datadog/workflows/mitigate-widget.json`, `mitigate-session.json`, `rollback-backend-api.json` | Workflow 정의(이름·handle 자리표시, `*` 허용) | 수정 |
| `datadog/tests/check-env.sh` | 정의 정적 검사 | 수정 |
| `scripts/datadog_profile.py` | 프로필 로드·env 필터·자리표시 렌더 | 신규 |
| `scripts/datadog_workflows.py` | Workflow 정의 검사·렌더·트리거 줄(프로필 handle 앞머리 지원) | 수정 |
| `scripts/datadog_apply.py` | 반영 엔진(check/adopt/apply/delete), CLI | 신규 |
| `scripts/datadog-apply.sh` | 래퍼(인증서·python 실행). `datadog-workflows.sh`는 삭제 | 신규/삭제 |
| `scripts/tests/test_datadog_profile.py`, `test_datadog_apply.py`, `test_datadog_workflows.py`, `datadog-apply-test.sh` | 테스트 | 신규/수정 |
| `.github/workflows/datadog-apply.yml` | 공유 repo 전용 반영 실행 | 신규 |
| `.github/workflows/env.yml` | env up/down/list | 신규 |
| `infra/terraform/team/github.tf`, `main.tf`, `outputs.tf`, `variables.tf`, `terraform.tfvars.example` | 인프라 Role·EKS 관리자 신뢰 | 수정 |
| `scripts/share-manifest.txt`, `scripts/export-share.sh`, `scripts/tests/export-share-test.sh` | 내보내기 범위 | 수정 |
| `docs/setup/01~04`, `datadog/README.md`, `docs/demo/01-flash-sale-db/{README,datadog-setup,datadog-workflow}.md`, `docs/HANDOFF.md` | 문서·인수인계 | 수정/신규 |

---

### Task 1: 정의 파일 자리표시화 + 정적 검사

**Files:**
- Modify: `datadog/monitors/{rum-checkout-slow,apm-checkout-p95,composite-checkout,trending-p95,db-blocking-sessions,checkout-error-rate,watchdog-backend-api}.json`
- Modify: `datadog/dashboards/{demo-flash-sale-db,rum-visitors,demo-bad-deploy}.json` (title만)
- Modify: `datadog/workflows/{mitigate-widget,mitigate-session,rollback-backend-api}.json`
- Modify: `datadog/tests/check-env.sh`

**Interfaces:**
- Produces (자리표시 이름, Task 2·3·4가 채움):
  - 모니터: `<NAME_PREFIX>`(이름 `[<NAME_PREFIX> {{env.name}}] …`과 메시지 안 다른 모니터 언급), `<ENV_METRIC_FILTER>`(메트릭 쿼리 `{…}` 첫 항목), `<ENV_SEARCH_FILTER>`(RUM·이벤트 검색 문자열 첫 항목), `<SLACK_MENTION>`(Composite·② 모니터 알림, 기존 `@slack-<SLACK_ACCOUNT>-<CHANNEL>` 대체), 태그 `ringdog_profile:<PROFILE>`·`ringdog_def:<파일 이름(확장자 없음)>`. Composite 쿼리는 기존대로 `<RUM_CHECKOUT_SLOW_ID> && <APM_CHECKOUT_P95_ID>`.
  - 대시보드: title `[<NAME_PREFIX>] …`(예 `[<NAME_PREFIX>] 01 타임세일 DB 병목`). template variable `env` 기본값 `demo-*` 유지.
  - Workflow: `name` `<HANDLE_PREFIX> 인기상품 장애 대응` / `<HANDLE_PREFIX> 배치 세션 종료` / `<HANDLE_PREFIX> backend-api 롤백 (예비)`, `spec.handle` `<HANDLE_PREFIX>-mitigate-widget` 등. `Resolve_env` 허용 검사: `<WORKFLOW_ENVS>`가 `*`이면 모든 `demo-<id>` 허용.

- [ ] **Step 1: check-env.sh 규칙을 먼저 바꾼다(실패 확인용)**

바꿀 규칙(기존 규칙 중 `env:demo-*` 강제·`{{env.name}}` 강제 부분 교체):
  - 모니터(Composite 제외) `query`에 `<ENV_METRIC_FILTER>`(type `query alert`) 또는 `<ENV_SEARCH_FILTER>`(type `rum alert`·`event-v2 alert`)가 있어야 함. 리터럴 `env:demo-*`는 금지.
  - 모니터 `name`이 `[<NAME_PREFIX> {{env.name}}]`로 시작.
  - 모니터 `tags`에 `ringdog_profile:<PROFILE>`과 `ringdog_def:<파일 stem>`이 있어야 함.
  - 메시지에 `@slack-`가 있으면 `<SLACK_MENTION>`만 허용(`@slack-<SLACK_ACCOUNT>`·실제 핸들 금지).
  - 대시보드 `title`이 `[<NAME_PREFIX>]`로 시작.
  - 기존 유지: JSON 파싱, `ringdog-demo` 금지, `env:demo` 고정 금지, group-by env, 대시보드 템플릿 변수 규칙, Composite 자리표시 규칙.

- [ ] **Step 2: 실행해 실패 확인**

Run: `bash datadog/tests/check-env.sh`
Expected: `FAILED (n)` — 각 모니터에 `<ENV_*_FILTER>` 없음, 이름 앞머리 없음, 태그 없음.

- [ ] **Step 3: 정의 파일을 자리표시로 바꾼다**

  - 메트릭 모니터: `{env:demo-*,` → `{<ENV_METRIC_FILTER>,`. RUM: `rum("env:demo-* …")` → `rum("<ENV_SEARCH_FILTER> …")`. Watchdog 이벤트: `events("source:watchdog env:demo-* …")` → `events("source:watchdog <ENV_SEARCH_FILTER> …")`.
  - 이름·메시지의 `RingDog demo` → `<NAME_PREFIX>`(메시지 속 `[RingDog demo] 결제 장애` 언급 포함).
  - 태그 2개 추가. 기존 `project:ringdog`, `scenario:*` 유지(② Bits scope가 `scenario:02-bad-deploy`에 의존).
  - Workflow JSON: 이름·handle 자리표시, `Resolve_env` 코드에 `allowed[0] === '*' ||` 조건 추가.

- [ ] **Step 4: 정적 검사 통과 확인**

Run: `bash datadog/tests/check-env.sh` → Expected: `PASS`
Run: `python3 -m json.tool` 각 파일 → 파싱 성공

- [ ] **Step 5: Commit** `feat(datadog): profile placeholders in monitor, dashboard and workflow definitions`

---

### Task 2: 프로필 로드·env 필터·렌더 (`scripts/datadog_profile.py`)

**Files:**
- Create: `scripts/datadog_profile.py`
- Test: `scripts/tests/test_datadog_profile.py`

**Interfaces:**
- Produces:
  - `PROFILE_VARS = ("RINGDOG_PROFILE", "NAME_PREFIX", "HANDLE_PREFIX", "ENV_INCLUDE", "ENV_EXCLUDE", "SLACK_MENTION", "SLACK_TEAM_ID", "SLACK_CHANNEL", "GITHUB_REPO")`
  - `class Profile` (dataclass, frozen): `name: str`(`dev`|`share`), `name_prefix: str`, `handle_prefix: str`, `include: tuple[str, ...]`, `exclude: tuple[str, ...]`, `slack_mention: str`, `slack_team_id: str`, `slack_channel: str`, `github_repo: str`
  - `load_profile(environ: Mapping[str, str]) -> Profile` — 모든 변수 필수(`ENV_INCLUDE`/`ENV_EXCLUDE`는 **정확히 하나만** 비어 있지 않아야 함). env_id는 `datadog_workflows.parse_envs` 규칙. `RINGDOG_PROFILE`은 `dev`|`share`. `GITHUB_REPO`는 `owner/name`. 위반 시 `ValueError`(한국어 메시지).
  - `env_metric_filter(p: Profile) -> str`
  - `env_search_filter(p: Profile) -> str`
  - `workflow_envs(p: Profile) -> str` — include면 `"a,b"`, exclude면 `"*"`
  - `values(p: Profile) -> dict[str, str]` — 자리표시 이름 → 값: `NAME_PREFIX, HANDLE_PREFIX, ENV_METRIC_FILTER, ENV_SEARCH_FILTER, SLACK_MENTION, SLACK_TEAM_ID, SLACK_CHANNEL, GITHUB_REPO, WORKFLOW_ENVS, PROFILE`
  - `render_text(text: str, vals: Mapping[str, str], keep: Iterable[str] = ()) -> str` — `<NAME>` 치환(JSON 문자열 안전하게 이스케이프), `keep`에 든 자리표시(예 Composite 자식 ID)는 남기고, 그 밖에 남은 자리표시가 있으면 `ValueError`.

- [ ] **Step 1: 실패하는 테스트 작성** (`unittest`, 네트워크 없음)

```python
DEV = {"RINGDOG_PROFILE": "dev", "NAME_PREFIX": "RingDog demo", "HANDLE_PREFIX": "ringdog",
       "ENV_INCLUDE": "arin", "ENV_EXCLUDE": "", "SLACK_MENTION": "@slack-Acct-chan",
       "SLACK_TEAM_ID": "TTEAM", "SLACK_CHANNEL": "#chan", "GITHUB_REPO": "owner/repo"}
SHARE = dict(DEV, RINGDOG_PROFILE="share", NAME_PREFIX="RingDog share", HANDLE_PREFIX="ringdog-share",
             ENV_INCLUDE="", ENV_EXCLUDE="arin,arin2")

def test_metric_filter_include_single(self):
    self.assertEqual(env_metric_filter(load_profile(DEV)), "env:demo-arin")
def test_metric_filter_include_many(self):
    p = load_profile(dict(DEV, ENV_INCLUDE="arin,arin2"))
    self.assertEqual(env_metric_filter(p), "env IN (demo-arin,demo-arin2)")
def test_metric_filter_exclude(self):
    self.assertEqual(env_metric_filter(load_profile(SHARE)), "env:demo-*,!env:demo-arin,!env:demo-arin2")
def test_search_filter_include_many(self):
    p = load_profile(dict(DEV, ENV_INCLUDE="arin,arin2"))
    self.assertEqual(env_search_filter(p), "(env:demo-arin OR env:demo-arin2)")
def test_search_filter_exclude(self):
    self.assertEqual(env_search_filter(load_profile(SHARE)), "env:demo-* -env:demo-arin -env:demo-arin2")
def test_workflow_envs(self):
    self.assertEqual(workflow_envs(load_profile(DEV)), "arin")
    self.assertEqual(workflow_envs(load_profile(SHARE)), "*")
def test_both_include_and_exclude_rejected(self):
    with self.assertRaises(ValueError): load_profile(dict(DEV, ENV_EXCLUDE="x1"))
def test_neither_include_nor_exclude_rejected(self):
    with self.assertRaises(ValueError): load_profile(dict(DEV, ENV_INCLUDE=""))
def test_bad_env_id_rejected(self):
    with self.assertRaises(ValueError): load_profile(dict(DEV, ENV_INCLUDE="Arin"))
def test_missing_github_repo_rejected(self):
    with self.assertRaises(ValueError): load_profile(dict(DEV, GITHUB_REPO=""))
def test_render_keeps_listed_and_rejects_others(self):
    out = render_text('"<NAME_PREFIX> <RUM_CHECKOUT_SLOW_ID>"', {"NAME_PREFIX": 'R"x'}, keep=["RUM_CHECKOUT_SLOW_ID"])
    self.assertEqual(out, '"R\\"x <RUM_CHECKOUT_SLOW_ID>"')
    with self.assertRaises(ValueError): render_text('"<NOPE>"', {})
```

- [ ] **Step 2: 실패 확인** — Run: `python3 -m unittest scripts/tests/test_datadog_profile.py -v` → `ModuleNotFoundError: datadog_profile`
- [ ] **Step 3: `scripts/datadog_profile.py` 구현** (위 시그니처. 테스트 파일은 기존 `test_datadog_workflows.py`처럼 `sys.path`에 `scripts/` 추가)
- [ ] **Step 4: 통과 확인** — 같은 명령 → `OK`
- [ ] **Step 5: Commit** `feat(datadog): profile loading and env filters for per-repo apply`

---

### Task 3: Workflow 도구를 프로필 handle 앞머리로 일반화 (`scripts/datadog_workflows.py`)

**Files:**
- Modify: `scripts/datadog_workflows.py`
- Modify: `scripts/tests/test_datadog_workflows.py`

**Interfaces:**
- Consumes: Task 1의 Workflow 자리표시 `<HANDLE_PREFIX>`, `<WORKFLOW_ENVS>`(`*` 허용)
- Produces:
  - `PLACEHOLDERS`에 `"HANDLE_PREFIX"` 추가.
  - `WORKFLOWS` 항목: `{"file", "suffix", "monitor_def", "scenario"}` — `suffix` = `mitigate-widget`|`mitigate-session`|`rollback-backend-api`, `monitor_def` = 트리거 모니터 정의 stem(`trending-p95`|`db-blocking-sessions`|`None`), `scenario` = `1`|`2`. handle은 `"%s-%s" % (handle_prefix, suffix)`로 만든다. 모니터를 **이름으로 찾던 부분은 Task 4로 옮기고 여기서 삭제**한다.
  - `trigger_mark(handle_prefix: str) -> str` = `"@workflow-%s-mitigate-" % handle_prefix`
  - `build_trigger_line(handle: str, env_ids: list[str] | None) -> str` — `env_ids`가 `None`(공유 `*`)이면 `{{#is_alert}}@workflow-<handle>(env_name="{{env.name}}"){{/is_alert}}`, 아니면 기존 형식.
  - `is_trigger_line(line: str, handle_prefix: str) -> bool` — 기존 접두어 형식과 `*` 형식 둘 다, 그리고 **해당 handle 앞머리 표식이 있을 때만** 참.
  - `remove_trigger_lines(message: str, handle_prefix: str) -> str`, `upsert_trigger_line(message: str, line: str, handle_prefix: str) -> str`
  - `parse_envs(raw)`는 `"*"`를 받으면 `None` 반환.
  - `check_definition(defn, raw_text)` 그대로(자리표시 목록만 확장).
  - 기존 `apply`/`delete`/`main`/`find_monitor`/`_existing_ids`는 Task 4의 `datadog_apply.py`로 옮긴다(이 모듈은 Workflow 정의 검사·렌더·트리거 줄만).

- [ ] **Step 1: 테스트 수정·추가**

```python
def test_trigger_line_share_star(self):
    line = dw.build_trigger_line("ringdog-share-mitigate-widget", None)
    self.assertEqual(line, '{{#is_alert}}@workflow-ringdog-share-mitigate-widget(env_name="{{env.name}}"){{/is_alert}}')
def test_remove_only_own_prefix(self):
    msg = "body\n" + dw.build_trigger_line("ringdog-mitigate-widget", ["arin"]) + "\n" + \
          dw.build_trigger_line("ringdog-share-mitigate-widget", None)
    out = dw.remove_trigger_lines(msg, "ringdog-share")
    self.assertIn("@workflow-ringdog-mitigate-widget", out)
    self.assertNotIn("@workflow-ringdog-share-", out)
def test_parse_envs_star(self):
    self.assertIsNone(dw.parse_envs("*"))
def test_render_workflow_names_from_prefix(self):
    defn, _ = load("mitigate-widget.json")
    r = dw.render(defn, dict(VALUES, HANDLE_PREFIX="ringdog-share", WORKFLOW_ENVS="*"))
    self.assertEqual(r["name"], "ringdog-share 인기상품 장애 대응")
    self.assertEqual(r["spec"]["handle"], "ringdog-share-mitigate-widget")
```
기존 `ApplyTest`·`MainTest`(이름 기반 모니터 찾기)는 Task 4 테스트로 옮기거나 삭제. `DefinitionTest`는 유지(자리표시 목록만 맞춤).

- [ ] **Step 2: 실패 확인** — `bash scripts/tests/datadog-workflows-test.sh` → 새 테스트 FAIL
- [ ] **Step 3: 구현** (위 Interfaces)
- [ ] **Step 4: 통과 확인** — 같은 명령 → `OK`
- [ ] **Step 5: Commit** `refactor(datadog): workflow handles and trigger lines per profile prefix`

---

### Task 4: 반영 엔진 `scripts/datadog_apply.py` + 래퍼

**Files:**
- Create: `scripts/datadog_apply.py`, `scripts/datadog-apply.sh`
- Delete: `scripts/datadog-workflows.sh`
- Test: `scripts/tests/test_datadog_apply.py`, `scripts/tests/datadog-apply-test.sh`(기존 `datadog-workflows-test.sh` 이름 변경, 세 python 테스트 모두 실행)

**Interfaces:**
- Consumes: Task 2 `load_profile`, `values`, `render_text`, `workflow_envs`; Task 3 `WORKFLOWS`, `check_definition`, `render`, `build_trigger_line`, `upsert_trigger_line`, `remove_trigger_lines`, `parse_envs`, `trigger_mark`; 기존 `DatadogClient`, `ApiError`, `_urllib_transport`(이 모듈로 옮김)
- Produces:
  - `MONITORS` = 정의 목록 `[{"def": "rum-checkout-slow", "scenario": 1}, …, {"def": "composite-checkout", "scenario": 1, "children": {"RUM_CHECKOUT_SLOW_ID": "rum-checkout-slow", "APM_CHECKOUT_P95_ID": "apm-checkout-p95"}}, {"def": "checkout-error-rate", "scenario": 2}, {"def": "watchdog-backend-api", "scenario": 2}]`
  - `DASHBOARDS` = `[{"def": "demo-flash-sale-db", "scenario": 1}, {"def": "rum-visitors", "scenario": 1}, {"def": "demo-bad-deploy", "scenario": 2}]`
  - 프로필 `share`면 `scenario == 2` 항목은 건너뛴다(파일이 없어도 오류 아님). `dev`면 전부 다룬다.
  - 태그 규칙: 모든 모니터에 `ringdog_profile:<p>`, `ringdog_def:<def>`; `dev`면 `ringdog_env_include:<id>`(각각), `share`면 `ringdog_env_exclude:<id>`(각각).
  - `own_monitors(c, profile) -> dict[str, dict]` — `GET /api/v1/monitor?monitor_tags=ringdog_profile:<p>` 결과를 `ringdog_def` 값으로 묶음. 같은 def가 둘 이상이면 `ValueError`.
  - `overlap_problems(c, profile) -> list[str]` — 다른 프로필 모니터의 include/exclude 태그를 읽어: 내가 `share`면 dev include 각각이 내 exclude에 있어야 하고, 내가 `dev`면 내 include 각각이 share exclude에 있어야 한다(share 모니터가 아직 없으면 문제 없음).
  - `adopt(c, profile, defs_root) -> list[str]` — 각 정의를 렌더한 **현재 이름**(Composite는 렌더 이름)으로 `GET /api/v1/monitor?name=` 정확 일치 1개를 찾아 기존 태그 ∪ 프로필 태그로 PUT(태그만). 대시보드·Workflow는 이름/제목 기준이라 adopt 불필요. 찾은 모니터 원본을 `BACKUP_DIR`(기본 `~`)에 `ringdog-datadog-backup-<KST 타임스탬프>.json`으로 저장. `create` 호출 금지.
  - `apply(c, profile, defs_root) -> list[str]` — 순서: overlap 검사(문제 있으면 아무것도 쓰지 않고 `ValueError`) → 자식 모니터 upsert → Composite(자식 ID 채움) upsert → 대시보드 upsert(제목 정확 일치, 없으면 생성) → Workflow upsert(이름 정확 일치) → 트리거 모니터 메시지 = 렌더 메시지 + 트리거 줄(같은 PUT). 모니터 PUT 본문은 `name, type, query, message, tags, options`이고 `options`는 **기존 options에 정의 options를 덮어 합친 것**. 읽기·검사를 모두 끝낸 뒤 쓴다.
  - `delete(c, profile, defs_root) -> list[str]` — 자기 태그 모니터, 자기 앞머리 Workflow, 자기 제목 대시보드만 삭제. `dev` 프로필은 `--yes` 없이는 거부.
  - `check(defs_root, profile=None, c=None, live=False) -> list[str]` — 정적: Workflow `check_definition` + 렌더 가능 여부. `live`면 overlap 검사 + 렌더된 각 모니터를 `POST /api/v1/monitor/validate`.
  - `main(argv, environ=None, transport=None) -> int` — `datadog-apply.sh {check|check --live|adopt|apply|delete [--yes]}`. `DD_API_KEY`, `DD_APP_KEY` 필수(정적 `check` 제외), `DD_SITE` 기본 `datadoghq.com`. 프로필은 `load_profile(environ)`. 출력·오류 한국어.
  - `scripts/datadog-apply.sh`: 기존 래퍼처럼 `SSL_CERT_FILE`(있으면) 설정 후 `python3 scripts/datadog_apply.py "$@"`. 사용법 주석: 개발은 `set -a; source ~/.ringdog-datadog.dev.env; set +a`.

- [ ] **Step 1: 실패하는 테스트 작성** (기존 `FakeTransport`를 이 파일로 옮겨 확장: 모니터 태그 검색·이름 검색·validate·대시보드 목록 응답)

```python
def test_apply_creates_children_before_composite_and_fills_ids(self): ...
    # POST 순서: 자식 4개 → composite, composite query == "<rum id> && <apm id>" (숫자 ID)
def test_apply_share_skips_scenario2(self): ...
    # share 프로필: checkout-error-rate·watchdog·demo-bad-deploy·rollback-backend-api 요청 없음
def test_apply_tags_include_profile_def_and_env_scope(self): ...
    # dev: "ringdog_env_include:arin" / share: "ringdog_env_exclude:arin"
def test_overlap_detected_blocks_apply(self): ...
    # dev 모니터에 ringdog_env_include:arin2, share exclude="arin" → ValueError, 쓰기 요청 0건
def test_adopt_tags_existing_without_create(self): ...
    # 이름 정확 일치 모니터 7개 → PUT(tags만) 7건, POST 0건, 백업 파일 생성
def test_adopt_fails_on_duplicate_name(self): ...
def test_apply_updates_same_id_after_adopt(self): ...
    # own_monitors가 찾은 id로 PUT, POST 없음
def test_apply_merges_existing_options(self): ...
    # 기존 options {"x_ui_only": 1, "thresholds": {...}} + 정의 options → PUT options에 x_ui_only 유지
def test_trigger_line_in_same_put_as_message(self): ...
    # trending-p95 PUT message 끝 줄 == build_trigger_line("ringdog-mitigate-widget", ["arin"])
def test_share_trigger_line_star(self): ...
def test_delete_dev_requires_yes(self): ...
def test_check_live_calls_validate(self): ...
    # validate POST가 렌더된 모니터 수만큼
def test_main_missing_keys_exit_2(self): ...
```

- [ ] **Step 2: 실패 확인** — `bash scripts/tests/datadog-apply-test.sh` → FAIL(`ModuleNotFoundError: datadog_apply`)
- [ ] **Step 3: 구현** (위 Interfaces). 렌더는 `render_text(raw, values(p), keep=composite 자식 자리표시)` 후 `json.loads`.
- [ ] **Step 4: 통과 확인** — 같은 명령 → 세 테스트 파일 모두 `OK`. 이어서 `bash datadog/tests/check-env.sh` → `PASS`
- [ ] **Step 5: Commit** `feat(datadog): per-profile apply for monitors, composite, dashboards and workflows`

---

### Task 5: 공유 repo 전용 반영 워크플로 `datadog-apply.yml`

**Files:**
- Create: `.github/workflows/datadog-apply.yml`

**Interfaces:**
- Consumes: Task 4 CLI `scripts/datadog-apply.sh {check --live|apply}`
- Produces: Actions 워크플로 `datadog-apply`, 입력 `command`(choice: `check`, `apply`, 기본 `check`)

내용(결정값):
- `on: workflow_dispatch`, `run-name: datadog-apply ${{ inputs.command }}`
- job `if: github.repository == 'mzc-isv-group/ringdog-demo'`
- `env`: `RINGDOG_PROFILE: share`, `NAME_PREFIX: ${{ vars.NAME_PREFIX }}`, `HANDLE_PREFIX: ${{ vars.HANDLE_PREFIX }}`, `ENV_INCLUDE: ""`, `ENV_EXCLUDE: ${{ vars.ENV_EXCLUDE }}`, `SLACK_MENTION: ${{ vars.SLACK_MENTION }}`, `SLACK_TEAM_ID: ${{ vars.SLACK_TEAM_ID }}`, `SLACK_CHANNEL: ${{ vars.SLACK_CHANNEL }}`, `GITHUB_REPO: ${{ github.repository }}`, `DD_API_KEY: ${{ secrets.DD_API_KEY }}`, `DD_APP_KEY: ${{ secrets.DD_APP_KEY }}`
- step: checkout → `bash scripts/datadog-apply.sh check --live` → (`apply`일 때만) `bash scripts/datadog-apply.sh apply` → 출력을 `$GITHUB_STEP_SUMMARY`에도 기록. `apply` 끝에 "Composite에 Bits AI SRE 자동 조사를 화면에서 켜세요(mzc_tech 로그인)" 안내 출력.
- `permissions: contents: read`

- [ ] **Step 1:** 작성
- [ ] **Step 2: 검증** — Run: `actionlint .github/workflows/datadog-apply.yml`(WSL에 있으면) 또는 `python3 -c "import yaml,sys;yaml.safe_load(open(sys.argv[1]))" .github/workflows/datadog-apply.yml` → 오류 없음. `grep -n "github.repository == 'mzc-isv-group/ringdog-demo'"` → 1줄.
- [ ] **Step 3: Commit** `feat(ci): datadog-apply workflow for the share repo`

---

### Task 6: 인프라 Role + EKS 관리자 신뢰 (team 스택)

**Files:**
- Modify: `infra/terraform/team/github.tf`, `infra/terraform/team/main.tf`(eks_admin 신뢰), `infra/terraform/team/outputs.tf`, `infra/terraform/team/variables.tf`(설명), `infra/terraform/team/terraform.tfvars.example`

**Interfaces:**
- Produces:
  - `aws_iam_role.github_infra[key]` 이름 `ringdog-gha-infra-<key>`, 신뢰는 기존 `github_deploy_trust[key]`와 같은 문서(같은 repo, `refs/heads/main`). 정책: `arn:aws:iam::aws:policy/AdministratorAccess` 연결(팀 IAM 그룹과 같은 수준 — `main.tf:12-14`). `max_session_duration = 7200`(up 약 40분 + cd).
  - `ringdog-demo-eks-admin`(eks_admin) 신뢰에 `values(aws_iam_role.github_infra)[*].arn` 추가 → Actions에서 `update_kubeconfig`가 공용 관리자 Role을 쓸 수 있게(CLI로 만든 클러스터도 Actions가 내릴 수 있음).
  - output `github_infra_role_arns` (repo key → ARN). 각 repo Secret `AWS_INFRA_ROLE_ARN`에 넣는다.

- [ ] **Step 1:** 작성
- [ ] **Step 2: 검증** — WSL 로컬 복사본에서(`/mnt/d` provider timeout 회피, 기존 방식): `terraform fmt -check` → 0, `terraform validate` → `Success!`. (apply는 Task 10에서 사용자 확인 후)
- [ ] **Step 3: Commit** `feat(infra): per-repo GitHub Actions infra role for env up/down`

---

### Task 7: env up/down/list 워크플로 `env.yml`

**Files:**
- Create: `.github/workflows/env.yml`
- Modify: `scripts/lib-demo-env.sh`(Actions에서 `gh auth status` 대신 `GH_TOKEN` 허용 — `require_tools`가 `GITHUB_ACTIONS=true`면 `gh auth status` 생략), `scripts/demo-up.sh`(마지막 `준비 완료: http://…` 줄 형식 유지 — 워크플로가 읽음)
- Test: `scripts/tests/lib-demo-env-test.sh`(require_tools Actions 분기 1건 추가)

**Interfaces:**
- Consumes: Task 6 Secret `AWS_INFRA_ROLE_ARN`; 기존 `scripts/demo-up.sh <id> --yes`, `scripts/demo-down.sh <id> --yes`, `scripts/demo-list.sh`
- Produces: Actions 워크플로 `env`, 입력 `action`(choice `up`|`down`|`list`), `env_id`(string, `list`면 무시). run-name `env ${{ inputs.action }} ${{ inputs.env_id }}`.

내용(결정값):
- `permissions: id-token: write, contents: read, actions: write`(demo-up이 `cd`를 dispatch)
- `concurrency: group: env-${{ inputs.env_id || 'list' }}, cancel-in-progress: false`
- `timeout-minutes: 90`
- 첫 step: `env_id` 정규식 `^[a-z][a-z0-9]{1,11}$`·`demo` 금지 검사(`list` 제외), `down`이면 입력 확인 없이 진행(Actions 실행 자체가 확인).
- AWS: `aws-actions/configure-aws-credentials`(cd.yml과 같은 버전) `role-to-assume: ${{ secrets.AWS_INFRA_ROLE_ARN }}`, `role-session-name: gha-${{ github.actor }}`, `role-duration-seconds: 7200`, region `ap-northeast-2` → terraform의 `Owner` 태그가 `gha-<actor>`가 된다(`envs/demo/main.tf:8`, 변경 없음).
- 도구: `hashicorp/setup-terraform`(버전은 `infra/terraform/envs/demo/versions.tf` 제약에 맞춤, `terraform_wrapper: false`), `azure/setup-kubectl`, `azure/setup-helm`(cd.yml과 같은 버전). gh·rsync는 러너 기본.
- `GH_TOKEN: ${{ github.token }}`
- up: `bash scripts/demo-up.sh "$ENV_ID" --yes | tee up.log`, 이어 `grep '준비 완료: http' up.log`를 Job Summary에 "쇼핑몰 주소"로.
- down: `bash scripts/demo-down.sh "$ENV_ID" --yes`, 끝에 `bash scripts/demo-list.sh`를 Summary에.
- list: `bash scripts/demo-list.sh` 출력을 Summary에 코드 블록으로.

- [ ] **Step 1: lib 테스트에 Actions 분기 테스트 추가** — `GITHUB_ACTIONS=true`, `gh` 가짜 명령이 `auth status`에서 실패해도 `require_tools` 통과.
- [ ] **Step 2: 실패 확인** — `bash scripts/tests/lib-demo-env-test.sh` → 새 테스트 FAIL
- [ ] **Step 3: lib 수정 + `env.yml` 작성**
- [ ] **Step 4: 검증** — `bash scripts/tests/lib-demo-env-test.sh` → 전부 통과. `env.yml` YAML 파싱·actionlint 통과.
- [ ] **Step 5: Commit** `feat(ci): env workflow to run demo up/down/list from GitHub Actions`

---

### Task 8: 공유 내보내기 범위

**Files:**
- Modify: `scripts/share-manifest.txt`, `scripts/export-share.sh`(LINK_RE), `scripts/tests/export-share-test.sh`

**Interfaces:**
- Produces(공유 repo에 들어가야 하는 것): `datadog/workflows/mitigate-widget.json`, `mitigate-session.json`, `scripts/datadog_apply.py`, `datadog_profile.py`, `datadog_workflows.py`, `datadog-apply.sh`, 세 python 테스트 + `datadog-apply-test.sh`, `.github/workflows/datadog-apply.yml`, `env.yml`, `docs/demo/01-flash-sale-db/datadog-workflow.md`, `docs/HANDOFF.md`
- 계속 빠지는 것: `datadog/workflows/rollback-backend-api.json`, ② 모니터 2개·대시보드 1개, `demo-deploy.yml`, `demo-build.yml`, `deploy/demo/demo-deploy.sh`(+테스트), `scripts/demo-deploy.sh`, `scripts/tests/rollback-summarize-test.js`, `docs/demo/02-*`, `docs/design/`, `docs/worklog/`, `apps/android-app/`, 내보내기 도구 자신.
- `LINK_RE`: `datadog-workflow.md` 링크 삭제 규칙 제거(`02-bad-deploy`, `docs/design` 규칙은 유지).

- [ ] **Step 1: 테스트 기대값 변경** — "Workflow 도구 없어야 함" → "위 목록 있어야 함 + `rollback-backend-api.json` 없어야 함"
- [ ] **Step 2: 실패 확인** — `bash scripts/tests/export-share-test.sh` → FAIL
- [ ] **Step 3: manifest·LINK_RE 수정**
- [ ] **Step 4: 통과 확인** — 같은 명령 → 전부 통과
- [ ] **Step 5: Commit** `feat(share): export scenario 1 workflow tooling and env workflow`

---

### Task 9: 문서·인수인계

**Files:**
- Modify: `docs/setup/01-prerequisites.md`, `02-infra.md`, `03-deploy.md`, `04-datadog.md`, `datadog/README.md`, `docs/demo/01-flash-sale-db/README.md`, `datadog-setup.md`, `datadog-workflow.md`
- Create: `docs/HANDOFF.md`

결정값(문서가 말해야 하는 것):
- **01 사전 준비:** 팀원 필수 = 공유 repo Write, Datadog org 계정, Slack `#mzc_kisv_datadog_dev`. AWS IAM 사용자·WSL 도구는 "CLI 대체 경로·kubectl 디버깅용(선택)" 절로 이동.
- **02 인프라:** 1순위 = Actions → `env` → Run workflow(`up`/`down`/`list`, 시간 40분/20분). CLI는 대체 경로. team 스택에 인프라 Role(`ringdog-gha-infra-<key>`, AdministratorAccess, main만 신뢰) 추가 절차와 output 이름.
- **03 배포:** Secret 표에 `AWS_INFRA_ROLE_ARN` 추가. 공유 repo Variables 표: `NAME_PREFIX=RingDog share`, `HANDLE_PREFIX=ringdog-share`, `ENV_EXCLUDE`(개발 env 목록), `SLACK_MENTION`, `SLACK_TEAM_ID`, `SLACK_CHANNEL` — 값 자체는 문서에 쓰지 않음. 공유 repo `DD_API_KEY`/`DD_APP_KEY`는 `mzc_tech` 소유 키.
- **04 Datadog:** 공유 쪽 Slack 워크스페이스 `[mzc]_internal ws` 연동·채널 등록·Datadog 앱 초대. 모니터·대시보드·Workflow는 UI import가 아니라 반영 도구(공유: Actions `datadog-apply`, 개발: 로컬 `datadog-apply.sh`).
- **`datadog-workflow.md`:** "개발 repo 전용" 문구 삭제. 프로필 표(dev/share 값 예시·변수 이름), 개발 쪽 첫 전환(`adopt` → `apply`) 절차, 공유 쪽 Actions 절차, 겹침 검사, Datadog GitHub App을 `mzc-isv-group/ringdog-demo`에 설치.
- **시나리오 ① README:** "자동 대처(개발 중)" 문구를 "Slack 승인 자동 대처 + 수동 대체"로. 대본의 대처 단계에 "승인 버튼 → 안 오면 `demo-control mitigate`". 체크리스트에 `env` 워크플로.
- **`docs/HANDOFF.md`(공유 repo에도 들어감):** 무엇이 어디에(repo 구조 한 표), 팀원 시연 5단계(env up → inject → 승인 2번 → reset/env down), 관리자 일(팀원 초대·회수, 개발 env 추가 시 두 쪽 env 목록 함께 수정, `datadog-apply`), 비용·정리(env-report 18:00), 알려진 문제·다음 단계: ① App Builder 앱(설계 5.8 요약), ② 시나리오 ② 공유(Bits scope·guardrail·승인자, RUM 쿠폰 수정 브랜치 `fix/rum-browser-coupon-clear`, Bits Triage `watch` 대응), ③ Owner 배너 버그(`print_env_banner`).

- [ ] **Step 1:** 작성
- [ ] **Step 2: 검증** — `bash scripts/tests/export-share-test.sh` 통과(링크 규칙). `grep -rn "개발 repo 전용" docs/ datadog/ scripts/` → 0줄. 민감값 검사(`export-share.sh`가 쓰는 패턴)로 문서에 ID·키 없음.
- [ ] **Step 3: Commit** `docs: teammate handoff for share repo scenario 1`

---

### Task 10: 실환경 반영·검증 (사용자와 함께, 순서 고정)

자동 테스트가 아닌 체크리스트. 각 단계 결과(시각 KST, 링크, 실패 원인)를 `docs/HANDOFF.md` 검증 기록 절과 작업 로그에 남긴다. AWS 비용이 드는 단계 전에는 사용자 확인.

- [ ] **Step 1: 머지 준비** — 이 브랜치와 `fix/rum-browser-coupon-clear`를 사용자가 main에 머지(main의 미push 커밋 포함). Claude는 main에 push하지 않는다.
- [ ] **Step 2: team 스택 apply(사용자 확인)** — tfvars `github_repos`에 `share = "mzc-isv-group/ringdog-demo"` 추가 → WSL 로컬 복사본에서 `terraform apply` → `github_deploy_role_arns`·`github_infra_role_arns` 확인 → 개발 repo Secret `AWS_INFRA_ROLE_ARN` 등록.
- [ ] **Step 3: 개발 쪽 전환(공유 켜기 전)** — (리뷰 #5) 먼저 Composite 모니터 전체 JSON을 GET해 저장하고, 화면에서 Bits AI SRE 토글을 껐다 켜며 다시 GET해 토글이 어느 필드에 저장되는지 diff로 확인한다. apply 후 다시 GET해 그 필드가 유지되는지 본다. 그다음 `~/.ringdog-datadog.dev.env`(dev 값, `ENV_INCLUDE=arin`) → `datadog-apply.sh check --live` → `adopt`(백업 파일 확인) → `apply` → 개발 모니터 7개 쿼리가 `demo-arin`만 보는지, Composite Bits 토글 유지, Bits Autonomous Ops scope(`scenario:02-bad-deploy`) 연결 유지 확인.
- [ ] **Step 4: 사용자 설치 3가지** — `mzc-isv-group/ringdog-demo` private 생성(기본 `main`), Datadog GitHub App을 이 repo에 설치(Actions 쓰기), Datadog Slack 연동에 `[mzc]_internal ws` 추가·`#mzc_kisv_datadog_dev` 등록·Datadog 앱 초대.
- [ ] **Step 5: 내보내기·첫 push** — `export-share.sh` → 결과 확인 → 사용자 확인 후 push. 공유 repo Secret(`AWS_ROLE_ARN`=share deploy, `AWS_INFRA_ROLE_ARN`=share infra, `DD_API_KEY`/`DD_APP_KEY`=`mzc_tech`, RUM 값, `SLACK_WEBHOOK_URL`) · Variables 입력. 브랜치 보호(main).
- [ ] **Step 6: 공유 쪽 반영** — Actions `datadog-apply` `check` → `apply` → `[RingDog share …]` 모니터 5개·대시보드·Workflow 2개 생성, 쿼리가 `demo-*` − `demo-arin`, 겹침 검사 통과 → `mzc_tech`로 Composite Bits 토글.
- [ ] **Step 7: 팀원 시점 검증(브라우저만, AWS 비용)** — 공유 repo Actions `env up`(env_id 예 `kisv1`) → Summary에 쇼핑몰 주소 → `demo-control` `inject` → `#mzc_kisv_datadog_dev`에만 Composite 알림·승인 요청(개발 채널 무반응) → 승인 2번 → 공유 repo `demo-control` 실행·3분 뒤 보고 → 수동 `mitigate` 1회 → `reset` → `env down` → `env list`에서 사라짐 + AWS 직접 확인(EKS·RDS·MSK·OpenSearch·ALB·NAT·VPC 없음). `Owner` 태그 `gha-<actor>` 확인.
- [ ] **Step 8: 정리·기록** — 검증 기록을 `docs/HANDOFF.md`에, 남은 문제를 "다음 단계"에. 사용자가 팀원에게 공유 repo 링크·HANDOFF 전달.
