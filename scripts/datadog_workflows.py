#!/usr/bin/env python3
"""시나리오 ① 자동 대처 Datadog Workflow 반영 도구 (개발 repo 전용).

정의 파일: datadog/workflows/*.json (비밀 값은 <...> 자리표시)
실행: bash scripts/datadog-workflows.sh {apply|check|delete}
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

PLACEHOLDERS = ("SLACK_TEAM_ID", "SLACK_CHANNEL", "GITHUB_REPO", "WORKFLOW_ENVS")

WORKFLOWS = [
    {"file": "mitigate-widget.json", "handle": "ringdog-mitigate-widget",
     "monitor": "[RingDog demo {{env.name}}] 인기상품 API 지연 지속"},
    {"file": "mitigate-session.json", "handle": "ringdog-mitigate-session",
     "monitor": "[RingDog demo {{env.name}}] DB 블로킹 세션 지속"},
    # 시나리오 ② 예비 롤백: 모니터에 연결하지 않는다(monitor None) — Bits 승인 요청과 겹치지 않게, 화면/API 수동 실행만
    {"file": "rollback-backend-api.json", "handle": "ringdog-rollback-backend-api", "monitor": None},
]

ENV_ID_RE = re.compile(r"^[a-z][a-z0-9]{1,11}$")
PLACEHOLDER_RE = re.compile(r"<([A-Z_]+)>")
WHOLE_TEMPLATE_RE = re.compile(r"^\{\{ [A-Za-z0-9_.]+ \}\}$")
SECRET_PATTERNS = [
    ("Slack 토큰", re.compile(r"xoxb-")),
    ("GitHub 토큰", re.compile(r"ghp_|github_pat_")),
    ("12자리 숫자(계정/org ID 의심)", re.compile(r"\b\d{12}\b")),
    ("Slack ID(워크스페이스·채널·사용자) 의심", re.compile(r"\b[TCUW]0[A-Z0-9]{7,}\b")),
    ("이메일 주소", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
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


# ---------------------------------------------------------------- Datadog API

class ApiError(Exception):
    def __init__(self, status, path, body):
        super().__init__("Datadog API %s 응답 %s: %s" % (path, status, body))
        self.status = status
        self.path = path


def _urllib_transport(method, url, headers, body):
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class DatadogClient:
    def __init__(self, site, api_key, app_key, transport=None):
        self.base = "https://api." + site
        self.headers = {"DD-API-KEY": api_key, "DD-APPLICATION-KEY": app_key,
                        "Content-Type": "application/json", "Accept": "application/json"}
        self.transport = transport or _urllib_transport

    def request(self, method, path, body=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        status, raw = self.transport(method, self.base + path, dict(self.headers), data)
        text = raw.decode("utf-8", "replace") if raw else ""
        if not 200 <= status < 300:
            raise ApiError(status, path, text[:1500])
        return json.loads(text) if text.strip() else {}


def list_workflows(c):
    return c.request("GET", "/api/v2/workflows").get("data", [])


def find_monitor(c, name):
    found = c.request("GET", "/api/v1/monitor?name=" + urllib.parse.quote_plus(name))
    exact = [m for m in found if m.get("name") == name]
    if len(exact) != 1:
        raise ValueError("이름이 정확히 같은 모니터가 %d개입니다 (1개여야 함): %s" % (len(exact), name))
    return exact[0]


def _rendered(values, defs_dir):
    envs = parse_envs(values.get("WORKFLOW_ENVS", ""))
    vals = dict(values, WORKFLOW_ENVS=",".join(envs))
    out = []
    for wf in WORKFLOWS:
        path = os.path.join(defs_dir, wf["file"])
        defn = load_definition(path)
        with open(path, encoding="utf-8") as f:
            problems = check_definition(defn, f.read())
        if problems:
            raise ValueError("%s 정의 문제: %s" % (wf["file"], "; ".join(problems)))
        out.append((wf, render(defn, vals)))
    return envs, out


def _existing_ids(c, names):
    by_name = {}
    for w in list_workflows(c):
        n = (w.get("attributes") or {}).get("name")
        if n in names:
            by_name.setdefault(n, []).append(w["id"])
    for n, ids in by_name.items():
        if len(ids) > 1:
            raise ValueError("이름이 같은 Workflow가 %d개입니다. 화면에서 정리한 뒤 다시 실행하세요: %s" % (len(ids), n))
    return {n: ids[0] for n, ids in by_name.items()}


def apply(c, values, defs_dir):
    envs, rendered = _rendered(values, defs_dir)
    existing = _existing_ids(c, [r["name"] for _, r in rendered])
    # 읽기(중복 검사)를 모두 끝낸 뒤에 쓴다: 모니터가 중복이면 Workflow도 바꾸지 않는다
    monitors = [(wf, find_monitor(c, wf["monitor"])) for wf, _ in rendered if wf["monitor"]]
    lines = []
    for _, attrs in rendered:
        wid = existing.get(attrs["name"])
        if wid:
            c.request("PATCH", "/api/v2/workflows/" + wid,
                      {"data": {"type": "workflows", "id": wid, "attributes": attrs}})
            lines.append("Workflow 갱신: %s (%s)" % (attrs["name"], wid))
        else:
            res = c.request("POST", "/api/v2/workflows", {"data": {"type": "workflows", "attributes": attrs}})
            lines.append("Workflow 생성: %s (%s)" % (attrs["name"], (res.get("data") or {}).get("id")))
    for wf, attrs in rendered:
        if not wf["monitor"]:
            lines.append("모니터 연결 없음(수동 실행): %s" % attrs["name"])
    for wf, m in monitors:
        msg = upsert_trigger_line(m.get("message", ""), build_trigger_line(wf["handle"], envs))
        c.request("PUT", "/api/v1/monitor/%s" % m["id"], {"message": msg})
        lines.append("모니터 연결: %s (%s) → @workflow-%s, 허용 환경 %s"
                     % (m["name"], m["id"], wf["handle"], ", ".join("demo-" + e for e in envs)))
    return lines


def delete(c, values, defs_dir):
    _, rendered = _rendered(values, defs_dir)
    lines = []
    for wf, _ in rendered:
        if not wf["monitor"]:
            continue
        m = find_monitor(c, wf["monitor"])
        msg = m.get("message", "")
        if msg != remove_trigger_lines(msg):
            c.request("PUT", "/api/v1/monitor/%s" % m["id"], {"message": remove_trigger_lines(msg)})
            lines.append("모니터 연결 해제: %s (%s)" % (m["name"], m["id"]))
    existing = _existing_ids(c, [r["name"] for _, r in rendered])
    for _, attrs in rendered:
        wid = existing.get(attrs["name"])
        if wid:
            c.request("DELETE", "/api/v2/workflows/" + wid)
            lines.append("Workflow 삭제: %s (%s)" % (attrs["name"], wid))
    return lines


REQUIRED_ENV = ("DD_API_KEY", "DD_APP_KEY", "SLACK_TEAM_ID", "SLACK_CHANNEL", "WORKFLOW_ENVS")
DEFS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "datadog", "workflows")


def main(argv, environ=None, transport=None):
    environ = os.environ if environ is None else environ
    cmd = argv[0] if argv else ""
    if cmd == "check":
        bad = 0
        for wf in WORKFLOWS:
            path = os.path.join(DEFS_DIR, wf["file"])
            with open(path, encoding="utf-8") as f:
                problems = check_definition(load_definition(path), f.read())
            print("%s: %s" % (wf["file"], "통과" if not problems else "; ".join(problems)))
            bad += len(problems)
        return 1 if bad else 0
    if cmd not in ("apply", "delete"):
        print("사용법: datadog-workflows.sh {apply|check|delete}", file=sys.stderr)
        return 2
    missing = [k for k in REQUIRED_ENV if not environ.get(k)]
    if missing:
        print("필요한 환경변수가 없습니다: " + ", ".join(missing)
              + "\n(~/.ringdog-workflows.env 를 source 했는지 확인하세요)", file=sys.stderr)
        return 2
    values = {k: environ[k] for k in PLACEHOLDERS if environ.get(k)}
    values.setdefault("GITHUB_REPO", "arin-kr/ringdog")
    c = DatadogClient(environ.get("DD_SITE") or "datadoghq.com", environ["DD_API_KEY"], environ["DD_APP_KEY"], transport)
    try:
        lines = (apply if cmd == "apply" else delete)(c, values, DEFS_DIR)
    except (ValueError, ApiError) as e:
        print("실패: %s" % e, file=sys.stderr)
        return 1
    for ln in lines:
        print(ln)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
