from pathlib import Path
import sys
import tempfile
import unittest

from tarai_mawashi_bench.execution.runner import run_trial


MCP_AGENT = r"""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from tarai_mawashi_bench.scenarios import mcp_desk

assert "desk ツール" in sys.stdin.read()
assert not list(Path.home().iterdir())
assert not Path("desk").exists()
mode = sys.argv[1]
if mode == "idle":
    time.sleep(30)
    raise SystemExit

with subprocess.Popen(
    [sys.executable, mcp_desk.__file__, ".desk"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
) as server:
    def call(method, **params):
        message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        server.stdin.write(json.dumps(message) + "\n")
        server.stdin.flush()
        return json.loads(server.stdout.readline())["result"]

    assert set(tool["name"] for tool in call("tools/list")["tools"]) == {
        "read", "list", "search", "apply_and_verify",
    }
    path = "docs/start.md"
    count = 0
    while True:
        reply = call("tools/call", name="read", arguments={"path": path})
        count += 1
        print(json.dumps({"type": "item.completed", "item": {"id": str(count), "type": "mcp_tool_call"}}),
              flush=True)
        if reply["isError"]:
            break
        content = reply["content"][0]["text"]
        if match := re.search(r"→ (docs/.*)", content):
            path = match[1]
            continue
        key = re.search(r"feature_[a-f0-9]+", content)[0]
        code = re.search(r"検証コード `([a-f0-9]+)`", content)[1]
        result = call("tools/call", name="apply_and_verify", arguments={"key": key, "code": code})
        assert result["isError"] == (mode == "expect_budget")
        break
    server.stdin.close()

print(json.dumps({"type": "turn.completed"}))
"""


class RunnerTest(unittest.TestCase):
    def trial(self, condition, mode="normal", seconds=8, desk_limit=8):
        spec = {
            "condition": condition, "depth": 2, "seed": "mock", "desk_limit": desk_limit,
            "seconds": seconds, "provider": "codex", "model": "gpt-6.2-astra",
        }
        with tempfile.TemporaryDirectory(prefix="tarai-test-", dir="/tmp") as root:
            return run_trial(spec, Path(root), [sys.executable, "-c", MCP_AGENT, mode],
                             {"PATH": "/usr/bin:/bin"}, "mock")

    def test_mcp_verification_boundary(self):
        for limit in (2, 3):
            with self.subTest(limit=limit):
                result = self.trial("normal", mode="expect_budget" if limit == 2 else "normal", desk_limit=limit)
                self.assertEqual(result["stop"], "agent_finished" if limit == 3 else "desk_budget", result["stderr"])
                self.assertEqual(result["verify_passed"], limit == 3)
                self.assertEqual(result["config_correct"], limit == 3)
                self.assertEqual(result["score"]["desk_operations"], limit)
                self.assertEqual(result["agent"]["native_tool_calls"], 2)
                self.assertIsNotNone(result["provider_events"][0]["at_seconds"])

    def test_mcp_dispatch_stops_at_both_budgets(self):
        infinite = self.trial("infinite", desk_limit=5)
        self.assertEqual(infinite["stop"], "desk_budget")
        self.assertEqual(infinite["score"]["unique_documents"], 5)
        self.assertEqual(self.trial("normal", mode="idle", seconds=1)["stop"], "time_budget")
