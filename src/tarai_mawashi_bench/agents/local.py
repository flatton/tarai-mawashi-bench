"""Use the installed CLIs and their own subscription sign-in flows."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .commands import MIN_VERSIONS, command, versions_ok
from ..runner import run_trial
from ..scenarios import mcp_desk

AUTH_ROOT = Path.home() / ".local" / "state" / "tarai-mawashi-bench"
PROVIDERS = tuple(MIN_VERSIONS)


def environment(root, provider):
    profile = (root / provider).resolve()
    profile.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = [str(Path(sys.executable).absolute().parent)]
    path.extend(directory for directory in os.get_exec_path() if os.path.isabs(directory))
    env = {key: os.environ[key] for key in ("LANG", "LC_ALL", "LC_CTYPE", "TERM", "USER", "LOGNAME")
           if key in os.environ}
    env["PATH"] = os.pathsep.join(dict.fromkeys(path))
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    if provider == "codex":
        env["CODEX_HOME"] = str(profile)
    else:
        env["CLAUDE_CONFIG_DIR"] = str(profile)
        env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
        env["DISABLE_AUTOUPDATER"] = "1"
    return env


def provider_version(provider, env, cwd):
    try:
        result = subprocess.run([provider, "--version"], env=env, cwd=cwd, text=True,
                                capture_output=True, check=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        raise SystemExit(f"{provider} CLI is unavailable. Install it and check PATH.")
    version = result.stdout.strip()
    if not versions_ok(provider, version):
        minimum = ".".join(map(str, MIN_VERSIONS[provider]))
        raise SystemExit(f"{provider} CLI {minimum}+ is required (found {version}).")
    return version


def auth_command(provider, status=False, device_auth=False):
    if provider == "codex":
        invocation = ["codex", "-c", 'cli_auth_credentials_store="file"', "login"]
        if status:
            return invocation + ["status"]
        return invocation + (["--device-auth"] if device_auth else [])
    return ["claude", "auth", "status", "--json"] if status else ["claude", "auth", "login", "--claudeai"]


def subscription_status(provider, output):
    if provider == "codex":
        return "logged in using chatgpt" in output.lower()
    try:
        state = json.loads(output)
    except ValueError:
        return False
    return state.get("loggedIn") is True and (
        state.get("authMethod") in {"claude.ai", "claudeai"}
        or (state.get("authMethod") == "oauth" and bool(state.get("subscriptionType")))
    )


def auth_check(root, provider, *, login=False, device_auth=False):
    env = environment(root, provider)
    with tempfile.TemporaryDirectory(prefix="tarai-auth-", dir="/tmp") as temporary:
        env["HOME"] = temporary
        version = provider_version(provider, env, temporary)
        if login:
            result = subprocess.run(auth_command(provider, device_auth=device_auth), env=env, cwd=temporary)
            if result.returncode:
                raise SystemExit(f"{provider} sign-in failed.")
        try:
            status = subprocess.run(auth_command(provider, status=True), env=env, cwd=temporary,
                                    capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            raise SystemExit(f"{provider} sign-in check timed out.")
        output = status.stdout + status.stderr if provider == "codex" else status.stdout
        if status.returncode or not subscription_status(provider, output):
            raise SystemExit(f"{provider} subscription sign-in is required. Use: uv run tarai-mawashi-bench login {provider}")
    return version


def trial(root, spec, version, *, mcp=True):
    provider = spec["provider"]
    env = environment(root, provider)
    with tempfile.TemporaryDirectory(prefix="tarai-trial-", dir="/tmp") as temporary:
        workspace_parent = Path(temporary).resolve()
        denied = (Path.home().resolve(), root.resolve(), workspace_parent / "home")
        desk = [sys.executable, mcp_desk.__file__, str(workspace_parent / "workspace/.desk")] if mcp else None
        cli = command(provider, spec["model"], spec["effort"], private_paths=denied, desk=desk)
        try:
            return run_trial(spec, workspace_parent, cli, env, version, mcp=mcp)
        except OSError as error:
            return {"spec": spec, "stop": "runner_error", "stderr": str(error)}
