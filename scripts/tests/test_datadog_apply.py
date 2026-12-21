"""scripts/datadog_apply.py 테스트 (네트워크 없음, 메모리 속 가짜 Datadog).

실행 (WSL): bash scripts/tests/datadog-apply-test.sh
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import datadog_apply as da  # noqa: E402
import datadog_workflows as dw  # noqa: E402
from datadog_profile import load_profile  # noqa: E402

DEFS = os.path.join(ROOT, "datadog")
DEV_ENV = {"RINGDOG_PROFILE": "dev", "NAME_PREFIX": "RingDog demo", "HANDLE_PREFIX": "ringdog",
           "ENV_INCLUDE": "arin", "ENV_EXCLUDE": "", "SLACK_MENTION": "@slack-Acct-chan",
           "SLACK_TEAM_ID": "TTEAM", "SLACK_CHANNEL": "#chan", "GITHUB_REPO": "owner/repo"}
SHARE_ENV = dict(DEV_ENV, RINGDOG_PROFILE="share", NAME_PREFIX="RingDog share", HANDLE_PREFIX="ringdog-share",
                 ENV_INCLUDE="", ENV_EXCLUDE="arin", SLACK_MENTION="@slack-Other-dev")
DEV = load_profile(DEV_ENV)
SHARE = load_profile(SHARE_ENV)
# 옛 공유 트리에는 시나리오 ② 파일이 없다: ②가 필요한 테스트는 건너뛴다
SCEN2_PRESENT = all(os.path.exists(os.path.join(DEFS, f)) for f in (
    "monitors/checkout-error-rate.json", "monitors/watchdog-backend-api.json",
    "dashboards/demo-bad-deploy.json", "workflows/rollback-backend-api.json"))
NEEDS_SCEN2 = unittest.skipUnless(SCEN2_PRESENT, "시나리오 ② 파일 없음(공유 repo)")
SCEN1_DEFS = ["rum-checkout-slow", "apm-checkout-p95", "trending-p95", "db-blocking-sessions", "composite-checkout"]
SCEN2_DEFS = ["checkout-error-rate", "watchdog-backend-api"]


class FakeDatadog:
    """Datadog API 일부를 메모리에서 흉내 낸다. 모든 호출을 calls에 남긴다."""

    def __init__(self, monitors=None, dashboards=None, workflows=None, fail=None):
        self.monitors = {m["id"]: dict(m) for m in (monitors or [])}
        self.dashboards = {d["id"]: dict(d) for d in (dashboards or [])}
        self.workflows = {w["id"]: dict(w) for w in (workflows or [])}
        self.calls = []
        self.fail = fail or {}  # {(method, path 접두사): status}
        self.next_id = 1000

    def _id(self):
        self.next_id += 1
        return self.next_id

    def __call__(self, method, url, headers, body):
        parts = urlsplit(url)
        path, q = parts.path, parse_qs(parts.query)
        data = json.loads(body.decode("utf-8")) if body else None
        self.calls.append((method, path + (("?" + parts.query) if parts.query else ""), data, headers))
        for (fm, fp), status in self.fail.items():
            if fm == method and path.startswith(fp):
                return status, b'{"errors":["denied"]}'
        r = self._route(method, path, q, data)
        return 200, json.dumps(r).encode("utf-8")

    def _route(self, method, path, q, data):
        seg = path.strip("/").split("/")
        if path == "/api/v1/monitor/validate" or (path.startswith("/api/v1/monitor/") and path.endswith("/validate")):
            return {}
        if path == "/api/v1/monitor" and method == "GET":
            ms = list(self.monitors.values())
            if "monitor_tags" in q:
                want = q["monitor_tags"][0].split(",")
                ms = [m for m in ms if all(t in m.get("tags", []) for t in want)]
            if "name" in q:
                ms = [m for m in ms if q["name"][0] in m["name"]]
            return ms
        if path == "/api/v1/monitor" and method == "POST":
            m = dict(data, id=self._id())
            self.monitors[m["id"]] = m
            return m
        if seg[:3] == ["api", "v1", "monitor"] and len(seg) == 4:
            mid = int(seg[3])
            if method == "PUT":
                self.monitors[mid].update(data)
                return self.monitors[mid]
            if method == "DELETE":
                del self.monitors[mid]
                return {"deleted_monitor_id": mid}
            return self.monitors[mid]
        if path == "/api/v1/dashboard" and method == "GET":
            start, count = int(q.get("start", ["0"])[0]), int(q.get("count", ["100"])[0])
            ds = list(self.dashboards.values())[start:start + min(count, 100)]
            return {"dashboards": [{"id": d["id"], "title": d["title"]} for d in ds]}
        if path == "/api/v1/dashboard" and method == "POST":
            d = dict(data, id="dash-%d" % self._id())
            self.dashboards[d["id"]] = d
            return d
        if seg[:3] == ["api", "v1", "dashboard"] and len(seg) == 4:
            if method == "PUT":
                self.dashboards[seg[3]] = dict(data, id=seg[3])
                return self.dashboards[seg[3]]
            if method == "DELETE":
                del self.dashboards[seg[3]]
                return {"deleted_dashboard_id": seg[3]}
        if path == "/api/v2/workflows" and method == "GET":
            size, num = int(q.get("page[size]", ["100"])[0]), int(q.get("page[number]", ["0"])[0])
            size = min(size, 100)
            ws = list(self.workflows.values())[num * size:(num + 1) * size]
            return {"data": [{"id": w["id"], "attributes": {"name": w["name"]}} for w in ws]}
        if path == "/api/v2/workflows" and method == "POST":
            w = dict(data["data"]["attributes"], id="wf-%d" % self._id())
            self.workflows[w["id"]] = w
            return {"data": {"id": w["id"]}}
        if seg[:3] == ["api", "v2", "workflows"] and len(seg) == 4:
            if method == "PATCH":
                self.workflows[seg[3]] = dict(data["data"]["attributes"], id=seg[3])
                return {"data": {"id": seg[3]}}
            if method == "DELETE":
                del self.workflows[seg[3]]
                return {}
        raise AssertionError("가짜 Datadog에 없는 경로: %s %s" % (method, path))

    def writes(self):
        return [c for c in self.calls if c[0] in ("POST", "PUT", "PATCH", "DELETE")
                and not c[1].startswith("/api/v1/monitor/validate")]

    def by_def(self, d):
        ms = [m for m in self.monitors.values() if "ringdog_def:%s" % d in m.get("tags", [])]
        assert len(ms) == 1, (d, ms)
        return ms[0]


def client(fake):
    return da.DatadogClient("datadoghq.com", "api-k", "app-k", transport=fake)


def rendered_name(profile, d):
    return da.render_monitor(DEFS, profile, d)["name"]


def existing_dev_monitors(start=1):
    """adopt 이전 개발 쪽 실제 상태: 정의 이름 그대로, ringdog_* 태그 없음."""
    out = []
    for i, d in enumerate(SCEN1_DEFS + SCEN2_DEFS):
        m = da.render_monitor(DEFS, DEV, d)
        tags = [t for t in m["tags"] if not t.startswith("ringdog_")]
        out.append({"id": start + i, "name": m["name"], "type": m["type"], "query": "old",
                    "message": "old", "tags": tags, "options": {"x_ui_only": 1}})
    return out


class ApplyTest(unittest.TestCase):
    @NEEDS_SCEN2
    def test_apply_creates_children_before_composite_and_fills_ids(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        posts = [c[2]["name"] for c in f.calls if c[0] == "POST" and c[1] == "/api/v1/monitor"]
        comp = rendered_name(DEV, "composite-checkout")
        self.assertGreater(posts.index(comp), posts.index(rendered_name(DEV, "rum-checkout-slow")))
        self.assertGreater(posts.index(comp), posts.index(rendered_name(DEV, "apm-checkout-p95")))
        self.assertEqual(len(posts), 7)
        rum, apm = f.by_def("rum-checkout-slow")["id"], f.by_def("apm-checkout-p95")["id"]
        self.assertEqual(f.by_def("composite-checkout")["query"], "%d && %d" % (rum, apm))

    @NEEDS_SCEN2
    def test_apply_share_handles_scenario2(self):
        f = FakeDatadog()
        da.apply(client(f), SHARE, DEFS)
        self.assertEqual(len(f.monitors), 7)
        self.assertEqual(len(f.dashboards), 3)
        self.assertIn("ringdog-share backend-api 롤백 (예비)", [w["name"] for w in f.workflows.values()])
        err = f.by_def("checkout-error-rate")
        self.assertIn("ringdog_profile:share", err["tags"])
        self.assertIn("scenario:02-bad-deploy", err["tags"])
        self.assertIn("!env:demo-arin", err["query"])
        self.assertTrue(err["name"].startswith("[RingDog share {{env.name}}]"))
        # 예비 롤백 Workflow는 모니터에 연결하지 않는다
        self.assertFalse(any("rollback-backend-api" in m["message"] for m in f.monitors.values()))

    @NEEDS_SCEN2
    def test_share_overlap_ok_after_dev_apply_with_scenario2(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        da.apply(client(f), SHARE, DEFS)
        self.assertEqual(da.overlap_problems(client(f), SHARE), [])

    @NEEDS_SCEN2
    def test_apply_dev_handles_all(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        self.assertEqual(len(f.monitors), 7)
        self.assertEqual(len(f.dashboards), 3)
        self.assertEqual(len(f.workflows), 3)

    def test_apply_renders_profile_values(self):
        f = FakeDatadog()
        da.apply(client(f), SHARE, DEFS)
        m = f.by_def("trending-p95")
        self.assertTrue(m["name"].startswith("[RingDog share {{env.name}}]"))
        self.assertIn("{env:demo-*,!env:demo-arin,service:", m["query"])
        self.assertIn("@slack-Other-dev", f.by_def("composite-checkout")["message"])
        self.assertIn("rum(\"env:demo-* -env:demo-arin ", f.by_def("rum-checkout-slow")["query"])

    @NEEDS_SCEN2
    def test_apply_tags_include_profile_def_and_env_scope(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        tags = f.by_def("trending-p95")["tags"]
        for t in ("ringdog_profile:dev", "ringdog_def:trending-p95", "ringdog_env_include:arin", "project:ringdog"):
            self.assertIn(t, tags)
        f2 = FakeDatadog()
        da.apply(client(f2), SHARE, DEFS)
        self.assertIn("ringdog_env_exclude:arin", f2.by_def("trending-p95")["tags"])
        self.assertIn("ringdog_profile:share", f2.by_def("trending-p95")["tags"])

    @NEEDS_SCEN2
    def test_apply_is_idempotent(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        snapshot = (json.dumps(f.monitors, sort_keys=True), len(f.dashboards), len(f.workflows))
        n = len(f.calls)
        da.apply(client(f), DEV, DEFS)
        self.assertFalse([c for c in f.calls[n:] if c[0] == "POST" and c[1] != "/api/v1/monitor/validate"])
        self.assertEqual((json.dumps(f.monitors, sort_keys=True), len(f.dashboards), len(f.workflows)), snapshot)

    @NEEDS_SCEN2
    def test_trigger_line_in_same_put_as_message(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        msg = f.by_def("trending-p95")["message"]
        self.assertEqual(msg.split("\n")[-1], dw.build_trigger_line("ringdog-mitigate-widget", ["arin"]))
        self.assertTrue(msg.startswith(da.render_monitor(DEFS, DEV, "trending-p95")["message"]))
        sess = f.by_def("db-blocking-sessions")["message"]
        self.assertEqual(sess.split("\n")[-1], dw.build_trigger_line("ringdog-mitigate-session", ["arin"]))
        self.assertNotIn("@workflow-", f.by_def("checkout-error-rate")["message"])

    def test_share_trigger_line_star(self):
        f = FakeDatadog()
        da.apply(client(f), SHARE, DEFS)
        msg = f.by_def("trending-p95")["message"]
        self.assertEqual(msg.split("\n")[-1], dw.build_trigger_line("ringdog-share-mitigate-widget", None))

    @NEEDS_SCEN2
    def test_workflows_written_before_monitors_mention_them(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        kinds = [c[1].split("/")[3] for c in f.writes()]
        self.assertLess(max(i for i, k in enumerate(kinds) if k == "workflows"),
                        min(i for i, k in enumerate(kinds) if k == "monitor"))


class AdoptAndUpdateTest(unittest.TestCase):
    @NEEDS_SCEN2
    def test_adopt_tags_existing_without_create(self):
        f = FakeDatadog(monitors=existing_dev_monitors())
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
            backups = os.listdir(tmp)
            self.assertEqual(len(backups), 1)
            with open(os.path.join(tmp, backups[0]), encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(sorted(m["id"] for m in saved), list(range(1, 8)))
        self.assertFalse([c for c in f.calls if c[0] == "POST"])
        puts = [c for c in f.calls if c[0] == "PUT"]
        self.assertEqual(len(puts), 7)
        for c in puts:
            self.assertEqual(set(c[2]), {"tags"})
        m = f.monitors[3]
        self.assertIn("ringdog_profile:dev", m["tags"])
        self.assertIn("ringdog_def:trending-p95", m["tags"])
        self.assertIn("ringdog_env_include:arin", m["tags"])
        self.assertIn("project:ringdog", m["tags"])
        self.assertEqual(m["query"], "old")

    @NEEDS_SCEN2
    def test_adopt_fails_on_duplicate_name(self):
        ms = existing_dev_monitors()
        ms.append(dict(ms[2], id=99))
        f = FakeDatadog(monitors=ms)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                da.adopt(client(f), DEV, DEFS, tmp)
        self.assertFalse(f.writes())

    @NEEDS_SCEN2
    def test_adopt_ignores_longer_names(self):
        ms = existing_dev_monitors()
        ms.append(dict(ms[2], id=99, name=ms[2]["name"] + " (사본)"))
        f = FakeDatadog(monitors=ms)
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
        self.assertNotIn("ringdog_profile:dev", f.monitors[99]["tags"])

    @NEEDS_SCEN2
    def test_apply_updates_same_id_after_adopt(self):
        f = FakeDatadog(monitors=existing_dev_monitors())
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
        n = len(f.calls)
        da.apply(client(f), DEV, DEFS)
        self.assertFalse([c for c in f.calls[n:] if c[0] == "POST" and c[1] == "/api/v1/monitor"])
        self.assertEqual(sorted(f.monitors), list(range(1, 8)))
        self.assertNotEqual(f.monitors[3]["query"], "old")

    @NEEDS_SCEN2
    def test_apply_merges_existing_options(self):
        f = FakeDatadog(monitors=existing_dev_monitors())
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
        da.apply(client(f), DEV, DEFS)
        comp = f.by_def("composite-checkout")
        self.assertEqual(comp["options"]["x_ui_only"], 1)
        self.assertIs(comp["options"]["include_tags"], False)
        put = [c for c in f.calls if c[0] == "PUT" and c[1] == "/api/v1/monitor/%d" % comp["id"]][-1]
        self.assertEqual(set(put[2]), {"name", "type", "query", "message", "tags", "options"})

    @NEEDS_SCEN2
    def test_apply_keeps_foreign_tags(self):
        ms = existing_dev_monitors()
        ms[2]["tags"].append("team:sre")
        f = FakeDatadog(monitors=ms)
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
        da.apply(client(f), DEV, DEFS)
        self.assertIn("team:sre", f.monitors[3]["tags"])

    @NEEDS_SCEN2
    def test_own_monitors_rejects_duplicate_def(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        dup = dict(f.by_def("trending-p95"), id=555)
        f.monitors[555] = dup
        with self.assertRaises(ValueError):
            da.own_monitors(client(f), DEV)


class OverlapTest(unittest.TestCase):
    @NEEDS_SCEN2
    def test_overlap_detected_blocks_apply(self):
        f = FakeDatadog()
        da.apply(client(f), load_profile(dict(DEV_ENV, ENV_INCLUDE="arin,arin2")), DEFS)
        n = len(f.writes())
        with self.assertRaises(ValueError) as cm:
            da.apply(client(f), SHARE, DEFS)
        self.assertIn("arin2", str(cm.exception))
        self.assertEqual(len(f.writes()), n)

    @NEEDS_SCEN2
    def test_overlap_from_dev_side(self):
        f = FakeDatadog()
        da.apply(client(f), SHARE, DEFS)
        n = len(f.writes())
        with self.assertRaises(ValueError):
            da.apply(client(f), load_profile(dict(DEV_ENV, ENV_INCLUDE="kisv1")), DEFS)
        self.assertEqual(len(f.writes()), n)

    @NEEDS_SCEN2
    def test_no_overlap_both_profiles_apply(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        da.apply(client(f), SHARE, DEFS)
        self.assertEqual(len(f.monitors), 14)  # 두 프로필 × (① 5 + ② 2)
        self.assertEqual(da.overlap_problems(client(f), DEV), [])
        self.assertEqual(da.overlap_problems(client(f), SHARE), [])

    @NEEDS_SCEN2
    def test_share_does_not_touch_dev_trigger_lines(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        dev_msg = f.by_def("trending-p95")["message"]
        da.apply(client(f), SHARE, DEFS)
        dev = [m for m in f.monitors.values() if "ringdog_profile:dev" in m["tags"]
               and "ringdog_def:trending-p95" in m["tags"]][0]
        self.assertEqual(dev["message"], dev_msg)


class DeleteCheckMainTest(unittest.TestCase):
    @NEEDS_SCEN2
    def test_delete_dev_requires_yes(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        n = len(f.writes())
        with self.assertRaises(ValueError):
            da.delete(client(f), DEV, DEFS)
        self.assertEqual(len(f.writes()), n)
        da.delete(client(f), DEV, DEFS, yes=True)
        self.assertEqual(f.monitors, {})
        self.assertEqual(f.workflows, {})
        self.assertEqual(f.dashboards, {})

    @NEEDS_SCEN2
    def test_delete_share_only_own(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        da.apply(client(f), SHARE, DEFS)
        da.delete(client(f), SHARE, DEFS)
        self.assertEqual(len(f.monitors), 7)
        self.assertTrue(all("ringdog_profile:dev" in m["tags"] for m in f.monitors.values()))
        self.assertEqual(len(f.workflows), 3)
        self.assertEqual(len(f.dashboards), 3)

    def test_delete_removes_composite_before_children(self):
        f = FakeDatadog()
        da.apply(client(f), SHARE, DEFS)
        comp = f.by_def("composite-checkout")["id"]
        da.delete(client(f), SHARE, DEFS)
        dels = [c[1] for c in f.calls if c[0] == "DELETE" and c[1].startswith("/api/v1/monitor/")]
        self.assertEqual(dels[0], "/api/v1/monitor/%d" % comp)

    def test_check_static_passes(self):
        self.assertEqual(da.check(DEFS), [])

    def test_check_live_calls_validate(self):
        f = FakeDatadog()
        problems = da.check(DEFS, SHARE, client(f), live=True)
        self.assertEqual(problems, [])
        validates = [c for c in f.calls if c[1] == "/api/v1/monitor/validate"]
        self.assertEqual(len(validates), 6 if SCEN2_PRESENT else 4)  # Composite는 자식 ID가 생긴 뒤에만 검증
        self.assertFalse(f.writes())

    @NEEDS_SCEN2
    def test_check_live_reports_invalid(self):
        f = FakeDatadog(fail={("POST", "/api/v1/monitor/validate"): 400})
        problems = da.check(DEFS, DEV, client(f), live=True)
        self.assertEqual(len(problems), 6)

    def test_request_headers(self):
        f = FakeDatadog()
        client(f).request("GET", "/api/v2/workflows")
        h = f.calls[0][3]
        self.assertEqual(h["DD-API-KEY"], "api-k")
        self.assertEqual(h["DD-APPLICATION-KEY"], "app-k")

    def _main(self, argv, env, fake=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = da.main(argv, environ=env, transport=fake)
        return code, out.getvalue() + err.getvalue()

    def test_main_missing_keys_exit_2(self):
        code, text = self._main(["apply"], dict(DEV_ENV, DD_API_KEY="secret-api"))
        self.assertEqual(code, 2)
        self.assertIn("DD_APP_KEY", text)
        self.assertNotIn("secret-api", text)

    def test_main_bad_profile_exit_2(self):
        code, text = self._main(["apply"], dict(DEV_ENV, DD_API_KEY="a", DD_APP_KEY="b", ENV_EXCLUDE="x1"))
        self.assertEqual(code, 2)
        self.assertIn("ENV_INCLUDE", text)

    def test_main_check_needs_no_env(self):
        self.assertEqual(self._main(["check"], {})[0], 0)

    def test_main_apply_runs(self):
        f = FakeDatadog()
        code, text = self._main(["apply"], dict(SHARE_ENV, DD_API_KEY="a", DD_APP_KEY="b"), f)
        self.assertEqual(code, 0, text)
        self.assertEqual(len(f.monitors), 7 if SCEN2_PRESENT else 5)
        self.assertIn("Bits AI SRE", text)

    def test_main_api_error_exit_1(self):
        f = FakeDatadog(fail={("GET", "/api/v1/monitor"): 403})
        code, text = self._main(["apply"], dict(SHARE_ENV, DD_API_KEY="a", DD_APP_KEY="b"), f)
        self.assertEqual(code, 1)
        self.assertIn("403", text)

    def test_main_delete_dev_without_yes_exit_1(self):
        f = FakeDatadog()
        code, _ = self._main(["delete"], dict(DEV_ENV, DD_API_KEY="a", DD_APP_KEY="b"), f)
        self.assertEqual(code, 1)

    def test_main_unknown_command_exit_2(self):
        self.assertEqual(self._main(["nope"], {})[0], 2)


SCEN2_FILES = ["monitors/checkout-error-rate.json", "monitors/watchdog-backend-api.json",
               "dashboards/demo-bad-deploy.json", "workflows/rollback-backend-api.json"]


def share_shaped_defs(tmp):
    """공유 repo로 내보낸 모양: 시나리오 ② 파일이 없다."""
    root = os.path.join(tmp, "datadog")
    shutil.copytree(DEFS, root)
    for f in SCEN2_FILES:
        if os.path.exists(os.path.join(root, f)):
            os.remove(os.path.join(root, f))
    return root


class ReviewFixTest(unittest.TestCase):
    def test_check_flags_dashboard_layout_without_xy(self):
        # 기존 대시보드 PUT은 layout에 x·y가 없으면 400 ("'x' is a required property")
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "datadog")
            shutil.copytree(DEFS, root)
            path = os.path.join(root, "dashboards", "rum-visitors.json")
            d = json.load(open(path, encoding="utf-8"))
            next(da._layouts(d["widgets"])).pop("x", None)
            json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False)
            problems = da.check(root)
        self.assertTrue(any("rum-visitors" in x and "x·y" in x for x in problems), problems)

    def test_dashboard_definitions_have_full_layouts(self):
        self.assertEqual([x for x in da.check(DEFS) if "layout" in x], [])

    def test_check_and_apply_without_scenario2_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = share_shaped_defs(tmp)
            self.assertEqual(da.check(root), [])
            f = FakeDatadog()
            self.assertEqual(da.check(root, SHARE, client(f), live=True), [])
            da.apply(client(f), SHARE, root)
            self.assertEqual(len(f.monitors), 5)

    @NEEDS_SCEN2
    def test_share_blocked_when_handle_prefix_equals_dev(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        n = len(f.writes())
        bad = load_profile(dict(SHARE_ENV, HANDLE_PREFIX="ringdog"))
        with self.assertRaises(ValueError):
            da.apply(client(f), bad, DEFS)
        with self.assertRaises(ValueError):
            da.delete(client(f), bad, DEFS)
        self.assertEqual(len(f.writes()), n)

    @NEEDS_SCEN2
    def test_share_blocked_when_name_prefix_equals_dev(self):
        f = FakeDatadog()
        da.apply(client(f), DEV, DEFS)
        n = len(f.writes())
        with self.assertRaises(ValueError):
            da.apply(client(f), load_profile(dict(SHARE_ENV, NAME_PREFIX="RingDog demo")), DEFS)
        self.assertEqual(len(f.writes()), n)

    @NEEDS_SCEN2
    def test_share_blocked_by_untagged_dev_monitors(self):
        # 개발 쪽 adopt 전: ringdog 모니터가 프로필 태그 없이 demo-* 전체를 본다
        f = FakeDatadog(monitors=existing_dev_monitors())
        with self.assertRaises(ValueError) as cm:
            da.apply(client(f), SHARE, DEFS)
        self.assertIn("adopt", str(cm.exception))
        self.assertFalse(f.writes())

    @NEEDS_SCEN2
    def test_share_blocked_by_dev_monitor_still_broad(self):
        # adopt는 했지만 apply 전: 태그는 있고 쿼리는 아직 env:demo-*
        f = FakeDatadog(monitors=[dict(m, query="avg(last_5m):x{env:demo-*} by {env} > 1")
                                  for m in existing_dev_monitors()])
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
        n = len(f.writes())
        with self.assertRaises(ValueError):
            da.apply(client(f), SHARE, DEFS)
        self.assertEqual(len(f.writes()), n)

    @NEEDS_SCEN2
    def test_options_merge_drops_conflicting_keys(self):
        ms = existing_dev_monitors()
        for m in ms:
            m["options"] = {"x_ui_only": 1, "on_missing_data": "show_no_data", "silenced": {}}
        f = FakeDatadog(monitors=ms)
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
        da.apply(client(f), DEV, DEFS)
        opts = f.by_def("rum-checkout-slow")["options"]
        self.assertNotIn("on_missing_data", opts)
        self.assertNotIn("silenced", opts)
        self.assertEqual(opts["x_ui_only"], 1)

    @NEEDS_SCEN2
    def test_check_live_validates_merged_body_for_existing(self):
        f = FakeDatadog(monitors=existing_dev_monitors())
        with tempfile.TemporaryDirectory() as tmp:
            da.adopt(client(f), DEV, DEFS, tmp)
        self.assertEqual(da.check(DEFS, DEV, client(f), live=True), [])
        per_id = [c for c in f.calls if c[0] == "POST" and c[1].endswith("/validate") and c[1] != "/api/v1/monitor/validate"]
        self.assertEqual(len(per_id), 7)  # Composite 포함 (자식 ID가 있으므로)
        comp = [c for c in per_id if c[1] == "/api/v1/monitor/5/validate"][0]
        self.assertEqual(comp[2]["options"]["x_ui_only"], 1)

    @NEEDS_SCEN2
    def test_adopt_dev_fails_when_monitor_missing(self):
        ms = existing_dev_monitors()
        ms[2]["name"] += " (이름 바뀜)"
        f = FakeDatadog(monitors=ms)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                da.adopt(client(f), DEV, DEFS, tmp)
        self.assertFalse(f.writes())

    @NEEDS_SCEN2
    def test_lists_are_paged(self):
        f = FakeDatadog(dashboards=[{"id": "d%d" % i, "title": "남의 대시보드 %d" % i} for i in range(150)],
                        workflows=[{"id": "w%d" % i, "name": "남의 Workflow %d" % i} for i in range(150)])
        da.apply(client(f), DEV, DEFS)
        n_d, n_w = len(f.dashboards), len(f.workflows)
        da.apply(client(f), DEV, DEFS)
        self.assertEqual((len(f.dashboards), len(f.workflows)), (n_d, n_w))


if __name__ == "__main__":
    unittest.main()
