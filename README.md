# RingDog

Datadog 풀스택 관측성(RUM · APM · Logs · DBM · DSM · LLM Observability · CI/CD Visibility · Infrastructure)과 **Bits AI·Workflow 자동 대처**를 시연하기 위한 키링 쇼핑몰 데모입니다.
팀원마다 자기 AWS 환경을 GitHub Actions 버튼으로 올리고, 장애를 넣고, Slack 승인으로 조치하고, 내립니다.

## 처음 왔다면

| 나는 | 이 순서로 읽기 |
|---|---|
| **시연하는 팀원** (브라우저만 사용) | [팀원 세팅](./docs/setup/00-team-onboarding.md) → [데모 시나리오](./docs/demo/README.md) → [인수인계 안내 HANDOFF](./docs/HANDOFF.md) |
| **새 데모를 만드는 개발자** | 이 README 전체 → [새 데모 시나리오 추가하기](./docs/demo/adding-a-scenario.md) → [유지보수 인수인계](./docs/MAINTAINER-HANDOFF.md) |
| **관리자** (권한·키·처음 구축) | [HANDOFF 3절 관리자 일](./docs/HANDOFF.md#3-관리자-일) → [setup 01~04](./docs/README.md) |

> 💰 환경 하나가 떠 있는 동안 EKS·RDS·MSK·OpenSearch 비용이 계속 나갑니다. 다 쓰면 Actions **env** `down`으로 **반드시 내립니다**.

## 목차

1. [서비스 구조](#1-서비스-구조) — 앱 · 인프라 · CI/CD · Datadog 구성 · 저장소와 브랜치
2. [시나리오](#2-시나리오)
3. [새 데모 추가 방법](#3-새-데모-추가-방법)
4. [테스트와 운영](#4-테스트와-운영)
5. [남은 일](#5-남은-일)

---

## 1. 서비스 구조

### 1.1 아키텍처

```mermaid
flowchart LR
    user(["👤 사용자 (브라우저)"])
    android(["📱 Android 앱"])
    gha["GitHub Actions<br/>env / cd / demo-*"]
    dd[("🐶 Datadog<br/>RUM · APM · Logs · DBM · DSM<br/>LLM Obs · CI Visibility · Bits AI")]

    subgraph aws["AWS · ap-northeast-2"]
        ecr["ECR<br/>이미지 4종 (공용)"]
        sm["Secrets Manager<br/>RDS / JWT 시크릿"]
        bedrock["Amazon Bedrock<br/>Claude 3 Haiku"]

        subgraph vpc["VPC 10.60.0.0/16 · 2 AZ (2a / 2c) · 환경마다 하나"]
            subgraph pub["Public Subnet × 2"]
                alb["ALB<br/>(AWS LB Controller가 Ingress로 생성)"]
                nat["NAT Gateway × 1"]
            end

            subgraph priv["Private Subnet × 2"]
                subgraph eks["EKS ringdog-{env_id} · k8s 1.33 · t4g.medium(ARM) × 3 노드"]
                    subgraph ns["namespace: ringdog"]
                        fe["frontend<br/>Next.js :3000"]
                        api["backend-api<br/>Express :4000"]
                        chat["chatbot-service<br/>Express :4001"]
                        oc["order-consumer<br/>Kafka Consumer"]
                        k6["traffic-gen (k6)<br/>데모 트래픽"]
                    end
                    agent["Datadog Agent (DaemonSet)<br/>+ Cluster Agent<br/>+ Private Action Runner"]
                end
                rds[("RDS PostgreSQL 16<br/>db.t4g.small")]
                msk[["MSK Kafka 3.8<br/>kafka.t3.small × 2 브로커"]]
                os[("OpenSearch 2.15<br/>t3.small.search × 1")]
            end
        end
    end

    user -->|HTTP| alb
    android -->|HTTP /api| alb
    k6 -->|"API·브라우저 트래픽"| alb
    alb -->|"/"| fe
    alb -->|"/api"| api
    alb -->|"/api/chat"| chat

    api -->|주문·회원·장바구니| rds
    api -->|상품 검색| os
    api -->|"OrderPlaced 발행<br/>(ringdog.orders)"| msk
    msk -->|구독| oc
    oc -->|주문 상태 PENDING→PAID| rds
    chat -->|InvokeModel| bedrock

    api -.->|IRSA| sm
    gha -->|"OIDC → 이미지 push"| ecr
    gha -->|"terraform / helm"| eks
    ecr -.->|image pull| eks

    agent -.->|traces · logs · metrics · DBM| dd
    dd -.->|"승인된 롤백 (Bits)"| agent
    dd -.->|"승인된 조치 (Workflow → Actions)"| gha
    user -.->|RUM| dd
    android -.->|RUM| dd
    gha -.->|CI Visibility · 배포 마커| dd
```

| 경로 | 흐름 |
|---|---|
| 웹 페이지 | 사용자 → ALB `/` → `frontend` (Next.js SSR) |
| 상품·검색·장바구니·주문 API | ALB `/api` → `backend-api` → RDS(PostgreSQL) / OpenSearch |
| 주문 처리 (비동기) | `backend-api`가 MSK `ringdog.orders`에 `OrderPlaced` 발행 → `order-consumer`가 소비 → RDS에서 주문을 `PAID`로 |
| 챗봇 | ALB `/api/chat` → `chatbot-service` → Amazon Bedrock (Claude 3 Haiku) |
| 데모 트래픽 | `traffic-gen`(k6)이 ALB 주소로 API·브라우저 트래픽을 보냄. 비율은 helm 값 `trafficGen.*`, 시나리오가 프로필(평시·spike·coupon)을 바꿈 |
| 관측성 | Pod의 dd-trace → 노드별 Datadog Agent → Datadog / 브라우저·Android RUM SDK → Datadog |
| 자동 대처 | 시나리오 ①: Datadog Workflow → Slack 승인 → GitHub Actions `demo-control` / 시나리오 ②: Bits → Slack 승인 → 클러스터 안 Private Action Runner가 롤백 |

프론트는 백엔드를 **상대경로**(`/api`)로 호출합니다. ALB가 세 경로를 같은 호스트로 묶기 때문이며, 빌드 시점에 ALB 주소를 알 수 없어서입니다([architecture.md 5절](./docs/architecture.md#5-프론트엔드--백엔드-통신-상대경로same-origin-사용-이유)).

### 1.2 앱 (모노레포)

```
apps/
  frontend/           Next.js (App Router) 쇼핑몰 + Datadog RUM
  backend-api/        Express — 인증/상품/검색/장바구니/주문 API, Kafka producer
                        src/jobs/inventoryBatch.ts  시나리오 ① 세일가 반영 배치(k8s Job)
                        src/lib/orderTotal.ts       시나리오 ② 쿠폰 계산 (버그는 demo/bad-deploy 브랜치)
  chatbot-service/    Express — Amazon Bedrock 챗봇, LLM Observability
  order-consumer/     Node — MSK OrderPlaced 컨슈머
  android-app/        Kotlin/Jetpack Compose 모바일 앱 (Android RUM, 공유 repo에는 없음)
packages/
  shared/             서비스 공용 TS 타입·이벤트 스키마
  db/                 Prisma 스키마·마이그레이션·시드 (단일 소스)
infra/terraform/
  bootstrap/          Terraform state용 S3 + DynamoDB (계정당 1회)
  team/               팀 IAM 그룹, EKS 관리자·GitHub 배포/인프라 Role, 공용 ECR (계정당 1회, 관리자)
  modules/            vpc / eks / rds / msk / opensearch / ecr / iam-irsa / secrets
  envs/demo/          환경 하나를 만드는 루트 스택 (env_id별 state)
deploy/
  helm/charts/ringdog/   앱 Helm 차트 (기능 플래그 featureFlags.*, 트래픽 trafficGen.*, k6 스크립트 files/traffic/)
  helm/datadog-agent/    Agent values (+ bits-actions-values.yaml: Private Action Runner)
  demo/                  시나리오 조작 스크립트(demo-control.sh, demo-deploy.sh), 배치 Job, SQL
  dbm/                   DBM용 Postgres 사용자·권한 SQL
scripts/              환경 up/down/list, datadog-apply(반영 도구), export-share(공유 repo 내보내기)
datadog/              모니터·대시보드·Workflow 정의 JSON (자리표시 + 프로필)
.github/workflows/    ci, cd, env, env-report, demo-control, demo-build, demo-deploy, datadog-apply
docs/                 setup(구축), demo(시나리오), HANDOFF·MAINTAINER-HANDOFF(인수인계)
```

| 서비스 | 역할 | 포트 | Ingress 경로 | 비고 |
|---|---|---|---|---|
| `frontend` | 쇼핑몰 웹 + RUM | 3000 | `/` | RUM 설정 `apps/frontend/src/lib/datadogRum.ts` |
| `backend-api` | 인증·상품·검색·장바구니·주문, Kafka producer | 4000 | `/api` | HPA 있음. 기능 플래그는 ConfigMap `ringdog-feature-flags` |
| `chatbot-service` | Bedrock 챗봇, LLM Observability | 4001 | `/api/chat` | |
| `order-consumer` | `OrderPlaced` 소비 → 주문 `PAID` | (health 4002) | 없음 | |
| `traffic-gen` | k6 데모 트래픽 | — | 없음 | `demo-control start/spike/coupon/stop`이 켜고 바꿈 |

### 1.3 인프라 (`infra/terraform/envs/demo`, 환경 하나)

데모용 **비용 최소화 사양**입니다. 값은 `variables.tf` 기본값입니다.

| 구분 | 리소스 | 사양 / 설정 |
|---|---|---|
| 네트워크 | VPC | `10.60.0.0/16`, 2 AZ, AZ별 Public 1 + Private 1, NAT 1개 |
| 컴퓨팅 | EKS | `ringdog-<env_id>`, Kubernetes 1.33, **t4g.medium × 3**(Graviton·ARM, min 1 / max 4). 앱 이미지는 arm64 |
| | 인그레스 | AWS Load Balancer Controller → internet-facing ALB (HTTP :80) |
| DB | RDS | PostgreSQL 16, `db.t4g.small`, 20GB, Single-AZ |
| 메시징 | MSK | Kafka 3.8, `kafka.t3.small` × 2 브로커, 앱은 평문 9092 |
| 검색 | OpenSearch | 2.15, `t3.small.search` × 1 |
| 레지스트리 | ECR | `ringdog-frontend` / `-backend-api` / `-chatbot-service` / `-order-consumer` — 모든 환경 공용(team 스택) |
| 권한 | IRSA, Secrets Manager | 서비스별 ServiceAccount Role, RDS 접속 정보·JWT 키 |
| | GitHub OIDC Role | 배포용 `AWS_ROLE_ARN`, 환경 생성·삭제용 `AWS_INFRA_ROLE_ARN`(AdministratorAccess). repo별, `main` 브랜치만 신뢰 |
| AI | Bedrock | `anthropic.claude-3-haiku-20240307-v1:0` |
| State | S3 + DynamoDB | 환경별 key `envs/<env_id>/terraform.tfstate`, 락 공용 |

환경 이름 규칙: `env_id` = 소문자로 시작하는 2~12자 소문자·숫자(`demo` 금지). AWS 리소스 `ringdog-<env_id>`, Datadog `env:demo-<env_id>`. 동시에 최대 4개(VPC 한도).

### 1.4 CI/CD와 조작 워크플로

모든 조작은 **GitHub Actions `workflow_dispatch`(Branch `main`)** 이고, 같은 스크립트를 CLI(`scripts/*.sh`)로도 실행할 수 있습니다.

| 워크플로 | 입력 | 하는 일 | 소요 |
|---|---|---|---|
| `env` | action `up`/`down`/`list`, env_id | `scripts/demo-up.sh`: terraform apply → `cd` 실행 → 노드·HPA·트래픽 확인 → ALB 주소 / `demo-down.sh`: 트래픽 끄기 → Ingress(ALB) 삭제 → destroy | 40분 / 20분 |
| `cd` | env_id | 이미지 4개 arm64 빌드 → ECR(태그 = 커밋 sha, 있으면 생략) → Datadog Agent 설치 → DB 마이그레이션·시드 → ALB Controller → Helm 배포 → 배포 마커 → 스모크 테스트. RDS·MSK·OpenSearch 주소는 매번 AWS에서 이름으로 조회 | 약 9분 |
| `demo-control` | env_id, action, target | 시나리오 조작: `inject`·`mitigate`(widget/session)·`fix-index`·`reset`·`seed`·`start`·`spike`·`coupon`·`stop` (`deploy/demo/demo-control.sh`) | 1~3분 |
| `demo-build` | version `1.0.0`/`1.1.0`, force | ② 버전 이미지: 1.0.0 = `main`, 1.1.0 = `demo/bad-deploy` 빌드 → ECR `ringdog-backend-api:<버전>` | 수 분 |
| `demo-deploy` | env_id, version | ② backend-api만 해당 버전으로 교체, 현재·직전 이미지 출력 (`deploy/demo/demo-deploy.sh`) | 약 2분 |
| `datadog-apply` | `check`/`apply` | `datadog/*.json`을 프로필 값으로 채워 Datadog에 반영 | 수십 초 |
| `env-report` | (평일 18:00 KST 예약) | `ringdog-*` EKS 목록·Owner·경과 시간을 Slack(`SLACK_WEBHOOK_URL`)으로 알림. 삭제는 안 함 | 수 초 |
| `ci` | PR | lint → 단위 테스트 → terraform fmt/validate | 1분 |

### 1.5 Datadog 구성

| 항목 | 내용 | 어디에 |
|---|---|---|
| Agent | APM, Logs, Process, DSM, Remote Configuration, Kube State Metrics, Kafka 체크, **DBM(Postgres 체크)**. `BITS_ACTIONS_ENABLED=true`이면 Cluster Agent에 **Private Action Runner**(허용 액션 `rollbackDeployment` 하나) | `deploy/helm/datadog-agent/values.yaml`, `bits-actions-values.yaml` |
| 태그 | Unified Service Tagging: `env:demo-<env_id>`, `service:ringdog-<서비스>`, `version:<커밋 sha 또는 1.0.0/1.1.0>`. Agent 전역 태그 `project:ringdog`, `ringdog_profile:<dev\|share>` | `cd.yml`, 차트 템플릿 |
| RUM | 브라우저 RUM(Session Replay 100%, 백엔드 트레이스 연결), Android RUM | `apps/frontend/src/lib/datadogRum.ts`, Secrets `DD_RUM_*` |
| 모니터·대시보드·Workflow | JSON 정의 → 반영 도구가 프로필별로 생성. 모니터 7개(① 5개, ② 2개), 대시보드 3개, Workflow 3개(① 조치 2개, ② 예비 롤백) | [`datadog/README.md`](./datadog/README.md) |
| 화면에서만 하는 설정 | Composite 모니터의 Bits AI SRE 자동 조사, ② Bits Autonomous Ops scope·guardrail(쪽별 한 벌), Slack 연동, RUM 앱 | 시나리오 폴더의 `datadog-setup.md` |
| Slack | 공유 repo: `[mzc]_internal ws` `#mzc_kisv_datadog_dev` / 개발 repo: 별도 채널 | repo Variables `SLACK_*` |

**프로필(dev / share)**: 개발 repo와 공유 repo가 **같은 Datadog org**를 씁니다. 반영 도구가 이름 앞머리(`RingDog demo` / `RingDog share`), 감시 env 범위(개발 `ENV_INCLUDE` 목록만 / 공유 `demo-*`에서 `ENV_EXCLUDE` 제외), Slack 대상, GitHub repo를 프로필 값으로 채웁니다. 한 env가 양쪽 모니터에 동시에 잡히면 `datadog-apply`가 멈춥니다. Bits 승인 규칙도 `ringdog_profile` 태그로 쪽마다 나뉩니다(공유 쪽 승인자 = Datadog Team `ringdog-demo`).

### 1.6 저장소와 브랜치

| 저장소 | 용도 | 바꾸는 법 |
|---|---|---|
| 개발 repo [`Arin-kr/ringdog`](https://github.com/Arin-kr/ringdog) (public) | 코드·문서 원본, 설계(`docs/design/`)·작업 기록(`docs/worklog/`), Android 앱 포함 | 브랜치 → PR → `main` 머지 |
| 공유 repo [`mzc-isv-group/ringdog-demo`](https://github.com/mzc-isv-group/ringdog-demo) (private) | 팀원 시연용 스냅샷. 브라우저(Actions)만으로 시연 | **직접 고치지 않음.** 개발 repo에서 `scripts/export-share.sh`로 내보내기(커밋 메시지에 `release: <개발 커밋>`) |

**공유 repo 브랜치**

| 브랜치 | 용도 | 주의 |
|---|---|---|
| `main` | 시연에 쓰는 유일한 기준. 모든 Actions는 여기서 실행(OIDC가 `main`만 신뢰) | 직접 커밋 금지(브랜치 보호가 없어 기술적으로는 가능) |
| `demo/bad-deploy` | 시나리오 ② 버그 버전(`main` + 커밋 1개: 쿠폰 처리). `demo-build 1.1.0`이 빌드 | 내보낼 때마다 다시 만들어짐. 머지 금지 |
| `demo/ws1-aap` | 보안 공격 탐지(AAP) 시연 작업 브랜치, PR #1 | 이 인수인계 범위 밖의 별도 작업 |
| `demo/fix-index-<env_id>-…` | 시나리오 ① 시연 중 MCP가 만드는 인덱스 PR 브랜치 | `demo-control reset`이 자동으로 닫고 지움 |
| `dd/fix/…` | Bits 조사 화면의 "코드 수정 PR"이 만드는 브랜치 | base가 `main`으로 잡힘 → 머지하지 말고 닫고 삭제 |

**개발 repo 브랜치**

| 브랜치 | 용도 |
|---|---|
| `main` | 개발 기준. 내보내기는 여기서 |
| `demo/bad-deploy` | 시나리오 ② 버그 원본(`main` 위 커밋 1개). 고치면 다시 내보내야 공유 repo에 반영 |
| `docs/handoff` 등 작업 브랜치 | PR용. 머지되면 지워도 됨 |
| `master`, `feat/demo-01-flash-sale`, `design/*`, `fix/*` | 오래된·머지 완료 브랜치(`main`에 모두 포함). 정리 대상 |

---

## 2. 시나리오

| # | 시나리오 | 장애 | 탐지 → 조치 |
|---|---|---|---|
| ① | [타임세일 트래픽 폭주 → DB 병목](./docs/demo/01-flash-sale-db/README.md) (약 31분) | 트래픽 급증 + 인덱스 없는 인기상품 쿼리 + 상품 행을 오래 잠그는 배치 | Composite 알림 → Bits AI SRE 조사 → Slack 승인 3번(위젯 OFF → 인덱스 후 위젯 ON → 블로킹 세션 종료) → Workflow가 `demo-control` 실행 |
| ② | [배포 후 결제 에러 급증](./docs/demo/02-bad-deploy/README.md) (약 18분) | backend-api 1.1.0 배포, 쿠폰 없는 주문이 500 | 에러율 알림 → Bits Autonomous Ops 조사 → Slack 승인 → runner가 롤백 → 수정 PR |

동작 원리 비교표와 공통 규칙: [docs/demo/README.md](./docs/demo/README.md). 팀원 시연 단계 요약: [HANDOFF 2절](./docs/HANDOFF.md#2-팀원-시연-5단계).

## 3. 새 데모 추가 방법

[새 데모 시나리오 추가하기](./docs/demo/adding-a-scenario.md) — 공통 틀(준비 → 주입 → 탐지 → 조치 → 리셋), 장애를 넣는 세 가지 방법(트래픽 프로필 / 기능 플래그·Job·SQL / 버전 배포), 앱·helm·`demo-control`·Datadog 정의·문서·내보내기에서 고칠 곳 체크리스트, 검증 순서.

## 4. 테스트와 운영

| 할 일 | 문서 |
|---|---|
| 로컬 단위 테스트 (**WSL에서**: pnpm lint/test, 셸·파이썬 테스트, terraform validate) | [MAINTAINER-HANDOFF 5절](./docs/MAINTAINER-HANDOFF.md#5-테스트-방법) |
| 로컬 실행 (docker compose) | 아래 [로컬 개발](#로컬-개발) |
| 실제 환경 테스트 (Actions·`gh`) | [MAINTAINER-HANDOFF 5.3](./docs/MAINTAINER-HANDOFF.md#53-실제-환경-테스트-공유-repo-기준) |
| 팀원 합류·이탈, 권한·키 | [팀원 세팅 A](./docs/setup/00-team-onboarding.md#a-관리자가-할-일-팀원-1명당), [HANDOFF 3절](./docs/HANDOFF.md#3-관리자-일) |
| 비용·정리, 보안 점검 | [HANDOFF 3·4절](./docs/HANDOFF.md#4-비용정리) |
| 처음부터 구축 (새 계정·새 org) | [docs/README.md](./docs/README.md) → setup 01~04 |

### 로컬 개발

```bash
corepack enable
pnpm install
cp .env.example .env   # 각 서비스 .env 도 필요 시 개별 작성

docker compose up -d          # postgres / kafka / opensearch 로컬 기동
pnpm --filter @ringdog/db run generate
pnpm --filter @ringdog/db run migrate
pnpm --filter @ringdog/db run build     # dist 빌드 (다른 서비스가 컴파일된 클라이언트를 require 함)
pnpm --filter @ringdog/db run seed      # 샘플 키링 상품 60개 시드 (선택)

pnpm dev                      # frontend:3000, backend-api:4000, chatbot-service:4001
```

Bedrock·Datadog 연동은 로컬에서 키가 없으면 빠집니다.

## 5. 남은 일

우선순위와 상세는 [MAINTAINER-HANDOFF 7.2](./docs/MAINTAINER-HANDOFF.md#72-남은-일알려진-문제-우선순위-순)에 있습니다. 요약:

1. Bits 코드 수정 PR의 base가 `main`으로 잡힘 — 시연 대본을 Bits PR로 바꿀지 결정
2. 인프라 Role(AdministratorAccess) 권한 축소, 공유 repo 브랜치 보호(GitHub Team 필요)
3. `env-report` 예약 실행이 6~10시간 늦음 — cron 분 조정 또는 외부 스케줄러
4. GitHub Actions Node 20 경고 — 액션 버전 올리기·SHA 고정
5. ASM(App and API Protection) 앱 배선 미완료, `docs/architecture.md` 4절 현행화
6. 개발 repo 쪽 시나리오 ② 모니터·guardrail 재구성(지금 지워져 있음)
