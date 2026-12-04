import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tarai_mawashi_bench.agents import commands as agent, local


class AgentCommandTest(unittest.TestCase):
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
