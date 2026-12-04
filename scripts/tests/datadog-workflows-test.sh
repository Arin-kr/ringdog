#!/usr/bin/env bash
# scripts/datadog_workflows.py 테스트 (네트워크 없음). 실행 (WSL): bash scripts/tests/datadog-workflows-test.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 -m unittest -v test_datadog_workflows
