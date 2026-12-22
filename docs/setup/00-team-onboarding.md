# 0. 팀원 세팅 (처음 합류할 때 한 번)

이 문서만 순서대로 따라 하면 **처음 온 팀원이 혼자서 데모 환경을 올리고, 시나리오를 돌리고, 내릴 수 있는 상태**가 됩니다.
관리자가 할 일(A)과 팀원이 할 일(B)이 나뉘어 있습니다. B의 각 단계 끝에 있는 **확인**이 통과해야 다음 단계로 갑니다.

| 구분 | 필수 여부 | 걸리는 시간 |
|---|---|---|
| A. 관리자: 초대·권한 | 필수 | 팀원 1명당 약 10분 |
| B-1 ~ B-4. 팀원: 계정 연결 | 필수 | 약 20분 |
| B-5. 팀원: 첫 리허설(환경 올리기 → 확인 → 내리기) | 필수 | 약 1시간 10분(대부분 기다림) |
| B-6. 로컬 도구(WSL CLI) | 선택 — 터미널로 조작하거나 `kubectl`로 볼 때 | 약 30분 |
| B-7. Claude Code + Datadog MCP | 선택 — "IDE에서 원인 분석·수정 PR" 장면을 시연할 때 | 약 15분 |

> 💰 환경 하나가 떠 있는 동안 EKS·RDS·MSK·OpenSearch 비용이 계속 나갑니다. 리허설이든 시연이든 끝나면 **반드시 내립니다**.

---

## A. 관리자가 할 일 (팀원 1명당)

| # | 어디서 | 무엇을 | 왜 |
|---|---|---|---|
| A-1 | GitHub `mzc-isv-group/ringdog-demo` → Settings → Collaborators | 팀원 GitHub 계정을 **Write**로 초대 | Actions 수동 실행은 Write 이상만 가능 |
| A-2 | Datadog → Organization Settings → Users → Invite | 팀원 이메일 초대. 역할은 시연에 필요한 화면을 볼 수 있는 역할(Standard 등) | 대시보드·APM·RUM·모니터·Bits 화면 |
| A-3 | Datadog → Organization Settings → Roles | 팀원 역할에 `bits_investigations_write`, `guardrails_read` 권한이 있는지 확인(없으면 해당 권한이 있는 역할 추가) | 시나리오 ② Bits 롤백 **승인** 버튼 |
| A-4 | Datadog → Teams → `ringdog-demo` → Add member | 팀원 추가 | 시나리오 ② 승인 규칙의 승인자 = 이 Team. guardrail은 고치지 않음 |
| A-5 | Slack `[mzc]_internal ws` | 워크스페이스·`#mzc_kisv_datadog_dev` 채널 초대 | 알림·승인 버튼·조치 보고가 오는 곳 |
| A-6 | (선택) AWS IAM | 팀원이 CLI·`kubectl`을 쓸 때만: 본인 전용 IAM 사용자 + 그룹 `ringdog-demo-team` — 명령은 [01 사전 준비 1-1](./01-prerequisites.md#팀원-추가제거-repo-관리자용) | Actions만 쓰면 필요 없음 |

**팀원이 떠날 때**: 위 A-1·A-2·A-4·A-5(·A-6)에서 빼면 끝입니다. 쓰기 권한자 목록은 주 1회 점검합니다([HANDOFF 3절](../HANDOFF.md#3-관리자-일)).

> 이미 한 번만 하면 되는 org·repo 설정(Secrets, Variables, Slack 연동, 모니터 반영, Bits scope·guardrail)은 끝나 있습니다. 새 org·새 repo에서 처음 구축할 때만 [01](./01-prerequisites.md) ~ [04](./04-datadog.md)와 [HANDOFF 3절](../HANDOFF.md#3-관리자-일)을 따릅니다.

---

## B. 팀원이 할 일

### B-1. GitHub 초대 수락

1. 메일 또는 <https://github.com/mzc-isv-group/ringdog-demo/invitations>에서 초대를 수락합니다.
2. repo → **Actions** 탭 → 왼쪽 목록에서 **env** → 오른쪽 **Run workflow** → Branch `main`, action `list`, env_id 비움 → **Run workflow**.

**확인**: 1분 안에 실행이 초록색으로 끝나고, 실행 화면 Summary에 "떠 있는 환경" 목록(비어 있어도 됨)이 보입니다.
`Run workflow` 버튼이 없으면 Write 권한이 아직 없는 것입니다 → 관리자에게 A-1 요청.

### B-2. Datadog 가입

1. 초대 메일로 가입·로그인합니다(데모 org인지 화면 왼쪽 아래 org 이름으로 확인).
2. Teams → `ringdog-demo`에 내가 보이는지 확인합니다.

**확인**: Monitors → 검색창에 `RingDog share` → 모니터 7개가 보입니다.

### B-3. Slack 채널 참여와 Datadog 계정 연결

1. `[mzc]_internal ws` 초대를 수락하고 `#mzc_kisv_datadog_dev`에 들어갑니다.
2. Slack 계정을 Datadog 계정과 연결합니다. 채널에 온 Datadog 앱 메시지의 버튼(승인 등)을 처음 누르면 연결 안내가 뜹니다. 안내대로 Datadog에 로그인해 연결한 뒤 버튼을 다시 누릅니다.

**확인**: 채널에 지난 알림(`[RingDog share demo-…]`)이 보입니다. 계정 연결은 첫 시연 때 승인 버튼으로 다시 확인됩니다.

### B-4. 내 환경 이름(env_id) 정하기

- 규칙: **소문자로 시작하는 2~12자 소문자·숫자**, `demo` 금지. 예: `kisv1`, `minji`.
- 다른 사람과 겹치지 않게 합니다. 이 이름으로 AWS 리소스 `ringdog-<env_id>`, Datadog 태그 `env:demo-<env_id>`가 만들어집니다.
- 개발 repo가 쓰는 이름(관리자에게 확인, repo Variable `ENV_EXCLUDE`)은 쓰지 않습니다. 그 이름으로 올리면 공유 모니터가 울리지 않습니다.
- 동시에 떠 있을 수 있는 환경은 **최대 4개**입니다. B-1의 `list`로 확인합니다.

**env_id는 어디에 설정하나요?** 미리 등록하는 곳은 없습니다. **워크플로를 실행할 때마다 입력칸에 적는 값**입니다.

| 어디서 | 넣는 곳 |
|---|---|
| Actions 화면 | **env**·**cd**·**demo-control**·**demo-deploy** → Run workflow → `env_id` 칸 |
| CLI 스크립트 | 첫 번째 인자: `bash scripts/demo-up.sh <내 이름>`, `bash scripts/demo-control.sh <내 이름> inject` |
| `gh` | `-f env_id=<내 이름>` |

워크플로가 형식을 검사한 뒤 이 값으로 이름을 정합니다: AWS `ringdog-<env_id>`, Terraform state `envs/<env_id>/`, Datadog `env:demo-<env_id>`, runner `ringdog-<env_id>`. 그래서 올리기 → 조작 → 내리기까지 **매번 같은 값**을 넣어야 같은 환경을 가리킵니다. 한 번 정한 이름을 메모해 두고 계속 씁니다.

### B-5. 첫 리허설: 올리기 → 확인 → 내리기

모든 조작은 **Actions → 워크플로 선택 → Run workflow (Branch `main`)** 입니다.

| 순서 | 실행 | 입력 | 기다림 | 확인 |
|---|---|---|---|---|
| 1 | **env** | action `up`, env_id `<내 이름>` | 약 40분 (중간에 `cd <내 이름>`이 자동으로 이어서 돔) | 실행 화면 Summary의 `준비 완료: http://k8s-ringdog-…elb.amazonaws.com` |
| 2 | 브라우저 | 위 주소 | DNS 전파 2~3분 | 쇼핑몰 화면. `…/api/products?limit=1`에 JSON 응답 |
| 3 | 쇼핑몰 | 회원가입 → 로그인 → 상품 담기 → 주문 | 1분 | 주문 내역에서 상태가 `PENDING` → `PAID` |
| 4 | Datadog | APM → Services, 검색 `env:demo-<내 이름>` | 5분 | `ringdog-backend-api` 등 서비스가 보임 |
| 5 | Datadog | Dashboards → `[RingDog share] …` → 상단 `env`를 `demo-<내 이름>` | — | 그래프에 값이 들어옴 |
| 6 | Datadog | Actions → Action Catalog → **Private Action Runners** | — | `ringdog-<내 이름>` runner가 **Active** (시나리오 ② 롤백용) |
| 7 | **env** | action `down`, env_id `<내 이름>` | 약 20분 | 로그 끝 `삭제 완료: EKS·RDS·ALB 없음` |
| 8 | **env** | action `list` | 수 초 | 내 환경이 목록에 없음 |

- 실행 화면은 닫아도 됩니다. 결과는 Actions 목록에서 다시 볼 수 있습니다.
- 1에서 실패하면 실행 화면의 빨간 단계 로그를 관리자에게 전달합니다. 같은 env_id로 `down`을 한 번 실행해 반쯤 만들어진 리소스를 지운 뒤 다시 `up`합니다.
- 평일 18시 무렵 Slack 봇 `ringdog-env-report`가 떠 있는 환경을 알려 줍니다(실제로는 늦게 올 수 있음). 내 환경이 있으면 내립니다.

여기까지 되면 세팅 완료입니다. 시연은 시나리오 문서를 따릅니다: [① 타임세일 DB 병목](../demo/01-flash-sale-db/README.md), [② 배포 후 결제 에러](../demo/02-bad-deploy/README.md), 요약은 [HANDOFF 2절](../HANDOFF.md#2-팀원-시연-5단계).

---

### B-6. (선택) 로컬 도구: WSL에서 CLI로 조작하기

브라우저 대신 터미널에서 같은 일을 하거나 `kubectl`로 클러스터를 보고 싶을 때만 합니다. Windows는 **WSL(Ubuntu)** 에서 합니다.

1. WSL 설치: PowerShell(관리자)에서 `wsl --install -d Ubuntu` → 재부팅 → Ubuntu 사용자 만들기.
2. 도구 설치(Ubuntu 안):
   ```bash
   sudo apt update && sudo apt install -y git unzip jq curl
   # GitHub CLI
   (type -p wget >/dev/null || sudo apt install -y wget) && sudo mkdir -p -m 755 /etc/apt/keyrings \
     && wget -qO- https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg >/dev/null \
     && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null \
     && sudo apt update && sudo apt install -y gh
   gh auth login            # GitHub.com → HTTPS → 브라우저 로그인
   ```
   AWS CLI v2·Terraform 1.7+·kubectl·Helm 3이 더 필요하면 [01 사전 준비 1-2](./01-prerequisites.md#1-2-로컬-도구-선택-cli-대체-경로)의 표를 따릅니다. `kubectl`·`aws`를 쓰려면 A-6의 IAM 사용자로 `aws configure`(region `ap-northeast-2`)를 합니다.
3. repo를 **WSL 내부 경로**에 clone합니다(`/mnt/c`·`/mnt/d`는 느리고 terraform이 timeout 남).
   ```bash
   git clone https://github.com/mzc-isv-group/ringdog-demo.git ~/ringdog-demo && cd ~/ringdog-demo
   ```
4. 사내망이 TLS 검사를 하면 [01 사전 준비 1-4](./01-prerequisites.md#1-4-사내망tls-검사-환경인-경우)를 먼저 합니다.

CLI로 Actions를 실행하는 법(로컬에 AWS 권한이 없어도 됨):
```bash
R=mzc-isv-group/ringdog-demo
gh workflow run env.yml          -R $R --ref main -f action=up -f env_id=<내 이름>
gh workflow run demo-control.yml -R $R --ref main -f env_id=<내 이름> -f action=inject
gh workflow run demo-deploy.yml  -R $R --ref main -f env_id=<내 이름> -f version=1.1.0
gh run list -R $R -L 5           # 진행 상황
gh run watch <run id> -R $R      # 끝날 때까지 보기
```
`bash scripts/demo-control.sh <내 이름> <action>`처럼 스크립트로 실행해도 같은 워크플로를 실행하고 끝까지 지켜봅니다.

**확인**: `gh run list -R mzc-isv-group/ringdog-demo -L 3`이 최근 실행을 보여 줍니다.

### B-7. (선택) Claude Code + Datadog MCP

시나리오 ①의 "인덱스 PR", ②의 "수정 PR" 장면을 직접 시연할 PC에만 합니다.

1. Claude Code 설치 후 로그인.
2. Datadog MCP Server 연결: <https://docs.datadoghq.com/bits_ai/mcp_server/setup/> 를 따라 데모 org로 로그인.
3. B-6의 clone 폴더(`~/ringdog-demo`)에서 Claude Code를 실행하고 `Datadog에서 ringdog-backend-api 서비스 상태 알려줘`를 입력합니다.

**확인**: Claude Code가 Datadog MCP 도구로 서비스 정보를 조회해 답합니다. PR을 만들려면 `gh auth status`가 로그인 상태여야 합니다.

---

## 자주 막히는 곳

| 증상 | 원인 → 해결 |
|---|---|
| Actions에 `Run workflow` 버튼이 없음 | Write 권한 없음 → A-1 |
| `env up` 로그에 "이미 4개 환경이 떠 있습니다" 경고 후 terraform apply 실패 | VPC 한도(동시 4개) → `list`로 확인, 안 쓰는 환경 주인에게 내려 달라고 요청한 뒤 내 env_id로 `down` → `up` |
| `env up`의 `Configure AWS credentials` 실패 | `main`이 아닌 브랜치에서 실행 → Branch `main`으로 다시 |
| 쇼핑몰 주소가 안 열림 | DNS 전파 2~3분 대기. 그래도 안 되면 `cd <내 이름>` 실행 결과 확인 |
| Datadog에 내 env 데이터가 없음 | 5분 대기 → `cd` 로그의 "Deploy / upgrade Datadog Agent" 단계 확인 |
| 내 env 장애에 모니터가 안 울림 | env_id가 개발 repo 이름(`ENV_EXCLUDE`)과 겹침 → 다른 이름으로 다시 올림 |
| Slack 승인 버튼이 "권한 없음" | Slack–Datadog 계정 미연결(B-3) 또는 A-3·A-4 누락 |
| runner가 Active가 아님 | 관리자에게 알림([② datadog-setup 2절](../demo/02-bad-deploy/datadog-setup.md#2-runner-확인정리)) |

다음: [1. 사전 준비](./01-prerequisites.md)는 관리자·CLI 사용자용 상세, 시연은 [데모 시나리오](../demo/README.md).
