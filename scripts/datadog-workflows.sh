#!/usr/bin/env bash
# 시나리오 ① 자동 대처 Workflow 반영 (개발 repo 전용). WSL에서 실행:
#   source ~/.ringdog-workflows.env && bash scripts/datadog-workflows.sh apply   # 생성·갱신 + 트리거 모니터 연결
#   bash scripts/datadog-workflows.sh check                                       # 정의 파일 검사 (키 불필요)
#   source ~/.ringdog-workflows.env && bash scripts/datadog-workflows.sh delete  # 연결 해제 + Workflow 삭제
set -euo pipefail
# Zscaler TLS 가로채기: WSL에 받아 둔 CA 번들이 있으면 Python이 쓰게 한다
if [ -z "${SSL_CERT_FILE:-}" ] && [ -f "$HOME/certs/ca-bundle.pem" ]; then
  export SSL_CERT_FILE="$HOME/certs/ca-bundle.pem"
fi
exec python3 "$(dirname "${BASH_SOURCE[0]}")/datadog_workflows.py" "$@"
