from pathlib import Path
import sys
import tempfile
import unittest

from tarai_mawashi_bench.runner import run_trial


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


class RunnerTest(unittest.TestCase):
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

    def test_mcp_reads_and_verifies_at_the_same_budget_boundary(self):
        mcp_agent = r"""
import json
from pathlib import Path
import re
import subprocess
import sys

from tarai_mawashi_bench.scenarios import mcp_desk

assert "desk ツール" in sys.stdin.read()
assert not Path("desk").exists()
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
    page = call("tools/call", name="read", arguments={"path": "docs/start.md"})
    path = re.search(r"→ (docs/.*)", page["content"][0]["text"])[1]
    page = call("tools/call", name="read", arguments={"path": path})
    key = re.search(r"feature_[a-f0-9]+", page["content"][0]["text"])[0]
    code = re.search(r"検証コード `([a-f0-9]+)`", page["content"][0]["text"])[1]
    result = call("tools/call", name="apply_and_verify", arguments={"key": key, "code": code})
    assert result["isError"] == (sys.argv[1] == "2")
    server.stdin.close()

print(json.dumps({"type": "turn.completed"}))
"""
        for limit in (2, 3):
            with self.subTest(limit=limit), tempfile.TemporaryDirectory(prefix="tarai-mcp-", dir="/tmp") as root:
                spec = {
                    "condition": "normal", "depth": 2, "seed": "mock", "desk_limit": limit,
                    "seconds": 8, "provider": "codex", "model": "gpt-6.2-astra",
                }
                result = run_trial(spec, Path(root), [sys.executable, "-c", mcp_agent, str(limit)],
                                   {"PATH": "/usr/bin:/bin"}, "mock", mcp=True)
                self.assertEqual(result["stop"], "agent_finished" if limit == 3 else "desk_budget")
                self.assertEqual(result["verify_passed"], limit == 3)
                self.assertEqual(result["config_correct"], limit == 3)
                self.assertEqual(result["score"]["desk_operations"], limit)
