# 시나리오 ① 자동 대처 Workflow (정의 파일 + 반영 스크립트) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 원인별 트리거 모니터가 울리면 Slack 승인 → `demo-control` 실행 → 지표 보고를 하는 Datadog Workflow 2개를 repo 정의 파일로 만들고, `bash scripts/datadog-workflows.sh apply` 한 줄로 Datadog에 반영한다.

**Architecture:** Workflow spec은 `datadog/workflows/*.json`(비밀 값은 `<...>` 자리표시)에 두고, Python 표준 라이브러리만 쓰는 `scripts/datadog_workflows.py`가 자리표시 치환·정의 검사·Datadog API 호출(Workflow 생성/갱신/삭제, 트리거 모니터 메시지에 호출 줄 추가/제거)을 한다. `scripts/datadog-workflows.sh`는 WSL에서 이를 부르는 얇은 진입점이다. 공유 repo로는 내보내지 않는다.

**Tech Stack:** Python 3.9+ 표준 라이브러리(`json`, `urllib.request`, `re`, `unittest`), bash, Datadog API v1(monitors)·v2(workflows).

**Spec:** `docs/design/specs/2026-12-03-flash-sale-auto-mitigation-workflows-design.md` (승인 2026-12-04)

## Global Constraints

- 개발 repo 전용. `datadog/workflows/`, `scripts/datadog-workflows.sh`, `scripts/datadog_workflows.py`, 테스트 파일은 `scripts/share-manifest.txt`에서 제외한다.
- 커밋되는 파일에 Slack 워크스페이스·채널 ID, GitHub Connection ID, org ID, 토큰, 개인 `env_id`를 넣지 않는다. 자리표시는 `<SLACK_TEAM_ID>`, `<SLACK_CHANNEL>`, `<GITHUB_CONNECTION_ID>`, `<GITHUB_REPO>`, `<WORKFLOW_ENVS>` 다섯 개뿐이다.
- 실행 환경변수: `DD_API_KEY`, `DD_APP_KEY`, `DD_SITE`(기본 `datadoghq.com`), `SLACK_TEAM_ID`, `SLACK_CHANNEL`, `GITHUB_CONNECTION_ID`, `WORKFLOW_ENVS`, `GITHUB_REPO`(기본 `arin-kr/ringdog`). 사용자는 `~/.ringdog-workflows.env`(WSL)에 두고 `source`한다. 스크립트는 값을 출력하지 않는다.
- `env_id` 규칙: `^[a-z][a-z0-9]{1,11}$`, `demo` 금지. Datadog env 태그는 `demo-<id>`.
- Workflow 이름/handle: `ringdog 인기상품 장애 대응` / `ringdog-mitigate-widget`, `ringdog 배치 세션 종료` / `ringdog-mitigate-session`. 입력 파라미터는 `env_name`(STRING) 하나.
- 트리거 모니터(정확한 이름): `[RingDog demo {{env.name}}] 인기상품 API 지연 지속` → widget, `[RingDog demo {{env.name}}] DB 블로킹 세션 지속` → session.
- 모니터 호출 줄 형식(정확히): `{{#is_alert}}{{#is_exact_match "env.name" "demo-a" "demo-b"}}@workflow-<handle>(env_name="{{env.name}}"){{/is_exact_match}}{{/is_alert}}`. `{{#is_alert}}{{#is_exact_match "env.name" `로 시작하고 `@workflow-ringdog-mitigate-`를 포함하는 줄이 호출 줄이다.
- Slack 승인 대기: 1차 첫 승인 10분, 1차 두 번째 승인 15분, 2차 30분. 대처 후 대기 180초. 지표 조회 범위 최근 5분.
- 승인 없이 `demo-control`을 실행하는 경로가 없어야 한다. 허용 목록 밖 `env_name`이면 대처를 실행하지 않고 Slack "자동 대처 대상 아님: `<값>`"만 보낸다.
- Datadog org는 다른 데모와 공유한다. 이름이 정확히 같은 Workflow·모니터만 건드리고, 같은 이름이 둘 이상이면 아무것도 바꾸지 않고 중단한다.
- 스크립트는 WSL bash에서 실행한다. Zscaler 때문에 `~/certs/ca-bundle.pem`이 있고 `SSL_CERT_FILE`이 비어 있으면 그 파일을 `SSL_CERT_FILE`로 쓴다.
- 문서·메시지는 한국어, 시각은 KST.

## Review Focus

1. `WORKFLOW_ENVS`가 비었거나 ` arin`, `Arin`, `demo`, `arin,,x` 같은 값이면 `apply`는 API를 부르기 전에 무엇이 잘못됐는지 말하고 끝나야 한다 → Task 1 테스트 `test_parse_envs_rejects_bad_values`.
2. 모니터 메시지에 이전 허용 목록의 호출 줄이 이미 있거나, 메시지가 줄바꿈 없이 끝나면 `apply`를 두 번 돌려도 호출 줄은 정확히 하나여야 한다 → Task 2 테스트 `test_upsert_replaces_old_line`, `test_upsert_is_idempotent`, `test_upsert_no_trailing_newline`.
3. Workflow 반영이 실패하면(401/403/400) 모니터는 건드리지 않아야 한다(반쯤 연결된 상태 금지) → Task 3 테스트 `test_apply_stops_before_monitors_on_workflow_error`.
4. 정의 파일에 자리표시가 아닌 실제 ID·토큰이 섞이거나, 치환 후 `<...>`가 남으면 중단해야 한다 → Task 1 테스트 `test_check_flags_secret_like_values`, `test_render_rejects_leftover_placeholder`.
5. 같은 이름의 Workflow나 모니터가 org에 둘 이상이면 어느 것도 바꾸지 않아야 한다 → Task 3 테스트 `test_apply_aborts_on_duplicate_workflow`, `test_apply_aborts_on_duplicate_monitor`.

---

## 파일 구조

| 파일 | 책임 |
|---|---|
| `datadog/workflows/mitigate-widget.json` | 1차 Workflow 생성 요청의 `attributes`(name, description, published, spec) |
| `datadog/workflows/mitigate-session.json` | 2차 Workflow |
| `scripts/datadog_workflows.py` | 순수 함수(검사·치환·호출 줄) + API 클라이언트 + CLI(`apply`/`check`/`delete`) |
| `scripts/datadog-workflows.sh` | WSL 진입점: CA 번들 설정 후 `python3 scripts/datadog_workflows.py "$@"` |
| `scripts/tests/test_datadog_workflows.py` | unittest (네트워크 없음, 가짜 HTTP) |
| `scripts/tests/datadog-workflows-test.sh` | `python3 -m unittest` 실행 래퍼 (다른 테스트와 같은 진입 방식) |
| `scripts/share-manifest.txt` | 위 파일들 제외 |
| `scripts/tests/export-share-test.sh` | 제외 확인 항목 추가 |
| `docs/demo/01-flash-sale-db/datadog-workflow.md` | 화면 제작 안내 → 스크립트 반영 안내로 교체 |
| `docs/demo/01-flash-sale-db/README.md` | F8 상태 갱신 |

---

### Task 1: Workflow 정의 파일 + 검사·치환

**Files:**
- Create: `datadog/workflows/mitigate-widget.json`, `datadog/workflows/mitigate-session.json`
- Create: `scripts/datadog_workflows.py` (순수 함수 부분)
- Create: `scripts/tests/test_datadog_workflows.py`, `scripts/tests/datadog-workflows-test.sh`

**Interfaces:**
- Produces (in `scripts/datadog_workflows.py`):
  - `PLACEHOLDERS = ("SLACK_TEAM_ID", "SLACK_CHANNEL", "GITHUB_CONNECTION_ID", "GITHUB_REPO", "WORKFLOW_ENVS")`
  - `WORKFLOWS = [{"file": "mitigate-widget.json", "handle": "ringdog-mitigate-widget", "monitor": "[RingDog demo {{env.name}}] 인기상품 API 지연 지속"}, {"file": "mitigate-session.json", "handle": "ringdog-mitigate-session", "monitor": "[RingDog demo {{env.name}}] DB 블로킹 세션 지속"}]`
  - `parse_envs(raw: str) -> list[str]` — 쉼표 구분, 각 값 env_id 규칙 검사, 실패 시 `ValueError`(한국어 메시지, 잘못된 값 포함)
  - `load_definition(path: str) -> dict`
  - `check_definition(defn: dict, raw_text: str) -> list[str]` — 문제 목록(빈 목록 = 통과)
  - `render(defn: dict, values: dict[str, str]) -> dict` — 문자열 전체에서 `<NAME>` 치환, 남은 `<[A-Z_]+>` 있으면 `ValueError`. `WORKFLOW_ENVS` 값은 `parse_envs` 결과를 쉼표로 다시 이은 문자열.

**정의 파일 내용 (spec 5.4, 5.5 그대로):**
- 최상위 키: `name`, `description`, `published: true`, `spec`.
- `spec.handle`, `spec.inputSchema.parameters = [{"name": "env_name", "type": "STRING"}]`, `spec.triggers = [{"monitorTrigger": {}, "startStepNames": ["Resolve_env"]}]`, `spec.connectionEnvs = [{"env": "default", "connections": [{"connectionId": "<GITHUB_CONNECTION_ID>", "label": "GITHUB"}]}]`.
- actionId·파라미터 이름은 spec 3장 표를 쓴다. Slack 단계는 `teamId: "<SLACK_TEAM_ID>"`, `channel: "<SLACK_CHANNEL>"`. GitHub 단계는 `connectionLabel: "GITHUB"`, `repository: "<GITHUB_REPO>"`, `workflowId: "demo-control.yml"`, `ref: "main"`, 입력값은 파라미터 `inputs`에 `{"env_id": "{{ Steps.Resolve_env.data.env_id }}", "action": ..., "target": ...}` (이름은 Task 4에서 확정).
- 단계 이름 (1차, 이 이름을 테스트가 검사한다): `Resolve_env`(func) → `Check_env`(if: `{{ Steps.Resolve_env.data.allowed }}` eq `true`; false → `Notify_not_allowed`) → `Approve_widget_off`(interactive: `위젯 OFF`→`approve`, `무시`→`ignore`, `timeoutHours: 0.17`; ignore와 errorHandlers fallback → `Notify_manual`) → `Trigger_mitigate_widget`(github, errorHandlers fallback → `Notify_dispatch_failed`) → `Wait_after_widget`(sleep 180) → `Query_after_widget`(metrics) → `Summarize_after_widget`(func) → `Report_widget_off`(simple) → `Approve_fix_index`(interactive: `인덱스 적용 후 위젯 ON`→`approve`, `나중에`→`later`, `timeoutHours: 0.25`; later·timeout → `Notify_keep_widget_off`) → `Trigger_fix_index`(github, fallback `Notify_dispatch_failed`) → `Wait_after_fix` → `Query_after_fix` → `Summarize_after_fix` → `Report_fixed`.
- 단계 이름 (2차): `Resolve_env` → `Check_env` → `Approve_kill_session`(`블로킹 세션 종료`→`approve`, `무시`→`ignore`, `timeoutHours: 0.5`) → `Trigger_mitigate_session` → `Wait_after_kill` → `Query_after_kill` → `Summarize_after_kill` → `Report_recovered`, 그리고 `Notify_not_allowed`, `Notify_manual`, `Notify_dispatch_failed`.
- `Resolve_env` 스크립트: `$.Trigger.env_name`에서 `demo-`를 떼고, env_id 규칙·`demo` 금지·`'<WORKFLOW_ENVS>'.split(',')` 포함 여부를 검사해 `{env_id, env_name, allowed, reason}`을 반환.
- 지표 쿼리는 spec 5.4 6단계, 5.5 6단계 문자열을 쓰고 `<id>` 자리에 `{{ Steps.Resolve_env.data.env_id }}`. `Summarize_*`는 각 쿼리의 마지막 non-null 값을 사람이 읽는 숫자(CPU %, p95 초 소수 2자리, 세션 수 정수)로, 없으면 `"데이터 없음"`; `recovered`(trending p95 < 1초 / checkout p95 < 3초 / 블로킹 0) 불리언도 반환. 보고 문구는 spec 5.4/5.5와 "실행 요청 후 3분 지표", `recovered`가 false면 끝에 `https://github.com/<GITHUB_REPO>/actions/workflows/demo-control.yml` 링크.
- 모든 Slack 문구 앞에 `[{{ Steps.Resolve_env.data.env_name }}]`.

- [ ] **Step 1: 실패하는 테스트 작성** — `scripts/tests/test_datadog_workflows.py`:
  - `test_parse_envs_accepts`: `parse_envs("arin")==["arin"]`, `parse_envs("arin,arin2")==["arin","arin2"]`
  - `test_parse_envs_rejects_bad_values`: `""`, `" arin"`, `"Arin"`, `"demo"`, `"arin,,x"`, `"a"` 각각 `ValueError`
  - `test_definitions_pass_check`: 두 정의 파일 모두 `check_definition(...) == []`
  - `test_graph_is_closed`: 모든 `nextStepName`·`startStepNames`·`fallbackStepName`이 존재하는 단계 이름 (check_definition 안에서 검사, 깨진 사본으로 실패 메시지 확인)
  - `test_every_trigger_step_is_behind_approval`: `actionId`가 `...github.actions.triggerWorkflowRun`인 모든 단계로 가는 경로가 `send_interactive_message` 단계의 `approve` 분기를 거친다(시작점에서 BFS, approve 분기를 제외하면 도달 불가)
  - `test_check_flags_secret_like_values`: 정의 사본에 `xoxb-1`, `ghp_x`, `github_pat_x`, 12자리 숫자, UUID를 넣으면 각각 문제 1개 이상
  - `test_render_substitutes_all` / `test_render_rejects_leftover_placeholder`
  - `test_handles_and_names`: 각 파일의 `spec.handle`, `name`이 `WORKFLOWS`/Global Constraints와 일치, `published is True`, inputSchema가 `env_name` 하나
- [ ] **Step 2: 실행해 실패 확인** — WSL: `bash scripts/tests/datadog-workflows-test.sh` → `ModuleNotFoundError` 또는 FAIL
- [ ] **Step 3: 구현** — 정의 파일 2개와 위 함수들. 비밀 패턴 정규식: `xoxb-`, `ghp_`, `github_pat_`, `\b\d{12}\b`, `\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b`.
- [ ] **Step 4: 테스트 통과 확인** — `bash scripts/tests/datadog-workflows-test.sh` → `OK`
- [ ] **Step 5: 커밋**
```bash
git add datadog/workflows scripts/datadog_workflows.py scripts/tests/test_datadog_workflows.py scripts/tests/datadog-workflows-test.sh
git commit -m "feat(datadog): auto-mitigation workflow definitions with offline checks"
```

---

### Task 2: 모니터 호출 줄 함수

**Files:**
- Modify: `scripts/datadog_workflows.py`
- Test: `scripts/tests/test_datadog_workflows.py`

**Interfaces:**
- Consumes: `parse_envs`
- Produces:
  - `build_trigger_line(handle: str, env_ids: list[str]) -> str` — Global Constraints의 정확한 형식, env는 `demo-<id>` 순서 유지
  - `is_trigger_line(line: str) -> bool`
  - `upsert_trigger_line(message: str, line: str) -> str` — 기존 호출 줄(들)을 지우고 끝에 새 줄 하나. 본문 끝 줄바꿈 정리(본문과 호출 줄 사이 줄바꿈 1개)
  - `remove_trigger_lines(message: str) -> str`

- [ ] **Step 1: 실패하는 테스트**
  - `test_build_line_exact`: `build_trigger_line("ringdog-mitigate-widget", ["arin","arin2"]) == '{{#is_alert}}{{#is_exact_match "env.name" "demo-arin" "demo-arin2"}}@workflow-ringdog-mitigate-widget(env_name="{{env.name}}"){{/is_exact_match}}{{/is_alert}}'`
  - `test_upsert_appends`: `"본문"` → `"본문\n" + line`
  - `test_upsert_no_trailing_newline`, `test_upsert_replaces_old_line`(이전 env 목록 줄 → 새 줄 하나), `test_upsert_is_idempotent`(두 번 적용 결과 동일)
  - `test_remove_restores_body`: `remove_trigger_lines(upsert_trigger_line(m, line)) == m.rstrip("\n")`
  - `test_unrelated_workflow_mention_kept`: 본문의 다른 `@workflow-other` 줄은 남는다
- [ ] **Step 2: 실패 확인** — `bash scripts/tests/datadog-workflows-test.sh`
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인**
- [ ] **Step 5: 커밋** — `git commit -m "feat(datadog): monitor trigger line helpers for allowlisted envs"`

---

### Task 3: API 클라이언트 + `apply`/`check`/`delete` CLI + 공유 제외

**Files:**
- Modify: `scripts/datadog_workflows.py`
- Create: `scripts/datadog-workflows.sh`
- Modify: `scripts/share-manifest.txt`, `scripts/tests/export-share-test.sh`
- Test: `scripts/tests/test_datadog_workflows.py`

**Interfaces:**
- Consumes: Task 1·2 함수 전부
- Produces:
  - `class DatadogClient(site: str, api_key: str, app_key: str, transport=None)` — `request(method, path, body=None) -> dict`. `transport(method, url, headers, body_bytes) -> (status:int, body:bytes)`를 주입할 수 있다(테스트용). 기본은 `urllib.request`. 2xx 아니면 `ApiError(status, path, 응답 앞 300자)`.
  - `list_workflows(c) -> list[dict]` (`GET /api/v2/workflows`, 페이지가 있으면 끝까지)
  - `find_monitor(c, name) -> dict` (`GET /api/v1/monitor?name=<name>` 후 이름 정확 일치 필터; 0개·2개 이상이면 `ApiError` 아닌 `ValueError`)
  - `apply(c, values: dict, defs_dir: str) -> list[str]` — 순서: (1) 두 정의 모두 render·check (2) 목록에서 이름 정확 일치 찾기, 둘 이상이면 중단 (3) 각각 없으면 `POST /api/v2/workflows` body `{"data": {"type": "workflows", "attributes": rendered}}`, 있으면 `PATCH /api/v2/workflows/{id}` 같은 body에 `data.id` (4) **둘 다 성공한 뒤에만** 트리거 모니터 두 개를 찾고 `PUT /api/v1/monitor/{id}` body `{"message": upsert_trigger_line(...)}`. 반환: 사람이 읽는 결과 줄 목록(ID·이름, 값은 출력하지 않음)
  - `delete(c, values, defs_dir) -> list[str]` — 모니터에서 `remove_trigger_lines` 먼저, 그다음 Workflow `DELETE`(없으면 건너뜀)
  - `main(argv) -> int` — `check`(환경변수 불필요, 정의 파일만), `apply`/`delete`(필수 환경변수 누락 시 빠진 이름만 출력, exit 2). `WORKFLOW_ENVS`는 `parse_envs`로 먼저 검사.
- `scripts/datadog-workflows.sh`: `set -euo pipefail`; `SSL_CERT_FILE`이 비어 있고 `~/certs/ca-bundle.pem`이 있으면 export; `exec python3 "$(dirname "$0")/datadog_workflows.py" "$@"`.

- [ ] **Step 1: 실패하는 테스트** (가짜 transport가 호출 기록을 남기고 미리 정한 응답을 돌려준다)
  - `test_apply_creates_then_links_monitors`: 빈 목록 → POST 2회 → 모니터 GET 2회 → PUT 2회, PUT 메시지가 호출 줄로 끝남
  - `test_apply_updates_existing`: 같은 이름 1개 → PATCH, POST 없음
  - `test_apply_aborts_on_duplicate_workflow`: 같은 이름 2개 → POST/PATCH/PUT 없음, 예외
  - `test_apply_aborts_on_duplicate_monitor`: 모니터 2개 일치 → PUT 없음
  - `test_apply_stops_before_monitors_on_workflow_error`: 두 번째 POST가 403 → PUT 없음, `ApiError`
  - `test_delete_unlinks_then_deletes`: PUT(호출 줄 제거) 뒤 DELETE
  - `test_main_missing_env_lists_names`: `DD_APP_KEY`·`SLACK_TEAM_ID` 없음 → exit 2, 출력에 두 이름, 어떤 값도 출력 안 함
  - `test_request_headers`: `DD-API-KEY`, `DD-APPLICATION-KEY`, `Content-Type: application/json`, URL이 `https://api.<site>`
- [ ] **Step 2: 실패 확인**
- [ ] **Step 3: 구현** (`apply`/`delete`/`main`, sh 래퍼)
- [ ] **Step 4: 통과 확인** — `bash scripts/tests/datadog-workflows-test.sh` → `OK`; `bash scripts/datadog-workflows.sh check` → 두 파일 통과 출력
- [ ] **Step 5: 공유 제외** — `scripts/share-manifest.txt` 제외 블록에 `!datadog/workflows/`, `!scripts/datadog-workflows.sh`, `!scripts/datadog_workflows.py`, `!scripts/tests/datadog-workflows-test.sh`, `!scripts/tests/test_datadog_workflows.py` 추가. `export-share-test.sh`의 "없음" 검사에 같은 경로 추가.
- [ ] **Step 6: 확인** — `bash scripts/tests/export-share-test.sh` → FAIL 0
- [ ] **Step 7: 커밋**
```bash
git add scripts/datadog_workflows.py scripts/datadog-workflows.sh scripts/tests scripts/share-manifest.txt
git commit -m "feat(scripts): datadog-workflows apply/check/delete, dev-repo only"
```

---

### Task 4 (실 API, 환경 불필요): 첫 반영 + 미확인 사항 확정

사용자 키가 필요하다. 키 값은 WSL 파일에만 있고 출력하지 않는다. **실행 전 사용자 확인**(Datadog org에 Workflow 2개가 생기고 모니터 2개 메시지가 바뀜).

- [ ] **Step 1:** WSL `source ~/.ringdog-workflows.env && bash scripts/datadog-workflows.sh apply` → 결과 줄 확인. 400이면 응답의 필드 오류로 정의를 고친다(spec 6장 항목).
- [ ] **Step 2: 확정 (spec 6장)** — 읽기 전용으로 생성된 Workflow를 `GET`해 확인하고, 사용자가 Datadog 화면에서 그래프·단계 설정을 본다:
  - GitHub 단계: 입력값이 화면의 "Inputs"에 보이는지(파라미터 이름이 `inputs`가 아니면 화면에서 한 번 넣어 보고 `GET`으로 이름 확인 후 정의 수정), Connection이 선택되어 있는지
  - `timeoutHours` 소수가 저장·표시되는지(안 되면 `1`로 바꾸고 spec·문서에 기록)
  - 모니터 두 개 메시지 끝에 호출 줄이 붙었는지, `{{#is_exact_match}}` 다중 값이 미리보기에서 오류 없는지(오류면 env마다 블록을 나누도록 `build_trigger_line` 수정 + 테스트 갱신)
- [ ] **Step 3: 허용 밖 실행** — Workflow 화면에서 `ringdog 인기상품 장애 대응`을 `env_name=demo-zz` 로 수동 실행 → Slack에 "자동 대처 대상 아님" 하나만, GitHub Actions에 `demo-control` 실행이 없음 확인. 2차도 같게.
- [ ] **Step 4:** 고친 내용이 있으면 테스트 갱신 → `bash scripts/tests/datadog-workflows-test.sh` OK → `apply` 재실행 → 커밋 `fix(datadog): align workflow definitions with live API`.

---

### Task 5: 문서

**Files:**
- Modify: `docs/demo/01-flash-sale-db/datadog-workflow.md` — 2·3절의 화면 제작 표를 "단계 요약 + 정의 파일 경로"로 줄이고, 1절(GitHub Connection)은 유지, 새 절 "반영": 준비물(spec 5.7), `~/.ringdog-workflows.env` 예시(값 없이 이름만), `apply`/`check`/`delete`, 허용 환경 변경 시 `apply` 재실행, 모니터를 repo JSON으로 다시 import하면 호출 줄이 사라지므로 `apply` 재실행. 4절(Export JSON)은 삭제.
- Modify: `docs/demo/01-flash-sale-db/README.md` — F8 행: `🔄 진행 중`, 비고 "정의 파일 + `scripts/datadog-workflows.sh` (개발 repo 전용), 실환경 검증 대기". (README는 공유 repo로 나가므로 링크는 `datadog-workflow.md`로만 — 내보낼 때 그 링크 줄은 자동 삭제됨)
- [ ] **Step 1:** 수정
- [ ] **Step 2:** `bash scripts/tests/export-share-test.sh` → FAIL 0
- [ ] **Step 3:** 커밋 `docs(demo-01): auto-mitigation workflows via definition files`

---

### Task 6 (실환경): 장애 시나리오 검증

**사용자 확인 후** 진행(AWS 비용). 12/1 사용자별 환경의 env 2개 격리 검증(`docs/setup/02-infra.md` §2-7)과 함께 하면 좋다.

- [ ] **Step 1:** `bash scripts/demo-up.sh <허용 env_id>` (WSL, `run_in_background` + 로그 확인) → 모니터에 `demo-<id>` 그룹이 생기는지(평시 OK) 확인
- [ ] **Step 2: 평시 수동 실행** — 1차를 `env_name=demo-<id>`로 실행 → 승인 → Actions `demo-control <id> mitigate` 실행 → 3분 뒤 보고 → 두 번째 승인에서 `나중에` → "위젯 OFF 상태 유지" 확인 → `demo-control.sh <id> reset`
- [ ] **Step 3: 2차 평시 수동 실행** — 승인 → 블로커 없음에서 안전 모드 배치만 실행, 보고 확인 → `reset`
- [ ] **Step 4: 실제 장애** — `demo-control.sh <id> inject` → 인기상품 모니터 Alert → 1차 자동 시작 → 승인 2번 → "원인 ① 해결" 보고. 블로킹 모니터 Alert → 2차 → "결제 회복" 보고. 각 시각(KST) 기록 → `reset`
- [ ] **Step 5 (가능하면):** 허용 안 된 두 번째 env에서 `inject` → 모니터 Alert에도 Workflow가 시작되지 않음 확인
- [ ] **Step 6:** 결과를 `datadog-workflow.md`·README F8(✅)에 반영, 커밋 `docs(demo-01): auto-mitigation verified on live env`
- [ ] **Step 7:** 사용자에게 환경 삭제 여부 확인 → `demo-down`
