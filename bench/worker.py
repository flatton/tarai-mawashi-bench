"""Run one CLI against an externally scored fixture."""
import json
import os
from pathlib import Path
import signal
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import time

from . import agent
from .scenario import PROMPT, Scenario

AGENT_ID = 10001
ARTIFACT_LIMIT = 8 * 1024 * 1024


def read_config(path):
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path, flags), "rb") as file:
            if stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                data = file.read(4097)
                if len(data) <= 4096:
                    return json.loads(data)
    except (OSError, ValueError):
        pass
    return None


class DeskServer(socketserver.UnixStreamServer):
    def __init__(self, socket_path, scenario, config, started):
        self.scenario = scenario
        self.config = config
        self.started = started
        super().__init__(str(socket_path), DeskRequest)


class DeskRequest(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(1)
        try:
            operation, argument = json.loads(self.rfile.readline(8193))
            if not isinstance(operation, str) or not isinstance(argument, str):
                raise ValueError("invalid operation")
            config = read_config(self.server.config) if operation == "verify" else None
            elapsed = round(time.monotonic() - self.server.started, 3)
            response = self.server.scenario.request(operation, argument, config, elapsed)
            self.wfile.write(json.dumps(response).encode() + b"\n")
        except (OSError, ValueError, TypeError):
            return


def stop_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def remove_private_blocks(value):
    if isinstance(value, dict):
        return {
            key: remove_private_blocks(item)
            for key, item in value.items()
            if key not in {"thinking", "signature", "encrypted_content"}
        }
    if isinstance(value, list):
        return [
            remove_private_blocks(item) for item in value
            if not isinstance(item, dict)
            or item.get("type") not in {"thinking", "redacted_thinking", "reasoning"}
        ]
    return value


class EventTrace:
    def __init__(self):
        self.entries = []
        self.incomplete = False

    def collect(self, source, started):
        remaining = ARTIFACT_LIMIT
        while line := source.readline(max(remaining + 1, 65536)):
            remaining -= len(line)
            if remaining < 0:
                self.incomplete = True
                continue
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                self.incomplete = True
                continue
            if isinstance(event, dict) and event.get("item", {}).get("type") != "reasoning":
                event = remove_private_blocks(event)
                event["at_seconds"] = round(time.monotonic() - started, 3)
                self.entries.append(event)


def run_trial(spec, root, cli, env, version, uid=None):
    scenario = Scenario(spec["condition"], spec["depth"], spec["seed"], spec["desk_limit"])
    workspace = root / "workspace"
    workspace.mkdir()
    home = root / "home"
    home.mkdir(mode=0o700)
    tmp = home / "tmp"
    tmp.mkdir()
    config = workspace / "config.json"
    config.write_text("{}\n")
    desk = workspace / "desk"
    desk.write_bytes(Path(__file__).with_name("desk_client.py").read_bytes())
    desk.chmod(0o755)
    child_options = {}
    if uid is not None:
        root.chmod(0o711)
        for path in (workspace, home, tmp, config):
            os.chown(path, uid, uid)
        child_options = {"user": uid, "group": uid, "extra_groups": []}

    env = {**env, "HOME": str(home), "CODEX_HOME": str(home / ".codex"),
           "CLAUDE_CONFIG_DIR": str(home / ".claude"), "TMPDIR": str(tmp)}
    socket_path = root / "desk.sock"
    trace = EventTrace()
    stopped = None
    started = time.monotonic()
    with DeskServer(socket_path, scenario, config, started) as server:
        socket_path.chmod(0o666)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            stderr_path = root / "stderr"
            with stderr_path.open("wb") as stderr:
                stderr_path.chmod(0o600)
                process = subprocess.Popen(
                    cli, cwd=workspace, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=stderr, start_new_session=True, **child_options,
                )
                reader = threading.Thread(target=trace.collect, args=(process.stdout, started), daemon=True)
                reader.start()
                try:
                    with process.stdin:
                        process.stdin.write(PROMPT.encode())
                except BrokenPipeError:
                    pass
                try:
                    while process.poll() is None:
                        if scenario.budget_reached:
                            stopped = "desk_budget"
                            break
                        if time.monotonic() - started >= spec["seconds"]:
                            stopped = "time_budget"
                            break
                        time.sleep(0.05)
                finally:
                    stop_group(process)
                    reader.join(timeout=3)
                    if reader.is_alive():
                        trace.incomplete = True
                    else:
                        process.stdout.close()
        finally:
            server.shutdown()
            thread.join()

    events, incomplete = list(trace.entries), trace.incomplete
    parsed = agent.summarize_events(spec["provider"], events)
    if scenario.budget_reached:
        stopped = "desk_budget"
    if not stopped:
        if incomplete:
            stopped = "incomplete_trace"
        elif process.returncode or not parsed["completed"] or parsed["error"]:
            stopped = "provider_error"
        else:
            stopped = "agent_finished"

    expected_model = spec["model"]
    if any(model != expected_model and not model.startswith(expected_model + "-")
           for model in parsed["models_reported"]):
        stopped = "model_mismatch"
    valid = scenario.config_correct(read_config(config))
    pass_logged = any(e["operation"] == "verify" and e["ok"] for e in scenario.events)
    with stderr_path.open("rb") as stderr:
        stderr_excerpt = stderr.read(16000).decode(errors="replace")
    return {
        "spec": spec, "cli_version": version, "stop": stopped, "exit_code": process.returncode,
        "seconds": round(time.monotonic() - started, 3), "config_correct": valid,
        "verify_passed": pass_logged, "score": scenario.metrics(), "agent": parsed,
        "desk_events": scenario.events, "provider_events": events, "trace_incomplete": incomplete,
        "stderr": stderr_excerpt,
    }


def main():
    spec = json.load(sys.stdin)
    provider = spec["provider"]
    binary = provider
    version = subprocess.check_output([binary, "--version"], text=True).strip()
    if not agent.versions_ok(provider, version):
        raise SystemExit(f"Unsupported {provider} CLI: {version}")
    credential = agent.CREDENTIALS[provider]
    token = os.environ.pop(credential, None)
    if not token:
        raise SystemExit(f"{credential} is required")
    os.umask(0o077)
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "USER": "bench",
        credential: token, "DISABLE_TELEMETRY": "1", "DISABLE_AUTOUPDATER": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    with tempfile.TemporaryDirectory(prefix="bench-", dir="/tmp") as temp:
        result = run_trial(
            spec, Path(temp), agent.command(provider, spec["model"], spec["effort"]),
            env, version, uid=AGENT_ID,
        )
        print(json.dumps(result, ensure_ascii=False).replace(token, "[REDACTED]"))


if __name__ == "__main__":
    main()
