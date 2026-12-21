#!/usr/bin/env bash
# Bits 롤백(Kubernetes 액션 + Private Action Runner) 스위치 검사. 사용: bash deploy/helm/datadog-agent/tests/bits-actions-test.sh
# 스위치(repo 변수 BITS_ACTIONS_ENABLED=true)가 꺼져 있으면 Agent 설정은 지금과 같아야 한다 (공유 repo 영향 없음).
set -euo pipefail
cd "$(dirname "$0")/../../../.."
fail() { echo "FAIL: $*"; exit 1; }

f=deploy/helm/datadog-agent/bits-actions-values.yaml
[ -f "$f" ] || fail "bits values missing"
[ "$(grep -c '"com\.datadoghq\.' "$f")" = 1 ] || fail "allowlist must hold exactly one action"
grep -q '"com.datadoghq.kubernetes.apps.rollbackDeployment"' "$f" || fail "rollbackDeployment allowed"
grep -q 'apiKeyOnlyEnrollment: true' "$f" || fail "ownerless runner (API key only enrollment)"
grep -q '\*' "$f" && fail "no wildcard actions"
grep -q 'bits-actions-values.yaml' .github/workflows/cd.yml || fail "cd.yml wires bits values"
grep -q "vars.BITS_ACTIONS_ENABLED == 'true'" .github/workflows/cd.yml || fail "switch is the repo variable"
grep -qi 'privateActionRunner\|kubernetesActions' deploy/helm/datadog-agent/values.yaml && fail "base values stay unchanged (switch off = today)"
grep -q -- "--version 3.230.0" .github/workflows/cd.yml && fail "chart still 3.230.0"
grep -q -- "--version 3.279.1" .github/workflows/cd.yml || fail "chart pinned to 3.279.1"
# Bits guardrail을 개발·공유로 나누는 Agent 전역 태그 (공유 repo 시나리오 ② 설계 5.1)
grep -qF "RINGDOG_PROFILE: \${{ github.repository == 'mzc-isv-group/ringdog-demo' && 'share' || 'dev' }}" .github/workflows/cd.yml \
  || fail "RINGDOG_PROFILE is share only in the share repo"
grep -qF 'datadog.tags={project:ringdog,env:${DD_ENV},ringdog_profile:${RINGDOG_PROFILE}}' .github/workflows/cd.yml \
  || fail "agent tags carry ringdog_profile"
echo "ALL PASS"
