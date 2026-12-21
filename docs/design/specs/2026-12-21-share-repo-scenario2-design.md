# 공유 repo(`ringdog-demo`)에 시나리오 ② 추가 — Bits 자동 대처를 개발·공유로 나눠서

작성: 2026-12-21 · 상태: 초안(사용자 확인 전)
이어받는 문서: [`2026-12-15-share-repo-scenario1-design.md`](./2026-12-15-share-repo-scenario1-design.md)(①의 dev/share 프로필 분리, 접근안 B)와 [`2026-12-04-demo-bad-deploy-bits-remediation-design.md`](./2026-12-04-demo-bad-deploy-bits-remediation-design.md)(② 줄거리·Bits 대처). 두 문서에서 바꾸는 것만 적는다.

## 1. 왜 하나

시나리오 ①은 공유 repo `mzc-isv-group/ringdog-demo`로 넘어갔고 팀원 시점 실검증까지 끝났다(2026-12-16). ②(배포 후 결제 에러 → Bits 조사 → 승인 롤백 → MCP 수정 PR)는 개발 repo에서만 돈다. **팀원이 ②도 혼자 시연할 수 있어야 한다**: 자기 env에 v1.1.0을 배포하고, Bits가 조사·롤백을 제안하면 공유 채널에서 승인하고, MCP로 수정 PR까지 만든다.

①과 같은 원칙을 지킨다: 개발 쪽과 공유 쪽은 같은 Datadog org를 쓰지만 알림·승인·실행이 섞이지 않고, 공유 쪽은 Arin 개인 자원에 기대지 않는다.

## 2. 목표 / 비목표 / 안티목표

**목표**
- 공유 repo에서 ② 전체 흐름: `demo-build` → `demo-deploy` 1.0.0/1.1.0 → `demo-control coupon` → 공유 쪽 checkout 에러율 모니터 → **공유 쪽 Bits scope**가 조사 → **공유 쪽 guardrail** 승인 요청이 `#mzc_kisv_datadog_dev`에 → 팀원 승인 → 팀원 클러스터 runner가 롤백 → Verify Resolution → MCP 수정 PR(공유 repo `demo/bad-deploy` 대상).
- 예비 롤백 Workflow(수동 실행)도 공유 쪽에 하나 둔다.
- 개발 쪽 ② 동작은 바뀌지 않는다(알림 `#mzc-datadog`, 승인자 Arin). 이번 범위는 **팀원 공유용만**이다(사용자 결정 2026-12-21). 개발 쪽은 공유 쪽과 섞이지 않게 하는 최소 변경(scope·guardrail에 `ringdog_profile:dev` 추가)만 하고, 개발 env를 올려 확인하지 않는다.

**비목표**
- Bits 완전 자동 실행(Allow), Bits Code(12/4 설계 그대로).
- scope·guardrail 코드화(공개 API가 문서에 없음, 1회 설정) — 화면 절차 문서로 둔다(사용자 결정 2026-12-21).
- Datadog App Builder(①의 5.8, 다음 단계).

**안티목표 (돌아가도 실패)**
- 팀원 env의 Bits 조사·승인 요청이 `#mzc-datadog`으로 가거나, 개발 env(`demo-arin`) 것이 `#mzc_kisv_datadog_dev`로 간다.
- 같은 알림에 Bits 조사가 두 번(개발 scope + 공유 scope) 돈다(AI Credits 두 배, 승인 요청 두 개).
- 팀원이 승인 버튼으로 **개발 env**를 롤백할 수 있다 — 개발 env는 공유 guardrail 범위 밖이어야 한다. 팀원끼리는 ①과 같이 서로의 env도 승인할 수 있고, 승인 메시지의 env·클러스터를 보고 자기 것만 누른다(① 5.5 규칙을 따름, *내 결정*).
- 공유 repo `demo-build force`가 개발 쪽 시연 중 ECR 이미지를 바꾼다.
- repo에 계정 ID·Slack/Datadog ID·키가 들어간다.

## 3. 지금 상태 (2026-12-21 확인)

- **개발 repo ②**: 2026-12-14 Bits 롤백 리허설 성공. 모니터 2개(`checkout-error-rate`, `watchdog-backend-api`)·대시보드는 `datadog-apply`의 dev 프로필이 이미 반영(`env:demo-arin`만). 예비 롤백 Workflow는 `<HANDLE_PREFIX>` 자리표시로 이미 프로필화되어 있음.
- **반영 도구**: `scripts/datadog_apply.py`의 `_active()`가 share 프로필이면 scenario 2 항목을 건너뛴다. 공유 트리에 ② 파일이 없을 때도 건너뛴다.
- **내보내기**: `scripts/share-manifest.txt`가 ② 전용 파일(`demo-build.yml`, `demo-deploy.yml`, `deploy/demo/demo-deploy.sh`, `scripts/demo-deploy.sh`, ② 모니터·대시보드, `rollback-backend-api.json`, `rollback-summarize-test.js`, `docs/demo/02-bad-deploy/`)을 뺀다. `export-share.sh`는 `02-bad-deploy` 링크 줄을 지운다. 결과는 공유 repo main의 커밋 하나(`release: <sha>`)이고 **브랜치는 내보내지 않는다.**
- **버그 브랜치** `demo/bad-deploy`(개발 repo): 2026-12-04 main 위의 커밋 1개(`8f450bb`, `orderTotal.ts` + 테스트).
- **Agent**: `cd.yml`이 `BITS_ACTIONS_ENABLED=true`(repo 변수)일 때만 Kubernetes 액션 + Private Action Runner(ownerless, 허용 액션 `rollbackDeployment` 하나)를 켠다. Agent 전역 태그는 `datadog.tags={project:ringdog,env:<DD_ENV>}`. 공유 repo에는 이 변수가 없다(꺼짐).
- **Bits 설정(org 공용, 화면에서 만든 것)**: scope `[RingDog demo] 02 배포 후 결제 에러`(Watch monitor alerts, 태그 `scenario:02-bad-deploy`, guidance에 Slack 채널을 직접 적음 — 12/7 리허설에서 모니터 메시지의 Slack 핸들을 잘못 읽어서). guardrail `[RingDog demo] backend-api 롤백 승인`(Ask, `rollbackDeployment`, 태그 `service:ringdog-backend-api`, 승인자 Arin).
- **알려진 문제**(HANDOFF 2절): Bits Triage가 `watch`로 판정하면 조사를 시작하지 않는다 → 수동으로 조사를 시작하는 절차가 필요.
- **Datadog 문서에서 확인한 것**(2026-12-21):
  - scope는 여러 개 만들 수 있고, Watch monitor alerts는 "tag or query"로 모니터를 고르며, scope마다 Slack 알림을 설정한다.
  - guardrail마다 Slack 워크스페이스·채널을 정하고(Ask면 승인 요청이 그 채널로), 태그는 **정확 일치·와일드카드 불가**. 키가 다른 태그 여러 개 = **모두 가진 리소스만**. 겹치는 Ask guardrail은 **어느 쪽 승인자든 승인 가능**.
  - 승인자 조건: `bits_investigations_write`·`guardrails_read` 권한, guardrail에 이름(사용자·팀·역할), Slack에서 승인하려면 Slack 계정 연결.

## 4. 접근안

### 4.1 Bits scope (사용자 결정 2026-12-21)
| 안 | 내용 | 판단 |
|---|---|---|
| **A. scope 둘** | dev scope는 `scenario:02-bad-deploy` + `ringdog_profile:dev` 모니터만, share scope는 `+ ringdog_profile:share`만. guidance·Slack 채널도 각자 | **선택.** ①의 "같은 env가 두 채널로 안 울림"과 같은 분리 |
| B. scope 하나 공유 | 모든 Bits 알림이 한 채널 | ①에서 안티목표로 정한 채널 섞임이 생김 |

### 4.2 guardrail (사용자 결정 2026-12-21)
| 안 | 내용 | 판단 |
|---|---|---|
| **A. guardrail 둘, Agent 태그로 구분** | 두 repo의 `cd.yml`이 Agent 전역 태그에 `ringdog_profile:<dev|share>`를 더한다. dev guardrail = `service:ringdog-backend-api` + `ringdog_profile:dev`(승인자 Arin, `#mzc-datadog`), share guardrail = `+ ringdog_profile:share`(승인자 팀원, `#mzc_kisv_datadog_dev`) | **선택.** 승인 요청 채널·승인자가 쪽마다 갈리고, 팀원은 개발 env를 승인할 수 없음. **전제: 롤백 대상 리소스(Deployment)에 Agent 전역 태그가 붙어야 함 — 미검증** |
| B. guardrail 하나 | 승인자에 팀원 추가 | 승인 요청 채널이 하나뿐 → 개발 env 승인 요청도 공유 채널로 감. A가 안 될 때의 후퇴안 |

**후퇴 순서**(빌더가 실환경 확인 후 판단): ① `datadog.tags`로 Deployment에 태그가 붙는지 → ② 안 붙으면 Deployment·Pod 라벨(`ringdog_profile`)을 Helm 차트에 넣고 Agent의 라벨→태그 매핑으로 붙이기 → ③ 그래도 안 되면 **그 자리에서 멈추고 사용자에게 묻는다.** B는 안티목표 1(개발 env 승인 요청이 공유 채널로)을 어기므로 확인 없이 진행하지 않는다 *(내 결정)*.

### 4.3 버그 브랜치 (사용자 결정 2026-12-21)
| 안 | 내용 | 판단 |
|---|---|---|
| **A. 내보낼 때 브랜치도** | 공유 repo에 `demo/bad-deploy`를 만든다 | **선택.** MCP 수정 PR 단계까지 팀원이 시연 가능 |
| B. 내보내지 않음 | 이미지는 공용 ECR에 있음 | MCP 단계가 빠짐 |

### 4.4 scope·guardrail 관리 (사용자 결정 2026-12-21)
화면 절차 문서로 둔다(개발용·공유용 두 벌). guardrail 생성 공개 API가 문서에 없고 1회 설정이다.

## 5. 설계

### 5.1 Agent 프로필 태그 (`cd.yml`, 공통)
- `datadog.tags`에 `ringdog_profile:<profile>`을 더한다. `<profile>`은 `github.repository`가 공유 repo면 `share`, 아니면 `dev`(`env-report.yml`처럼 repo 이름으로 판단 — repo에 들어가는 문자열은 공유 repo 이름뿐이고 이미 쓰고 있음). repo 변수로 둘지는 빌더 판단.
- ①에도 영향(모든 지표에 태그 하나 추가, env당 값 하나라 카디널리티 변화 없음). ① 모니터 쿼리는 이 태그를 쓰지 않는다 — 모니터 분리는 지금처럼 env 범위로 한다.
- 개발 쪽은 다음 `cd` 실행부터 붙는다. 개발 env를 올릴 때 확인.

### 5.2 반영 도구: share 프로필이 ②를 다룬다
- `_active()`의 "share는 scenario 1만" 규칙을 없앤다. ② 파일이 없는 트리에서 건너뛰는 규칙은 남긴다(옛 공유 트리 호환).
- 공유 쪽에 만들어지는 것: `[RingDog share {{env.name}}] checkout 에러율 > 5%`, Watchdog 보조 모니터, ② 대시보드, `ringdog-share-rollback-backend-api` 예비 Workflow(모니터 연결 없음). 쿼리 env 범위·`ringdog_profile:share` 태그·Slack 핸들은 ①과 같은 프로필 값.
- 겹침 검사(`check --live`)는 ② 모니터에도 그대로 적용된다(태그 기반이라 추가 작업 없음을 빌더가 확인).
- 예비 Workflow의 허용 env: 공유는 `*`(①과 같음), GitHub 단계는 `GITHUB_REPO` = 공유 repo의 `demo-deploy`.
- Bits scope가 쪽별 모니터를 고르는 태그 `ringdog_profile:<dev|share>`는 이미 반영 도구가 모든 모니터에 붙인다(①). 새 태그 불필요.

### 5.3 내보내기
- `share-manifest.txt`: ② 전용 제외 줄을 없앤다 → `demo-build.yml`, `demo-deploy.yml`, `deploy/demo/demo-deploy.sh`(+테스트), `scripts/demo-deploy.sh`, ② 모니터 2·대시보드·`rollback-backend-api.json`·`rollback-summarize-test.js`, `docs/demo/02-bad-deploy/` 포함.
- `export-share.sh`: `02-bad-deploy` 링크 줄 삭제 규칙을 뺀다(`docs/design` 링크 삭제는 유지).
- **버그 브랜치 내보내기**: main 커밋을 만든 뒤, 그 커밋에서 `demo/bad-deploy` 브랜치를 새로 만들고 개발 repo `demo/bad-deploy`의 **main 대비 변경분**(`git diff <merge-base> demo/bad-deploy`)을 적용해 커밋 하나(`release(bad-deploy): <sha>`)를 만든다. 그러면 공유 쪽 버그 브랜치는 **항상 공유 main 최신 + 버그 한 줄**이라, 개발 repo처럼 rebase할 일이 없다. 변경분이 manifest 밖 파일을 건드리거나 적용이 실패하면 중단한다. 민감값 검사는 브랜치에도 한다.
- push는 지금처럼 사람이 한다. `demo/bad-deploy`는 매 내보내기마다 새로 만들어지므로 `--force-with-lease`로 push(안내 출력). 시연 중 생긴 `demo/fix-coupon-*` PR은 리셋 절차에서 닫는다.
- 내보내기 테스트: "② 파일 없어야 함" → "있어야 함", 브랜치 커밋 생성·변경분 범위 검사 추가.

### 5.4 ECR 이미지 (공유 repo `demo-build`)
- 이미지 `ringdog-backend-api:1.0.0`/`1.1.0`은 팀 스택 ECR 하나를 두 repo가 같이 쓴다. 이미 있으면 건너뛰는 지금 규칙으로 충분하다.
- 공유 repo의 `force=true`는 개발 쪽 시연 중 이미지를 바꿀 수 있다 → 공유 쪽 문서에 "force는 관리자와 상의 후"를 적는다. 막는 장치까지는 두지 않는다 *(내 결정: 두 쪽 소스는 같은 코드라 결과 이미지 차이가 작고, 막으면 이미지가 오래됐을 때 공유 쪽이 혼자 못 고침)*.
- 공유 repo의 배포 Role이 ECR push·`demo/bad-deploy` checkout을 할 수 있는지 빌더가 확인(`cd.yml`이 이미 이미지를 push하므로 권한은 있을 것).

### 5.5 Bits 설정 두 벌 (화면 절차)
`docs/demo/02-bad-deploy/datadog-setup.md`를 개발·공유 공통 문서로 고친다(값만 표로 나눔).

| 항목 | 개발 쪽 | 공유 쪽 |
|---|---|---|
| scope 이름 | `[RingDog demo] 02 배포 후 결제 에러`(기존) | `[RingDog share] 02 배포 후 결제 에러` |
| scope 모니터 | `scenario:02-bad-deploy` **+ `ringdog_profile:dev`**(기존 scope 수정) | `scenario:02-bad-deploy` + `ringdog_profile:share` |
| guidance Slack 채널 | `#mzc-datadog` | `[mzc]_internal ws` / `#mzc_kisv_datadog_dev` |
| guardrail 이름 | `[RingDog demo] backend-api 롤백 승인`(기존) | `[RingDog share] backend-api 롤백 승인` |
| guardrail 태그 | `service:ringdog-backend-api` **+ `ringdog_profile:dev`**(기존 수정) | `service:ringdog-backend-api` + `ringdog_profile:share` |
| 승인자 | Arin | 팀원(아래) |
| 승인 요청 채널 | `#mzc-datadog` | `#mzc_kisv_datadog_dev` |
| 만드는 계정 | Arin | `mzc_tech`(①의 공유 쪽 소유 계정) |

- **순서(①과 같은 원칙): 개발 쪽을 먼저 좁힌다.** 개발 scope·guardrail에 `ringdog_profile:dev`를 더한 뒤 공유 쪽을 만든다. 거꾸로 하면 공유 scope가 생긴 순간 팀원 env 알림을 개발 scope도 잡아 조사가 두 번 돈다.
- guardrail을 좁히면 개발 env가 다음 `cd`(5.1) 전에는 롤백 대상에서 빠진다 → 개발 env를 다시 올린 뒤 확인.
- scope가 "태그 두 개를 모두 가진 모니터"를 고르는 표현(쿼리 `tag:… tag:…` 등)은 빌더가 화면에서 확인한다. 안 되면 공유 모니터에만 다른 시나리오 태그(`scenario:02-bad-deploy-share` 등)를 붙이는 쪽으로 반영 도구를 고친다.
- **승인자 = 각 팀원**(사용자 결정 2026-12-21): 공유 guardrail 승인자는 Datadog Team(예: `ringdog-demo`)으로 넣고 팀원을 그 팀에 넣는다 — 팀원 추가·회수가 guardrail을 안 고치고 된다 *(내 결정)*. 승인 요청은 공유 채널로 가고, 채널에서 승인자 누구나 누를 수 있다. **이번 검증은 Arin이 그 팀에 들어가 직접 승인한다**(팀원 계정 검증은 인수인계 때). 팀원 준비물에 "Datadog 역할에 `bits_investigations_write`·`guardrails_read`, Slack 계정 연결"을 더한다.
- **runner 선택**: Bits Kubernetes 액션은 대상 클러스터 Cluster Agent 안의 ownerless runner로 실행되고, ownerless runner는 Connection 대신 Execution Policy로 권한을 받는다(Datadog 문서). 지금까지 리허설은 org에 runner가 하나뿐이었으므로, **runner가 여럿일 때 대상 클러스터의 runner로 가는지**를 검증 항목에 넣는다(Action History에서 실행 runner·클러스터 확인). 어긋나면 멈추고 사용자에게 묻는다 *(내 결정)*.
- **만드는 계정**: `mzc_tech`는 공용 admin 계정(① 6절)이라 scope·guardrail·Team을 만들 수 있다.
- **AI Credits**: 공유 scope도 한도를 두지 않는다(12/4 결정을 그대로). 공유 쪽 리허설 1회 사용량을 기록한다.
- **Triage가 `watch`로 판정할 때**: 모니터 알림 화면의 **Investigate with Bits AI**로 수동 시작하는 절차를 문서에 넣는다(HANDOFF 2절의 남은 문제).

### 5.6 공유 repo 설정
- repo 변수 `BITS_ACTIONS_ENABLED=true`.
- `mzc_tech`의 Agent API key(공유 repo Secret `DD_API_KEY`)에 **Remote Configuration·Private Action Runner** 권한. 키 값은 바꾸지 않는다. Remote Configuration은 org 설정이라 이미 켜져 있다.
- Datadog GitHub App은 ①에서 공유 repo에 설치됨 — 예비 Workflow의 `demo-deploy` dispatch에 그대로 쓴다.

### 5.7 문서
- `docs/demo/02-bad-deploy/README.md`: 공유 repo 기준 명령(Actions 버튼 우선, CLI는 대체), 6절 진행 현황 표는 개발 repo 이력이라 빼거나 짧게.
- `docs/HANDOFF.md`: ②가 들어왔음, 팀원 준비물(승인자 조건, Claude Code + Datadog MCP — MCP 수정 단계용), 2절 "② 없음" 줄 삭제.
- `docs/demo/README.md`·①README의 ② 링크 복원(내보내기에서 지우지 않게 되므로).

### 5.8 검증 (실환경, 사용자와 함께, 순서 고정)
1. **개발 쪽 좁히기**: 개발 scope·guardrail에 `ringdog_profile:dev` 추가. 개발 env는 올리지 않는다(범위 밖). 개발 ② README 당일 체크리스트에 "`cd` 뒤 backend-api에 `ringdog_profile:dev` 태그 확인"을 한 줄 넣어 다음 개발 시연 때 확인되게 한다.
2. **태그 전파 확인**(4.2 전제): 공유 쪽 env 하나(`kisv1`)를 `BITS_ACTIONS_ENABLED=true`로 올리고, backend-api Deployment(그리고 Bits 롤백 대상 리소스)에 `ringdog_profile:share`가 붙는지 Datadog에서 확인. 안 되면 4.2 후퇴 순서.
3. 공유 쪽 `datadog-apply check → apply` → ② 모니터·대시보드·예비 Workflow 생성, 겹침 검사 통과.
4. `mzc_tech`로 공유 scope·guardrail 생성, 승인자 팀.
5. 팀원 시점(브라우저만): `demo-build`(있음 → 건너뜀) → `demo-deploy kisv1 1.0.0` → `demo-control coupon` → `demo-deploy 1.1.0` → `#mzc_kisv_datadog_dev`에만 모니터 알림·Bits 조사·승인 요청(개발 채널 무반응, Bits Runs에 조사 1건만) → **Arin이 공유 승인자 팀 구성원으로** `#mzc_kisv_datadog_dev`에서 승인 → 롤백(Action History에서 실행 runner가 `ringdog-kisv1`의 것이고 개발 runner가 아닌지 확인) → Verify Resolution → 예비 Workflow 1회(Run → 승인 → `demo-deploy 1.0.0`).
6. 공유 repo `demo/bad-deploy`가 main + 버그 한 커밋인지, MCP 프롬프트로 수정 PR이 공유 repo에 생기는지(1회).
7. 리셋 → `env down` → runner 정리. 공유 쪽 AI Credits 사용량 기록.
8. 결과를 HANDOFF 검증 기록에.

## 6. 빌더에게 맡기는 것
- `ringdog_profile` 값을 `cd.yml`이 repo 이름으로 정할지 repo 변수로 받을지.
- 버그 브랜치 변경분 적용 방식(`git diff | git apply` vs cherry-pick)과 실패 처리.
- scope 모니터 선택 표현(태그 두 개)과 안 될 때의 대체 태그.
- 4.2 후퇴 순서 ②의 라벨→태그 매핑 구체 값.
- 테스트 갱신 범위(`test_datadog_apply.py`의 share+② 케이스, `export-share-test.sh`, `check-env.sh`).

## 7. 결정 기록
- 2026-12-21 사용자: ②를 공유 repo에 추가. Bits scope 둘로 나눔(A). guardrail도 둘(Agent 태그로 구분), 버그 브랜치 내보내기, scope·guardrail은 화면 절차 — 세 가지 모두 추천안.
- 2026-12-21 사용자: 공유 쪽 승인자는 각 팀원, 승인 요청은 공유 채널로. 이번 검증은 Arin이 직접 승인. 개발 env 확인은 하지 않고 팀원 공유용만.
- 2026-12-21 빌더 확인 반영(내 결정): 팀원끼리 서로의 env 승인 가능(① 규칙), 실행 runner 확인을 검증에 추가, guardrail 분리 실패 시 멈추고 확인.
