# 공유 repo(`ringdog-demo`) 시나리오 ① 개설 — 수동 대처 + 자동 대처(Workflow)

작성: 2026-12-15 · 상태: 초안(사용자 확인 전)
대체 범위: [`2026-11-05-per-user-env-and-share-repo-design.md`](./2026-11-05-per-user-env-and-share-repo-design.md)의 **4.6(Datadog Workflow 공유 제외)·5(내보내기 범위 중 Workflow 제외)·6(팀원 흐름의 대처 방법)·10(Slack·Datadog org 미결)**. 나머지(env_id 규칙, Terraform 구조, 사용자별 state, `demo-up/down/control`, ECR 공용, 남은 환경 알림)는 11/5 설계를 그대로 따른다.

## 1. 왜 하나

시나리오 ①·②가 개발 repo(`arin-kr/ringdog`)에서 원하는 수준으로 동작한다(①: 2026-12-04 자동 대처 Workflow 검증, ②: 2026-12-14 Bits 롤백 리허설 성공).
이제 **팀원이 같은 시연을 스스로 할 수 있어야 한다**: 자기 env를 올리고, 장애를 넣고, 대처하고, 내린다. 순서는 ① 먼저, ②는 나중(사용자 결정 2026-12-14).

11/5 설계는 공유 repo에 "사람이 `demo-control.sh`로 대처하는 수동 흐름"만 넣었다. 그때는 자동 대처 Workflow가 검증 전이었기 때문이다.
이번에 **수동 대처와 Slack 승인 자동 대처를 둘 다** 공유 repo에 넣는다(사용자 결정 2026-12-14). ①의 핵심 장면이 "모니터 → Slack 승인 → 자동 조치"라서, 이게 빠지면 팀원 시연은 터미널 명령 데모가 된다.

## 2. 목표 / 비목표 / 안티목표

**목표**
- 공유 repo `mzc-isv-group/ringdog-demo`(private)를 처음 만든다. 내보내기 → 팀 스택(배포 Role) → repo Secret → 팀원 시점 검증까지.
- 팀원 env에서 장애가 나면 **공유 쪽 모니터**가 울리고, **공유 쪽 Workflow**가 `#mzc_kisv_datadog_dev`에 승인 요청을 보내며, 승인하면 **공유 repo의 GitHub Actions**(`demo-control.yml`)가 조치한다.
- 수동 대처(`demo-control.sh <id> mitigate|fix-index`)도 그대로 쓸 수 있다. Workflow가 안 될 때의 대체 경로.
- 개발 repo의 기존 동작(내 env `demo-arin`의 모니터·Workflow·`#mzc-datadog` 알림)은 바뀌지 않는다.

**비목표**
- 시나리오 ②(bad deploy, Bits Autonomous Ops) 공유. ②용 파일은 지금처럼 내보내기에서 뺀다.
- Datadog App Builder 앱(다음 단계, 5.8).
- Datadog org 분리. **같은 org를 쓴다**(사용자 결정 2026-12-15).
- 환경 자동 삭제, 사람마다 다른 AWS 계정.

**안티목표 (돌아가도 실패)**
- 팀원 env 알림이 `#mzc-datadog`(개발 채널)로 가거나, 내 env 알림이 `#mzc_kisv_datadog_dev`로 간다. 같은 env가 두 채널로 두 번 울린다.
- 한쪽(개발/공유)에서 반영(apply)하면 다른 쪽 모니터 문구·Workflow가 바뀌거나 지워진다.
- 공유 쪽이 Arin 개인 자원(개인 repo, 개인 Slack 워크스페이스, 개인 키)에 기대서, Arin이 빠지면 공유 쪽이 멈춘다(11/5 원칙).
- 승인 버튼으로 다른 사람 env를 조치한다.
- repo(개발 repo는 public)에 계정 ID·ARN·Slack/Datadog ID·키가 들어간다.

## 3. 제약 · 현재 상태

- **같은 Datadog org.** 모니터·Workflow·대시보드가 한 org에 공존한다. 알림 채널만 다르다.
  - 개발 쪽: 지금 쓰는 Slack 연동(`@slack-Arin-mzc-datadog`, `#mzc-datadog`).
  - 공유 쪽: Slack 워크스페이스 **`[mzc]_internal ws`**, 채널 **`#mzc_kisv_datadog_dev`**(사용자 결정 2026-12-15). 공유 쪽의 모니터 알림·Workflow 승인 요청·결과 보고 **모두** 이 채널.
- **공유 repo는 아직 없다**(2026-12-14 `gh repo view` → 없음). 내보내기(`scripts/export-share.sh`)는 테스트만 통과했고 실제로 돌린 적 없다.
- 팀 스택 배포 Role: `infra/terraform/team/github.tf`가 `var.github_repos`의 키마다 `ringdog-gha-deploy-<key>`를 만든다(신뢰는 `refs/heads/main`만). 예시에는 `share = "mzc-isv-group/ringdog-demo"`가 있지만 **실제 tfvars에는 `dev`만** 있다.
- GitHub Actions는 role·repo 이름을 직접 쓰지 않고 `secrets.AWS_ROLE_ARN`만 쓴다. repo 이름 하드코딩은 `env-report.yml:21`(공유 repo에서만 실행) 하나.
- Workflow의 GitHub 단계는 Connection이 아니라 **Datadog GitHub App**으로 인증한다(12/4 검증). App이 대상 repo에 설치되어 있어야 한다.
- Workflow는 **App key 소유자 권한으로 실행**된다(`datadog-workflow.md:16`).
- 지금 모니터 반영은 **UI에서 JSON import**(사람이 Composite 자식 ID·Slack 핸들을 손으로 채움). 정적 검사 `datadog/tests/check-env.sh`가 쿼리에 `env:demo-*`를, 이름·메시지에 `{{env.name}}`을 강제하고, `ringdog-demo` 문자열을 금지한다.
- Workflow 반영 도구 `scripts/datadog_workflows.py`:
  - Workflow 이름·handle이 JSON에 고정(`ringdog 인기상품 장애 대응` / `ringdog-mitigate-widget` 등), 이름 정확 일치로 기존 Workflow를 찾는다.
  - 트리거 모니터를 **이름 정확 일치 1개**로 찾고(`py:19,21`), 모니터 메시지에 넣는 줄 표식이 `@workflow-ringdog-mitigate-`로 고정(`py:120`). `apply`는 모니터 메시지 전체를 PUT한다.
  - `GITHUB_REPO` 기본값이 `arin-kr/ringdog`(`py:300`).
  - 공유 내보내기에서 도구·정의·문서가 모두 제외돼 있다(`share-manifest.txt:45-51`), 내보내기 테스트도 "없어야 함"을 검사한다.
- 시나리오 ① 모니터 5개(`datadog/monitors/`): RUM 결제 지연, APM checkout p95, 결제 장애 Composite(**Slack 알림은 이것 하나**), 인기상품 API 지연 지속(Workflow 1 트리거), DB 블로킹 세션 지속(Workflow 2 트리거). 모두 `env:demo-*` multi-alert `by {env}`, 태그 `project:ringdog`·`scenario:01-flash-sale-db`. Bits AI SRE 자동 조사는 Composite에 UI 토글(API 불가, 모니터당 24시간 1회).
- 대시보드는 모니터를 참조하지 않는다(ID 충돌 없음).

## 4. 접근안

| 안 | 내용 | 장점 | 단점 |
|---|---|---|---|
| A. 모니터 한 벌, env별 분기 | 모니터 하나에 `{{#is_exact_match "env.name" ...}}`로 개발 env는 개발 Workflow·채널, 나머지는 공유 Workflow·채널 | 모니터·대시보드 한 벌 | 두 repo가 **같은 모니터를 같이 고친다**. 한쪽 apply가 다른 쪽 줄을 지울 수 있고, 퇴사 뒤에도 공유 모니터에 개인 env 설정이 남음 |
| **B. repo별로 모니터·Workflow 따로 (선택)** | 공유 쪽이 자기 모니터·Composite·Workflow·대시보드·채널을 가진다. 이름 앞머리와 env 범위로 겹치지 않게 | 11/5 "공유 쪽은 개인 쪽에 기대지 않는다"와 맞음. 한쪽 반영이 다른 쪽에 영향 없음 | 같은 org에 두 벌. 같은 정의 파일을 "어느 쪽"인지만 바꿔 반영해야 함 |
| C. 공유 repo 하나로 통합 | 개인 env도 공유 Workflow 사용 | 한 벌 | 퇴사 후 개인 repo를 계속 쓰는 계획과 충돌 → 제외 |

**B를 택했다**(사용자 결정 2026-12-15).

## 5. 설계

### 5.1 "어느 쪽" 프로필

같은 정의 파일(`datadog/monitors/*.json`, `datadog/dashboards/*.json`, `datadog/workflows/*.json`)을 프로필 값으로 채워 반영한다. 프로필 값은 **repo 파일에 두지 않는다.** 개발 쪽은 반영하는 사람의 로컬 파일(`~/.ringdog-datadog.dev.env`, `chmod 600`), 공유 쪽은 공유 repo의 GitHub Variables(6절)에 둔다. repo에는 변수 이름과 예시(자리표시)만.

| 값 | 개발 쪽 (예) | 공유 쪽 (예) | 쓰는 곳 |
|---|---|---|---|
| 이름 앞머리 | `RingDog demo` | `RingDog share` | 모니터 이름 `[<앞머리> {{env.name}}] …`, 대시보드 제목, Workflow 이름 |
| handle 앞머리 | `ringdog` | `ringdog-share` | Workflow handle `<앞머리>-mitigate-widget` 등, 모니터 줄 표식 |
| env 포함 | `arin` (목록) | 비움 = 전체 | 모니터 쿼리 env 범위 |
| env 제외 | 비움 | `arin` (목록) | 모니터 쿼리 env 범위 |
| Slack 알림 핸들 | `@slack-Arin-mzc-datadog` | `@slack-<연동 계정 이름>-mzc_kisv_datadog_dev` | Composite 메시지 |
| Slack team/channel | 지금 값 | `[mzc]_internal ws`의 team ID / `#mzc_kisv_datadog_dev` | Workflow Slack 단계 |
| GitHub repo | `arin-kr/ringdog` | `mzc-isv-group/ringdog-demo` | Workflow GitHub 단계·안내 링크 |
| Workflow 허용 env | `arin` | 비움 = 공유 쪽 env 전체 | Workflow 안 2차 env 검사 |

- **env 범위 규칙:** 개발 쪽은 "포함 목록만", 공유 쪽은 "`demo-*` 전체에서 제외 목록 빼기". 두 쪽 목록이 같은 env(개발 env)를 가리키므로 **같은 env가 두 쪽 모니터에 동시에 잡히지 않는다.** 개발 env를 추가하면 두 쪽 파일을 같이 고친다(문서에 명시).
- 쿼리 형태는 모니터 종류별로 만든다: 메트릭 `{env:demo-*,!env:demo-arin}` / `{env:demo-arin}`, RUM·이벤트 검색 `env:demo-* -env:demo-arin` / `env:demo-arin`. 정확한 문법은 빌더가 확인한다.
- **공유 쪽 Workflow 허용 env "비움 = 전체"**: 팀원이 새로 들어와도 공유 쪽 반영을 다시 하지 않아도 된다. 대신 Workflow 안에서 승인 메시지에 env를 크게 보여 주고, 조치 대상은 항상 알림의 env(`{{env.name}}`)라 다른 사람 env를 조치할 수 없다. 개발 env는 모니터 단계에서 이미 빠진다. *(내 결정)*
- 개발 repo의 지금 이름(`[RingDog demo …]`, `ringdog-mitigate-*`)은 바꾸지 않는다. 바꾸면 기존 모니터·Workflow를 다시 만들어야 하고 얻는 것이 없다. *(내 결정)*
- **시나리오 ② 개발 모니터 2개(`checkout-error-rate`, `watchdog-backend-api`)도 개발 쪽 env 범위(포함 목록)로 좁힌다.** 지금 `env:demo-*`라 팀원 env의 결제 에러·Watchdog이 `#mzc-datadog`으로 가고, Bits Autonomous Ops scope(`scenario:02-bad-deploy`)가 팀원 env에 롤백을 제안할 수 있다. ②는 공유하지 않으므로 공유 쪽 사본은 만들지 않는다. 반영 도구의 개발 프로필이 이 2개도 다룬다. *(내 결정, 빌더 확인 2026-12-15)*

### 5.2 반영 도구: Workflow 도구를 "Datadog 반영 도구"로 넓힌다 *(내 결정)*

모니터 쿼리·이름이 프로필마다 달라지면 UI import로는 손으로 고칠 곳이 너무 많고(5개 × 쿼리·이름 + Composite 자식 ID), 실수하면 안티목표(두 채널 중복 알림)로 바로 이어진다. 그래서 **모니터·Composite·대시보드·Workflow를 한 도구가 프로필 값으로 반영**한다.

- 기존 `scripts/datadog_workflows.py`를 확장한다(새 이름은 빌더가 정함, 예: `datadog-apply`). 명령 `apply | check | delete`, 인자로 프로필 파일.
- `apply` 순서: 자식 모니터 4개 upsert → Composite upsert(자식 ID 자동 채움) → 대시보드 upsert → Workflow upsert → 트리거 모니터 메시지에 Workflow 줄 붙이기.
- **찾는 기준을 이름이 아니라 태그로 바꾼다.** 반영한 모든 리소스에 `ringdog_profile:<dev|share>` 같은 태그(대시보드는 제목 앞머리)를 붙여, 각 쪽은 자기 태그가 붙은 것만 찾고 고치고 지운다. 다른 쪽 리소스는 이름이 비슷해도 건드리지 않는다.
- 모니터 메시지의 Workflow 줄 표식도 handle 앞머리를 따라간다(`@workflow-<handle 앞머리>-mitigate-`).
- `check`: 정의 파일과 org의 실제 상태 차이를 보여 주고, **두 쪽 env 범위가 겹치지 않는지**(같은 env 이름이 양쪽 모니터에 잡히는지) 검사한다.
- 정의 JSON은 자리표시로 둔다(`<NAME_PREFIX>`, `<ENV_FILTER_*>` 등). `datadog/tests/check-env.sh`는 "`env:demo-*` 고정" 대신 "자리표시 사용 + `{{env.name}}`"을 검사하도록 바꾼다.
- `GITHUB_REPO`는 기본값 없이 필수로 바꾼다(공유 쪽이 개발 repo로 실행하는 실수 방지).
- Bits AI SRE 자동 조사(Composite)는 API로 못 켜므로 반영 뒤 UI 토글 안내만 출력한다.
- 개발 쪽 첫 전환: 지금 UI로 만든 개발 모니터 5개·Workflow 2개를 도구가 "자기 것"으로 인식하게 태그를 붙이는 1회 절차(`adopt`)가 필요하다. 다시 만들면 모니터 ID가 바뀌어 기존 Bits 조사 기록·대시보드 링크가 끊기므로, 가능하면 붙잡아 쓰는 쪽. *(빌더 판단)*

### 5.3 공유 repo로 내보내기

- `share-manifest.txt`: Workflow 도구·정의(시나리오 ① 2개)·테스트를 **포함으로 바꾼다.** 시나리오 ② `rollback-backend-api.json`과 ② 모니터·대시보드·워크플로는 계속 제외.
- `datadog-workflow.md`(개발 전용 문서)는 공유용 문서로 바꿔 내보낸다: 개발 repo 전용 문구·`Arin-kr/ringdog` 언급을 프로필 설명으로 대체. 개발·공유 공통으로 쓸 수 있게 한 문서로 정리하는 것을 우선한다. *(빌더 판단)*
- `docs/demo/01-flash-sale-db/README.md`의 "자동 대처(개발 중)는 개발 repo 문서 참고" 문구와 F8 링크 삭제 규칙을 고친다(이제 공유 쪽에도 있음).
- 내보내기 테스트(`scripts/tests/export-share-test.sh`)의 "Workflow 도구 없어야 함"을 "있어야 함 + ② 파일 없어야 함"으로 바꾼다.
- 민감값 검사는 그대로(Slack team ID·채널 ID는 repo에 들어가지 않음 → 로컬 프로필 파일에만).

### 5.4 공유 repo 개설 (1회, 관리자)

1. `mzc-isv-group/ringdog-demo` private repo 생성, 기본 브랜치 `main`.
2. 팀 스택 tfvars에 `share = "mzc-isv-group/ringdog-demo"` 추가 → `team/` apply → `ringdog-gha-deploy-share` Role ARN 확인.
3. repo Secret: `AWS_ROLE_ARN`(share Role), `DD_API_KEY`, `DD_APP_KEY`, RUM 값, `SLACK_WEBHOOK_URL`(env-report, `#mzc_kisv_datadog_dev`). 이름은 개발 repo와 같고 값은 6절 "공유 쪽 소유자"의 키. (11/5 설계 4.x의 "개발 repo와 같은 값"은 이 문서로 대체.)
4. Datadog GitHub App을 `mzc-isv-group`의 `ringdog-demo`에 설치(Actions 쓰기).
5. Datadog Slack 연동에 `[mzc]_internal ws` 워크스페이스 추가, `#mzc_kisv_datadog_dev` 채널 등록, Datadog 앱을 채널에 초대.
6. **개발 쪽 먼저 좁히기:** 개발 프로필 파일 작성(포함 env `arin`) → `adopt`(기존 리소스에 표식 태그) → `apply`(개발) → 개발 모니터(① 5개 + ② 2개)가 `demo-arin`만 보는지 확인. 공유 쪽을 켜기 **전에** 해야 팀원 env가 두 채널로 울리는 구간이 생기지 않는다. *(내 결정, 빌더 확인 2026-12-15)*
7. `export-share.sh` → 확인 → 첫 push.
8. 공유 repo Variables에 공유 프로필 값 입력 → Actions `datadog-apply`(check → apply) → 겹침 없음 확인 → Composite에 Bits AI SRE 토글(`mzc_tech`로 로그인해서).

- `adopt`는 기존 모니터·Workflow를 **다시 만들지 않고 태그만 붙여** 붙잡는 방식을 기본으로 한다(모니터 ID가 바뀌면 Bits 조사 기록·링크가 끊김). 시작 전 개발 모니터 정의를 백업한다.

### 5.5 팀원 흐름 (공유 repo 기준)

11/5 6절 그대로(관리자에게 repo Write·Datadog org·Slack 채널 초대 요청 → clone → `demo-up <id>` → 시연 → `demo-down <id>`)에 대처 부분만 바뀐다.

- 장애 주입(`demo-control <id> inject`) → `#mzc_kisv_datadog_dev`에 Composite 알림 + 인기상품 지연 Workflow 승인 요청 → [승인] → 공유 repo `demo-control.yml` 실행 → 3분 뒤 결과 보고 → 2차(DB 블로킹) 같은 흐름.
- 승인 버튼이 안 오거나 실패하면: `demo-control <id> mitigate` / `fix-index`로 수동 대처.
- 승인할 수 있는 사람: Slack 채널 멤버(Workflow 승인 버튼은 guardrail 승인자 제한이 없음 — ②의 Bits guardrail과 다름). 승인 메시지에서 env가 내 것인지 확인하고 누른다.

### 5.6 검증 (실환경, 사용자와 함께)

1. 공유 repo에서 개발 env가 아닌 env(예: `kisv1`)로 `demo-up`.
2. `inject` → 공유 모니터만 울리고 `#mzc_kisv_datadog_dev`로만 알림. `#mzc-datadog`에는 아무것도 안 옴.
3. 공유 Workflow 승인 → 공유 repo Actions 실행 → 회복 보고.
4. 수동 `mitigate`/`fix-index`도 한 번.
5. 동시에 개발 env `arin`을 올려 같은 장애 → 개발 쪽만 울림(겹침 없음). 비용·시간상 생략 가능 — 5.2 `check`의 겹침 검사로 대신할지 사용자와 정함.
6. `demo-down` 후 env-report가 `#mzc_kisv_datadog_dev`에 남은 환경을 알리는지(다음 18:00).

### 5.7 환경 올리기·내리기를 GitHub Actions로 (사용자 결정 2026-12-15)

**왜:** 이번 주(2026-12-18) 안에 팀원에게 인수인계한다. 팀원이 가장 막히기 쉬운 곳이 자기 PC에서 도는 `demo-up/down`(WSL·terraform·AWS 키·사내망 인증서)이고, 실행 로그도 그 PC에만 남는다. 실행을 전부 Actions로 모으면 리뷰·디버깅·인수인계가 한 곳에서 된다. GitHub "Run workflow" 화면이 입력 칸+버튼 역할을 한다.

- 새 워크플로(예: `env.yml`, `workflow_dispatch`): 입력 `env_id`, `action`(`up` | `down` | `list`).
  - `up`: 동시 환경 수 확인(최대 4) → terraform apply(state key `envs/<id>/…`) → `cd` 실행 → 노드·HPA·트래픽·ALB 확인 → **ALB 주소를 Job Summary에 출력.** 지금 `scripts/demo-up.sh`가 하는 일과 같다.
  - `down`: 트래픽 끄기 → Ingress(ALB) 삭제 → terraform destroy → 삭제 확인(`demo-down.sh`와 같음).
  - `list`: 떠 있는 env, owner, 올린 시각을 Job Summary에 표로.
  - `cd` 호출 방식(재사용 워크플로 `workflow_call` 또는 dispatch)은 빌더가 정한다.
- 같은 env의 up/down이 겹치지 않게 `concurrency: env-<id>`. terraform state 잠금(DynamoDB)이 CLI와 Actions 사이도 막는다.
- **인프라용 AWS Role을 따로 둔다** *(내 결정)*: 팀 스택에 repo별 `ringdog-gha-infra-<key>`(VPC·EKS·RDS·MSK·OpenSearch·IAM(IRSA)·Secrets 생성·삭제 권한, state 버킷·잠금 테이블 접근). 기존 배포 Role(`ringdog-gha-deploy-<key>`)은 그대로 좁게 둔다. 신뢰는 둘 다 `refs/heads/main`만. repo Secret `AWS_INFRA_ROLE_ARN` 추가.
- **owner 태그:** IAM 사용자 대신 `github.actor`(실행한 GitHub 계정)를 `owner` 태그로 남긴다. CLI로 올리면 지금처럼 IAM 사용자 이름.
- terraform은 Actions 러너에서 그대로 돈다(사내망 인증서·WSL `/mnt/d` 문제 없음). 타임아웃 90분.
- **기존 CLI(`demo-up/down.sh`)는 대체 경로로 남긴다.** 같은 state를 쓰므로 어느 쪽으로 올려도 다른 쪽으로 내릴 수 있다.
- 두 repo(개발·공유) 모두 같은 워크플로를 갖는다(Role만 repo별).
- **팀원 준비가 줄어든다:** 필요한 것은 공유 repo Write 권한, Datadog 계정, Slack 채널뿐. AWS IAM 사용자·WSL 도구는 CLI 대체 경로나 `kubectl` 디버깅을 할 때만 필요(`docs/setup/01` 재구성).
- 인프라 Role은 권한이 넓으므로 실행 가능한 사람 = 공유 repo Write 권한자로 제한된다(GitHub `workflow_dispatch` 규칙). 팀원 초대·회수가 곧 권한 관리.

**검증(5.6에 추가):** 팀원 시점으로 **브라우저만 써서** `env up`(개발 env가 아닌 이름) → `demo-control inject`(Actions) → Slack 승인 2번 → `env down` → `env list`에서 사라짐 확인.

### 5.8 다음 단계 (이번 범위 밖): Datadog App Builder

모든 실행이 Actions에 있으므로, App Builder 앱은 그 위에 얹는 얇은 화면이 된다(env 목록, up/down, inject/조치 버튼, 실행 상태). 인수인계 문서에 이 설계 메모만 남긴다. App 정의는 API로 반영 가능하므로 Workflow처럼 repo 정의 파일 + 반영 도구로 관리하는 것을 권한다.

## 6. 공유 쪽 소유자·권한 (사용자 답 2026-12-15)

- **공유 쪽 Datadog 소유 계정 = `mzc_tech`**(공용 admin 계정). 공유 repo의 `DD_API_KEY`·`DD_APP_KEY`는 이 계정의 키이고, 공유 쪽 Workflow는 이 계정 권한으로 실행된다. 개발 repo 키와 섞지 않는다.
- **공유 쪽 반영은 공유 repo의 GitHub Actions에서 한다** *(내 결정)*: 수동 실행 워크플로(예: `datadog-apply.yml`, `workflow_dispatch`, 입력 `apply|check`)가 repo Secret(`mzc_tech` 키)과 repo **Variables**(공유 프로필 값: 이름·handle 앞머리, env 제외 목록, Slack 핸들·team ID·채널, `GITHUB_REPO`)를 읽어 반영 도구를 실행한다. 개인 PC의 프로필 파일에 기대지 않으므로 repo 관리 권한이 있는 사람이면 누구든 반영할 수 있다. 내보내기는 repo 파일만 덮어쓰고 Variables·Secret은 건드리지 않는다.
  - 개발 쪽 반영은 지금처럼 로컬 프로필 파일(`~/.ringdog-datadog.dev.env`)에서 한다(개발 repo는 public이라 Variables에 Slack ID를 두지 않는다).
  - 이 워크플로는 공유 repo에서만 실행되게 막는다(`env-report.yml`처럼 `github.repository` 조건).
- **설치 권한: 사용자(Arin)가 가지고 있다** — `mzc-isv-group` repo 생성·Datadog GitHub App 설치, `[mzc]_internal ws`를 Datadog Slack 연동에 추가. 5.4의 1·4·5단계는 사용자가 직접 한다.

## 7. 빌더에게 맡기는 것

- 반영 도구의 이름·파일 구성, 프로필 파일 변수 이름, 리소스 표식 태그 이름.
- 모니터 종류별 env 제외 쿼리의 정확한 문법(메트릭·RUM·이벤트·Composite).
- 개발 쪽 기존 리소스 `adopt` 방식(태그 붙이기 vs 재생성).
- `datadog-workflow.md`를 개발·공유 공통 문서로 합칠지.
- 테스트 갱신 범위(`check-env.sh`, `test_datadog_workflows.py`, `export-share-test.sh`).

## 8. 결정 기록

- 2026-12-14 사용자: 팀원 공유는 케이스 ①부터. 공유 repo는 `mzc-isv-group/ringdog-demo`. ① 대처는 수동 + Slack 승인 Workflow 둘 다.
- 2026-12-15 사용자: 같은 Datadog org. 공유 쪽 Slack은 `[mzc]_internal ws`의 `#mzc_kisv_datadog_dev`, 공유 쪽 알림은 모두 이 채널. 접근안 B. 공유 쪽 소유 계정 `mzc_tech`. GitHub org·Slack 설치 권한은 사용자에게 있음.
- 2026-12-15 사용자: 이번 주(12-18) 인수인계. 환경 올리기·내리기까지 GitHub Actions로 옮긴다(5.7). App Builder는 다음 단계(5.8).
- 2026-12-15 빌더 확인 반영(내 결정): ② 개발 모니터 2개도 개발 env로 좁힘, 개발 쪽 좁히기를 공유 쪽 켜기 전에, `adopt`는 태그만 붙이기, 공유 쪽 반영은 공유 repo Actions + Variables.
