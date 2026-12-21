# RingDog 데모 인수인계 (시나리오 ① 타임세일 DB 병목)

이 repo(`mzc-isv-group/ringdog-demo`)만으로 **브라우저에서** 데모 환경을 올리고, 장애를 넣고, Slack 승인으로 조치하고, 내릴 수 있습니다.
팀원에게 필요한 것은 **GitHub(이 repo Write) · Datadog org 계정 · Slack `[mzc]_internal ws`의 `#mzc_kisv_datadog_dev`** 세 가지입니다. AWS 계정·로컬 도구는 필요 없습니다.

> 💰 환경 하나가 떠 있는 동안 EKS·RDS·MSK·OpenSearch 비용이 계속 나갑니다. 다 쓰면 **반드시 내립니다**. 평일 18:00(KST) `env-report`가 떠 있는 환경을 알려 줍니다.

## 1. 무엇이 어디에

| 무엇 | 어디 | 비고 |
|---|---|---|
| 쇼핑몰 앱 (frontend, backend-api, chatbot-service, order-consumer) | `apps/`, `packages/` | pnpm monorepo |
| 인프라 (VPC·EKS·RDS·MSK·OpenSearch) | `infra/terraform/envs/demo` | 환경마다 state `envs/<env_id>/terraform.tfstate` |
| 팀 공용 권한 (IAM 그룹·EKS 관리자 Role·GitHub 배포/인프라 Role·ECR) | `infra/terraform/team` | 관리자가 1회 apply |
| 배포 (Helm 차트, 트래픽 생성기 k6) | `deploy/` | |
| 환경 올리기·내리기·목록 | Actions **env** → `scripts/demo-up.sh`·`demo-down.sh`·`demo-list.sh` | CLI로도 같은 스크립트 실행 가능 |
| 서비스 배포 | Actions **cd** (env up이 자동 실행) | |
| 장애 넣기·조치·리셋 | Actions **demo-control** → `scripts/demo-control.sh` | |
| Datadog 모니터·대시보드·자동 대처 Workflow | `datadog/` + Actions **datadog-apply** | [datadog/README.md](../datadog/README.md) |
| 시연 대본·체크리스트 | [docs/demo/01-flash-sale-db/README.md](./demo/01-flash-sale-db/README.md) | |
| 처음 구축 순서 | [docs/setup/](./setup/01-prerequisites.md) | 관리자용 |

## 2. 팀원 시연 5단계

모두 GitHub → **Actions** → 워크플로 선택 → **Run workflow** (브랜치 `main`)입니다. `env_id`는 본인 환경 이름(소문자로 시작하는 2~12자 소문자·숫자, `demo` 금지, 예 `kisv1`)입니다.

| # | 할 일 | 실행 | 결과 확인 |
|---|---|---|---|
| 1 | 환경 올리기 (시연 전날·전에, 약 40분) | **env**: action `up`, env_id | 실행 화면 Summary의 쇼핑몰 주소. 동시에 최대 4개 — 먼저 `list`로 확인 |
| 2 | 장애 넣기 | **demo-control**: env_id, action `inject` | 3분 뒤 배치 시작, 약 4분 뒤 Slack에 Composite 알림 |
| 3 | 1차 조치 (인기상품 지연) | Slack 승인 요청 **`위젯 OFF`** → 3분 뒤 보고 → 인덱스 PR 시연 → 두 번째 승인 **`인덱스 적용 후 위젯 ON`** | 승인 메시지의 env가 내 것(`demo-<env_id>`)인지 보고 누릅니다 |
| 4 | 2차 조치 (DB 블로킹) | Slack 승인 요청 **`블로킹 세션 종료`** (30분 대기) | 3분 뒤 "checkout p95 …, 블로킹 세션 0개" 보고 |
| 5 | 정리 | 이어서 쓰면 **demo-control** `reset` / 끝내면 **env** `down` (약 20분) | `down` Summary의 남은 환경 목록에 내 환경이 없음 |

- **승인 버튼이 안 오거나 실패하면** demo-control로 같은 조치를 합니다: `mitigate`(target `widget` / `session`), `fix-index`.
- 승인 버튼을 처음 누를 때 Slack 계정을 Datadog 계정과 연결하라는 안내가 나옵니다. 연결한 뒤 다시 누릅니다.
- `reset` 직후 승인 요청이 한 번 더 올 수 있습니다(재시작 중 잠깐 느려짐). `무시`를 누릅니다.
- 시연 중에는 **cd를 다시 실행하지 않습니다**(위젯 플래그·트래픽 설정이 초기화됨).
- 대본(31분)과 멘트는 [시나리오 ① README 3장](./demo/01-flash-sale-db/README.md#3-데모-대본-약-31분)에 있습니다.

## 3. 관리자 일

| 언제 | 할 일 |
|---|---|
| 팀원 합류 | 이 repo Write 초대, Datadog org 초대, `#mzc_kisv_datadog_dev` 초대 |
| 팀원 이탈 | 위 세 곳에서 제거 (AWS 계정은 쓰지 않으므로 회수할 것 없음) |
| 개발 repo가 쓰는 env를 늘릴 때 | 이 repo Variable `ENV_EXCLUDE`에 먼저 추가 → **datadog-apply** `apply` → 그다음 개발 repo 쪽 `ENV_INCLUDE` 반영. 두 쪽이 겹치면 반영 도구가 멈춥니다 |
| `datadog/` 정의를 고쳤을 때 | **datadog-apply** `check` → `apply`. 화면에서 고친 내용은 다음 `apply`가 덮어씁니다 |
| 처음 반영한 뒤 1회 | `mzc_tech`로 로그인해 Composite 모니터 `[RingDog share {{env.name}}] 결제 장애 (Composite)`의 **Investigate with Bits AI SRE** 켜기 |
| 권한 키 교체 | repo Secrets `DD_API_KEY`·`DD_APP_KEY`(`mzc_tech` 소유), `AWS_ROLE_ARN`·`AWS_INFRA_ROLE_ARN`(team 스택 output) |

보안: `AWS_INFRA_ROLE_ARN` Role은 환경 전체를 만들고 지우는 관리자 권한(AdministratorAccess, 데모 AWS 계정)이며 이 repo의 `main`만 신뢰합니다. `mzc-isv-group`은 GitHub Free 요금제라 private repo에 브랜치 보호를 켤 수 없어, **Write 권한자 누구나 `main`의 워크플로를 고쳐 이 Role을 쓸 수 있습니다.** 2026-12-15 결정으로 이 위험을 수용하고 다음으로 관리합니다.

- Write 권한은 사내 데모 팀원에게만 줍니다. 팀을 떠나면 바로 뺍니다.
- 관리자가 주 1회 점검합니다: 쓰기 권한자 목록(`gh api repos/mzc-isv-group/ringdog-demo/collaborators -q '.[]|[.login,.role_name]|@tsv'`), PR 없이 `main`에 올라간 커밋, CloudTrail `AssumeRoleWithWebIdentity` 이벤트의 세션 이름(`gha-<GitHub 사용자>`).
- 팀원은 공유 repo에서 코드를 고치지 않습니다(시연용 `demo/*` 브랜치·PR만).
- 조직을 GitHub Team으로 올리면 `main` 브랜치 보호(PR 리뷰 1명)를 켭니다. 인프라 Role 권한 축소는 §5 다음 단계에 있습니다.

## 4. 비용·정리

- 환경 하나 = EKS 노드 3대(t4g.medium) + RDS db.t4g.small + MSK 2브로커 + OpenSearch 1대 + NAT·ALB. 하루 단위로 쌓이므로 시연이 끝나면 바로 `down`.
- `down`이 실패하면 실행 로그의 남은 리소스(ALB·보안 그룹)를 확인하고 한 번 더 `down`합니다. 그래도 남으면 관리자가 AWS 콘솔에서 `ringdog-<env_id>` 태그 리소스를 확인합니다.
- `list`의 Owner가 `gha-<GitHub 사용자>`이면 Actions로, IAM 사용자 이름이면 CLI로 올린 환경입니다. 누가 올렸든 같은 env_id로 `down`할 수 있습니다.

## 5. 알려진 문제·다음 단계

1. **Datadog App Builder 앱 (다음 단계).** 모든 실행이 Actions에 있으므로 App Builder 앱은 그 위의 얇은 화면이 됩니다: 환경 목록, up/down 버튼, inject·조치 버튼, 실행 상태 표시. App 정의도 API로 반영할 수 있으므로 Workflow처럼 repo 정의 파일 + 반영 도구(`datadog-apply`)로 관리하는 것을 권합니다.
2. **시나리오 ② (배포 후 결제 에러, Bits Autonomous Ops)는 아직 이 repo에 없습니다.** 개발 repo에서만 돌며, 공유하려면 Bits scope·guardrail 승인자 설정과 Triage가 `watch`로 판정할 때의 수동 조사 시작 절차를 함께 정리해야 합니다.
3. 환경 올리기 로그 첫 줄의 Owner 표시에 `\n`이 그대로 찍히는 표시 버그가 있습니다(동작에는 영향 없음, `scripts/lib-demo-env.sh` `print_env_banner`).
4. GitHub Actions 서드파티 액션은 태그(`@v6` 등)로 참조합니다. 보안 강화를 하려면 커밋 SHA로 고정합니다.
5. **인프라 Role 권한 축소.** `ringdog-gha-infra-*`는 지금 AdministratorAccess입니다. 브랜치 보호를 못 쓰는 동안의 위험을 줄이려면 환경 올리기·내리기에 필요한 서비스(VPC·EKS·RDS·MSK·OpenSearch·ELB·IAM 서비스 Role·S3/DynamoDB state)만 허용하는 정책으로 바꿉니다(`infra/terraform/team/github.tf`).

## 6. 검증 기록

| 날짜 (KST) | 확인 | 결과 |
|---|---|---|
| 2026-12-15 | 공유 쪽 `datadog-apply` check → apply, 개발 env와 겹침 없음 | 통과. Actions로 공유 Workflow 2·모니터 5·대시보드 2 생성. 공유 모니터는 `demo-arin` 제외, 개발 모니터 7개는 `env:demo-arin`만 봄(API 확인) |
| 2026-12-16 | 팀원 시점: env up → inject → 승인 3번(위젯 OFF, 인덱스 적용 후 위젯 ON, 블로킹 세션 종료) → 보고 → 수동 mitigate(widget·session) → reset → env down | 통과. Owner 태그 `gha-<GitHub 사용자>`. 위젯 OFF 후 인기상품 p95 1ms, 인덱스+위젯 ON 후 125ms, 세션 종료 후 checkout p95 294ms·블로킹 세션 0개. Composite 알림·회복 알림·Bits AI SRE 자동 조사 확인. `down` 66개 삭제, 남은 리소스 없음 |
| 2026-12-16 | 실검증 중 고친 것 | OIDC 변하지 않는 subject 형식 신뢰(PR #6), 내보내기에 `.npmrc`·lint 설정 포함(PR #7) |
| 2026-12-16 | 개발 쪽과 분리 | 승인 조치는 공유 repo `demo-control`만 실행(개발 repo 실행 없음). 개발 모니터는 `demo-arin`만 보므로 공유 환경에서 울리지 않음. 개발 Slack 채널은 직접 확인하지 않음 |
