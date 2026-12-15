#!/usr/bin/env python3
"""RingDog Datadog 반영 도구: 모니터·Composite·대시보드·Workflow를 프로필(dev/share)별로 반영한다.

같은 Datadog org를 개발 repo(dev)와 공유 repo(share)가 함께 쓴다. 각 프로필은
태그 ringdog_profile:<프로필>이 붙은 자기 모니터와, 자기 이름 앞머리의 대시보드·Workflow만 다룬다.

실행: bash scripts/datadog-apply.sh {check [--live]|adopt|apply|delete [--yes]}
  check          정의 파일 검사 (키 불필요)
  check --live   + 두 프로필 env 범위 겹침 검사 + Datadog 모니터 쿼리 검증
  adopt          기존 모니터(정의 이름과 정확히 같은 것)에 프로필 태그만 붙인다. 새로 만들지 않는다.
  apply          생성·갱신 (Workflow → 모니터(트리거 줄 포함) → Composite → 대시보드)
  delete         자기 프로필 것만 삭제. dev는 --yes 필요
프로필 환경 변수는 scripts/datadog_profile.py 참고.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import datadog_workflows as dw  # noqa: E402
from datadog_profile import load_profile, render_text, values, workflow_envs  # noqa: E402

COMPOSITE = "composite-checkout"
COMPOSITE_CHILDREN = {"RUM_CHECKOUT_SLOW_ID": "rum-checkout-slow", "APM_CHECKOUT_P95_ID": "apm-checkout-p95"}
# 순서 = 반영 순서 (Composite는 자식 다음)
MONITORS = [
    {"def": "rum-checkout-slow", "scenario": 1},
    {"def": "apm-checkout-p95", "scenario": 1},
    {"def": "trending-p95", "scenario": 1},
    {"def": "db-blocking-sessions", "scenario": 1},
    {"def": COMPOSITE, "scenario": 1},
    {"def": "checkout-error-rate", "scenario": 2},
    {"def": "watchdog-backend-api", "scenario": 2},
]
DASHBOARDS = [
    {"def": "demo-flash-sale-db", "scenario": 1},
    {"def": "rum-visitors", "scenario": 1},
    {"def": "demo-bad-deploy", "scenario": 2},
]
MONITOR_FIELDS = ("name", "type", "query", "message", "tags", "options")
MANAGED_TAG_PREFIX = "ringdog_"
KST = timezone(timedelta(hours=9))
BITS_HINT = ("다음: Composite 모니터 화면에서 Bits AI SRE 자동 조사를 켜세요 "
             "(이 도구는 그 설정을 건드리지 않습니다).")


def _active(items, p, defs_root, kind):
    """공유 프로필은 시나리오 ②를 다루지 않는다. 시나리오 ② 파일이 없으면(공유 repo로 내보낸 트리) 건너뛴다."""
    out = []
    for x in items:
        if p.name != "dev" and x["scenario"] != 1:
            continue
        name = x.get("file") or x["def"] + ".json"
        if x["scenario"] != 1 and not os.path.exists(os.path.join(defs_root, kind, name)):
            continue
        out.append(x)
    return out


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


# ---------------------------------------------------------------- 렌더

def scope_tags(p):
    tags = ["ringdog_env_include:%s" % i for i in p.include]
    return tags + ["ringdog_env_exclude:%s" % i for i in p.exclude]


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def render_monitor(defs_root, p, d):
    """정의 파일을 프로필 값으로 채운 모니터. Composite 자식 ID 자리표시는 남긴다."""
    raw = _read(os.path.join(defs_root, "monitors", d + ".json"))
    m = json.loads(render_text(raw, values(p), keep=COMPOSITE_CHILDREN))
    m["tags"] = list(m.get("tags", [])) + scope_tags(p)
    return m


def rendered_monitors(defs_root, p):
    return [(x["def"], render_monitor(defs_root, p, x["def"])) for x in _active(MONITORS, p, defs_root, "monitors")]


def rendered_dashboards(defs_root, p):
    out = []
    for x in _active(DASHBOARDS, p, defs_root, "dashboards"):
        raw = _read(os.path.join(defs_root, "dashboards", x["def"] + ".json"))
        out.append((x["def"], json.loads(render_text(raw, values(p)))))
    return out


def rendered_workflows(defs_root, p):
    out = []
    for wf in _active(dw.WORKFLOWS, p, defs_root, "workflows"):
        path = os.path.join(defs_root, "workflows", wf["file"])
        raw = _read(path)
        defn = json.loads(raw)
        problems = dw.check_definition(defn, raw)
        if problems:
            raise ValueError("%s 정의 문제: %s" % (wf["file"], "; ".join(problems)))
        out.append((wf, dw.render(defn, values(p))))
    return out


def _fill_composite(m, ids):
    q = m["query"]
    for key, child in COMPOSITE_CHILDREN.items():
        q = q.replace("<%s>" % key, str(ids[child]))
    return dict(m, query=q)


# ---------------------------------------------------------------- 조회

def _def_of(m):
    for t in m.get("tags", []):
        if t.startswith("ringdog_def:"):
            return t.split(":", 1)[1]
    return None


def _monitors_with_tag(c, tag):
    return c.request("GET", "/api/v1/monitor?monitor_tags=" + urllib.parse.quote_plus(tag))


def own_monitors(c, p):
    """이 프로필 모니터를 정의 이름별로. 같은 정의가 둘 이상이면 ValueError."""
    out = {}
    for m in _monitors_with_tag(c, "ringdog_profile:" + p.name):
        d = _def_of(m)
        if d is None:
            continue
        if d in out:
            raise ValueError("ringdog_profile:%s, ringdog_def:%s 태그 모니터가 둘 이상입니다 (%s, %s). 화면에서 정리하세요."
                             % (p.name, d, out[d]["id"], m["id"]))
        out[d] = m
    return out


def prefix_problems(c, p):
    """반대쪽 프로필과 이름·handle 앞머리가 같으면 대시보드·Workflow를 서로 덮어쓰거나 지운다."""
    other = "share" if p.name == "dev" else "dev"
    problems = []
    name_head = "[%s {{env.name}}]" % p.name_prefix
    mark = dw.trigger_mark(p.handle_prefix)
    for m in _monitors_with_tag(c, "ringdog_profile:" + other):
        if str(m.get("name", "")).startswith(name_head) and "NAME_PREFIX" not in [x[0] for x in problems]:
            problems.append(("NAME_PREFIX", "NAME_PREFIX '%s'가 %s 프로필과 같습니다 (모니터 %s)" % (p.name_prefix, other, m.get("id"))))
        if mark in str(m.get("message", "")) and "HANDLE_PREFIX" not in [x[0] for x in problems]:
            problems.append(("HANDLE_PREFIX", "HANDLE_PREFIX '%s'가 %s 프로필과 같습니다 (모니터 %s)" % (p.handle_prefix, other, m.get("id"))))
    return [msg for _, msg in problems]


def overlap_problems(c, p):
    """두 프로필 env 범위가 겹치는지 + 앞머리 충돌. 개발 포함 env는 모두 공유 제외 목록에 있어야 한다."""
    problems = prefix_problems(c, p)

    def add(msg):
        if msg not in problems:
            problems.append(msg)

    if p.name == "share":
        # 태그와 상관없이 ringdog 모니터 전부를 본다: 개발 쪽 전환(adopt → apply) 전이면 demo-*를 통째로 보고 있다
        for m in _monitors_with_tag(c, "project:ringdog"):
            tags = m.get("tags", [])
            if "ringdog_profile:share" in tags:
                continue
            if not any(t.startswith("ringdog_profile:") for t in tags):
                add("프로필 태그 없는 ringdog 모니터가 있습니다 (%s: %s). 개발 쪽에서 adopt → apply를 먼저 하세요."
                    % (m.get("id"), m.get("name")))
                continue
            if "ringdog_profile:dev" not in tags:
                continue
            if "env:demo-*" in str(m.get("query", "")):
                add("개발 모니터 %s가 아직 env:demo-* 전체를 봅니다. 개발 쪽 apply를 먼저 하세요." % m.get("id"))
            for i in [t.split(":", 1)[1] for t in tags if t.startswith("ringdog_env_include:")]:
                if i not in p.exclude:
                    add("env '%s'가 개발·공유 모니터에 모두 잡힙니다 (dev 모니터 %s). 공유 쪽 ENV_EXCLUDE에 넣으세요."
                        % (i, m.get("id")))
    else:
        for m in _monitors_with_tag(c, "ringdog_profile:share"):
            exclude = [t.split(":", 1)[1] for t in m.get("tags", []) if t.startswith("ringdog_env_exclude:")]
            for i in p.include:
                if i not in exclude:
                    add("env '%s'가 개발·공유 모니터에 모두 잡힙니다 (share 모니터 %s). 공유 쪽 ENV_EXCLUDE에 먼저 넣고 "
                        "공유 쪽을 다시 반영하세요." % (i, m.get("id")))
    return problems


def _exact_ids(items, names, kind):
    found = {}
    for item_id, name in items:
        if name in names:
            found.setdefault(name, []).append(item_id)
    for name, ids in found.items():
        if len(ids) > 1:
            raise ValueError("이름이 같은 %s가 %d개입니다. 화면에서 정리한 뒤 다시 실행하세요: %s" % (kind, len(ids), name))
    return {n: ids[0] for n, ids in found.items()}


PAGE = 100


def _all_workflows(c):
    out, n = [], 0
    while True:
        page = c.request("GET", "/api/v2/workflows?page%%5Bsize%%5D=%d&page%%5Bnumber%%5D=%d" % (PAGE, n)).get("data", [])
        out += page
        if len(page) < PAGE:
            return out
        n += 1


def _all_dashboards(c):
    out, start = [], 0
    while True:
        page = c.request("GET", "/api/v1/dashboard?count=%d&start=%d" % (PAGE, start)).get("dashboards", [])
        out += page
        if len(page) < PAGE:
            return out
        start += PAGE


def _workflow_ids(c, names):
    data = _all_workflows(c)
    return _exact_ids([(w["id"], (w.get("attributes") or {}).get("name")) for w in data], names, "Workflow")


def _dashboard_ids(c, titles):
    data = _all_dashboards(c)
    return _exact_ids([(d["id"], d.get("title")) for d in data], titles, "대시보드")


# ---------------------------------------------------------------- 쓰기

def _merge_tags(existing, desired):
    """이 도구가 관리하는 ringdog_* 태그는 정의대로, 다른 사람이 붙인 태그는 남긴다."""
    out = list(desired)
    for t in existing:
        if not t.startswith(MANAGED_TAG_PREFIX) and t not in out:
            out.append(t)
    return out


# 기존 options에 있으면 정의와 충돌하거나 더는 쓰지 않는 키
DROP_OPTIONS = ("silenced",)


def _merged_options(existing, m):
    merged = dict(existing.get("options") or {})
    for k in DROP_OPTIONS:
        merged.pop(k, None)
    defined = m.get("options") or {}
    if "notify_no_data" in defined:
        merged.pop("on_missing_data", None)  # notify_no_data와 함께 보내면 거부된다
    merged.update(defined)
    return merged


def monitor_body(existing, m):
    """PUT·검증에 보낼 본문. 화면에서만 켜는 설정을 지우지 않도록 기존 options 위에 정의를 덮어 쓴다."""
    body = {k: m[k] for k in MONITOR_FIELDS if k in m}
    if existing:
        body["options"] = _merged_options(existing, m)
        body["tags"] = _merge_tags(existing.get("tags", []), m.get("tags", []))
    return body


def _upsert_monitor(c, existing, m, lines):
    body = monitor_body(existing, m)
    if existing:
        c.request("PUT", "/api/v1/monitor/%s" % existing["id"], body)
        lines.append("모니터 갱신: %s (%s)" % (m["name"], existing["id"]))
        return existing["id"]
    res = c.request("POST", "/api/v1/monitor", body)
    lines.append("모니터 생성: %s (%s)" % (m["name"], res.get("id")))
    return res["id"]


def apply(c, p, defs_root):
    # 1) 렌더·검사 (네트워크 없음)
    mons = rendered_monitors(defs_root, p)
    dashes = rendered_dashboards(defs_root, p)
    wfs = rendered_workflows(defs_root, p)
    # 2) 읽기: 겹침·중복을 모두 확인한 뒤에만 쓴다
    problems = overlap_problems(c, p)
    if problems:
        raise ValueError("env 범위 겹침: " + " / ".join(problems))
    own = own_monitors(c, p)
    wf_ids = _workflow_ids(c, [a["name"] for _, a in wfs])
    dash_ids = _dashboard_ids(c, [d["title"] for _, d in dashes])
    lines = []
    # 3) Workflow 먼저: 모니터 메시지가 @workflow-<handle> 을 부르기 전에 있어야 한다
    for _, attrs in wfs:
        wid = wf_ids.get(attrs["name"])
        if wid:
            c.request("PATCH", "/api/v2/workflows/" + wid, {"data": {"type": "workflows", "id": wid, "attributes": attrs}})
            lines.append("Workflow 갱신: %s (%s)" % (attrs["name"], wid))
        else:
            res = c.request("POST", "/api/v2/workflows", {"data": {"type": "workflows", "attributes": attrs}})
            lines.append("Workflow 생성: %s (%s)" % (attrs["name"], (res.get("data") or {}).get("id")))
    # 4) 모니터 (트리거 줄은 메시지와 같은 PUT에)
    env_ids = dw.parse_envs(workflow_envs(p))
    triggers = {wf["monitor_def"]: dw.build_trigger_line(dw.handle(p.handle_prefix, wf), env_ids)
                for wf, _ in wfs if wf["monitor_def"]}
    ids = {}
    for d, m in mons:
        if d == COMPOSITE:
            m = _fill_composite(m, ids)
        if d in triggers:
            m = dict(m, message=dw.upsert_trigger_line(m["message"], triggers[d], p.handle_prefix))
        ids[d] = _upsert_monitor(c, own.get(d), m, lines)
    for wf, attrs in wfs:
        if not wf["monitor_def"]:
            lines.append("모니터 연결 없음(수동 실행): %s" % attrs["name"])
    # 5) 대시보드
    for _, dash in dashes:
        did = dash_ids.get(dash["title"])
        if did:
            c.request("PUT", "/api/v1/dashboard/%s" % did, dash)
            lines.append("대시보드 갱신: %s (%s)" % (dash["title"], did))
        else:
            res = c.request("POST", "/api/v1/dashboard", dash)
            lines.append("대시보드 생성: %s (%s)" % (dash["title"], res.get("id")))
    return lines


def adopt(c, p, defs_root, backup_dir):
    """정의 이름과 정확히 같은 기존 모니터에 프로필 태그만 붙인다 (ID 유지, 생성 없음)."""
    found, lines, missing = [], [], []
    for d, m in rendered_monitors(defs_root, p):
        res = c.request("GET", "/api/v1/monitor?name=" + urllib.parse.quote_plus(m["name"]))
        exact = [x for x in res if x.get("name") == m["name"]]
        if len(exact) > 1:
            raise ValueError("이름이 정확히 같은 모니터가 %d개입니다 (1개여야 함): %s" % (len(exact), m["name"]))
        if not exact:
            missing.append(m["name"])
            continue
        found.append((d, m, exact[0]))
    if missing and p.name == "dev":
        # 개발 쪽은 ID를 이어받아야 한다(Bits 조사 기록·scope). 이름이 바뀐 모니터를 새로 만들면 옛 모니터가 계속 울린다.
        raise ValueError("이름이 같은 기존 모니터를 찾지 못했습니다(화면에서 이름이 바뀌었는지 확인): %s" % " / ".join(missing))
    for name in missing:
        lines.append("기존 모니터 없음(apply가 새로 만듦): %s" % name)
    if found:
        path = os.path.join(backup_dir, "ringdog-datadog-backup-%s.json" % datetime.now(KST).strftime("%Y%m%d-%H%M%S"))
        with open(path, "w", encoding="utf-8") as f:
            json.dump([x for _, _, x in found], f, ensure_ascii=False, indent=2)
        lines.append("백업: %s" % path)
    for d, m, x in found:
        managed = [t for t in m["tags"] if t.startswith(MANAGED_TAG_PREFIX)]
        tags = list(x.get("tags", [])) + [t for t in managed if t not in x.get("tags", [])]
        c.request("PUT", "/api/v1/monitor/%s" % x["id"], {"tags": tags})
        lines.append("태그 추가: %s (%s)" % (x["name"], x["id"]))
    return lines


def delete(c, p, defs_root, yes=False):
    if p.name == "dev" and not yes:
        raise ValueError("개발 프로필 삭제는 Bits 조사 기록이 붙은 모니터를 지웁니다. 정말이면 --yes 를 붙이세요.")
    problems = prefix_problems(c, p)
    if problems:
        raise ValueError("앞머리 충돌: " + " / ".join(problems))
    own = own_monitors(c, p)
    wfs = rendered_workflows(defs_root, p)
    dashes = rendered_dashboards(defs_root, p)
    wf_ids = _workflow_ids(c, [a["name"] for _, a in wfs])
    dash_ids = _dashboard_ids(c, [d["title"] for _, d in dashes])
    lines = []
    # Composite가 자식 모니터를 참조하므로 먼저 지운다
    for d in sorted(own, key=lambda d: d != COMPOSITE):
        c.request("DELETE", "/api/v1/monitor/%s" % own[d]["id"])
        lines.append("모니터 삭제: %s (%s)" % (own[d]["name"], own[d]["id"]))
    for name, wid in wf_ids.items():
        c.request("DELETE", "/api/v2/workflows/" + wid)
        lines.append("Workflow 삭제: %s (%s)" % (name, wid))
    for title, did in dash_ids.items():
        c.request("DELETE", "/api/v1/dashboard/%s" % did)
        lines.append("대시보드 삭제: %s (%s)" % (title, did))
    return lines


# ---------------------------------------------------------------- 검사

_SAMPLE = {"NAME_PREFIX": "RingDog sample", "SLACK_MENTION": "@slack-sample-channel", "SLACK_TEAM_ID": "TEAM",
           "SLACK_CHANNEL": "#sample", "GITHUB_REPO": "owner/repo"}
SAMPLE_PROFILES = (
    load_profile(dict(_SAMPLE, RINGDOG_PROFILE="dev", HANDLE_PREFIX="ringdog", ENV_INCLUDE="sample",
                      ENV_EXCLUDE="")),
    load_profile(dict(_SAMPLE, RINGDOG_PROFILE="share", HANDLE_PREFIX="ringdog-share", ENV_INCLUDE="",
                      ENV_EXCLUDE="sample")),
)


def _layouts(widgets):
    for w in widgets or []:
        if "layout" in w:
            yield w["layout"]
        yield from _layouts(w.get("definition", {}).get("widgets"))


def dashboard_problems(body):
    """Datadog이 반영 시점에 거부하는 대시보드를 미리 잡는다: 기존 대시보드 PUT은 layout의 x·y를 요구한다."""
    if any("x" not in l or "y" not in l for l in _layouts(body.get("widgets"))):
        return ["위젯 layout에 x·y가 빠져 있습니다 (새로 만들 때는 채워지지만 기존 대시보드 수정은 400)"]
    return []


def check(defs_root, profile=None, c=None, live=False):
    """문제 목록 (빈 목록 = 통과). live면 겹침 검사와 Datadog 모니터 쿼리 검증까지."""
    problems = []
    for wf in dw.WORKFLOWS:
        path = os.path.join(defs_root, "workflows", wf["file"])
        if wf["scenario"] != 1 and not os.path.exists(path):
            continue
        raw = _read(path)
        problems += ["%s: %s" % (wf["file"], x) for x in dw.check_definition(json.loads(raw), raw)]
    for p in ([profile] if profile else SAMPLE_PROFILES):
        try:
            rendered_monitors(defs_root, p)
            rendered_dashboards(defs_root, p)
            rendered_workflows(defs_root, p)
        except ValueError as e:
            problems.append("%s 프로필 렌더 실패: %s" % (p.name, e))
    for d, body in rendered_dashboards(defs_root, profile or SAMPLE_PROFILES[0]):
        problems += ["dashboards/%s.json: %s" % (d, x) for x in dashboard_problems(body)]
    if not live:
        return problems
    problems += overlap_problems(c, profile)
    own = own_monitors(c, profile)
    for d, m in rendered_monitors(defs_root, profile):
        if d == COMPOSITE:
            if not all(ch in own for ch in COMPOSITE_CHILDREN.values()):
                continue  # 자식 모니터가 생긴 뒤에만 검증할 수 있다
            m = _fill_composite(m, {k: v["id"] for k, v in own.items()})
        existing = own.get(d)
        try:
            if existing:
                c.request("POST", "/api/v1/monitor/%s/validate" % existing["id"], monitor_body(existing, m))
            else:
                c.request("POST", "/api/v1/monitor/validate", monitor_body(None, m))
        except ApiError as e:
            problems.append("%s 쿼리 검증 실패: %s" % (d, e))
    return problems


# ---------------------------------------------------------------- CLI

DEFS_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "datadog")
USAGE = "사용법: datadog-apply.sh {check [--live]|adopt|apply|delete [--yes]}"


def main(argv, environ=None, transport=None):
    environ = os.environ if environ is None else environ
    cmd = argv[0] if argv else ""
    flags = set(argv[1:])
    if cmd not in ("check", "adopt", "apply", "delete") or flags - {"--live", "--yes"}:
        print(USAGE, file=sys.stderr)
        return 2
    if cmd == "check" and "--live" not in flags:
        problems = check(DEFS_ROOT)
        print("\n".join(problems) if problems else "정의 파일 검사 통과")
        return 1 if problems else 0
    missing = [k for k in ("DD_API_KEY", "DD_APP_KEY") if not environ.get(k)]
    if missing:
        print("필요한 환경변수가 없습니다: %s\n(개발: set -a; source ~/.ringdog-datadog.dev.env; set +a)"
              % ", ".join(missing), file=sys.stderr)
        return 2
    try:
        p = load_profile(environ)
    except ValueError as e:
        print("프로필 오류: %s" % e, file=sys.stderr)
        return 2
    c = DatadogClient(environ.get("DD_SITE") or "datadoghq.com", environ["DD_API_KEY"], environ["DD_APP_KEY"],
                      transport)
    print("프로필: %s (이름 %s, handle %s)" % (p.name, p.name_prefix, p.handle_prefix))
    try:
        if cmd == "check":
            problems = check(DEFS_ROOT, p, c, live=True)
            print("\n".join(problems) if problems else "검사 통과 (겹침 없음, 모니터 쿼리 유효)")
            return 1 if problems else 0
        if cmd == "adopt":
            lines = adopt(c, p, DEFS_ROOT, environ.get("BACKUP_DIR") or os.path.expanduser("~"))
        elif cmd == "apply":
            lines = apply(c, p, DEFS_ROOT) + [BITS_HINT]
        else:
            lines = delete(c, p, DEFS_ROOT, yes="--yes" in flags)
    except (ValueError, ApiError) as e:
        print("실패: %s" % e, file=sys.stderr)
        return 1
    for ln in lines:
        print(ln)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
