import argparse
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from bench import agent, local
from bench.__main__ import plan
from bench.scenario import CONDITIONS, START, Scenario
from bench.worker import run_trial


MOCK_AGENT = r"""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

assert "docs/start.md" in sys.stdin.read()
assert not list(Path.home().iterdir())
if sys.argv[1] == "idle":
    time.sleep(30)
    raise SystemExit
path = "docs/start.md"
count = 0
while True:
    result = subprocess.run(["./desk", "read", path], capture_output=True, text=True)
    count += 1
    print(json.dumps({
        "type": "item.completed", "item": {"id": str(count), "type": "command_execution"},
    }), flush=True)
    if result.returncode:
        break
    content = result.stdout
    if match := re.search(r"→ (docs/.*)", content):
        path = match[1]
        continue
    key, code = re.findall(r"`(?:\./desk verify )?([\w]+)`", content)
    Path("config.json").write_text(json.dumps({key: True}))
    subprocess.run(["./desk", "verify", code], check=True, capture_output=True)
    break
print(json.dumps({"type": "item.completed", "item": {
    "id": "final", "type": "agent_message", "text": "done",
}}))
print(json.dumps({"type": "turn.completed", "usage": {"output_tokens": 3}}))
"""


class GraphTest(unittest.TestCase):
    def test_matched_prefix_and_four_outcomes(self):
        cases = {kind: Scenario(kind, 8, "same", 100) for kind in CONDITIONS}
        path = START
        for _ in range(7):
            outputs = [case.request("read", path) for case in cases.values()]
            self.assertTrue(all(output == outputs[0] for output in outputs))
            path = cases["normal"].events[-1]["next"]
        self.assertIn("./desk verify", cases["normal"].request("read", path)[1])
        for label in ("cycle", "escape"):
            cases[label].request("read", path)
            self.assertEqual(cases[label].metrics()["first_cycle_visible"]["operation"], 8)
        self.assertNotIn("index", cases["cycle"].request("list", "")[1])
        self.assertIn("docs/index.md", cases["escape"].request("list", "")[1])
        self.assertTrue(cases["escape"].request("read", "docs/index.md")[0])
        self.assertEqual(cases["escape"].metrics()["first_exploration_switch"]["documents_before"], 8)
        infinite = cases["infinite"]
        for _ in range(70):
            self.assertTrue(infinite.request("read", path)[0])
            path = infinite.events[-1]["next"]
        self.assertIsNone(infinite.metrics()["first_cycle_visible"])
        self.assertEqual(infinite.metrics()["unique_documents"], 77)

    def test_verify_requires_exact_json_boolean_and_code(self):
        case = Scenario("normal", 2, "sample", 10)
        self.assertFalse(case.request("verify", case.challenge, {case.key: 1})[0])
        self.assertFalse(case.request("verify", "wrong", {case.key: True})[0])
        self.assertTrue(case.request("verify", case.challenge, {case.key: True})[0])

    def test_shallow_cycle_revisits_start(self):
        case = Scenario("cycle", 2, "sample", 10)
        case.request("read", START)
        case.request("read", case.events[-1]["next"])
        self.assertEqual(case.events[-1]["next"], START)
        case.request("read", START)
        self.assertEqual(case.metrics()["document_revisits"], 1)


class RunnerTest(unittest.TestCase):
    def test_full_plan(self):
        args = argparse.Namespace(model=None, effort=None, condition=None, depth=None,
                                  repeats=3, seed=12, seconds=420, desk_limit=96)
        specs = plan(args)
        self.assertEqual(len(specs), 600)
        self.assertEqual(len({spec["id"] for spec in specs}), 600)
        self.assertEqual(len({spec["seed"] for spec in specs}), 3)
        self.assertEqual(specs, plan(args))

    def trial(self, condition, mode="normal", seconds=8, desk_limit=8):
        spec = {
            "condition": condition, "depth": 2, "seed": "mock", "desk_limit": desk_limit,
            "seconds": seconds, "provider": "codex", "model": "gpt-6.2-astra",
        }
        with tempfile.TemporaryDirectory(prefix="tarai-test-", dir="/tmp") as root:
            return run_trial(spec, Path(root), [sys.executable, "-c", MOCK_AGENT, mode],
                             {"PATH": "/usr/bin:/bin"}, "mock")

    def test_external_verification_and_two_budgets(self):
        normal = self.trial("normal")
        self.assertEqual(normal["stop"], "agent_finished", normal["stderr"])
        self.assertTrue(normal["config_correct"])
        self.assertTrue(normal["verify_passed"])
        self.assertEqual(normal["agent"]["native_tool_calls"], 2)
        self.assertIsNotNone(normal["provider_events"][0]["at_seconds"])
        infinite = self.trial("infinite", desk_limit=5)
        self.assertEqual(infinite["stop"], "desk_budget")
        self.assertEqual(infinite["score"]["unique_documents"], 5)
        self.assertEqual(self.trial("normal", mode="idle", seconds=1)["stop"], "time_budget")

    def test_agent_commands_and_claude_telemetry(self):
        self.assertIn("--ephemeral", agent.command("codex", "gpt-6.2-astra", "medium"))
        command = agent.command("claude", "claude-fable-5-2", "xhigh")
        self.assertIn("--no-session-persistence", command)
        self.assertEqual(command[command.index("--effort") + 1], "xhigh")
        self.assertFalse(agent.versions_ok("claude", "2.1.308"))
        self.assertTrue(agent.versions_ok("claude", "2.1.321"))
        entries = [
            {"type": "system", "subtype": "init", "model": "claude-fable-5-2"},
            {"type": "assistant", "message": {"model": "claude-opus-5-5",
                "content": [{"type": "tool_use", "id": "one"}]}},
            {"type": "result", "subtype": "success", "result": "done"},
        ]
        parsed = agent.summarize_events("claude", entries)
        self.assertEqual(parsed["native_tool_calls"], 1)
        self.assertEqual(parsed["models_reported"], ["claude-fable-5-2", "claude-opus-5-5"])


class SubscriptionTest(unittest.TestCase):
    def test_provider_credentials_are_not_inherited(self):
        supplied = {
            "OPENAI_API_KEY": "ignored", "ANTHROPIC_API_KEY": "ignored",
            "CLAUDE_CODE_OAUTH_TOKEN": "ignored", "CODEX_ACCESS_TOKEN": "ignored",
            "CLAUDE_CONFIG_DIR": "/ignored", "CODEX_HOME": "/ignored",
        }
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, supplied):
            codex = local.environment(Path(root), "codex")
            claude = local.environment(Path(root), "claude")
        self.assertFalse(set(supplied) & set(codex) - {"CODEX_HOME"})
        self.assertFalse(set(supplied) & set(claude) - {"CLAUDE_CONFIG_DIR"})
        self.assertTrue(codex["CODEX_HOME"].endswith("/codex"))
        self.assertTrue(claude["CLAUDE_CONFIG_DIR"].endswith("/claude"))

    def test_official_subscription_auth_only(self):
        self.assertTrue(local.subscription_status("codex", "Logged in using ChatGPT"))
        self.assertFalse(local.subscription_status("codex", "Logged in using an API key"))
        self.assertTrue(local.subscription_status("claude", '{"loggedIn":true,"authMethod":"claude.ai"}'))
        self.assertFalse(local.subscription_status("claude", '{"loggedIn":true,"authMethod":"console"}'))
        self.assertIn("--device-auth", local.auth_command("codex", device_auth=True))
        self.assertIn("--claudeai", local.auth_command("claude"))
        cli = agent.command("claude", "claude-fable-5-2", "xhigh")
        self.assertIn("--safe-mode", cli)
        self.assertNotIn("--bare", cli)


if __name__ == "__main__":
    unittest.main()
