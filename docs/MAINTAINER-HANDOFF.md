# RingDog 유지보수 인수인계 (2026-12-22)

RingDog 데모를 **이어서 고치고 운영할 사람**을 위한 문서입니다. 시연만 하는 팀원은 [HANDOFF.md](./HANDOFF.md)(공유 repo 사용 안내)를 보면 됩니다.
개발 repo가 원본이며 공유 repo에도 함께 내보냅니다(설계 문서 링크 줄은 내보낼 때 빠짐). 처음이면 [루트 README](../README.md)의 서비스 구조부터 읽고, 새 시나리오는 [새 데모 시나리오 추가하기](./demo/adding-a-scenario.md)를 따릅니다.

## 1. 한눈에

- **무엇**: Datadog 풀스택 관측성(RUM·APM·Logs·DSM·LLM Obs·CI Visibility·Infra)을 시연하는 키링 쇼핑몰 앱 + 장애 시나리오 두 개.
  - 시나리오 ① 타임세일 DB 병목 → 모니터 → Datadog Workflow + Slack 승인으로 조치
  - 시나리오 ② 배포 후 결제 에러 → 모니터 → Bits AI SRE 조사 + Slack 승인으로 롤백 → 수정 PR(Claude Code + Datadog MCP, 또는 Bits 조사 화면의 코드 수정 제안)
- **어디서 돌아가나**: AWS 데모 계정 `ap-northeast-2`. 사람마다 `env_id`별 환경(EKS·RDS·MSK·OpenSearch)을 올리고 내립니다. 동시에 최대 4개.
- **비용**: 환경 하나가 떠 있는 동안 계속 과금됩니다. 쓰고 나면 반드시 `down`합니다. 평일 18:00(KST) `env-report`가 떠 있는 환경을 알려 줍니다.

## 2. 저장소 두 개

| | 개발 repo | 공유 repo |
|---|---|---|
| 위치 | `arin-kr/ringdog` (로컬 `D:/Demo`) | `mzc-isv-group/ringdog-demo` (private) |
| 용도 | 코드·문서 원본. 설계(`docs/design/`)·작업 기록(`docs/worklog/`) 포함 | 팀원 시연용 스냅샷. 브라우저(Actions)만으로 시연 |
| 바꾸는 방법 | 브랜치 → PR → `main` 머지 | **직접 고치지 않습니다.** 개발 repo에서 내보내기 |
| Datadog 프로필 | `dev` (`[RingDog demo …]`, 환경 포함 목록 `ENV_INCLUDE`) | `share` (`[RingDog share …]`, 제외 목록 `ENV_EXCLUDE`) |
| Slack | 개발 채널 | `[mzc]_internal ws` `#mzc_kisv_datadog_dev` |

### 내보내기 (개발 → 공유)

```bash
# WSL에서. 공유 repo를 따로 clone해 둔 경로를 넘긴다.
bash scripts/export-share.sh ~/ringdog-demo --dry-run   # 바뀔 파일·민감값 검사만
bash scripts/export-share.sh ~/ringdog-demo             # 커밋 1개 + demo/bad-deploy 브랜치 재생성 (push 안 함)
# 마지막 줄에 출력되는 push 명령을 그대로 실행한다. 예:
cd ~/ringdog-demo && git push origin main && git push --force-with-lease origin demo/bad-deploy
```

- 포함 목록은 `scripts/share-manifest.txt`입니다. 새 디렉터리·문서를 공유하려면 여기에 추가합니다.
- `demo/bad-deploy`(시나리오 ② 버그 버전)는 내보낼 때마다 공유 `main` 위에 버그 변경분 한 커밋으로 다시 만들어집니다. 개발 repo의 `demo/bad-deploy`를 고치면 다시 내보내야 합니다.
- 공유 clone이 `demo/bad-deploy`에 있거나 detached면 내보내기가 거부됩니다(`main`으로 checkout 후 실행).
- 내보낸 커밋 메시지에 `release: <개발 커밋>`이 남습니다. 공유 repo가 개발 repo의 어느 시점인지 이것으로 확인합니다(2026-12-22 현재 `6c343e4`).

## 3. 아키텍처

세부는 [루트 README](../README.md)(구조도·인프라 사양 표)와 [architecture.md](./architecture.md)에 있습니다. 요약하면:

```
브라우저(RUM) ─ ALB ─┬ /          frontend (Next.js)
                    ├ /api       backend-api (Express) ─ RDS PostgreSQL, OpenSearch, MSK(OrderPlaced 발행)
                    └ /api/chat  chatbot-service ─ Bedrock(Claude 3 Haiku), RDS
                                 order-consumer ─ MSK 구독 → RDS 주문 PAID 처리
모든 Pod ─ Datadog Agent(DaemonSet, Cluster Agent) ─ Datadog
```

운영 흐름은 모두 GitHub Actions가 중심입니다.

```mermaid
flowchart LR
    env["env up/down/list<br/>(demo-up.sh·demo-down.sh)"] --> tf["terraform envs/demo<br/>state: envs/&lt;env_id&gt;"]
    env --> cd["cd: 빌드·ECR·Helm 배포·Agent"]
    ctl["demo-control<br/>inject·mitigate·reset·coupon"] --> eks["EKS ringdog-&lt;env_id&gt;"]
    dep["demo-build / demo-deploy<br/>(② 1.0.0·1.1.0)"] --> eks
    cd --> eks
    apply["datadog-apply<br/>(datadog/*.json → Datadog)"] --> dd["Datadog 모니터·대시보드·Workflow"]
    dd -- "Slack 승인" --> ctl
    dd -- "Bits 롤백 (Private Action Runner)" --> eks
```

- AWS 인증은 GitHub OIDC만 씁니다. `AWS_ROLE_ARN`(배포용)과 `AWS_INFRA_ROLE_ARN`(환경 생성·삭제, AdministratorAccess)이 있고 둘 다 `main` 브랜치만 신뢰합니다. 그래서 워크플로는 반드시 `main`에서 실행합니다.
- Datadog Workflow의 조치(시나리오 ①)는 GitHub Actions `demo-control`을 호출합니다. 시나리오 ② 롤백은 클러스터 안 Private Action Runner(`ringdog-<env_id>`)가 실행합니다.
- 두 repo가 **같은 Datadog org**를 씁니다. 한 env가 두 프로필 모니터에 동시에 잡히지 않도록 개발 `ENV_INCLUDE` = 공유 `ENV_EXCLUDE`로 유지합니다(`datadog-apply`가 겹치면 멈춤).

## 4. 디렉터리 구조

| 경로 | 내용 | 손댈 때 |
|---|---|---|
| `apps/frontend` | Next.js 쇼핑몰 + RUM | `pnpm --filter frontend test` |
| `apps/backend-api` | 인증·상품·검색·장바구니·주문 API, Kafka producer. 시나리오 ①의 인기상품 쿼리·② 쿠폰 결제 로직이 여기 | `pnpm --filter backend-api test` |
| `apps/chatbot-service` | Bedrock 챗봇, LLM Observability | 테스트 없음 |
| `apps/order-consumer` | MSK `OrderPlaced` 소비 | 테스트 없음 |
| `apps/android-app` | Android RUM 앱 (공유 repo 제외) | Android Studio |
| `packages/db` | Prisma 스키마·마이그레이션·시드 (단일 소스) | `db:generate`·`db:migrate` |
| `packages/shared` | 서비스 공용 타입·이벤트 스키마 | `pnpm --filter @ringdog/shared test` |
| `infra/terraform/bootstrap` | state용 S3·DynamoDB (상시, 1회) | 거의 안 바꿈 |
| `infra/terraform/team` | IAM 그룹, GitHub OIDC Role, 공용 ECR (관리자 1회 apply) | Role 권한 바꿀 때 |
| `infra/terraform/envs/demo` + `modules/` | 환경 하나(VPC·EKS·RDS·MSK·OpenSearch) | ci의 fmt/validate |
| `deploy/helm/charts/ringdog` | 앱 Helm 차트 | `tests/render-test.sh` |
| `deploy/helm/datadog-agent` | Agent values (Private Action Runner 포함) | `tests/bits-actions-test.sh` |
| `deploy/demo` | 시나리오 스크립트(`demo-control.sh`·`demo-deploy.sh`), 배치 Job, SQL | `tests/*.sh` |
| `scripts/` | 환경 up/down/list, datadog-apply, export-share | `scripts/tests/` |
| `datadog/` | 모니터·대시보드·Workflow JSON (자리표시 + 프로필) — [datadog/README.md](../datadog/README.md) | `datadog-apply check` |
| `.github/workflows/` | ci, cd, env, env-report, demo-control, demo-build, demo-deploy, datadog-apply | |
| `docs/setup/` | 처음 구축 순서(관리자) | |
| `docs/demo/` | 시나리오별 대본·체크리스트·Datadog 화면 설정 | |
| `docs/design/` | 기능별 설계서(specs)·구현 계획(plans). 결정 배경은 여기서 찾습니다 | |

## 5. 테스트 방법

**모든 테스트는 WSL(Ubuntu)에서 실행합니다.** Windows Git Bash에는 python3·helm·gh가 없고, Windows 체크아웃은 CRLF라 셸 테스트가 거짓 실패합니다. Windows에서 만든 git worktree는 WSL git이 읽지 못합니다. WSL 안의 clone에서 돌립니다.

```bash
# WSL. Windows 쪽 repo를 원본으로 임시 clone (원본이 /mnt/d라 첫 clone은 몇 분 걸림)
git clone /mnt/d/Demo /tmp/rd-test && cd /tmp/rd-test
git branch demo/bad-deploy origin/demo/bad-deploy   # export-share-test가 로컬 브랜치를 읽음
```

### 5.1 로컬 단위 테스트

| 대상 | 명령 | 필요 도구 |
|---|---|---|
| 앱 lint·단위 테스트 | `pnpm install && pnpm --filter @ringdog/shared build && pnpm lint && pnpm test` | Node 20, pnpm 9 |
| 환경 스크립트 | `bash scripts/tests/lib-demo-env-test.sh` | bash |
| datadog-apply | `bash scripts/tests/datadog-apply-test.sh`, `python3 -m unittest discover -s scripts/tests` | python3 |
| 내보내기 | `bash scripts/tests/export-share-test.sh` | git, rsync |
| ② 롤백 요약 | `node scripts/tests/rollback-summarize-test.js` | Node |
| Helm 차트 렌더 | `bash deploy/helm/charts/ringdog/tests/render-test.sh` | helm |
| Agent·runner 설정 | `bash deploy/helm/datadog-agent/tests/bits-actions-test.sh` | bash |
| 시나리오 스크립트 | `bash deploy/demo/tests/demo-deploy-test.sh`, `bash deploy/demo/tests/render-test.sh` | bash |
| Datadog 정의 env 필터 | `bash datadog/tests/check-env.sh` | bash |
| Terraform | `terraform -chdir=infra/terraform/envs/demo init -backend=false && terraform -chdir=infra/terraform/envs/demo validate` | terraform |

PR을 올리면 `ci`가 lint·단위 테스트·terraform fmt/validate를 돌립니다.

**2026-12-22 WSL 실행 결과** (main `6c343e4` + 이 브랜치의 render-test 수정):

| 테스트 | 결과 |
|---|---|
| `pnpm lint` / `pnpm test` | 통과 — shared 1, backend-api 22, frontend 46 |
| python unittest (`scripts/tests`) | 108개 통과 |
| datadog-apply, check-env, rollback-summarize, bits-actions, demo-deploy | 통과 |
| lib-demo-env | 63개 통과 |
| export-share | 92개 통과 (로컬 `demo/bad-deploy` 브랜치 필요) |
| helm 차트 render | 통과 (첫 실행 1회 `script configmap` 실패, 재실행 3회 통과 — 간헐적) |
| deploy/demo render | 통과. env 하드코딩 검사가 `datadog-agent/tests/`의 테스트 파일 자체를 잡던 오탐을 고침(`--exclude-dir=tests`) |
| terraform validate·fmt (envs/demo) | 통과 |

- WSL에 Node가 없으면 `/tmp`에 Node 20 tarball을 풀고 `npm i -g pnpm@9.15.0`으로 씁니다. Node 20.18의 corepack은 서명키가 오래돼 `corepack enable`로 받은 pnpm이 실패합니다.

### 5.2 로컬 실행

[루트 README "로컬 개발 준비"](../README.md#로컬-개발-준비): `docker compose up -d`(postgres·kafka·opensearch) → `db:generate`·`migrate`·`seed` → `pnpm dev`. Bedrock·Datadog 연동은 로컬에서 키가 없으면 빠집니다.

### 5.3 실제 환경 테스트 (공유 repo 기준)

바꾼 내용을 내보낸 뒤 공유 repo Actions로 확인합니다. WSL의 `gh`로 실행할 수 있습니다.

```bash
R=mzc-isv-group/ringdog-demo
gh workflow run env.yml -R $R --ref main -f action=up -f env_id=kisv1      # 약 40분, cd까지 자동
gh workflow run demo-control.yml -R $R --ref main -f env_id=kisv1 -f action=inject
gh run list -R $R -L 5
gh workflow run env.yml -R $R --ref main -f action=down -f env_id=kisv1    # 약 20분, 꼭 내림
```

| 확인할 것 | 시나리오 ① | 시나리오 ② |
|---|---|---|
| 준비 | `env up` Summary의 쇼핑몰 주소 접속 | `demo-control coupon` → `demo-deploy 1.0.0` |
| 장애 | `demo-control inject` → 약 4분 뒤 Composite 알림 | `demo-deploy 1.1.0` → 약 5분 안에 `checkout 에러율 > 5%` |
| 조치 | Slack 승인 3번 (위젯 OFF → 인덱스 후 위젯 ON → 블로킹 세션 종료) | Bits 승인 → 롤백, Action History의 runner가 `ringdog-<env_id>`인지 |
| 리셋 | `demo-control reset` | `demo-deploy 1.0.0` → `demo-control start` |

대본·체크리스트: [① README](./demo/01-flash-sale-db/README.md), [② README](./demo/02-bad-deploy/README.md).

## 6. 운영 체크리스트

- **권한**: 공유 repo Write, Datadog org(② 승인은 `bits_investigations_write`·`guardrails_read`, Team `ringdog-demo`), Slack 채널. 관리자 업무 전체는 [HANDOFF.md 3절](./HANDOFF.md#3-관리자-일).
- **Secrets/Variables** (공유 repo): `AWS_ROLE_ARN`, `AWS_INFRA_ROLE_ARN`, `DD_API_KEY`·`DD_APP_KEY`(`mzc_tech` 소유), `ENV_EXCLUDE`, `BITS_ACTIONS_ENABLED`.
- **Datadog 화면에서만 하는 설정**(API로 못 함): Composite 모니터 Bits 자동 조사 켜기, ② Bits scope·guardrail(쪽별로 하나씩) — [② datadog-setup.md](./demo/02-bad-deploy/datadog-setup.md).
- **보안 주의**: GitHub Free라 브랜치 보호가 없어 공유 repo Write 권한자는 누구나 관리자 Role을 쓸 수 있습니다(2026-12-15 위험 수용 결정). 주 1회 권한자·커밋·CloudTrail 점검.

## 7. 현재 상태와 남은 일

### 7.1 동작 확인된 것 (2026-12-22 기준)

| 범위 | 상태 | 근거 |
|---|---|---|
| 공유 repo 시나리오 ① (DB 병목 → Workflow 승인 3번) | 통과 | 2026-12-16 실검증, [HANDOFF 6절](./HANDOFF.md#6-검증-기록) |
| 공유 repo 시나리오 ② (배포 에러 → Bits 조사·승인 → 롤백) | 통과 | 2026-12-22 실검증: 알림 약 6분, 공유 runner `ringdog-kisv1`이 롤백, 에러 0으로 회복 |
| 공유 repo env up/down, cd, demo-build/deploy, datadog-apply | 통과 | 위 실검증 과정 |
| 로컬 단위 테스트 전체(WSL) | 통과 | 5.1 |
| 개발 repo 쪽 시나리오 ② | **확인 안 함** | 개발 쪽 ② 모니터·guardrail·`[RingDog demo]` scope를 지운 상태라 지금은 시연 불가. 다시 쓰려면 `datadog-apply`(dev 프로필)와 [② datadog-setup.md](./demo/02-bad-deploy/datadog-setup.md) 3·4절을 개발 쪽으로 다시 만듭니다 |

### 7.2 남은 일·알려진 문제 (우선순위 순)

1. **Bits 코드 수정 PR의 base가 `main`.** ② 조사 화면에서 수정 PR을 만들면 base가 `main`이라 머지하면 안 됩니다(닫고 브랜치 삭제). 시연 대본의 "MCP로 수정 PR" 단계를 Bits PR로 바꿀지 결정이 필요합니다. ([HANDOFF 5절](./HANDOFF.md#5-알려진-문제다음-단계))
2. **인프라 Role 권한 축소·브랜치 보호.** `ringdog-gha-infra-*`가 AdministratorAccess이고 공유 repo에 브랜치 보호가 없습니다(GitHub Free). Team 요금제 전환 또는 Role 축소(`infra/terraform/team/github.tf`).
3. **`env-report` 알림이 크게 늦음.** 평일 18:00 KST(cron `0 9 * * 1-5`)가 목표인데 실제 실행은 00:37~04:19 KST 등 6~10시간 늦었습니다(12-16~12-22 기록). GitHub schedule은 정각에 몰려 지연·누락됩니다. cron 분을 정각이 아닌 값으로 옮기고(예 `17 8 * * 1-5`), 정확한 시각이 필요하면 외부 스케줄러(EventBridge 등 → `workflow_dispatch`)로 바꿉니다. 동작: `ringdog-*` EKS 클러스터 목록·Owner 태그·경과 시간을 Secret `SLACK_WEBHOOK_URL`(Slack 앱 `ringdog-env-report`의 Incoming Webhook, 채널은 Webhook이 정함)로 보냄. 삭제는 하지 않음.
4. **GitHub Actions Node 20 경고.** `azure/setup-helm@v4` 등이 Node 20 대상이라 경고가 뜹니다(지금은 Node 24로 강제 실행되어 동작함). 액션 버전을 올리고, 가능하면 커밋 SHA로 고정합니다.
5. **helm 차트 render-test 간헐 실패.** 첫 실행에서 `script configmap` 검사가 한 번 실패하고 재실행에서는 통과했습니다. 재현되면 `deploy/helm/charts/ringdog/tests/render-test.sh`의 helm 출력 캡처를 확인합니다.
6. **문서 현행화.** [architecture.md](./architecture.md) 4절 "현재 구현 상태"는 2026-07-10 기준이라 시나리오·공유 repo 내용이 없습니다. ASM 앱 배선(`DD_APPSEC_ENABLED`)은 아직 미완료입니다.
7. **환경 올리기 로그 표시 버그.** Owner 표시에 `\n`이 그대로 찍힙니다(`scripts/lib-demo-env.sh` `print_env_banner`, 동작 영향 없음).
8. **Datadog App Builder 앱(다음 단계 아이디어).** Actions 위의 얇은 화면(환경 목록·up/down·inject·조치 버튼). [HANDOFF 5절](./HANDOFF.md#5-알려진-문제다음-단계) 1번.

### 7.3 지금 떠 있는 것·열려 있는 것

- AWS 환경: 2026-12-22 검증 후 `kisv1`을 내렸습니다. 개발 repo 쪽 환경(`arin` 등)은 `bash scripts/demo-list.sh` 또는 Actions **env** `list`로 확인합니다.
- 공유 repo PR #1 `WS-1: AAP 보안 공격 탐지 시연 환경`(브랜치 `demo/ws1-aap`, 2026-12-18)이 열려 있습니다. 이 인수인계 범위 밖의 별도 작업입니다.
- 공유 repo `main` = 개발 repo `6c343e4` 내보내기. 이 문서 PR이 머지된 뒤 다시 내보내면 HANDOFF 갱신분이 공유 repo에도 반영됩니다.

## 8. 더 읽을 것

| 궁금한 것 | 문서 |
|---|---|
| 처음부터 구축 | [docs/setup/](./setup/01-prerequisites.md) |
| 환경별 분리·공유 repo 설계 | [design/specs/2026-11-05-per-user-env-and-share-repo-design.md](./design/specs/2026-11-05-per-user-env-and-share-repo-design.md) |
| 시나리오 ① 자동 대처 설계 | [design/specs/2026-12-03-flash-sale-auto-mitigation-workflows-design.md](./design/specs/2026-12-03-flash-sale-auto-mitigation-workflows-design.md) |
| 시나리오 ② Bits 롤백 설계 | [design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md](./design/specs/2026-12-04-demo-bad-deploy-bits-remediation-design.md) |
| ② 공유 repo 적용 설계 | [design/specs/2026-12-21-share-repo-scenario2-design.md](./design/specs/2026-12-21-share-repo-scenario2-design.md) |
| Datadog 정의·프로필 | [datadog/README.md](../datadog/README.md) |
