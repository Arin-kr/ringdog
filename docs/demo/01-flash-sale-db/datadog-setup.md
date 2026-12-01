# 시나리오 ① Datadog UI 설정 가이드

> Datadog 화면에서 직접 설정하는 항목입니다 (최초 1회, repo 관리자). 코드로 만들어지는 부분(Agent·DBM·모니터 JSON)은 다른 문서를 봅니다.
> **public repo 주의:** Connection ID, Slack 채널 ID, org ID, 토큰 값은 이 문서와 커밋에 남기지 않습니다. 아래 `<...>` 자리표시는 본인 환경 값으로 바꿔 쓰고, 값 자체는 저장하지 않습니다.

## 사전 조건

- 팀 권한 스택(`infra/terraform/team`) apply 완료. 이 apply는 **demo-up 전에 사용자가 한 번 수동으로** 합니다. Datadog AWS 연동 Role `ringdog-datadog-integration`이 여기서 만들어집니다.
- Datadog AWS Integration 타일이 권한 부족을 보고하면(예: 특정 서비스 메트릭 누락), 그 Role은 **허용 목록 방식 정책**(ReadOnlyAccess 없음)이므로 `infra/terraform/team/main.tf`에 해당 action을 추가하고 team 스택을 다시 apply합니다.
- `demo-control.yml`, `cd.yml`이 `main`에 있어야 합니다. 모든 데모 워크플로는 main에서 실행됩니다 (OIDC가 `ref:refs/heads/main`만 신뢰).
- DBM용 Postgres 비밀번호는 k8s Secret `datadog-postgres`(네임스페이스 `ringdog`)에 있고, `cd.yml`이 만듭니다. Agent가 `ENC[k8s_secret@ringdog/datadog-postgres/password]`로 읽으므로 Datadog UI에서 따로 입력할 값은 없습니다.

## 1. Slack 연동

경로: Datadog → **Integrations** → **Slack** → Install/Configure

| 순서 | 입력 |
|---|---|
| 1 | **Connect Slack Workspace** → 데모용 Slack 워크스페이스 승인 |
| 2 | Channels 탭 → **Add channel** → `#<데모 채널>` |
| 3 | Slack에서 해당 채널에 Datadog 앱 초대 (`/invite @Datadog`) |

Workflow의 "Make a decision" 버튼을 누르는 사람은 Slack 계정이 Datadog 계정과 연결되어 있어야 합니다 (첫 클릭 때 안내됨).

## 2. 모니터·대시보드 반영

모니터와 대시보드는 `env` 태그(`env:demo-<id>`)별로 한 벌의 정의를 씁니다. UI 반영 절차는 [`datadog/README.md`](../../../datadog/README.md)를 따릅니다(여기서 반복하지 않음).

자동 대처(Workflow, GitHub Connection)는 개발 중이며 [`datadog-workflow.md`](./datadog-workflow.md)에 있습니다(개발 repo 전용).

## 3. Bits AI SRE

모니터 알림이 오면 Bits AI SRE가 자동으로 조사하도록 **Composite 모니터 `[RingDog demo] 결제 장애 (Composite)`에만** 켭니다. API·Terraform으로는 켤 수 없어 UI에서 합니다(2026-10-22 공식 문서 확인).

| 방법 | 경로 |
|---|---|
| 모니터 하나 | 모니터 상태 페이지 → **Edit** → **Configure notifications & automations** → **Investigate with Bits AI SRE** 켜기 |
| 목록에서 | **Bits AI SRE → Monitors → Supported** → 해당 모니터의 **Auto-Investigate** 토글 |

- 자동 조사는 **Alert로 바뀔 때만** 시작합니다(Warn·No Data·재알림·테스트 알림은 시작 안 함).
- ⚠️ **모니터마다 24시간에 1번**만 자동 조사합니다(기본 한도). 시연 당일 리허설로 Composite가 한 번 울렸다면 본 시연 때는 자동 조사가 돌지 않으므로, 리허설은 전날 하거나 본 시연에서는 알림 화면의 **Investigate** 버튼으로 수동 시작합니다.
- 다른 모니터(트리거 2개, RUM·APM 개별)에는 켜지 않습니다. 같은 장애로 조사가 여러 번 돌면 결론이 흩어집니다.

## 시연 중 주의

- **시연 중에는 main에 push하지 않기.** cd.yml이 Helm을 기본값으로 다시 배포해 위젯 플래그와 트래픽 설정이 초기화됩니다.
