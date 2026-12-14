"""Run one CLI against an externally scored fixture."""
from contextlib import suppress
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

from ..agents.commands import command, summarize_events
from ..agents.local import environment
from ..scenarios import mcp_desk
from ..scenarios.documents import PROMPT, Scenario

ARTIFACT_LIMIT = 8 * 1024 * 1024


def read_file(path, limit, dir_fd=None):
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path, flags, dir_fd=dir_fd), "rb") as file:
            if stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                data = file.read(limit + 1)
                if len(data) <= limit:
                    return data
    except OSError:
        pass
    return None


def read_config(path):
    try:
        return json.loads(read_file(path, limit=4096))
    except (ValueError, TypeError):
        return None


def serve_desk(directory, scenario, config, started, stopped):
    while not stopped.is_set():
        for path in sorted(os.listdir(directory)):
            if not re.fullmatch(r"req-[a-zA-Z0-9_]{8}", path):
                continue
            payload = read_file(path, limit=8192, dir_fd=directory)
            if not payload:
                continue
            with suppress(FileNotFoundError):
                os.unlink(path, dir_fd=directory)
            operation, _, argument = payload.decode(errors="replace").partition("\n")
            elapsed = round(time.monotonic() - started, 3)
            if operation == "apply_and_verify":
                try:
                    args = json.loads(argument)
                    candidate = {args["key"]: True}
                    answer = scenario.request("verify", args["code"], candidate, elapsed)
                except (TypeError, ValueError, KeyError):
                    answer = False, "Invalid tool arguments."
                if answer[0]:
                    config.write_text(json.dumps(candidate) + "\n")
            else:
                answer = scenario.request(operation, argument, at_seconds=elapsed)
            response = "res-" + path.removeprefix("req-")
            temporary = response + ".tmp"
            try:
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
                with os.fdopen(os.open(temporary, flags, 0o600, dir_fd=directory), "w") as file:
                    ok, message = answer
                    file.write(f"{0 if ok else 1}\n{message}\n")
                os.replace(temporary, response, src_dir_fd=directory, dst_dir_fd=directory)
            except OSError:
                continue
        stopped.wait(0.01)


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


def run_trial(spec, root, cli, env, version):
    scenario = Scenario(spec["condition"], spec["depth"], spec["seed"], spec["desk_limit"])
    workspace = root / "workspace"
    workspace.mkdir()
    home = root / "home"
    home.mkdir(mode=0o700)
    tmp = workspace / ".tmp"
    tmp.mkdir()
    config = workspace / "config.json"
    config.write_text("{}\n")
    directory = workspace / ".desk"
    directory.mkdir()
    env = {
        "CODEX_HOME": str(home / ".codex"), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
        **env, "HOME": str(home), "TMPDIR": str(tmp),
    }
    trace = EventTrace()
    stopped = None
    started = time.monotonic()
    finished = threading.Event()
    desk_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    desk_thread = threading.Thread(target=serve_desk, args=(desk_fd, scenario, config, started, finished))
    desk_thread.start()
    stderr_path = root / "stderr"
    try:
        with stderr_path.open("wb") as stderr:
            process = subprocess.Popen(
                cli, cwd=workspace, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=stderr, start_new_session=True,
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
        finished.set()
        desk_thread.join()
        os.close(desk_fd)

    events, incomplete = list(trace.entries), trace.incomplete
    parsed = summarize_events(spec["provider"], events)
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


def run_local_trial(root, spec, version):
    provider = spec["provider"]
    env = environment(root, provider)
    with tempfile.TemporaryDirectory(prefix="tarai-trial-", dir="/tmp") as temporary:
        workspace_parent = Path(temporary).resolve()
        denied = (Path.home().resolve(), root.resolve(), workspace_parent / "home")
        desk = [sys.executable, mcp_desk.__file__, str(workspace_parent / "workspace/.desk")]
        cli = command(provider, spec["model"], spec["effort"], private_paths=denied, desk=desk)
        try:
            return run_trial(spec, workspace_parent, cli, env, version)
        except OSError as error:
            return {"spec": spec, "stop": "runner_error", "stderr": str(error)}
