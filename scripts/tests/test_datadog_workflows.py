"""scripts/datadog_workflows.py 테스트 (네트워크 없음).

실행 (WSL): bash scripts/tests/datadog-apply-test.sh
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

# 공유 repo로 내보낸 트리에는 시나리오 ② 예비 롤백 정의가 없다
PRESENT_WORKFLOWS = [w for w in dw.WORKFLOWS if os.path.exists(os.path.join(DEFS_DIR, w["file"]))]
NEEDS_SCEN2 = unittest.skipUnless(len(PRESENT_WORKFLOWS) == len(dw.WORKFLOWS), "시나리오 ② 파일 없음(공유 repo)")

VALUES = {
    "SLACK_TEAM_ID": "TTEAM",
    "SLACK_CHANNEL": "#chan",
    "GITHUB_REPO": "owner/repo",
    "WORKFLOW_ENVS": "arin,arin2",
    "HANDLE_PREFIX": "ringdog",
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

    def test_parse_envs_star_means_all(self):
        # 공유 프로필: 모든 demo-<id> (제외 env는 모니터 쿼리가 걸러 낸다)
        self.assertIsNone(dw.parse_envs("*"))

    def test_parse_envs_rejects_bad_values(self):
        for bad in ["", " arin", "Arin", "demo", "arin,,x", "a", "arin,demo"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    dw.parse_envs(bad)


class DefinitionTest(unittest.TestCase):
    def test_definitions_pass_check(self):
        for wf in PRESENT_WORKFLOWS:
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
        for wf in PRESENT_WORKFLOWS:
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
        for wf in PRESENT_WORKFLOWS:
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
        for wf in PRESENT_WORKFLOWS:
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

    @NEEDS_SCEN2
    def test_rollback_definition_has_no_monitor_trigger(self):
        # 설계(2026-12-04): 예비 롤백은 모니터에 연결하지 않는다 — Bits 승인 요청과 겹치지 않게. 화면/API 수동 실행만.
        defn, _ = load("rollback-backend-api.json")
        triggers = defn["spec"]["triggers"]
        self.assertFalse(any("monitorTrigger" in t for t in triggers))
        self.assertTrue(any("apiTrigger" in t for t in triggers))
        wf = [w for w in dw.WORKFLOWS if w["file"] == "rollback-backend-api.json"][0]
        self.assertIsNone(wf["monitor_def"])
        self.assertEqual(wf["scenario"], 2)

    @NEEDS_SCEN2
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

    @NEEDS_SCEN2
    def test_rollback_queries_use_monitor_metric(self):
        # 예비 롤백이 보여 주는 에러율은 checkout 에러율 모니터와 같은 메트릭·resource여야 한다
        with open(os.path.join(ROOT, "datadog", "monitors", "checkout-error-rate.json"), encoding="utf-8") as f:
            mon = json.load(f)["query"]
        defn, raw = load("rollback-backend-api.json")
        for metric in re.findall(r"trace\.[a-z_.]+", mon):
            self.assertIn(metric, raw)
        self.assertIn("resource_name:post_/api/orders/checkout", raw)

    @NEEDS_SCEN2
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
        for wf in PRESENT_WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                for st in defn["spec"]["steps"]:
                    if st["name"].startswith("Summarize_"):
                        script = st["parameters"][0]["value"]
                        self.assertIn("fmtSec(p95)", script, st["name"])
                        self.assertIn("'ms'", script, st["name"])

    def test_every_trigger_step_is_behind_approval(self):
        for wf in PRESENT_WORKFLOWS:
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
        # 이어 붙여 쓴다: 내보내기 민감값 검사(export-share.sh)가 테스트 값에 걸리지 않게
        for secret in ["xox" + "b-123", "gh" + "p_abc", "github" + "_pat_abc", "1234567" + "89012",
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
            "mitigate-widget.json": ("인기상품 장애 대응", "mitigate-widget", "trending-p95", 1),
            "mitigate-session.json": ("배치 세션 종료", "mitigate-session", "db-blocking-sessions", 1),
            "rollback-backend-api.json": ("backend-api 롤백 (예비)", "rollback-backend-api", None, 2),
        }
        for prefix in ("ringdog", "ringdog-share"):
            for wf in PRESENT_WORKFLOWS:
                with self.subTest(file=wf["file"], prefix=prefix):
                    defn, _ = load(wf["file"])
                    title, suffix, mon, scen = expected[wf["file"]]
                    r = dw.render(defn, dict(VALUES, HANDLE_PREFIX=prefix))
                    self.assertEqual(r["name"], "%s %s" % (prefix, title))
                    self.assertEqual(r["spec"]["handle"], "%s-%s" % (prefix, suffix))
                    self.assertEqual(dw.handle(prefix, wf), "%s-%s" % (prefix, suffix))
                    self.assertEqual((wf["suffix"], wf["monitor_def"], wf["scenario"]), (suffix, mon, scen))
                    self.assertIs(defn["published"], True)
                    self.assertEqual(defn["spec"]["inputSchema"]["parameters"],
                                     [{"name": "env_name", "type": "STRING"}])
                    self.assertEqual(defn["spec"]["triggers"][0]["startStepNames"], ["Resolve_env"])

    def test_resolve_env_accepts_star(self):
        # WORKFLOW_ENVS='*'(공유)이면 허용 목록 검사를 건너뛴다. 형식 검사는 그대로.
        for wf in PRESENT_WORKFLOWS:
            with self.subTest(file=wf["file"]):
                defn, _ = load(wf["file"])
                script = {s["name"]: s for s in defn["spec"]["steps"]}["Resolve_env"]["parameters"][0]["value"]
                self.assertIn("allowed[0] !== '*' && !allowed.includes(id)", script)


WIDGET_LINE = ('{{#is_alert}}{{#is_exact_match "env.name" "demo-arin" "demo-arin2"}}'
               '@workflow-ringdog-mitigate-widget(env_name="{{env.name}}"){{/is_exact_match}}{{/is_alert}}')


class TriggerLineTest(unittest.TestCase):
    def test_build_line_exact(self):
        self.assertEqual(dw.build_trigger_line("ringdog-mitigate-widget", ["arin", "arin2"]), WIDGET_LINE)

    def test_is_trigger_line(self):
        self.assertTrue(dw.is_trigger_line(WIDGET_LINE, "ringdog"))
        self.assertFalse(dw.is_trigger_line("@workflow-other", "ringdog"))
        self.assertFalse(dw.is_trigger_line("본문", "ringdog"))

    def test_upsert_appends(self):
        self.assertEqual(dw.upsert_trigger_line("본문", WIDGET_LINE, "ringdog"), "본문\n" + WIDGET_LINE)

    def test_upsert_no_trailing_newline(self):
        self.assertEqual(dw.upsert_trigger_line("본문\n\n", WIDGET_LINE, "ringdog"), "본문\n" + WIDGET_LINE)

    def test_upsert_replaces_old_line(self):
        old = dw.build_trigger_line("ringdog-mitigate-widget", ["old"])
        out = dw.upsert_trigger_line("줄1\n" + old + "\n줄2", WIDGET_LINE, "ringdog")
        self.assertEqual(out, "줄1\n줄2\n" + WIDGET_LINE)

    def test_upsert_is_idempotent(self):
        once = dw.upsert_trigger_line("본문\n둘째 줄", WIDGET_LINE, "ringdog")
        self.assertEqual(dw.upsert_trigger_line(once, WIDGET_LINE, "ringdog"), once)
        self.assertEqual(once.count("@workflow-ringdog-mitigate-"), 1)

    def test_remove_restores_body(self):
        m = "본문\n둘째 줄\n"
        self.assertEqual(dw.remove_trigger_lines(dw.upsert_trigger_line(m, WIDGET_LINE, "ringdog"), "ringdog"), m.rstrip("\n"))

    def test_unrelated_workflow_mention_kept(self):
        m = "본문\n@workflow-other(x=1)"
        out = dw.upsert_trigger_line(m, WIDGET_LINE, "ringdog")
        self.assertIn("@workflow-other(x=1)", out)
        self.assertNotIn("@workflow-other", dw.remove_trigger_lines(out, "ringdog").replace("@workflow-other(x=1)", ""))
        self.assertIn("@workflow-other(x=1)", dw.remove_trigger_lines(out, "ringdog"))


SHARE_LINE = '{{#is_alert}}@workflow-ringdog-share-mitigate-widget(env_name="{{env.name}}"){{/is_alert}}'


class ProfileTriggerLineTest(unittest.TestCase):
    def test_trigger_mark(self):
        self.assertEqual(dw.trigger_mark("ringdog-share"), "@workflow-ringdog-share-mitigate-")

    def test_trigger_line_share_star(self):
        self.assertEqual(dw.build_trigger_line("ringdog-share-mitigate-widget", None), SHARE_LINE)

    def test_star_line_is_trigger_line(self):
        self.assertTrue(dw.is_trigger_line(SHARE_LINE, "ringdog-share"))
        self.assertFalse(dw.is_trigger_line(SHARE_LINE, "ringdog"))

    def test_dev_line_not_share_line(self):
        self.assertFalse(dw.is_trigger_line(WIDGET_LINE, "ringdog-share"))

    def test_remove_only_own_prefix(self):
        msg = "body\n" + WIDGET_LINE + "\n" + SHARE_LINE
        out = dw.remove_trigger_lines(msg, "ringdog-share")
        self.assertIn("@workflow-ringdog-mitigate-widget", out)
        self.assertNotIn("@workflow-ringdog-share-", out)

    def test_upsert_star_replaces_star(self):
        once = dw.upsert_trigger_line("본문", SHARE_LINE, "ringdog-share")
        self.assertEqual(dw.upsert_trigger_line(once, SHARE_LINE, "ringdog-share"), "본문\n" + SHARE_LINE)


if __name__ == "__main__":
    unittest.main()
