# 4. Datadog 설정

Datadog Agent는 [3. 서비스 배포](./03-deploy.md)에서 자동으로 설치됩니다.
여기서는 최초 1회 설정과 배포 후 데이터 수집 확인 방법을 다룹니다.

## 4-1. 계정과 키

- 팀원: repo 관리자에게 Datadog org 초대를 받습니다.
- API Key / Application Key: repo 관리자가 GitHub Secrets에 등록해 두었습니다 ([3-1](./03-deploy.md#3-1-github-secrets와-variables-최초-1회-repo-관리자)). 팀원이 따로 만들 필요는 없습니다.

## 4-2. RUM 애플리케이션 (최초 1회, repo 관리자)

**이미 생성되어 있으므로 팀원은 건너뜁니다.**
Digital Experience → Manage Applications → New Application → **JS (브라우저)** 타입으로 만들고,
Application ID와 Client Token을 GitHub Secrets(`DD_RUM_APPLICATION_ID`, `DD_RUM_CLIENT_TOKEN`)에 등록합니다.
프론트엔드 코드의 RUM 설정은 `apps/frontend/src/lib/datadogRum.ts`에 있습니다 (Session Replay 100%, 백엔드 트레이스 연결 포함).

## 4-3. Slack 연동 (최초 1회)

공유 repo의 알림·승인 버튼·조치 보고는 모두 **`[mzc]_internal ws` 워크스페이스의 `#mzc_kisv_datadog_dev`** 채널로 갑니다(개발 repo는 별도 채널).

| 담당 | 할 일 |
|---|---|
| repo 관리자 | Datadog → Integrations → **Slack**에 `[mzc]_internal ws` 연결, `#mzc_kisv_datadog_dev`를 Datadog에 추가, 채널에 Datadog 앱 초대 (최초 1회) |
| repo 관리자 | 팀원을 Slack 워크스페이스와 데모 채널에 초대 |
| 팀원 | 초대 수락. **승인 버튼을 누르려면** Slack 계정을 Datadog 계정과 연결 (첫 클릭 때 안내됨) |

데모 채널은 알람 수신용입니다. 환경은 사람마다 따로 올리므로 사용 공지는 필요 없고, 누가 떠 있는지는 `bash scripts/demo-list.sh`로 봅니다.

## 4-4. Claude Code + Datadog MCP (MCP 시연용)

데모의 "IDE에서 원인 분석·수정" 장면을 시연하려면 시연자 PC에 설정합니다.
1. Claude Code 설치
2. Datadog MCP Server 연결: [공식 설정 문서](https://docs.datadoghq.com/bits_ai/mcp_server/setup/) 참고, 데모 org로 로그인
3. 이 repo를 clone한 폴더에서 Claude Code를 실행하고 "Datadog에서 ringdog-backend-api 서비스 상태 알려줘"로 연결 확인

## 4-5. 배포 후 수집 확인

| 확인 위치 | 정상 상태 |
|---|---|
| Infrastructure → Kubernetes | 클러스터 `ringdog-<env_id>`, 노드 3대, `ringdog` 네임스페이스 Pod |
| APM → Service Catalog | `ringdog-backend-api`, `ringdog-chatbot-service`, `ringdog-order-consumer` (`env:demo-<env_id>`) |
| Logs | `service:ringdog-backend-api` 로그, 로그에서 트레이스로 이동 가능 |
| Digital Experience → RUM | 쇼핑몰 접속 후 세션과 Session Replay 표시 |
| Data Streams Monitoring | `backend-api` → `ringdog.orders` → `order-consumer` 흐름 (주문 1건 이상 후) |
| Database Monitoring → Databases | `ringdog-<env_id>` 표시, Query Metrics에 쿼리 목록 (시나리오 ①, Agent의 Postgres 체크) |
| Infrastructure (Metrics/Kubernetes) | `kube_deployment:backend-api`의 HPA 지표 (시나리오 ①) |
| Metrics → Explorer (AWS 연동) | `aws.rds.cpuutilization` 수신 (Datadog AWS Integration 설정 후) |

데이터가 없으면 `kubectl get pods -n ringdog`에서 `datadog-agent` Pod가 Running인지,
GitHub Actions 로그에서 "Deploy / upgrade Datadog Agent" 단계가 실행되었는지(`DD_API_KEY` 등록 여부) 확인합니다.

## 4-5-1. 환경별 필터

환경마다 Datadog 태그가 `env:demo-<env_id>`로 갈라집니다. 화면에서는 이 태그로 거릅니다.
- 대시보드: 상단 템플릿 변수 `env`(기본 `demo-*`)를 `demo-<env_id>`로 바꿉니다. 자세한 반영·사용법은 [`datadog/README.md`](../../datadog/README.md).
- 모니터: 환경마다 따로 알림이 오며 이름·메시지에 환경(`demo-<env_id>`)이 표시됩니다.
- APM·Logs·RUM·Infrastructure: 검색창에 `env:demo-<env_id>`를 넣습니다.

## 4-6. 데모용 설정

모니터·대시보드·자동 대처 Workflow는 화면에서 만들지 않고 반영 도구로 만듭니다. 공유 repo는 관리자가 Actions → **datadog-apply**(`check` → `apply`)로 반영합니다(값은 repo Secrets·Variables, [3-1](./03-deploy.md#3-1-github-secrets와-variables-최초-1회-repo-관리자)). 자세한 내용은 [`datadog/README.md`](../../datadog/README.md).

시나리오별 설정은 각 시나리오 문서에 정리합니다.
→ [데모 시나리오 목록](../demo/README.md)

시나리오 ① 설정(Slack 연동, Bits AI SRE)은 [`docs/demo/01-flash-sale-db/datadog-setup.md`](../demo/01-flash-sale-db/datadog-setup.md), Slack 승인 자동 대처는 [`datadog-workflow.md`](../demo/01-flash-sale-db/datadog-workflow.md)를 따릅니다.

다음 단계: [5. 데모 시나리오](../demo/README.md)
