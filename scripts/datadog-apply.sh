#!/usr/bin/env bash
# RingDog Datadog 반영 (모니터·Composite·대시보드·Workflow). 프로필(dev/share)별로 자기 것만 다룬다.
#   개발(WSL):  set -a; source ~/.ringdog-datadog.dev.env; set +a
#               bash scripts/datadog-apply.sh check --live   # 겹침 검사 + 쿼리 검증
#               bash scripts/datadog-apply.sh adopt          # 첫 전환 때 한 번: 기존 모니터에 태그만
#               bash scripts/datadog-apply.sh apply
#   공유 repo:  GitHub Actions → datadog-apply (Secrets·Variables 사용)
#   bash scripts/datadog-apply.sh check                       # 정의 파일 검사 (키 불필요)
#   bash scripts/datadog-apply.sh delete [--yes]              # 자기 프로필 것만 삭제 (dev는 --yes)
set -euo pipefail
# Zscaler TLS 가로채기: WSL에 받아 둔 CA 번들이 있으면 Python이 쓰게 한다
if [ -z "${SSL_CERT_FILE:-}" ] && [ -f "$HOME/certs/ca-bundle.pem" ]; then
  export SSL_CERT_FILE="$HOME/certs/ca-bundle.pem"
fi
exec python3 "$(dirname "${BASH_SOURCE[0]}")/datadog_apply.py" "$@"
