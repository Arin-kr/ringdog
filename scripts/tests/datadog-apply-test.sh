#!/usr/bin/env bash
# Datadog 반영 도구 테스트 (네트워크 없음). 실행 (WSL): bash scripts/tests/datadog-apply-test.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 -m unittest -v test_datadog_profile test_datadog_workflows test_datadog_apply
