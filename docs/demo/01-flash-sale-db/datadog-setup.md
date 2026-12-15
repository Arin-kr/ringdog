# 시나리오 ① Datadog UI 설정 가이드

> Datadog 화면에서 직접 설정하는 항목입니다 (최초 1회, repo 관리자). 코드로 만들어지는 부분(Agent·DBM·모니터 JSON)은 다른 문서를 봅니다.
> **public repo 주의:** Connection ID, Slack 채널 ID, org ID, 토큰 값은 이 문서와 커밋에 남기지 않습니다. 아래 `<...>` 자리표시는 본인 환경 값으로 바꿔 쓰고, 값 자체는 저장하지 않습니다.

## 사전 조건

- 팀 권한 스택(`infra/terraform/team`) apply 완료(관리자 1회, [02-infra 2-2](../../setup/02-infra.md#2-2-team-스택-계정당-최초-1회-repo-관리자)). Datadog AWS 연동 Role은 여기서 만들어지며 이름은 team 스택 output `datadog_integration_role_name`입니다.
- Datadog AWS Integration 타일이 권한 부족을 보고하면(예: 특정 서비스 메트릭 누락), 그 Role은 **허용 목록 방식 정책**(ReadOnlyAccess 없음)이므로 `infra/terraform/team/main.tf`에 해당 action을 추가하고 team 스택을 다시 apply합니다.
- `demo-control.yml`, `cd.yml`이 `main`에 있어야 합니다. 모든 데모 워크플로는 main에서 실행됩니다.
- DBM용 Postgres 비밀번호는 k8s Secret `datadog-postgres`(네임스페이스 `ringdog`)에 있고, `cd.yml`이 만듭니다. Agent가 `ENC[k8s_secret@ringdog/datadog-postgres/password]`로 읽으므로 Datadog UI에서 따로 입력할 값은 없습니다.

## 1. Slack 연동

경로: Datadog → **Integrations** → **Slack** → Install/Configure

| 순서 | 입력 |
|---|---|
| 1 | **Connect Slack Workspace** → 데모용 Slack 워크스페이스 승인 |
| 2 | Channels 탭 → **Add channel** → `#<데모 채널>` |
| 3 | Slack에서 해당 채널에 Datadog 앱 초대 (`/invite @Datadog`) |

같은 Datadog org에 워크스페이스를 여러 개 연결할 수 있습니다. 공유 repo는 **`[mzc]_internal ws` 워크스페이스의 `#mzc_kisv_datadog_dev`** 채널을 씁니다(Slack 관리자가 연결·초대). 알림 대상 문자열(`@slack-<계정>-<채널>`)과 워크스페이스·채널 값은 공유 repo Variables `SLACK_MENTION`·`SLACK_TEAM_ID`·`SLACK_CHANNEL`에만 넣습니다.

## 2. 모니터·대시보드 반영

모니터·대시보드·Workflow는 반영 도구로 만듭니다(공유 repo: Actions `datadog-apply`, 개발 repo: `scripts/datadog-apply.sh`). 절차는 [`datadog/README.md`](../../../datadog/README.md)를 따릅니다(여기서 반복하지 않음).


## 3. Bits AI SRE

모니터 알림이 오면 Bits AI SRE가 자동으로 조사하도록 **Composite 모니터 `[<NAME_PREFIX> {{env.name}}] 결제 장애 (Composite)`에만** 켭니다(개발 `RingDog demo`, 공유 `RingDog share` — 각자 한 번씩, 공유 쪽은 `mzc_tech`로 로그인). API·Terraform으로는 켤 수 없어 UI에서 합니다(2026-10-22 공식 문서 확인).

| 방법 | 경로 |
|---|---|
| 모니터 하나 | 모니터 상태 페이지 → **Edit** → **Configure notifications & automations** → **Investigate with Bits AI SRE** 켜기 |
| 목록에서 | **Bits AI SRE → Monitors → Supported** → 해당 모니터의 **Auto-Investigate** 토글 |

- 자동 조사는 **Alert로 바뀔 때만** 시작합니다(Warn·No Data·재알림·테스트 알림은 시작 안 함).
- ⚠️ **모니터마다 24시간에 1번**만 자동 조사합니다(기본 한도). 시연 당일 리허설로 Composite가 한 번 울렸다면 본 시연 때는 자동 조사가 돌지 않으므로, 리허설은 전날 하거나 본 시연에서는 알림 화면의 **Investigate** 버튼으로 수동 시작합니다.
- 다른 모니터(트리거 2개, RUM·APM 개별)에는 켜지 않습니다. 같은 장애로 조사가 여러 번 돌면 결론이 흩어집니다.

## 시연 중 주의

- **시연 중에는 cd.yml을 다시 실행하지 않기.** cd는 main push로 돌지 않고 demo-up 또는 env_id를 넣은 수동 실행으로만 돌지만, 다시 돌리면 Helm이 기본값으로 재배포되어 위젯 플래그와 트래픽 설정이 초기화됩니다.
