#!/usr/bin/env python3
"""Datadog Workflow 정의 검사·렌더·모니터 트리거 줄 (프로필별 handle 앞머리).

정의 파일: datadog/workflows/*.json (이름·handle·비밀 값은 <...> 자리표시)
반영은 scripts/datadog_apply.py 가 한다 (bash scripts/datadog-apply.sh).
"""
import json
import re

PLACEHOLDERS = ("SLACK_TEAM_ID", "SLACK_CHANNEL", "GITHUB_REPO", "WORKFLOW_ENVS", "HANDLE_PREFIX")

# handle = <HANDLE_PREFIX>-<suffix>. monitor_def = 트리거 모니터 정의 파일 이름(확장자 없음).
WORKFLOWS = [
    {"file": "mitigate-widget.json", "suffix": "mitigate-widget", "monitor_def": "trending-p95", "scenario": 1},
    {"file": "mitigate-session.json", "suffix": "mitigate-session", "monitor_def": "db-blocking-sessions",
     "scenario": 1},
    # 시나리오 ② 예비 롤백: 모니터에 연결하지 않는다 — Bits 승인 요청과 겹치지 않게, 화면/API 수동 실행만
    {"file": "rollback-backend-api.json", "suffix": "rollback-backend-api", "monitor_def": None, "scenario": 2},
]

ENV_ID_RE = re.compile(r"^[a-z][a-z0-9]{1,11}$")
PLACEHOLDER_RE = re.compile(r"<([A-Z_]+)>")
WHOLE_TEMPLATE_RE = re.compile(r"^\{\{ [A-Za-z0-9_.]+ \}\}$")
# 패턴 문자열을 이어 붙여 쓴다: 공유 repo 내보내기의 민감값 검사(scripts/export-share.sh)가 이 파일을 잡지 않게
SECRET_PATTERNS = [
    ("Slack 토큰", re.compile("xox" + "b-")),
    ("GitHub 토큰", re.compile("gh" + "p_|github" + "_pat_")),
    ("12자리 숫자(계정/org ID 의심)", re.compile(r"\b\d{12}\b")),
    ("Slack ID(워크스페이스·채널·사용자) 의심", re.compile(r"\b[TCUW]0[A-Z0-9]{7,}\b")),
    ("이메일 주소", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("UUID(Connection ID 의심)", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")),
]


def parse_envs(raw):
    """WORKFLOW_ENVS(쉼표 구분 env_id)를 검사해 목록으로 돌려준다. '*'(공유: 모든 demo-<id>)면 None."""
    if raw == "*":
        return None
    if not raw:
        raise ValueError("WORKFLOW_ENVS가 비어 있습니다 (예: arin 또는 arin,arin2)")
    ids = raw.split(",")
    for i in ids:
        if not ENV_ID_RE.match(i) or i == "demo":
            raise ValueError(
                "WORKFLOW_ENVS 값이 env_id 규칙(소문자로 시작하는 2~12자 소문자·숫자, demo 금지)에 맞지 않습니다: '%s'" % i)
    return ids


def load_definition(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _step_refs(defn):
    spec = defn.get("spec", {})
    for t in spec.get("triggers", []):
        for n in t.get("startStepNames", []):
            yield "trigger", n
    for s in spec.get("steps", []):
        for e in s.get("outboundEdges", []):
            yield s["name"], e["nextStepName"]
        for h in s.get("errorHandlers", []):
            yield s["name"], h["fallbackStepName"]


def check_definition(defn, raw_text):
    """정의 파일 문제 목록 (빈 목록 = 통과)."""
    problems = []
    # 2026-12-07 실측: description이 UTF-8 300바이트를 넘으면 400 (한글은 글자당 3바이트)
    desc_bytes = len(defn.get("description", "").encode("utf-8"))
    if desc_bytes > 300:
        problems.append("description이 %d바이트입니다 (UTF-8 300바이트 이하)" % desc_bytes)
    names = [s.get("name") for s in defn.get("spec", {}).get("steps", [])]
    if len(names) != len(set(names)):
        problems.append("단계 이름이 중복됩니다")
    known = set(names)
    for src, dst in _step_refs(defn):
        if dst not in known:
            problems.append("%s 가 없는 단계 '%s'를 가리킵니다" % (src, dst))
    inbound = {}
    for src, dst in _step_refs(defn):
        if src != "trigger":
            inbound[dst] = inbound.get(dst, 0) + 1
    for s in defn.get("spec", {}).get("steps", []):
        if inbound.get(s.get("name"), 0) >= 2 and not s.get("readinessGate"):
            problems.append("%s 는 들어오는 연결이 %d개라 readinessGate가 필요합니다"
                            % (s["name"], inbound[s["name"]]))
    # GitHub Actions 단계는 Connection이 아니라 Datadog GitHub 연동(GitHub App)으로 인증한다.
    # Connection을 붙이면 실행 시 CONNECTION_INTEGRATION_NOT_ALLOWED_BY_BUNDLE (2026-12-04 실측).
    for s in defn.get("spec", {}).get("steps", []):
        if s.get("actionId", "").startswith("com.datadoghq.github.actions.") and s.get("connectionLabel"):
            problems.append("%s 는 GitHub Actions 단계라 Connection(connectionLabel)을 붙이면 안 됩니다" % s["name"])
    # 메트릭 쿼리 안의 {tag:x-{{ ... }}} 템플릿은 치환되지 않는다 (2026-12-04 실측: 400 parse error).
    for s in defn.get("spec", {}).get("steps", []):
        for p in s.get("parameters", []):
            if p.get("name") == "queries" and isinstance(p.get("value"), list):
                for q in p["value"]:
                    text = str(q.get("query", ""))
                    if "{{" in text and not WHOLE_TEMPLATE_RE.match(text):
                        problems.append("%s 쿼리에 템플릿이 섞여 있습니다. 쿼리 전체를 템플릿 하나로 쓰세요: %s"
                                        % (s["name"], text))
    # Slack·GitHub 대상은 항상 자리표시로 둔다 (public repo)
    must = {"teamId": "<SLACK_TEAM_ID>", "channel": "<SLACK_CHANNEL>", "repository": "<GITHUB_REPO>"}
    for s in defn.get("spec", {}).get("steps", []):
        for p in s.get("parameters", []):
            if p.get("name") in must and p.get("value") != must[p["name"]]:
                problems.append("%s 의 %s 값은 %s 자리표시여야 합니다" % (s["name"], p["name"], must[p["name"]]))
    for label, pat in SECRET_PATTERNS:
        if pat.search(raw_text):
            problems.append("비밀 값 의심: %s" % label)
    for ph in set(PLACEHOLDER_RE.findall(raw_text)):
        if ph not in PLACEHOLDERS:
            problems.append("알 수 없는 자리표시 <%s>" % ph)
    return problems


TRIGGER_LINE_PREFIX = '{{#is_alert}}{{#is_exact_match "env.name" '
TRIGGER_LINE_STAR = "{{#is_alert}}@workflow-"


def handle(handle_prefix, wf):
    return "%s-%s" % (handle_prefix, wf["suffix"])


def trigger_mark(handle_prefix):
    return "@workflow-%s-mitigate-" % handle_prefix


def build_trigger_line(handle, env_ids):
    """Alert일 때 Workflow를 부르는 모니터 메시지 한 줄.
    env_ids 목록이면 그 환경일 때만, None(공유 '*')이면 모니터가 잡은 모든 환경에서."""
    call = "@workflow-" + handle + '(env_name="{{env.name}}")'
    if env_ids is None:
        return "{{#is_alert}}" + call + "{{/is_alert}}"
    envs = " ".join('"demo-%s"' % i for i in env_ids)
    return TRIGGER_LINE_PREFIX + envs + "}}" + call + "{{/is_exact_match}}{{/is_alert}}"


def is_trigger_line(line, handle_prefix):
    if not (line.startswith(TRIGGER_LINE_PREFIX) or line.startswith(TRIGGER_LINE_STAR)):
        return False
    return trigger_mark(handle_prefix) in line


def remove_trigger_lines(message, handle_prefix):
    kept = [ln for ln in message.split("\n") if not is_trigger_line(ln, handle_prefix)]
    return "\n".join(kept).rstrip("\n")


def upsert_trigger_line(message, line, handle_prefix):
    body = remove_trigger_lines(message, handle_prefix)
    return (body + "\n" + line) if body else line


def render(defn, values):
    """<NAME> 자리표시를 values로 치환한 사본. 남은 자리표시가 있으면 ValueError."""
    text = json.dumps(defn, ensure_ascii=False)
    for name in PLACEHOLDERS:
        if name in values:
            text = text.replace("<%s>" % name, json.dumps(values[name], ensure_ascii=False)[1:-1])
    left = sorted(set(PLACEHOLDER_RE.findall(text)))
    if left:
        raise ValueError("채워지지 않은 자리표시: " + ", ".join("<%s>" % x for x in left))
    return json.loads(text)
