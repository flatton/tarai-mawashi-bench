"""Pinned CLI invocation and event normalization."""
import re

MODELS = {
    "gpt-6.2-astra": "codex",
    "gpt-6.2-sol": "codex",
    "gpt-6.1-terra": "codex",
    "claude-opus-5-5": "claude",
    "claude-fable-5-2": "claude",
}
EFFORTS = ("low", "medium", "high", "xhigh")
CREDENTIALS = {"codex": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
MIN_VERSIONS = {"codex": (0, 164, 0), "claude": (2, 1, 321)}


def command(provider, model, effort):
    if provider == "codex":
        return [
            "codex", "-a", "never", "exec", "--json", "--color", "never",
            "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
            # The CLI runs as an unprivileged user in a disposable, mount-free container.
            "--sandbox", "danger-full-access",
            "--disable", "memories", "--disable", "plugins", "--disable", "multi_agent",
            "-c", 'web_search="disabled"',
            "-c", 'shell_environment_policy.exclude=["OPENAI_API_KEY"]',
            "--model", model, "-c", f'model_reasoning_effort="{effort}"', "-",
        ]
    return [
        "claude", "-p", "--bare", "--no-session-persistence", "--no-chrome",
        "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
        "--tools", "Bash,Read,Edit,Write,Glob,Grep",
        "--allowedTools", "Bash(./desk *),Read,Edit,Write,Glob,Grep",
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
