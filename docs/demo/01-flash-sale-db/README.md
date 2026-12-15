# 데모 시나리오 ① 타임세일 트래픽 폭주 → DB 병목

> 탐지(Composite Monitor) → AI 분석(Bits AI SRE·Chat) → 원인 분리(RUM·APM·Log·DBM·Infra) → **Slack 승인 자동 대처**(Datadog Workflow → `demo-control`) 또는 수동 대처(`demo-control`) + 근본 수정안(MCP)
>
> 자동 대처 설정: [datadog-workflow.md](./datadog-workflow.md). 팀원 시연 흐름 요약: [인수인계 안내](../../HANDOFF.md)
>
> 각자 자기 환경(`env_id`, 소문자로 시작하는 2~12자 소문자·숫자)을 올려 쓰며 Datadog 화면에서는 `env:demo-<id>`로 거릅니다.
> 설계: [`docs/design/specs/2026-10-15-demo-flash-sale-db-design.md`](../../design/specs/2026-10-15-demo-flash-sale-db-design.md)
> 구축 순서: **이 시나리오를 먼저 구축**하면서 데모 공통 기반을 함께 만듭니다. 시나리오 ② [배포 후 결제 에러 급증](../02-bad-deploy/README.md)은 이 환경을 재사용합니다.

## 1. 한 줄 요약

타임세일에 트래픽이 5~10배 늘어난 상태에서 **인덱스 없는 인기상품 집계 쿼리**와 **세일가 반영 배치(`inventory-batch`)의 락**이 겹쳐 결제가 멈춥니다. 사용자 화면에서 시작해 DB 원인 두 개를 분리하고, 원인 ①은 위젯 OFF → MCP 인덱스 PR → 인덱스 적용으로, 원인 ②는 배치 세션 종료 → 안전 모드 재실행으로 하나씩 해결합니다.

| 사용 제품 | Infrastructure · APM · Log · RUM · DBM · Composite Monitor · Workflow Automation · **Bits AI SRE · Bits AI Chat · Datadog MCP** |
|---|---|

## 2. 진행 현황

| # | 항목 | 상태 | 비고 |
|---|---|---|---|
| 0 | 설계 초안 작성 | ✅ 완료 | 2026-10-15 |
| 1 | 결정 항목 반영, 설계 확정 | ✅ 완료 | 2026-10-16, 설계 8장 |
| 2 | 구현 계획 작성 | ✅ 완료 | `docs/design/plans/2026-10-16-demo-flash-sale-db.md` (Task 1~19) |
| 3 | 오프라인 구현 (계획 Task 1~14) | ✅ 완료 | 2026-10-19 |
| 4 | 실환경 생성·배포·수집 확인 (Task 15) | ✅ 완료 | 2026-10-19~20. `demo-up` 약 37분(리소스 75개, Graviton 기준) |
| 5 | 장애 재현·튜닝 (Task 16) | ✅ 완료 | 2026-10-22. 튜닝 값·소요 시간 실측은 [설계 3.4](../../design/specs/2026-10-15-demo-flash-sale-db-design.md#34-리허설-실측과-튜닝-값-2026-10-2022). Graviton 전체 리허설은 Task 19 |
| **공통 기반** | | | ②·3단계에서 재사용 |
| B1 | `cd.yml` 수동 실행(`workflow_dispatch`) | ✅ 완료 | `demo-up`이 호출해 배포까지 성공 |
| B2 | 팀 권한 스택 (IAM 그룹 + EKS 관리자 Role + Datadog AWS 연동 Role) | ✅ 완료 | `infra/terraform/team` apply 완료(IAM 3개). Datadog AWS 연동 Role은 계정에 기존 연동이 있어 만들지 않음 |
| B3 | Unified Service Tagging + 에러 로그 보강 | ✅ 완료 | APM `version`=커밋 sha, RUM `env:demo` 확인 |
| B4 | 트래픽 생성기 (k6 API + k6 browser), 평시/급증 프로필 | ✅ 완료 | k6 browser RUM 세션·Replay·프로파일링 수집 확인(2026-10-20). 로그인은 API 호출 + 토큰 주입 |
| B5 | Slack 연동 | ✅ 완료 | Slack 연동 완료(2026-10-22). 대처는 `demo-control.sh`로 수동 진행 |
| **시나리오 ① 전용** | | | |
| F1 | RDS db.t4g.small(2026-10-21 t3에서 전환) + 파라미터 그룹 + DBM 준비 SQL + Agent DBM cluster check | ✅ 완료 | Agent `postgres` 체크 `[OK]`, `ringdog.db.blocking_sessions` 수집 |
| F2 | Datadog AWS Integration (RDS·ALB·MSK) | ✅ 완료 | 계정에 이미 있는 연동 사용 |
| F3 | 인기상품 API·위젯 + checkout 재고 차감 트랜잭션 + 플래그(backend-api 소유) | ✅ 완료 | 장애 중 동작 확인(2026-10-20). checkout이 배치와 같은 순서로 상품을 잠그도록 수정(교착 방지), backend-api 커넥션 풀 Pod당 10. 위젯 표시 규칙: 설계 4.7 |
| F4 | 대량 시드 SQL (cd가 자동 실행, 수동은 `demo-control seed`) | ✅ 완료 | x86 50만 기준 약 76초 → Graviton 대응으로 주문 100만·`order_items` 약 300만 행(2026-10-21). 재실행 시 건너뜀 |
| F5 | HPA + metrics-server + EKS 노드 3대 고정·전 Pod requests/limits, 세일가 반영 배치 Job `inventory-batch` (장애 모드: 트랜잭션 1개·마지막에 커밋 / 안전 모드: 50개씩 커밋, 진행 로그, 서비스 태그) | ✅ 완료 | HPA 1→4, 장애 배치 약 30분 실행(1,200개 × 1.5초), 안전 모드 약 17초에 1,200/1,200 확인. 설계 4.1.1·4.6 |
| F6 | `demo-control.yml` (inject / mitigate / fix-index / reset + seed / start / spike / stop), `scripts/demo-up.sh`·`demo-down.sh` | ✅ 완료 | `demo-up`·`demo-down`·`inject`·`mitigate`(widget·session)·`fix-index`·`reset` 확인. reset 원복(세일가·인덱스·시연 PR)과 세션 종료 범위(manual-check 블로커는 안 끊김) 검증 완료(2026-10-21). 급증 프로필은 위젯 호출 35%·주문 내역 10% |
| F7 | 모니터: Composite(사람 알림), 인기상품 API 지연 지속, DB 블로킹 세션 지속 | 🔄 진행 중 | 5개 생성(MCP, draft 상태 — publish 필요), 정의는 [`datadog/monitors`](../../../datadog/README.md). 남은 것: publish, Composite에 Bits AI SRE 켜기(UI) |
| F8 | 자동 대처 Workflow (Slack 승인) | ✅ 완료 | 정의 파일 + 반영 도구 `scripts/datadog-apply.sh`(개발)·Actions `datadog-apply`(공유). 2026-12-04 `demo-arin` 실환경 검증(모니터 Alert → 승인 → 대처 → 회복 보고), 2026-12-15 공유 repo 확장. [datadog-workflow.md](./datadog-workflow.md). 버튼이 안 오면 수동 대처(`demo-control`) |
| F9 | 데모 대시보드 | ✅ 완료 | `[RingDog demo] 01 타임세일 DB 병목` (2026-10-22), 정의 `datadog/dashboards/demo-flash-sale-db.json` |
| F10 | MCP 근본 수정 시연 리허설 | ⬜ 대기 | |
| R | 전체 리허설 (타이밍·장애 강도 조정) | ⬜ 대기 | RDS CPU 크레딧 영향 확인 |

상태 표기: ⬜ 대기 / 🔄 진행 중 / ✅ 완료 / ✅ 코드 (코드·문서 작성 완료, 실환경 검증 대기) / ⚠️ 이슈

## 3. 데모 대본 (약 31분)

시연 단계별 상세(사용 제품, 화면, 대처 방법, 트리거 설계, 배치·위젯 동작)는 [설계 3장·4.1.1·4.4~4.7](../../design/specs/2026-10-15-demo-flash-sale-db-design.md#3-시연-진행-약-31분)을 따릅니다.
원인을 **하나씩 끝까지 해결**합니다. 1차에서 위젯 OFF → MCP 인덱스 PR → 인덱스 적용 + 위젯 ON으로 원인 ①을 끝냈는데도 결제가 실패하는 장면이 이 시나리오의 핵심입니다.

### 시연자가 하는 일 5가지

| # | 할 일 | 방법 |
|---|---|---|
| 1 | 환경 올리기 (시연 전 미리, 시연 시간에 포함 안 함) | Actions **env** (`up`, `env_id`) — terraform apply → cd(대량 시드·평시 트래픽 포함) → 확인까지 약 40분. 쇼핑몰 주소는 실행 화면 Summary. (CLI: `bash scripts/demo-up.sh <env_id>`) |
| 2 | 장애 주입 | Actions **demo-control** (`env_id`, action `inject`). (CLI: `bash scripts/demo-control.sh <env_id> inject`) |
| 3 | 1차 대처 + 원인 ① 근본 수정 | 알람·Bits AI 조사 확인 → Slack 승인 **`위젯 OFF`** → Claude Code로 인덱스 PR → Slack 승인 **`인덱스 적용 후 위젯 ON`**. 버튼이 안 오면 demo-control `mitigate widget` → `fix-index` |
| 4 | 2차 대처 | Slack 승인 **`블로킹 세션 종료`**. 버튼이 안 오면 demo-control `mitigate session` |
| 5 | 시연 후 (시연 시간에 포함 안 함) | 이어서 쓰면 demo-control `reset` / 끝내면 Actions **env** (`down`) |

| 시간 | 단계 | 시연자 행동 | 멘트 포인트 |
|---|---|---|---|
| 0:00 | 평시 | 서비스 맵·RUM·데모 대시보드 | "세일 직전, 정상 상태입니다" |
| 3:00 | 장애 주입 | `demo-control.sh <id> inject` (세일가 반영 배치는 3분 뒤 자동 시작) | "20시, 타임세일이 시작됩니다" (배치는 아직 언급하지 않음) |
| 4:00 | 탐지 + AI 1차 조사 | Slack 알림 (Composite) → Bits AI SRE 결과 | "사용자 체감과 서버 양쪽에서 확인될 때만 알립니다. AI가 먼저 방향을 잡아 줍니다" |
| 6:00 | 첫 번째 원인 | DBM Top Query → Explain Plan, Bits Chat Q1 | "인기상품 쿼리가 DB CPU를 다 쓰고 있습니다" |
| 9:00 | 1차 대처 (완화) | Slack "인기상품 API 지연 지속" 승인 요청(현재 RDS CPU·p95 표시) → `위젯 OFF` (수동: `mitigate widget`) → 3분 뒤 Slack 보고 | "롤백이 아닙니다. 같은 버전 그대로 기능 스위치만 끕니다. DB CPU가 내려갑니다" |
| 11:00 | 원인 ① 근본 수정 | Claude Code + MCP 프롬프트 → 인덱스 마이그레이션 PR (브랜치 이름은 `demo/fix-index-<env_id>-...`. `reset`은 자기 env_id 접두어의 PR만 닫음) | "DBM의 Explain Plan을 근거로 AI가 인덱스 수정안을 만듭니다" |
| 14:00 | 수정 적용 | Slack 두 번째 승인 `인덱스 적용 후 위젯 ON` (수동: `fix-index`) | "같은 인덱스를 적용하고 위젯을 다시 켰습니다. Index Scan으로 바뀌었고 DB도 안정적입니다. 이제 해결됐을까요?" |
| 16:00 | 그런데 결제는 여전히 실패 | RUM frustration 세션 → Replay | "인기상품은 빨리 뜨는데, 고객은 아직도 결제 버튼을 누르고 있습니다" |
| 18:00 | 서비스 지연 | checkout 트레이스 + 연결 로그 | "DB에서 계산하는 게 아니라 기다리고 있습니다" |
| 21:00 | 두 번째 원인 (4분) | DBM Blocking 트리 → 블로커 세션(`inventory-batch`, `idle in transaction`) → Kubernetes Explorer의 배치 Job → 배치 로그 → checkout 그래프의 이벤트 오버레이, Bits Chat Q2 | "범인은 세일가를 반영하는 운영 배치였습니다. 커밋을 마지막에 한 번만 해서, 고객이 사려는 상품을 계속 잠그고 있었습니다. 인덱스로는 해결되지 않는 문제입니다" |
| 25:00 | 인프라 확인 | 3:00~9:00 구간 Pod 수·커넥션·RDS CPU·크레딧 | "서버를 늘렸는데 응답 시간은 그대로였습니다. 병목은 DB입니다" |
| 27:00 | 2차 대처 (3분) | Slack "DB 블로킹 세션 지속" 승인 요청(11분 무렵 도착, 30분 대기) → `블로킹 세션 종료` (수동: `mitigate session`) → 배치 안전 모드 자동 재실행 → 배치 로그 "1,200/1,200 완료" | "세션을 끊으면 진행 중이던 세일가 반영은 롤백됩니다. 그래서 50개씩 커밋하는 안전 모드로 바로 다시 돌립니다. 결제도 회복되고 세일가도 반영됐습니다" |
| 30:00 | 정리 | (선택) MCP 포스트모템 초안 | "재발 방지: 인덱스·캐시(①), 배치 시간대 분리·작은 단위 커밋·`lock_timeout`(②)" |

## 4. 데모 전 체크리스트

### 최초 1회 (repo 관리자)
- [ ] [setup 가이드](../../README.md#시작하기-순서대로)의 bootstrap·team 스택·GitHub Secrets·Datadog 설정
- [ ] Datadog 설정: Slack 연동, 모니터·대시보드·Workflow 반영(공유: Actions `datadog-apply`, [`datadog/README.md`](../../../datadog/README.md)), Datadog GitHub App 설치, Bits AI SRE ([`datadog-setup.md`](./datadog-setup.md))

### 환경 올리기 (환경이 없을 때)
- [ ] Actions **env** (`up`, `env_id`) → Summary에 쇼핑몰 주소 (대량 시드·평시 트래픽까지 자동). CLI는 `bash scripts/demo-up.sh <env_id>` → 마지막 줄 `준비 완료: http://<ALB>`
- [ ] DBM 수집 확인: Datadog DBM에 RingDog DB 호스트와 쿼리 샘플 표시

### 당일 (30분 전)
- [ ] 내 env_id의 환경이 떠 있는지 Actions **env** (`list`)로 확인 (동시 최대 4개)
- [ ] 직전 시연 흔적이 있으면 `demo-control.sh <id> reset` (인덱스 없음, 위젯 OFF, 배치 Job 없음, 시연 PR 닫힘)
- [ ] 평시 트래픽 확인만: APM 요청량, RUM 세션, DBM 쿼리 수신 (demo-up이 켜 둠)
- [ ] 모니터 상태 OK, 열린 알람 없음. 승인 버튼을 누를 Slack 계정이 Datadog 계정과 연결됐는지
- [ ] ⚠️ **시연 중에는 cd.yml을 다시 실행하지 않기** (main push로는 안 돌지만 수동 실행·demo-up 재실행도 마찬가지) — Helm을 기본값으로 다시 배포해 위젯 플래그·트래픽 설정이 초기화됨
- [ ] Datadog 탭(대시보드 `env` 변수를 `demo-<id>`로, RUM·APM·DBM·Infra·Bits AI), Slack, Claude Code 미리 열기

## 5. 리셋 절차
1. demo-control `reset` (배치 정리, 세일가 원복, 인덱스 삭제, 위젯 OFF, 시연 PR 자동으로 닫기, 트래픽 평시)
2. 모니터 Resolve 확인
3. 환경을 더 쓰지 않으면 Actions **env** (`down`) (트래픽 끄기 → ALB 정리 → destroy → 삭제 확인, 약 20분)
4. 실행 Summary의 남은 환경 목록에서 내 환경이 사라졌는지 확인
5. `reset` 직후 Slack 승인 요청이 한 번 더 올 수 있습니다(재시작 중 잠깐 느려짐). `무시`를 누릅니다

## 6. 작업 로그
| 날짜 | 내용 |
|---|---|
| 2026-10-15 | 시나리오 설계 초안, 회의용 페이지 작성. 구축 순서를 ① 타임세일 → ② 배포 결함으로 확정, 공통 기반을 ①로 이관 |
| 2026-10-15 | 대처를 1차(위젯 OFF) / 2차(블로킹 세션 종료)로 분리, 원인별 트리거 모니터 2개, 락 주입 3분 지연·최대 30분, "스케일 아웃 함정" 설명 보강 |
| 2026-10-16 | 원인 ② 배치를 "세일가 반영 배치"로 구체화하고 7단계 발견 경로 추가(4분, 전체 약 28분), 위젯 표시 규칙, 10단계를 "원인 ① 근본 수정"으로 변경, "위젯 OFF는 롤백 아님" 멘트 추가 |
| 2026-10-16 | 2차 대처에 배치 안전 모드(50개씩 커밋) 자동 재실행 추가(세션 종료 시 세일가 반영 롤백 보완, 전체 약 29분), reset에 세일가 원복 추가, 설계에 EKS 내부 구조도(Node·Pod·Container) 추가 |
| 2026-10-16 | 설계 8장 1~4번 추천안대로 확정(RDS t3.small, ConfigMap 플래그, GitHub Actions 경유 대처, Jobs Monitoring은 같은 EKS + Spot). metrics-server 설치, 노드 3대 고정(최대 4), 전 Pod 리소스 요청값 추가 |
| 2026-10-16 | 설계 확정. 구축·시연은 1인 진행, 모든 구현 완료 후 팀원에게 공유 예정 |
| 2026-10-16 | 운영 흐름을 시연자 조작 5가지로 묶음(demo-up / inject / 1차+근본 수정 / 2차 / reset·demo-down). 원인 ① 근본 수정(인덱스 적용 + 위젯 ON)을 2차 대처 앞으로 이동(전체 약 31분), 배치 상품당 1.5초(약 30분), cd가 대량 시드·평시 트래픽까지 실행 |
| 2026-10-19 | 오프라인 구현(Task 1~14) 완료. 실환경 첫 생성: MSK 3.8.x로 변경(AWS가 3.6.0 거부), RDS `track_io_timing` 반영 방식 수정, GitHub 기본 브랜치 main으로 변경, k6 setup의 ALB DNS 대기·브라우저 선택자 수정. DBM 수집·대량 시드·reset 2회 확인 |
| 2026-10-20 | k6 browser RUM 0건 원인 수정: RUM 초기화가 화면을 그린 뒤 실행돼 첫 페이지 뷰가 버려지고, 클라이언트 라우팅 전까지 SDK가 시작되지 않음(실사용자도 첫 뷰 유실). 초기화를 렌더 중으로 옮김. `inject` 중 결제 버튼 Rage Click 확인, RUM 브라우저 프로파일링 활성화(`profilingSampleRate` + `Document-Policy: js-profiling`) |
| 2026-10-20 | 장애 강도 튜닝(Task 16 Step 1~3): 급증 때 매 반복 부르던 인기상품·주문 내역이 DB를 100%로 만들어 위젯을 꺼도 CPU가 안 내려감(주문 내역도 인덱스 없이 전체 스캔) → 급증 프로필 위젯 50%·주문 내역 10%. checkout과 배치가 반대 순서로 상품을 잠가 교착(40P01)으로 배치가 13초 만에 죽던 버그 수정. lock 대기 결제가 커넥션 풀을 막아 상품 목록이 느려져 backend-api 풀을 Pod당 10으로 |
| 2026-10-20 | 전체 시연 리허설 1회 성공(Task 16 Step 4~5): 위젯 ON RDS CPU 약 85% → 위젯 OFF 24%, 인덱스 생성 15초(배치 실행 중), 인기상품 7.2초 → 136ms, 그래도 결제 약 98% 실패, 27분에 배치 875/1,200 진행 중, 세션 종료 54초 후 결제 회복·세일가 1,200개 반영. 주의: 인기상품 p95 1.87초로 1차 트리거 기준(2초)에 못 미침 → 기준을 1초로 낮춤(2026-10-21), `orders`는 새 인덱스가 있어도 Seq Scan(원인 미확인) |
| 2026-10-20 | 인기상품 위젯 UI: 고정 높이(h-56) 때문에 생기던 세로 스크롤 제거(높이는 내용에 맞추고 스켈레톤도 같은 구조), 가로 스크롤바 대신 [<] [>] 버튼으로 넘기기. 코드만 반영, 실서버 확인은 다음 배포 때 |
| 2026-10-22 | 프론트 쇼핑몰형 개편 실서버 확인 완료(사용자 화면 승인). 확인 중 요청으로 카테고리를 태그 기준(`#동물`)으로 바꾸고 탈것 삭제, 신상품 페이지(`/new`, #41~#60) 추가, 할인 없는 상품 카드의 [장바구니] 줄 맞춤. k6 browser 선택자 에러 0건, RUM `장바구니`·`결제하기` 액션 수신, `inject` 중 결제하기 Rage Click 8건·인기상품 p95 0.6~2.1초(평시 수십 ms). Dead Click은 개편 전부터 있던 장바구니 화면의 이름 없는 요소(k6, 개편 전 약 250건) 외에 새 화면 요소 원인 없음 |
| 2026-10-22 | Task 16 마무리(Step 8): 튜닝 값과 소요 시간 실측을 설계 3.4에 정리. 시연 시간(약 31분)은 `inject`부터 2차 대처까지이고, `demo-up`(약 37분)·사전 준비·`reset`은 시연 전후 작업으로 따로 적음. `inject` Actions 실행이 약 2분이라 대본의 1분보다 김 |
