#!/usr/bin/env python3
"""시나리오 ① 자동 대처 Datadog Workflow 반영 도구 (개발 repo 전용).

정의 파일: datadog/workflows/*.json (비밀 값은 <...> 자리표시)
실행: bash scripts/datadog-workflows.sh {apply|check|delete}
"""
import json
import re

PLACEHOLDERS = ("SLACK_TEAM_ID", "SLACK_CHANNEL", "GITHUB_CONNECTION_ID", "GITHUB_REPO", "WORKFLOW_ENVS")

WORKFLOWS = [
    {"file": "mitigate-widget.json", "handle": "ringdog-mitigate-widget",
     "monitor": "[RingDog demo {{env.name}}] 인기상품 API 지연 지속"},
    {"file": "mitigate-session.json", "handle": "ringdog-mitigate-session",
     "monitor": "[RingDog demo {{env.name}}] DB 블로킹 세션 지속"},
]

ENV_ID_RE = re.compile(r"^[a-z][a-z0-9]{1,11}$")
PLACEHOLDER_RE = re.compile(r"<([A-Z_]+)>")
SECRET_PATTERNS = [
    ("Slack 토큰", re.compile(r"xoxb-")),
    ("GitHub 토큰", re.compile(r"ghp_|github_pat_")),
    ("12자리 숫자(계정/org ID 의심)", re.compile(r"\b\d{12}\b")),
    ("UUID(Connection ID 의심)", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")),
]


def parse_envs(raw):
    """WORKFLOW_ENVS(쉼표 구분 env_id)를 검사해 목록으로 돌려준다."""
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
    names = [s.get("name") for s in defn.get("spec", {}).get("steps", [])]
    if len(names) != len(set(names)):
        problems.append("단계 이름이 중복됩니다")
    known = set(names)
    for src, dst in _step_refs(defn):
        if dst not in known:
            problems.append("%s 가 없는 단계 '%s'를 가리킵니다" % (src, dst))
    for label, pat in SECRET_PATTERNS:
        if pat.search(raw_text):
            problems.append("비밀 값 의심: %s" % label)
    for ph in set(PLACEHOLDER_RE.findall(raw_text)):
        if ph not in PLACEHOLDERS:
            problems.append("알 수 없는 자리표시 <%s>" % ph)
    return problems


TRIGGER_LINE_PREFIX = '{{#is_alert}}{{#is_exact_match "env.name" '
TRIGGER_LINE_MARK = "@workflow-ringdog-mitigate-"


def build_trigger_line(handle, env_ids):
    """허용 환경의 Alert일 때만 Workflow를 부르는 모니터 메시지 한 줄."""
    envs = " ".join('"demo-%s"' % i for i in env_ids)
    return (TRIGGER_LINE_PREFIX + envs + "}}@workflow-" + handle
            + '(env_name="{{env.name}}"){{/is_exact_match}}{{/is_alert}}')


def is_trigger_line(line):
    return line.startswith(TRIGGER_LINE_PREFIX) and TRIGGER_LINE_MARK in line


def remove_trigger_lines(message):
    kept = [ln for ln in message.split("\n") if not is_trigger_line(ln)]
    return "\n".join(kept).rstrip("\n")


def upsert_trigger_line(message, line):
    body = remove_trigger_lines(message)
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
