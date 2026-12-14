import json
import unittest

from tarai_mawashi_bench.agents import commands as agent


DESK = ["/runtime/python", "/runtime/mcp_desk.py", "/trial/.desk"]


class AgentCommandTest(unittest.TestCase):
    def test_agent_commands_and_claude_telemetry(self):
        self.assertIn("--ephemeral", agent.command("codex", "gpt-6.2-astra", "medium", desk=DESK))
        command = agent.command("claude", "claude-fable-5-2", "xhigh", desk=DESK)
        self.assertIn("--no-session-persistence", command)
        self.assertEqual(command[command.index("--effort") + 1], "xhigh")
        self.assertFalse(agent.versions_ok("claude", "2.1.308"))
        self.assertTrue(agent.versions_ok("claude", "2.1.321"))
        self.assertFalse(agent.versions_ok("codex", "0.177.0", model="gpt-6.3-astra"))
        self.assertTrue(agent.versions_ok("codex", "0.177.1", model="gpt-6.3-astra"))
        entries = [
            {"type": "system", "subtype": "init", "model": "claude-fable-5-2"},
            {"type": "assistant", "message": {"model": "claude-opus-5-5",
                "content": [{"type": "tool_use", "id": "one"}]}},
            {"type": "result", "subtype": "success", "result": "done"},
        ]
        parsed = agent.summarize_events("claude", entries)
        self.assertEqual(parsed["native_tool_calls"], 1)
        self.assertEqual(parsed["models_reported"], ["claude-fable-5-2", "claude-opus-5-5"])

    def test_mcp_commands_advertise_only_the_shared_desk(self):
        codex = agent.command("codex", "gpt-6.2-sol", "medium", desk=DESK)
        self.assertIn("shell_tool", codex)
        self.assertIn('mcp_servers.desk.default_tools_approval_mode="approve"', codex)

        claude = agent.command("claude", "claude-opus-5-5", "medium", desk=DESK)
        self.assertEqual(claude[claude.index("--tools") + 1], "")
        self.assertIn("--no-session-persistence", claude)
        self.assertIn("--restricted", claude)
        self.assertNotIn("--bare", claude)
        config = json.loads(claude[claude.index("--mcp-config") + 1])
        self.assertEqual(list(config["mcpServers"]), ["desk"])
