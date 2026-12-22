# RingDog 데모 인수인계 (시나리오 ① 타임세일 DB 병목 · ② 배포 후 결제 에러)

이 repo(`mzc-isv-group/ringdog-demo`)만으로 **브라우저에서** 데모 환경을 올리고, 장애를 넣고, Slack 승인으로 조치하고, 내릴 수 있습니다.
팀원에게 필요한 것은 **GitHub(이 repo Write) · Datadog org 계정 · Slack `[mzc]_internal ws`의 `#mzc_kisv_datadog_dev`** 세 가지입니다. AWS 계정·로컬 도구는 필요 없습니다. **처음이면 [팀원 세팅](./setup/00-team-onboarding.md)을 먼저 따라 합니다.**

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
| 시연 대본·체크리스트 | ① [docs/demo/01-flash-sale-db/README.md](./demo/01-flash-sale-db/README.md), ② [docs/demo/02-bad-deploy/README.md](./demo/02-bad-deploy/README.md) | |
| ② 버전 배포 (1.0.0 정상 / 1.1.0 버그) | Actions **demo-build**·**demo-deploy**, 버그 코드는 브랜치 `demo/bad-deploy` | 이미지는 ECR 공용, `demo/bad-deploy`는 내보낼 때마다 다시 만들어짐 |
| ② Bits 자동 대처 설정(scope·승인 규칙) | Datadog 화면 — [docs/demo/02-bad-deploy/datadog-setup.md](./demo/02-bad-deploy/datadog-setup.md) | 개발·공유 쪽 한 벌씩 |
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

### 시나리오 ② (배포 후 결제 에러, 약 18분)

같은 환경으로 진행합니다(한 환경에서는 한 시나리오만). 대본은 [② README 3장](./demo/02-bad-deploy/README.md#3-시연-진행-약-18분), 당일 체크리스트는 6장입니다.

| # | 할 일 | 실행 | 결과 확인 |
|---|---|---|---|
| 1 | 준비 | **demo-control** `coupon` → **demo-deploy** version `1.0.0` | 로그 "현재: …:1.0.0". 이 뒤로 `cd` 재실행 금지 |
| 2 | 문제 버전 배포 | **demo-deploy** version `1.1.0` | 로그 "직전: …:1.0.0", 약 5분 안에 Slack `checkout 에러율 > 5%` |
| 3 | Bits 조사·승인 | `#mzc_kisv_datadog_dev`의 Bits 승인 요청에서 대상 클러스터가 `ringdog-<내 env_id>`인지 보고 **Approve** | Bits 조사 화면 **Verify Resolution** |
| 4 | 근본 수정 (MCP) | Claude Code에 ② README의 프롬프트 → 이 repo `demo/bad-deploy` 대상 PR | PR은 **머지하지 않고** 닫음 |
| 5 | 리셋 | **demo-deploy** `1.0.0` → **demo-control** `start` | 모니터 OK |

- Bits가 조사를 시작하지 않으면 알림 화면의 **Investigate with Bits AI**, 롤백을 제안하지 않으면 Workflow **ringdog-share backend-api 롤백 (예비)**를 Run합니다.
- 승인하려면 Datadog 역할 권한·Slack 계정 연결·Datadog Team `ringdog-demo` 가입이 필요합니다(관리자에게 요청). MCP 단계는 이 repo를 clone한 PC에 Claude Code + Datadog MCP가 필요합니다.

## 3. 관리자 일

| 언제 | 할 일 |
|---|---|
| 팀원 합류 | 이 repo Write 초대, Datadog org 초대(②를 승인하려면 역할에 `bits_investigations_write`·`guardrails_read`, Team `ringdog-demo` 가입), `#mzc_kisv_datadog_dev` 초대 |
| 팀원 이탈 | 위 곳(Team `ringdog-demo` 포함)에서 제거 (AWS 계정은 쓰지 않으므로 회수할 것 없음) |
| ② 처음 한 번 | repo Variable `BITS_ACTIONS_ENABLED=true`, `mzc_tech` API key에 Remote Configuration·Private Action Runner 권한, Team `ringdog-demo` 생성, `mzc_tech`로 공유 쪽 Bits scope·승인 규칙 생성 — [datadog-setup.md](./demo/02-bad-deploy/datadog-setup.md) 1·3·4절. **개발 쪽 scope·승인 규칙을 먼저 좁힌 뒤** |
| ② 이미지 다시 빌드 | **demo-build** `force`는 ECR을 개발 repo와 함께 쓰므로 다른 사람 시연 중이 아닐 때만 |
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
2. **Bits 코드 수정 PR의 base가 `main`.** ② 조사 화면의 코드 수정 제안으로 PR을 만들면 Bits가 base를 `main`으로 잡습니다. 버그는 `demo/bad-deploy`에만 있으므로 그 PR은 머지하지 않고 닫고 브랜치를 지웁니다(2026-12-22 확인). 수정 내용 자체(쿠폰 null-safe 처리 + 회귀 테스트)는 정확했습니다. 시연에서는 "원인 코드와 수정안을 Bits가 PR로 제시한다"까지만 보여 줍니다.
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
| 2026-12-22 | 공유 쪽 시나리오 ② (env `kisv1`, 공유 `release: 6c343e4`): env up(35분) → coupon → demo-deploy 1.0.0 → 1.1.0 → Slack 알림 → Bits 조사·승인 → 롤백 → Bits 코드 수정 PR → 리셋 → env down | 통과. 1.1.0 배포 약 6분 뒤 `[RingDog share demo-kisv1] checkout 에러율 > 5%` Alert(에러율 40~65%), 알림은 `#mzc_kisv_datadog_dev`. Bits 승인 후 롤백 실행 runner는 `ringdog-kisv1`(쪽별 guardrail·`ringdog_profile` 분리 확인), 승인 약 2분 뒤 `version:1.0.0`으로 바뀌고 checkout 에러 0. Bits 코드 수정 PR(#2)은 CI 통과했으나 base가 `main`이라 닫음(§5-2). 개발 쪽 ② 모니터·guardrail은 지워져 있어 개발 쪽 동시 확인은 하지 않음 |
