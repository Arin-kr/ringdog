"""scripts/datadog_workflows.py 테스트 (네트워크 없음).

실행 (WSL): bash scripts/tests/datadog-workflows-test.sh
"""
import copy
import json
import os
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
    "GITHUB_CONNECTION_ID": "conn-x",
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

    def test_render_substitutes_all(self):
        defn, _ = load("mitigate-widget.json")
        out = json.dumps(dw.render(defn, VALUES), ensure_ascii=False)
        self.assertNotRegex(out, r"<[A-Z_]+>")
        self.assertIn("TTEAM", out)
        self.assertIn("conn-x", out)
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


if __name__ == "__main__":
    unittest.main()
