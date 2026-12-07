"""scripts/datadog_workflows.py 테스트 (네트워크 없음).

실행 (WSL): bash scripts/tests/datadog-workflows-test.sh
"""
import copy
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import datadog_workflows as dw  # noqa: E402

DEFS_DIR = os.path.join(ROOT, "datadog", "workflows")
TRIGGER_ACTION = "com.datadoghq.github.actions.triggerWorkflowRun"
APPROVAL_ACTION = "com.datadoghq.slack.send_interactive_message"

VALUES = {
    "SLACK_TEAM_ID": "TTEAM",
    "SLACK_CHANNEL": "#chan",
    "GITHUB_REPO": "owner/repo",
    "WORKFLOW_ENVS": "arin,arin2",
}


def load(name):
    path = os.path.join(DEFS_DIR, name)
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    return dw.load_definition(path), raw


class ParseEnvsTest(unittest.TestCase):
    def test_parse_envs_accepts(self):
        self.assertEqual(dw.parse_envs("arin"), ["arin"])
        self.assertEqual(dw.parse_envs("arin,arin2"), ["arin", "arin2"])

    def test_parse_envs_rejects_bad_values(self):
        for bad in ["", " arin", "Arin", "demo", "arin,,x", "a", "arin,demo"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    dw.parse_envs(bad)


class DefinitionTest(unittest.TestCase):
    def test_definitions_pass_check(self):
        for wf in dw.WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, raw = load(wf["file"])
                self.assertEqual(dw.check_definition(defn, raw), [])

    def test_graph_is_closed(self):
        defn, _ = load("mitigate-widget.json")
        broken = copy.deepcopy(defn)
        broken["spec"]["steps"][0]["outboundEdges"][0]["nextStepName"] = "Nope"
        problems = dw.check_definition(broken, json.dumps(broken, ensure_ascii=False))
        self.assertTrue(any("Nope" in p for p in problems), problems)

    def test_description_fits_300_bytes(self):
        # 실 API(2026-12-07): description이 UTF-8 300바이트를 넘으면 400 "exceeds size limit of [300] characters"
        defn, _ = load("mitigate-widget.json")
        broken = copy.deepcopy(defn)
        broken["description"] = "가" * 101  # 101자 = 303바이트
        problems = dw.check_definition(broken, json.dumps(broken, ensure_ascii=False))
        self.assertTrue(any("description" in p for p in problems), problems)

    def test_merge_step_needs_readiness_gate(self):
        # 실 API(2026-12-04): 들어오는 연결(분기+오류 처리)이 2개 이상인 단계는 readinessGate가 없으면 400
        defn, _ = load("mitigate-widget.json")
        broken = copy.deepcopy(defn)
        for s in broken["spec"]["steps"]:
            if s["name"] == "Notify_manual":
                s.pop("readinessGate", None)
        problems = dw.check_definition(broken, json.dumps(broken, ensure_ascii=False))
        self.assertTrue(any("Notify_manual" in p and "readinessGate" in p for p in problems), problems)

    def test_github_actions_steps_use_integration_not_connection(self):
        # 실 실행(2026-12-04): GitHub Actions 단계에 Connection을 붙이면
        # CONNECTION_INTEGRATION_NOT_ALLOWED_BY_BUNDLE. 이 단계는 화면에도 Connection 칸이 없고
        # Datadog GitHub 연동(GitHub App)으로 인증한다 (org의 동작 중인 Workflow도 connectionEnvs 없음).
        for wf in dw.WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                self.assertNotIn("connectionEnvs", defn["spec"])
                for st in defn["spec"]["steps"]:
                    self.assertNotIn("connectionLabel", st, st["name"])
        defn, _ = load("mitigate-widget.json")
        broken = copy.deepcopy(defn)
        for st in broken["spec"]["steps"]:
            if st["actionId"] == TRIGGER_ACTION:
                st["connectionLabel"] = "INTEGRATION_GITHUB"
        broken["spec"]["connectionEnvs"] = [{"env": "default", "connections": [
            {"connectionId": "<GITHUB_REPO>", "label": "INTEGRATION_GITHUB"}]}]
        problems = dw.check_definition(broken, json.dumps(broken, ensure_ascii=False))
        self.assertTrue(any("Connection" in p and "Trigger_" in p for p in problems), problems)

    def test_metric_query_template_is_whole_value(self):
        # 실 실행(2026-12-04): 'avg:m{tag:x-{{ Steps.. }}}'처럼 중괄호 안의 템플릿은 치환되지 않고
        # 그대로 넘어가 400 (Rule 'or_op' didn't match). 쿼리는 템플릿 하나로만 쓴다.
        for wf in dw.WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                for st in defn["spec"]["steps"]:
                    for p in st.get("parameters", []):
                        if p["name"] == "queries":
                            for q in p["value"]:
                                if "{{" in q["query"]:
                                    self.assertRegex(q["query"], r"^\{\{ [A-Za-z0-9_.]+ \}\}$", st["name"])
        defn, _ = load("mitigate-widget.json")
        broken = copy.deepcopy(defn)
        for st in broken["spec"]["steps"]:
            for p in st.get("parameters", []):
                if p["name"] == "queries":
                    p["value"][0]["query"] = "avg:m{tag:x-{{ Steps.Resolve_env.data.env_id }}}"
        problems = dw.check_definition(broken, json.dumps(broken, ensure_ascii=False))
        self.assertTrue(any("쿼리" in p for p in problems), problems)

    def test_resolve_env_builds_queries(self):
        # Resolve_env가 만든 쿼리 이름이 Query 단계에서 쓰는 이름과 맞아야 한다
        for wf in dw.WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                steps = {s["name"]: s for s in defn["spec"]["steps"]}
                script = steps["Resolve_env"]["parameters"][0]["value"]
                for st in defn["spec"]["steps"]:
                    for p in st.get("parameters", []):
                        if p["name"] == "queries":
                            for q in p["value"]:
                                m = re.match(r"^\{\{ Steps\.Resolve_env\.data\.(\w+) \}\}$", q["query"])
                                self.assertTrue(m, q["query"])
                                self.assertIn(m.group(1) + ":", script)

    def test_widget_approval_reports_current_state_first(self):
        # 사용자 요청(2026-12-04): "위젯을 끌까요?" 전에 현재 상태(RDS CPU, 인기상품 p95)를 보여 준다.
        # 조회가 실패해도 승인 메시지는 나가야 한다(요약 단계로 fallback).
        defn, _ = load("mitigate-widget.json")
        steps = {s["name"]: s for s in defn["spec"]["steps"]}
        check_true = [e["nextStepName"] for e in steps["Check_env"]["outboundEdges"] if e["branchName"] == "true"]
        self.assertEqual(check_true, ["Query_before_widget"])
        q = steps["Query_before_widget"]
        self.assertEqual([e["nextStepName"] for e in q["outboundEdges"]], ["Summarize_before_widget"])
        self.assertEqual([h["fallbackStepName"] for h in q["errorHandlers"]], ["Summarize_before_widget"])
        self.assertEqual([e["nextStepName"] for e in steps["Summarize_before_widget"]["outboundEdges"]],
                         ["Approve_widget_off"])
        prompt = {p["name"]: p["value"] for p in steps["Approve_widget_off"]["parameters"]}["promptText"]
        self.assertIn("{{ Steps.Summarize_before_widget.data.cpu }}", prompt)
        self.assertIn("{{ Steps.Summarize_before_widget.data.p95 }}", prompt)
        self.assertLess(prompt.index("Summarize_before_widget"), prompt.index("끌까요?"))

    def test_session_approval_reports_current_state_first(self):
        # 사용자 요청(2026-12-04): "배치 세션을 끊을까요?" 전에 checkout p95, 블로킹 세션 수,
        # 가장 오래 막고 있는 트랜잭션 경과 시간을 보여 준다. 조회 실패해도 승인은 나간다.
        defn, _ = load("mitigate-session.json")
        steps = {s["name"]: s for s in defn["spec"]["steps"]}
        check_true = [e["nextStepName"] for e in steps["Check_env"]["outboundEdges"] if e["branchName"] == "true"]
        self.assertEqual(check_true, ["Query_before_session"])
        q = steps["Query_before_session"]
        self.assertEqual([e["nextStepName"] for e in q["outboundEdges"]], ["Summarize_before_session"])
        self.assertEqual([h["fallbackStepName"] for h in q["errorHandlers"]], ["Summarize_before_session"])
        queries = {p["name"]: p["value"] for p in q["parameters"]}["queries"]
        self.assertIn("{{ Steps.Resolve_env.data.q_blocking_age }}", [x["query"] for x in queries])
        self.assertEqual([e["nextStepName"] for e in steps["Summarize_before_session"]["outboundEdges"]],
                         ["Approve_kill_session"])
        prompt = {p["name"]: p["value"] for p in steps["Approve_kill_session"]["parameters"]}["promptText"]
        for field in ("p95", "blocking", "age"):
            self.assertIn("{{ Steps.Summarize_before_session.data.%s }}" % field, prompt)
        self.assertLess(prompt.index("Summarize_before_session"), prompt.index("끊을까요?"))

    def test_blocking_age_metric_is_collected_by_agent(self):
        # Workflow가 조회하는 ringdog.db.blocking_age_seconds는 Agent 커스텀 쿼리의 컬럼이어야 한다
        defn, raw = load("mitigate-session.json")
        self.assertIn("ringdog.db.blocking_age_seconds", raw)
        agent = open(os.path.join(HERE, "..", "..", "deploy", "helm", "datadog-agent", "postgres-values.tmpl.yaml"),
                     encoding="utf-8").read()
        self.assertIn("- name: blocking_age_seconds", agent)
        self.assertIn("AS blocking_age_seconds", agent)

    def test_rds_cpu_lag_handling(self):
        # 실측(2026-12-04): aws.rds.cpuutilization은 CloudWatch 경유로 5~10분 늦다.
        # 3분 뒤 보고에서는 빼고(위젯 OFF 후 83%처럼 장애 중 값이 보임),
        # 승인 전에는 20분 범위로 조회해 "약 10분 전 값"으로 표시한다 (사용자 결정 A).
        defn, _ = load("mitigate-widget.json")
        steps = {s["name"]: s for s in defn["spec"]["steps"]}
        for name in ("Report_widget_off", "Report_fixed"):
            text = {p["name"]: p["value"] for p in steps[name]["parameters"]}["text"]
            self.assertNotIn("RDS CPU", text, name)
        before = {p["name"]: p["value"] for p in steps["Query_before_widget"]["parameters"]}
        self.assertEqual(before["range"], "20m")
        self.assertIn("약 10분 전 값", steps["Summarize_before_widget"]["parameters"][0]["value"])

    def test_rollback_definition_has_no_monitor_trigger(self):
        # 설계(2026-12-04): 예비 롤백은 모니터에 연결하지 않는다 — Bits 승인 요청과 겹치지 않게. 화면/API 수동 실행만.
        defn, _ = load("rollback-backend-api.json")
        triggers = defn["spec"]["triggers"]
        self.assertFalse(any("monitorTrigger" in t for t in triggers))
        self.assertTrue(any("apiTrigger" in t for t in triggers))
        wf = [w for w in dw.WORKFLOWS if w["file"] == "rollback-backend-api.json"][0]
        self.assertIsNone(wf["monitor"])

    def test_rollback_flow(self):
        defn, _ = load("rollback-backend-api.json")
        steps = {s["name"]: s for s in defn["spec"]["steps"]}
        nxt = lambda n, b="main": [e["nextStepName"] for e in steps[n]["outboundEdges"] if e["branchName"] == b]
        self.assertEqual(nxt("Resolve_env"), ["Check_env"])
        self.assertEqual(nxt("Check_env", "true"), ["Query_before_rollback"])
        self.assertEqual(nxt("Check_env", "false"), ["Notify_not_allowed"])
        self.assertEqual([h["fallbackStepName"] for h in steps["Query_before_rollback"]["errorHandlers"]],
                         ["Summarize_before_rollback"])
        self.assertEqual(steps["Summarize_before_rollback"].get("readinessGate"), {"thresholdType": "ANY"})
        self.assertEqual(nxt("Summarize_before_rollback"), ["Approve_rollback"])
        prompt = {p["name"]: p["value"] for p in steps["Approve_rollback"]["parameters"]}["promptText"]
        self.assertIn("현재 checkout 에러율", prompt)
        self.assertIn("{{ Steps.Summarize_before_rollback.data.error_rate }}", prompt)
        self.assertIn("1.0.0으로 롤백할까요", prompt)
        self.assertEqual(nxt("Approve_rollback", "approve"), ["Trigger_rollback"])
        trig = steps["Trigger_rollback"]
        params = {p["name"]: p["value"] for p in trig["parameters"]}
        self.assertEqual(params["workflowId"], "demo-deploy.yml")
        self.assertEqual(params["ref"], "main")
        self.assertEqual(params["inputs"], {"env_id": "{{ Steps.Resolve_env.data.env_id }}", "version": "1.0.0"})
        self.assertNotIn("connectionLabel", trig)
        self.assertEqual(nxt("Trigger_rollback"), ["Wait_after_rollback"])
        wait = {p["name"]: p["value"] for p in steps["Wait_after_rollback"]["parameters"]}
        self.assertEqual(wait["durationSeconds"], 180)
        self.assertEqual(nxt("Wait_after_rollback"), ["Query_after_rollback"])
        self.assertEqual([h["fallbackStepName"] for h in steps["Query_after_rollback"]["errorHandlers"]],
                         ["Summarize_after_rollback"])
        self.assertEqual(steps["Summarize_after_rollback"].get("readinessGate"), {"thresholdType": "ANY"})
        self.assertEqual(nxt("Summarize_after_rollback"), ["Report_rollback"])
        report = {p["name"]: p["value"] for p in steps["Report_rollback"]["parameters"]}["text"]
        self.assertIn("https://app.datadoghq.com/bits-ai/investigations", report)
        self.assertIn("{{ Steps.Summarize_after_rollback.data.error_rate }}", report)
        # 에러율은 조회 구간 전체의 에러 합 / 요청 합 (마지막 점 하나가 아니라)
        for name in ("Summarize_before_rollback", "Summarize_after_rollback"):
            script = steps[name]["parameters"][0]["value"]
            self.assertIn("sumValues(res, 0)", script, name)
            self.assertIn("sumValues(res, 1)", script, name)

    def test_rollback_queries_use_monitor_metric(self):
        # 예비 롤백이 보여 주는 에러율은 checkout 에러율 모니터와 같은 메트릭·resource여야 한다
        with open(os.path.join(ROOT, "datadog", "monitors", "checkout-error-rate.json"), encoding="utf-8") as f:
            mon = json.load(f)["query"]
        defn, raw = load("rollback-backend-api.json")
        for metric in re.findall(r"trace\.[a-z_.]+", mon):
            self.assertIn(metric, raw)
        self.assertIn("resource_name:post_/api/orders/checkout", raw)

    def test_error_queries_default_zero(self):
        # 리뷰(최종) #4: 에러가 없으면 errors 메트릭이 비어 모니터가 OK로 돌아오지 못한다 -> default_zero
        with open(os.path.join(ROOT, "datadog", "monitors", "checkout-error-rate.json"), encoding="utf-8") as f:
            mon = json.load(f)["query"]
        self.assertIn("default_zero(sum:trace.express.request.errors", mon)
        _, raw = load("rollback-backend-api.json")
        self.assertIn("default_zero(sum:trace.express.request.errors", raw)

    def test_final_reports_link_bits_ai_investigations(self):
        # 사용자 요청(2026-12-04): 마지막 보고에 Bits AI 자동 조사 링크 (시연 뒤 보여 주기)
        url = "https://app.datadoghq.com/bits-ai/investigations"
        for f, name in (("mitigate-widget.json", "Report_fixed"), ("mitigate-session.json", "Report_recovered")):
            defn, _ = load(f)
            st = [s for s in defn["spec"]["steps"] if s["name"] == name][0]
            self.assertIn(url, {p["name"]: p["value"] for p in st["parameters"]}["text"], name)

    def test_after_queries_fall_back_to_report(self):
        # 리뷰 Important 2: 대처 뒤 지표 조회가 실패해도 보고(와 1차의 두 번째 승인)는 나가야 한다
        pairs = {"mitigate-widget.json": [("Query_after_widget", "Summarize_after_widget"),
                                          ("Query_after_fix", "Summarize_after_fix")],
                 "mitigate-session.json": [("Query_after_kill", "Summarize_after_kill")]}
        for f, items in pairs.items():
            defn, _ = load(f)
            steps = {s["name"]: s for s in defn["spec"]["steps"]}
            for q, summ in items:
                with self.subTest(step=q):
                    self.assertEqual([h["fallbackStepName"] for h in steps[q].get("errorHandlers", [])], [summ])
                    self.assertEqual(steps[summ].get("readinessGate"), {"thresholdType": "ANY"})

    def test_p95_under_one_second_shows_ms(self):
        # 보고의 "p95 0.00초" 방지: 1초 미만은 ms로 표시
        for wf in dw.WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                for st in defn["spec"]["steps"]:
                    if st["name"].startswith("Summarize_"):
                        script = st["parameters"][0]["value"]
                        self.assertIn("fmtSec(p95)", script, st["name"])
                        self.assertIn("'ms'", script, st["name"])

    def test_every_trigger_step_is_behind_approval(self):
        for wf in dw.WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                steps = {s["name"]: s for s in defn["spec"]["steps"]}
                triggers = [n for n, s in steps.items() if s["actionId"] == TRIGGER_ACTION]
                self.assertTrue(triggers)
                start = defn["spec"]["triggers"][0]["startStepNames"]
                # 승인 단계의 approve 분기를 끊으면 GitHub 실행 단계에 도달할 수 없어야 한다
                seen, todo = set(), list(start)
                while todo:
                    n = todo.pop()
                    if n in seen:
                        continue
                    seen.add(n)
                    s = steps[n]
                    for e in s.get("outboundEdges", []):
                        if s["actionId"] == APPROVAL_ACTION and e["branchName"] == "approve":
                            continue
                        todo.append(e["nextStepName"])
                    for h in s.get("errorHandlers", []):
                        todo.append(h["fallbackStepName"])
                for t in triggers:
                    self.assertNotIn(t, seen)

    def test_check_flags_secret_like_values(self):
        defn, _ = load("mitigate-session.json")
        for secret in ["xoxb-123", "ghp_abc", "github_pat_abc", "123456789012",
                       "0f8fad5b-d9cb-469f-a165-70867728950e"]:
            with self.subTest(secret=secret):
                d = copy.deepcopy(defn)
                d["description"] = "x " + secret
                problems = dw.check_definition(d, json.dumps(d, ensure_ascii=False))
                self.assertTrue(problems)

    def test_check_flags_literal_slack_and_repo_values(self):
        # 리뷰 Important 3: teamId·channel·repository는 자리표시여야 한다 (public repo)
        defn, _ = load("mitigate-session.json")
        for field, value in (("teamId", "T0ABCDEFGH"), ("channel", "#데모"), ("repository", "someone/ringdog")):
            with self.subTest(field=field):
                d = copy.deepcopy(defn)
                for st in d["spec"]["steps"]:
                    for p in st.get("parameters", []):
                        if p["name"] == field:
                            p["value"] = value
                problems = dw.check_definition(d, json.dumps(d, ensure_ascii=False))
                self.assertTrue(any(field in p for p in problems), problems)

    def test_check_flags_slack_ids_and_emails(self):
        defn, _ = load("mitigate-session.json")
        for secret in ["C0ABCDEFGH", "U01ABCDEFG", "someone@example.com"]:
            with self.subTest(secret=secret):
                d = copy.deepcopy(defn)
                d["description"] = "x " + secret
                problems = dw.check_definition(d, json.dumps(d, ensure_ascii=False))
                self.assertTrue(problems)

    def test_render_substitutes_all(self):
        defn, _ = load("mitigate-widget.json")
        out = json.dumps(dw.render(defn, VALUES), ensure_ascii=False)
        self.assertNotRegex(out, r"<[A-Z_]+>")
        self.assertIn("TTEAM", out)
        self.assertIn("arin,arin2", out)
        self.assertIn("owner/repo", out)

    def test_render_rejects_leftover_placeholder(self):
        defn, _ = load("mitigate-widget.json")
        values = dict(VALUES)
        del values["SLACK_CHANNEL"]
        with self.assertRaises(ValueError):
            dw.render(defn, values)

    def test_handles_and_names(self):
        expected = {
            "mitigate-widget.json": ("ringdog 인기상품 장애 대응", "ringdog-mitigate-widget"),
            "mitigate-session.json": ("ringdog 배치 세션 종료", "ringdog-mitigate-session"),
            "rollback-backend-api.json": ("ringdog backend-api 롤백 (예비)", "ringdog-rollback-backend-api"),
        }
        for wf in dw.WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                name, handle = expected[wf["file"]]
                self.assertEqual(defn["name"], name)
                self.assertEqual(defn["spec"]["handle"], handle)
                self.assertEqual(wf["handle"], handle)
                self.assertIs(defn["published"], True)
                self.assertEqual(defn["spec"]["inputSchema"]["parameters"],
                                 [{"name": "env_name", "type": "STRING"}])
                self.assertEqual(defn["spec"]["triggers"][0]["startStepNames"], ["Resolve_env"])


WIDGET_LINE = ('{{#is_alert}}{{#is_exact_match "env.name" "demo-arin" "demo-arin2"}}'
               '@workflow-ringdog-mitigate-widget(env_name="{{env.name}}"){{/is_exact_match}}{{/is_alert}}')


class TriggerLineTest(unittest.TestCase):
    def test_build_line_exact(self):
        self.assertEqual(dw.build_trigger_line("ringdog-mitigate-widget", ["arin", "arin2"]), WIDGET_LINE)

    def test_is_trigger_line(self):
        self.assertTrue(dw.is_trigger_line(WIDGET_LINE))
        self.assertFalse(dw.is_trigger_line("@workflow-other"))
        self.assertFalse(dw.is_trigger_line("본문"))

    def test_upsert_appends(self):
        self.assertEqual(dw.upsert_trigger_line("본문", WIDGET_LINE), "본문\n" + WIDGET_LINE)

    def test_upsert_no_trailing_newline(self):
        self.assertEqual(dw.upsert_trigger_line("본문\n\n", WIDGET_LINE), "본문\n" + WIDGET_LINE)

    def test_upsert_replaces_old_line(self):
        old = dw.build_trigger_line("ringdog-mitigate-widget", ["old"])
        out = dw.upsert_trigger_line("줄1\n" + old + "\n줄2", WIDGET_LINE)
        self.assertEqual(out, "줄1\n줄2\n" + WIDGET_LINE)

    def test_upsert_is_idempotent(self):
        once = dw.upsert_trigger_line("본문\n둘째 줄", WIDGET_LINE)
        self.assertEqual(dw.upsert_trigger_line(once, WIDGET_LINE), once)
        self.assertEqual(once.count("@workflow-ringdog-mitigate-"), 1)

    def test_remove_restores_body(self):
        m = "본문\n둘째 줄\n"
        self.assertEqual(dw.remove_trigger_lines(dw.upsert_trigger_line(m, WIDGET_LINE)), m.rstrip("\n"))

    def test_unrelated_workflow_mention_kept(self):
        m = "본문\n@workflow-other(x=1)"
        out = dw.upsert_trigger_line(m, WIDGET_LINE)
        self.assertIn("@workflow-other(x=1)", out)
        self.assertNotIn("@workflow-other", dw.remove_trigger_lines(out).replace("@workflow-other(x=1)", ""))
        self.assertIn("@workflow-other(x=1)", dw.remove_trigger_lines(out))


WIDGET_MON = "[RingDog demo {{env.name}}] 인기상품 API 지연 지속"
SESSION_MON = "[RingDog demo {{env.name}}] DB 블로킹 세션 지속"


class FakeTransport:
    """호출을 기록하고 (method, 경로 접두사) 규칙에 맞는 응답을 돌려준다."""

    def __init__(self, workflows=None, monitors=None, fail=None):
        self.calls = []
        self.workflows = workflows if workflows is not None else []
        self.monitors = monitors if monitors is not None else [
            {"id": 1, "name": WIDGET_MON, "message": "위젯 본문"},
            {"id": 2, "name": SESSION_MON, "message": "세션 본문"},
        ]
        self.fail = fail or {}  # {(method, n번째 호출): status}
        self.count = {}
        self.next_id = 100

    def __call__(self, method, url, headers, body):
        path = url.split("datadoghq.com", 1)[1]
        data = json.loads(body.decode("utf-8")) if body else None
        self.calls.append((method, path, headers, data))
        n = self.count[method] = self.count.get(method, 0) + 1
        if (method, n) in self.fail:
            return self.fail[(method, n)], b'{"errors":["denied"]}'
        if method == "GET" and path.startswith("/api/v2/workflows"):
            return 200, json.dumps({"data": self.workflows}).encode()
        if method == "GET" and path.startswith("/api/v1/monitor"):
            from urllib.parse import unquote_plus
            name = unquote_plus(path.split("name=", 1)[1])
            return 200, json.dumps([m for m in self.monitors if name in m["name"]]).encode()
        if method == "POST":
            self.next_id += 1
            return 201, json.dumps({"data": {"id": "wf-%d" % self.next_id}}).encode()
        return 200, b"{}"

    def of(self, method):
        return [c for c in self.calls if c[0] == method]


def client(t):
    return dw.DatadogClient("datadoghq.com", "api-k", "app-k", transport=t)


class ApplyTest(unittest.TestCase):
    def test_apply_creates_then_links_monitors(self):
        t = FakeTransport()
        dw.apply(client(t), VALUES, DEFS_DIR)
        self.assertEqual(len(t.of("POST")), 3)
        self.assertEqual(t.of("POST")[0][3]["data"]["type"], "workflows")
        self.assertEqual(t.of("POST")[0][3]["data"]["attributes"]["name"], "ringdog 인기상품 장애 대응")
        puts = t.of("PUT")
        self.assertEqual([p[1] for p in puts], ["/api/v1/monitor/1", "/api/v1/monitor/2"])
        self.assertTrue(puts[0][3]["message"].endswith(WIDGET_LINE))
        self.assertTrue(puts[0][3]["message"].startswith("위젯 본문\n"))
        self.assertEqual(list(puts[0][3].keys()), ["message"])
        # 모니터 PUT은 Workflow 반영 뒤에만
        order = [c[0] for c in t.calls]
        self.assertLess(max(i for i, m in enumerate(order) if m == "POST"), order.index("PUT"))

    def test_apply_updates_existing(self):
        t = FakeTransport(workflows=[{"id": "wf-1", "attributes": {"name": "ringdog 인기상품 장애 대응"}}])
        dw.apply(client(t), VALUES, DEFS_DIR)
        patches = t.of("PATCH")
        self.assertEqual([p[1] for p in patches], ["/api/v2/workflows/wf-1"])
        self.assertEqual(patches[0][3]["data"]["id"], "wf-1")
        self.assertEqual(len(t.of("POST")), 2)  # 세션·예비 롤백 Workflow만 새로 생성

    def test_apply_aborts_on_duplicate_workflow(self):
        same = {"attributes": {"name": "ringdog 배치 세션 종료"}}
        t = FakeTransport(workflows=[dict(same, id="a"), dict(same, id="b")])
        with self.assertRaises(ValueError):
            dw.apply(client(t), VALUES, DEFS_DIR)
        self.assertEqual(t.of("POST") + t.of("PATCH") + t.of("PUT"), [])

    def test_apply_aborts_on_duplicate_monitor(self):
        mons = [{"id": 1, "name": WIDGET_MON, "message": "a"}, {"id": 3, "name": WIDGET_MON, "message": "b"},
                {"id": 2, "name": SESSION_MON, "message": "c"}]
        t = FakeTransport(monitors=mons)
        with self.assertRaises(ValueError):
            dw.apply(client(t), VALUES, DEFS_DIR)
        self.assertEqual(t.of("PUT"), [])
        # 리뷰 Important 1: 모니터 중복이면 Workflow도 바꾸지 않는다 (읽기를 모두 끝낸 뒤 쓰기)
        self.assertEqual(t.of("POST") + t.of("PATCH"), [])

    def test_apply_ignores_monitors_with_longer_names(self):
        mons = [{"id": 9, "name": WIDGET_MON + " (copy)", "message": "x"},
                {"id": 1, "name": WIDGET_MON, "message": "a"}, {"id": 2, "name": SESSION_MON, "message": "c"}]
        t = FakeTransport(monitors=mons)
        dw.apply(client(t), VALUES, DEFS_DIR)
        self.assertEqual([p[1] for p in t.of("PUT")], ["/api/v1/monitor/1", "/api/v1/monitor/2"])

    def test_apply_stops_before_monitors_on_workflow_error(self):
        t = FakeTransport(fail={("POST", 2): 403})
        with self.assertRaises(dw.ApiError) as cm:
            dw.apply(client(t), VALUES, DEFS_DIR)
        self.assertEqual(cm.exception.status, 403)
        self.assertEqual(t.of("PUT"), [])

    def test_apply_rejects_bad_envs_before_any_call(self):
        t = FakeTransport()
        with self.assertRaises(ValueError):
            dw.apply(client(t), dict(VALUES, WORKFLOW_ENVS="Arin"), DEFS_DIR)
        self.assertEqual(t.calls, [])

    def test_delete_unlinks_then_deletes(self):
        line = dw.build_trigger_line("ringdog-mitigate-widget", ["arin"])
        mons = [{"id": 1, "name": WIDGET_MON, "message": "위젯 본문\n" + line},
                {"id": 2, "name": SESSION_MON, "message": "세션 본문"}]
        t = FakeTransport(workflows=[{"id": "wf-1", "attributes": {"name": "ringdog 인기상품 장애 대응"}}], monitors=mons)
        dw.delete(client(t), VALUES, DEFS_DIR)
        puts = t.of("PUT")
        self.assertEqual(puts[0][3]["message"], "위젯 본문")
        self.assertEqual([d[1] for d in t.of("DELETE")], ["/api/v2/workflows/wf-1"])
        order = [c[0] for c in t.calls]
        self.assertLess(order.index("PUT"), order.index("DELETE"))

    def test_apply_skips_monitor_for_unlinked_workflow(self):
        t = FakeTransport()
        lines = dw.apply(client(t), VALUES, DEFS_DIR)
        names = [c[3]["data"]["attributes"]["name"] for c in t.of("POST")]
        self.assertIn("ringdog backend-api 롤백 (예비)", names)
        mon_gets = [c[1] for c in t.of("GET") if c[1].startswith("/api/v1/monitor")]
        self.assertEqual(len(mon_gets), 2)  # 위젯·세션 모니터만 조회
        self.assertEqual([p[1] for p in t.of("PUT")], ["/api/v1/monitor/1", "/api/v1/monitor/2"])
        self.assertIn("모니터 연결 없음(수동 실행): ringdog backend-api 롤백 (예비)", lines)

    def test_delete_skips_monitor_for_unlinked_workflow(self):
        t = FakeTransport(workflows=[{"id": "wf-9", "attributes": {"name": "ringdog backend-api 롤백 (예비)"}}])
        dw.delete(client(t), VALUES, DEFS_DIR)
        mon_gets = [c[1] for c in t.of("GET") if c[1].startswith("/api/v1/monitor")]
        self.assertEqual(len(mon_gets), 2)
        self.assertEqual([d[1] for d in t.of("DELETE")], ["/api/v2/workflows/wf-9"])

    def test_request_headers(self):
        t = FakeTransport()
        client(t).request("GET", "/api/v2/workflows")
        method, path, headers, _ = t.calls[0]
        self.assertEqual(headers["DD-API-KEY"], "api-k")
        self.assertEqual(headers["DD-APPLICATION-KEY"], "app-k")
        self.assertEqual(headers["Content-Type"], "application/json")


class MainTest(unittest.TestCase):
    def test_main_missing_env_lists_names(self):
        import io
        from contextlib import redirect_stderr, redirect_stdout
        env = {"DD_API_KEY": "secret-api", "SLACK_CHANNEL": "#c", "GITHUB_CONNECTION_ID": "conn-secret",
               "WORKFLOW_ENVS": "arin"}
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = dw.main(["apply"], environ=env)
        text = out.getvalue() + err.getvalue()
        self.assertEqual(code, 2)
        self.assertIn("DD_APP_KEY", text)
        self.assertIn("SLACK_TEAM_ID", text)
        self.assertNotIn("secret-api", text)
        self.assertNotIn("conn-secret", text)

    def test_main_check_needs_no_env(self):
        import io
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()):
            self.assertEqual(dw.main(["check"], environ={}), 0)


if __name__ == "__main__":
    unittest.main()
