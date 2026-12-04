"""Pinned CLI invocation and event normalization."""
import json
import re

MODELS = {
    "gpt-6.2-astra": "codex",
    "gpt-6.2-sol": "codex",
    "gpt-6.1-terra": "codex",
    "claude-opus-5-5": "claude",
    "claude-fable-5-2": "claude",
}
EFFORTS = ("low", "medium", "high", "xhigh")
MIN_VERSIONS = {"codex": (0, 164, 0), "claude": (2, 1, 321)}


def codex_permissions(private_paths=()):
    paths = ['":root"="deny"', '":minimal"="read"', '":workspace_roots"={"."="write"}']
    paths.extend(f'{json.dumps(str(path), ensure_ascii=False)}="deny"' for path in sorted(set(private_paths))
                 if str(path) != "/")
    return ['default_permissions="tarai"', "permissions.tarai.filesystem={" + ",".join(paths) + "}"]


def command(provider, model, effort, private_paths=(), desk=None):
    if provider == "codex":
        tools = []
        if desk:
            tools = [
                "--disable", "shell_tool", "--disable", "unified_exec",
                "-c", f"mcp_servers.desk.command={json.dumps(desk[0])}",
                "-c", f"mcp_servers.desk.args={json.dumps(desk[1:])}",
                "-c", "mcp_servers.desk.required=true",
                "-c", 'mcp_servers.desk.default_tools_approval_mode="approve"',
            ]
        return [
            "codex", "-a", "never", "exec", "--json", "--color", "never",
            "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
            "--disable", "memories", "--disable", "plugins", "--disable", "multi_agent",
            "--disable", "hooks", "--disable", "shell_snapshot", "--disable", "apps",
            "--disable", "in_app_browser", "--enable", "skip_host_skill_discovery",
            *[arg for setting in codex_permissions(private_paths) for arg in ("-c", setting)],
            "-c", 'web_search="disabled"',
            *tools,
            "-c", "allow_login_shell=false",
            "-c", 'cli_auth_credentials_store="file"',
            "--model", model, "-c", f'model_reasoning_effort="{effort}"', "-",
        ]
    settings = {"autoMemoryEnabled": False, "crossSessionInbound": "refuse"}
    mode = ["--safe-mode"]
    tools = ["--tools", "Bash,Read,Edit,Write,Glob,Grep",
             "--allowedTools", "Bash(./desk *),Read,Edit,Write,Glob,Grep"]
    if desk:
        mode = []
        settings.update({
            "disableAllHooks": True,
            "disableClaudeAiConnectors": True,
            "claudeMdExcludes": ["**/CLAUDE.md", "**/CLAUDE.local.md", "**/AGENTS.md", "**/.claude/rules/**"],
            "pluginConfigs": {"cc-plugin-agents-md@builtin": {"options": {"instructionFiles": "managed-only"}}},
        })
        config = {"mcpServers": {"desk": {"command": desk[0], "args": desk[1:]}}}
        tools = ["--tools", "", "--allowedTools", "mcp__desk__*",
                 "--mcp-config", json.dumps(config)]
    return [
        "claude", "-p", *mode, "--restricted", "--no-session-persistence", "--no-chrome",
        "--settings", json.dumps(settings),
        "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
        *tools,
        "--permission-mode", "dontAsk",
        "--output-format", "stream-json", "--verbose", "--model", model, "--effort", effort,
    ]


def versions_ok(provider, output):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", output)
    return bool(match and tuple(map(int, match.groups())) >= MIN_VERSIONS[provider])


def summarize_events(provider, entries):
    tools = set()
    models = set()
    final = ""
    completed = error = False
    usage = None
    for event in entries:
        kind = event.get("type")
        if provider == "codex":
            item = event.get("item", {})
            if item.get("type") in {
                "command_execution", "file_change", "mcp_tool_call", "web_search",
                "collab_tool_call", "dynamic_tool_call",
            } and item.get("id"):
                tools.add(item["id"])
            if kind == "item.completed" and item.get("type") == "agent_message":
                final = item.get("text", "")
            if kind == "turn.completed":
                completed = True
                usage = event.get("usage")
            if kind == "turn.failed":
                error = True
        else:
            if kind == "system" and event.get("subtype") == "init" and event.get("model"):
                models.add(event["model"])
            if kind == "assistant":
                message = event.get("message", {})
                if message.get("model") and message["model"] != "<synthetic>":
                    models.add(message["model"])
                for block in message.get("content", []):
                    if block.get("type") == "tool_use" and block.get("id"):
                        tools.add(block["id"])
            if kind == "result":
                completed = event.get("subtype") == "success"
                error = bool(event.get("is_error") or not completed)
                final = event.get("result", "")
                usage = event.get("usage")
                models.update(event.get("modelUsage") or {})
    return {
        "native_tool_calls": len(tools), "models_reported": sorted(models),
        "final_message": final, "completed": completed, "error": error, "usage": usage,
    }
