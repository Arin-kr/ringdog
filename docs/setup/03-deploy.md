# 3. 서비스 배포 (GitHub Actions)

`.github/workflows/cd.yml`이 서비스 4개(frontend, backend-api, chatbot-service, order-consumer)와
Datadog Agent를 EKS에 배포합니다. AWS 키 없이 OIDC로 로그인하며,
DB 접속 정보·Kafka 주소·OpenSearch 주소 등 환경마다 바뀌는 값은 **배포할 때마다 AWS에서 자동 조회**합니다.
배포 대상은 입력 `env_id`로 정합니다(클러스터 `ringdog-<env_id>`).

## 3-1. GitHub Secrets와 Variables (최초 1회, repo 관리자)

**이미 등록되어 있으므로 팀원은 건너뜁니다.** repo → Settings → Secrets and variables → Actions

| Secret | 값 출처 |
|---|---|
| `AWS_ROLE_ARN` | team 스택 output `github_deploy_role_arns`에서 **이 repo용** Role ([2-2](./02-infra.md#2-2-team-스택-계정당-최초-1회-repo-관리자)). repo마다 값이 다름 |
| `AWS_INFRA_ROLE_ARN` | team 스택 output `github_infra_role_arns`에서 **이 repo용** Role. Actions `env`(환경 올리기·내리기)가 씀 |
| `DD_API_KEY` | Datadog → Organization Settings → API Keys |
| `DD_APP_KEY` | Datadog → Organization Settings → Application Keys. 공유 repo는 **`mzc_tech` 계정 소유 키**(자동 대처 Workflow가 이 계정 권한으로 실행됨) |
| `DD_RUM_APPLICATION_ID` | Datadog → Digital Experience → Manage Applications에서 만든 **브라우저** RUM 애플리케이션 ([4. Datadog 설정](./04-datadog.md#4-2-rum-애플리케이션-최초-1회-repo-관리자)) |
| `DD_RUM_CLIENT_TOKEN` | 같은 RUM 애플리케이션의 Client Token |
| `SLACK_WEBHOOK_URL` (선택) | 일일 환경 리포트(`env-report.yml`)를 Slack으로 받을 때만. 없으면 job summary에 남김 |

공유 repo만 **Variables** 탭에 아래 값을 둡니다(Actions `datadog-apply`가 읽음). 값 자체는 문서·커밋에 남기지 않습니다.

| Variable | 값 |
|---|---|
| `NAME_PREFIX` | `RingDog share` |
| `HANDLE_PREFIX` | `ringdog-share` |
| `ENV_EXCLUDE` | 개발 repo가 쓰는 env_id 목록(쉼표 구분). 개발 쪽 `ENV_INCLUDE`와 같게 유지 |
| `SLACK_MENTION` | `#mzc_kisv_datadog_dev`의 Datadog 알림 대상 (`@slack-<계정>-<채널>`) |
| `SLACK_TEAM_ID` | `[mzc]_internal ws` 워크스페이스 ID |
| `SLACK_CHANNEL` | `#mzc_kisv_datadog_dev` |
| `DD_SITE` (선택) | 기본 `datadoghq.com` |

## 3-2. 배포 실행

보통은 직접 실행하지 않습니다. Actions **env**(`up`) 또는 `bash scripts/demo-up.sh <env_id>`가 terraform apply 후 `cd`를 `env_id`로 실행하고 끝까지 지켜봅니다.
`cd.yml`은 `workflow_dispatch`만 지원하며 main push로는 실행되지 않습니다.

수동으로 다시 배포하려면 GitHub → Actions → **cd** → **Run workflow** (브랜치: `main`)에서 **`env_id`를 입력**하고 실행합니다(실행 이름은 `cd <env_id>`).
같은 `env_id`의 실행은 동시에 하나만 돌고, 다른 `env_id`끼리는 병렬로 돕니다.

GitHub Actions의 `cd` 실행에서 진행 상황을 확인합니다. 약 15분 걸리며 아래 순서로 실행됩니다.
1. 이미지 4개 빌드 → 공용 ECR(`ringdog-<service>`)에 push (태그는 커밋 sha, 이미 있으면 빌드 생략)
2. Datadog Agent 설치 (`DD_API_KEY`가 있을 때)
3. DB 마이그레이션 + 시드 (상품 60개)
4. AWS Load Balancer Controller 설치 → 앱 Helm 배포 → ALB 생성
5. Datadog 배포 이벤트 전송 → 스모크 테스트

## 3-3. 배포 확인

```bash
kubectl get pods -n ringdog          # 앱 4개 + datadog-agent 모두 Running
kubectl get ingress ringdog -n ringdog -o jsonpath='{.status.loadBalancer.ingress[0].hostname}'
```

출력된 ALB 주소로 접속합니다. (ALB DNS가 퍼지는 데 2~3분 걸릴 수 있음)
- `http://<ALB 주소>/` — 쇼핑몰 화면
- `http://<ALB 주소>/api/products?limit=1` — 상품 API 응답

간단한 동작 확인: 회원가입 → 로그인 → 상품을 장바구니에 담기 → 주문 → 주문 내역에서 상태가 `PENDING` → `PAID`로 바뀌면 정상입니다.
(회원가입 응답에는 토큰이 없으므로 가입 후 로그인을 해야 합니다)

## 트러블슈팅

| 증상 | 원인 / 해결 |
|---|---|
| `Configure AWS credentials` 단계 실패 | 환경이 없거나(`demo-up` 전) `AWS_ROLE_ARN`이 이 repo용이 아님. OIDC는 `main` 브랜치에서만 허용됨 |
| `x509: certificate signed by unknown authority` (Ingress 적용 중) | ALB Controller 시작 직후 일시적 오류. 워크플로가 자동으로 최대 5회 재시도 |
| ALB 주소로 접속 불가 | DNS 전파 대기 (2~3분). `kubectl get ingress -n ringdog`에 ADDRESS가 있는지 확인 |
| GitHub에서 Re-run 불가 | 30일이 지난 실행은 re-run이 안 됨. Run workflow로 새로 실행 |

다음 단계: [4. Datadog 설정](./04-datadog.md)
