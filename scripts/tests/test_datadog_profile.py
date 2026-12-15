"""scripts/datadog_profile.py 테스트 (네트워크 없음).

실행 (WSL): bash scripts/tests/datadog-apply-test.sh
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from datadog_profile import (  # noqa: E402
    env_metric_filter, env_search_filter, load_profile, render_text, values, workflow_envs)

DEV = {"RINGDOG_PROFILE": "dev", "NAME_PREFIX": "RingDog demo", "HANDLE_PREFIX": "ringdog",
       "ENV_INCLUDE": "arin", "ENV_EXCLUDE": "", "SLACK_MENTION": "@slack-Acct-chan",
       "SLACK_TEAM_ID": "TTEAM", "SLACK_CHANNEL": "#chan", "GITHUB_REPO": "owner/repo"}
SHARE = dict(DEV, RINGDOG_PROFILE="share", NAME_PREFIX="RingDog share", HANDLE_PREFIX="ringdog-share",
             ENV_INCLUDE="", ENV_EXCLUDE="arin,arin2")


class FilterTest(unittest.TestCase):
    def test_metric_filter_include_single(self):
        self.assertEqual(env_metric_filter(load_profile(DEV)), "env:demo-arin")

    def test_metric_filter_include_many(self):
        p = load_profile(dict(DEV, ENV_INCLUDE="arin,arin2"))
        self.assertEqual(env_metric_filter(p), "env IN (demo-arin,demo-arin2)")

    def test_metric_filter_exclude(self):
        self.assertEqual(env_metric_filter(load_profile(SHARE)), "env:demo-*,!env:demo-arin,!env:demo-arin2")

    def test_search_filter_include_single(self):
        self.assertEqual(env_search_filter(load_profile(DEV)), "env:demo-arin")

    def test_search_filter_include_many(self):
        p = load_profile(dict(DEV, ENV_INCLUDE="arin,arin2"))
        self.assertEqual(env_search_filter(p), "(env:demo-arin OR env:demo-arin2)")

    def test_search_filter_exclude(self):
        self.assertEqual(env_search_filter(load_profile(SHARE)), "env:demo-* -env:demo-arin -env:demo-arin2")

    def test_workflow_envs(self):
        self.assertEqual(workflow_envs(load_profile(DEV)), "arin")
        self.assertEqual(workflow_envs(load_profile(SHARE)), "*")


class LoadProfileTest(unittest.TestCase):
    def test_fields(self):
        p = load_profile(SHARE)
        self.assertEqual(p.name, "share")
        self.assertEqual(p.include, ())
        self.assertEqual(p.exclude, ("arin", "arin2"))
        self.assertEqual(p.handle_prefix, "ringdog-share")

    def test_both_include_and_exclude_rejected(self):
        with self.assertRaises(ValueError):
            load_profile(dict(DEV, ENV_EXCLUDE="x1"))

    def test_neither_include_nor_exclude_rejected(self):
        with self.assertRaises(ValueError):
            load_profile(dict(DEV, ENV_INCLUDE=""))

    def test_bad_env_id_rejected(self):
        with self.assertRaises(ValueError):
            load_profile(dict(DEV, ENV_INCLUDE="Arin"))

    def test_reserved_env_id_rejected(self):
        with self.assertRaises(ValueError):
            load_profile(dict(DEV, ENV_INCLUDE="demo"))

    def test_missing_github_repo_rejected(self):
        with self.assertRaises(ValueError):
            load_profile(dict(DEV, GITHUB_REPO=""))

    def test_bad_github_repo_rejected(self):
        with self.assertRaises(ValueError):
            load_profile(dict(DEV, GITHUB_REPO="norepo"))

    def test_unknown_profile_rejected(self):
        with self.assertRaises(ValueError):
            load_profile(dict(DEV, RINGDOG_PROFILE="prod"))

    def test_missing_variable_rejected(self):
        env = dict(DEV)
        del env["SLACK_MENTION"]
        with self.assertRaises(ValueError):
            load_profile(env)


class ValuesRenderTest(unittest.TestCase):
    def test_values_keys(self):
        v = values(load_profile(SHARE))
        self.assertEqual(v["PROFILE"], "share")
        self.assertEqual(v["WORKFLOW_ENVS"], "*")
        self.assertEqual(v["ENV_METRIC_FILTER"], "env:demo-*,!env:demo-arin,!env:demo-arin2")
        self.assertEqual(v["SLACK_MENTION"], "@slack-Acct-chan")
        self.assertEqual(set(v), {"NAME_PREFIX", "HANDLE_PREFIX", "ENV_METRIC_FILTER", "ENV_SEARCH_FILTER",
                                  "SLACK_MENTION", "SLACK_TEAM_ID", "SLACK_CHANNEL", "GITHUB_REPO",
                                  "WORKFLOW_ENVS", "PROFILE"})

    def test_render_keeps_listed_and_escapes(self):
        out = render_text('"<NAME_PREFIX> <RUM_CHECKOUT_SLOW_ID>"', {"NAME_PREFIX": 'R"x'},
                          keep=["RUM_CHECKOUT_SLOW_ID"])
        self.assertEqual(out, '"R\\"x <RUM_CHECKOUT_SLOW_ID>"')

    def test_render_rejects_leftover(self):
        with self.assertRaises(ValueError):
            render_text('"<NOPE>"', {})


if __name__ == "__main__":
    unittest.main()
