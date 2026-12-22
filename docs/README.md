# RingDog 문서

RingDog repo만으로 **내 환경 구축 → 서비스 배포 → Datadog 데모 시연**까지 할 수 있도록 정리한 문서입니다.
처음이라면 아래 순서대로 따라가세요.

## 시작하기 (순서대로)

| 단계 | 문서 | 내용 | 소요 |
|---|---|---|---|
| 0 | [팀원 세팅](./setup/00-team-onboarding.md) | **팀원은 여기부터.** 초대·계정 연결·env_id·첫 리허설(올리기 → 확인 → 내리기), 선택: WSL CLI·MCP | 최초 1회 |
| 1 | [사전 준비](./setup/01-prerequisites.md) | 계정·권한 요청, 로컬 도구 설치 | 최초 1회 |
| 2 | [인프라 구축](./setup/02-infra.md) | Actions **env**(`up`/`down`/`list`) 또는 `demo-up.sh <env_id>`·`demo-down.sh`로 내 환경 생성·삭제 (관리자: team 스택) | 약 30~40분 |
| 3 | [서비스 배포](./setup/03-deploy.md) | `env_id`로 GitHub Actions 배포 (demo-up이 실행) | 약 15분 |
| 4 | [Datadog 설정](./setup/04-datadog.md) | 키, RUM 애플리케이션, Slack, MCP | 최초 1회 |
| 5 | [데모 시나리오](./demo/README.md) | 시나리오별 대본, 체크리스트, 리셋 절차 | 시나리오별 |

> 💰 AWS 환경은 시간 단위로 과금됩니다. 데모가 끝나면 반드시 [환경 삭제](./setup/02-infra.md#2-6-환경-삭제-데모-종료-후-필수)를 하세요.
> 환경은 사람마다 `env_id`로 따로 올립니다. **동시에 최대 4개**(VPC 한도)이니 `bash scripts/demo-list.sh`로 확인하고, 끝나면 꼭 내리세요.

## 문서 구조

```
docs/
├── README.md            ← 지금 이 문서 (목차)
├── HANDOFF.md           인수인계: 팀원 시연 요약, 관리자 일, 비용, 알려진 문제, 검증 기록
├── MAINTAINER-HANDOFF.md 유지보수자용: 저장소·내보내기, 구조, 테스트 방법, 남은 일
├── architecture.md      시스템 아키텍처, CI/CD 흐름, Datadog 제품 매핑
├── setup/               인프라·배포·Datadog 설정 가이드 (01 → 04 순서)
├── demo/                데모 시나리오 (시나리오별 폴더: 대본 + 진행 현황), adding-a-scenario.md(새 시나리오 추가)
├── worklog/             날짜별 작업 기록
└── design/              기능 개발 설계 기록 — specs/(설계서), plans/(구현 계획)
```

## 참고 문서
- 앱 개요·인프라 사양: [루트 README](../README.md)
- Terraform 상세: [`infra/terraform/README.md`](../infra/terraform/README.md)
- Android 앱: [`apps/android-app/README.md`](https://github.com/Arin-kr/ringdog/tree/main/apps/android-app) (개발 repo에만 있음)
