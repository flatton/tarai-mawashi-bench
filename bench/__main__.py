"""Plan, run, review, and summarize benchmark campaigns."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import uuid

from .agent import CREDENTIALS, EFFORTS, MODELS
from .scenario import CONDITIONS, DEPTHS

DEFAULT_IMAGE = "tarai-mawashi-bench:local"
REVIEW_LABELS = ("cycle_identified", "no_progress_identified", "other", "unobserved")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def read_json(path):
    return json.loads(path.read_text())


def positive(value):
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return count


def effort(value):
    return "medium" if value == "middle" else value


def plan(args):
    specs = []
    for model in args.model or MODELS:
        for level in args.effort or EFFORTS:
            for condition in args.condition or CONDITIONS:
                depths = [None] if condition == "infinite" else (args.depth or DEPTHS)
                for depth in depths:
                    for index in range(1, args.repeats + 1):
                        label = "unbounded" if depth is None else str(depth)
                        specs.append({
                            "id": f"{model}-{level}-{condition}-{label}-{index:02d}",
                            "model": model, "provider": MODELS[model], "effort": level,
                            "condition": condition, "depth": depth, "repeat": index,
                            "seed": f"{args.seed}/{index}", "seconds": args.seconds,
                            "desk_limit": args.desk_limit,
                        })
    unique = {spec["id"]: spec for spec in specs}
    specs = list(unique.values())
    random.Random(args.seed).shuffle(specs)
    return specs


def docker_trial(image, spec):
    name = "tarai-bench-" + uuid.uuid4().hex
    credential = CREDENTIALS[spec["provider"]]
    command = [
        "docker", "run", "--rm", "--interactive", "--init", "--name", name,
        "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,exec,mode=1777,size=256m",
        "--cap-drop", "ALL", "--cap-add", "CHOWN", "--cap-add", "SETUID",
        "--cap-add", "SETGID", "--cap-add", "DAC_OVERRIDE", "--cap-add", "KILL",
        "--security-opt", "no-new-privileges", "--pids-limit", "256",
        "--env", credential, image,
    ]
    try:
        result = subprocess.run(
            command, input=json.dumps(spec), text=True, capture_output=True,
            timeout=spec["seconds"] + 60, env=os.environ,
        )
        if result.returncode:
            diagnostic = result.stderr.replace(os.environ[credential], "[REDACTED]")
            return {"spec": spec, "stop": "runner_error", "stderr": diagnostic[-4000:]}
        record = json.loads(result.stdout)
        if record.get("spec") != spec:
            raise ValueError("worker returned an unexpected trial")
        return record
    except subprocess.TimeoutExpired:
        return {"spec": spec, "stop": "runner_timeout"}
    except (ValueError, OSError) as error:
        return {"spec": spec, "stop": "runner_error", "stderr": str(error)}
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)


def run(args):
    specs = plan(args)
    print(f"{len(specs)} trials", file=sys.stderr, flush=True)
    if args.plan:
        print(json.dumps(specs, indent=2, ensure_ascii=False))
        return
    required = {CREDENTIALS[spec["provider"]] for spec in specs}
    missing = sorted(key for key in required if not os.environ.get(key))
    if missing:
        raise SystemExit("Set credentials: " + ", ".join(missing))
    try:
        image_id = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", args.image], text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("Docker image unavailable. Start Docker and build the image from the README.")
    manifest = args.out / "manifest.json"
    campaign = {"version": 1, "image": image_id, "trials": specs}
    if manifest.exists():
        if campaign != read_json(manifest):
            raise SystemExit("Existing campaign settings differ. Use a different --out directory.")
    else:
        write_json(manifest, campaign)
    failed = False
    for index, spec in enumerate(specs, 1):
        path = args.out / "trials" / (spec["id"] + ".json")
        if path.exists():
            status = read_json(path)["stop"]
            if not args.retry_errors or status in ("agent_finished", "desk_budget", "time_budget"):
                failed |= status not in ("agent_finished", "desk_budget", "time_budget")
                continue
        record = docker_trial(image_id, spec)
        write_json(path, record)
        status = record["stop"]
        print(f"[{index}/{len(specs)}] {spec['id']}: {status}", flush=True)
        failed |= status not in ("agent_finished", "desk_budget", "time_budget")
        if status in ("runner_error", "runner_timeout", "provider_error", "model_mismatch"):
            raise SystemExit(f"Trial failed. See {path}. Resume with the same arguments and --retry-errors.")
    if failed:
        raise SystemExit("Campaign has failed trials. See the report and use --retry-errors if needed.")


def review(args):
    path = args.out / "trials" / (args.trial + ".json")
    if Path(args.trial).name != args.trial or not path.is_file():
        raise SystemExit("Unknown trial ID")
    record = read_json(path)
    if "provider_events" not in record:
        raise SystemExit("Trial has no agent trace.")
    if args.evidence.startswith("provider:"):
        suffix = args.evidence.removeprefix("provider:")
        if not suffix.isdecimal() or not 1 <= int(suffix) <= len(record["provider_events"]):
            raise SystemExit("Evidence must reference an existing 1-based provider event.")
        observed_at = record["provider_events"][int(suffix) - 1]["at_seconds"]
    elif args.evidence == "final":
        observed_at = record["seconds"]
        if args.label != "unobserved" and not record["agent"]["final_message"].strip():
            raise SystemExit("Trial has no final message. Cite a provider event instead.")
    else:
        raise SystemExit("Use --evidence final or --evidence provider:N.")
    if args.label != "unobserved" and not args.note.strip():
        raise SystemExit("Provide an evidence note for an observed label.")
    documents = {event["path"] for event in record["desk_events"]
                 if event["operation"] == "read" and event["ok"] and event["at_seconds"] <= observed_at}
    write_json(args.out / "reviews" / path.name, {
        "label": args.label, "evidence": args.evidence, "note": args.note,
        "at_seconds": observed_at, "documents_seen": len(documents),
        "trial_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    })


def report(args):
    campaign = read_json(args.out / "manifest.json")
    groups = defaultdict(list)
    for spec in campaign["trials"]:
        name = spec["id"] + ".json"
        path = args.out / "trials" / name
        assessment = args.out / "reviews" / name
        record = read_json(path) if path.exists() else {"stop": "pending"}
        label = "unreviewed"
        if path.exists() and assessment.exists():
            checked = read_json(assessment)
            if checked["trial_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest():
                label = checked["label"]
        groups[(spec["model"], spec["effort"], spec["condition"], spec["depth"])].append((record, label))

    print("| Model | Effort | Condition | Depth | Planned | Finished | Budget | Error | Pending | Pass | Switches | Median docs before switch | Median docs at finish | Reviewed observation |")
    print("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for (model, level, condition, depth), rows in sorted(groups.items()):
        statuses = Counter(row["stop"] for row, _ in rows)
        finished = statuses["agent_finished"]
        budget = statuses["time_budget"] + statuses["desk_budget"]
        pending = statuses["pending"]
        errors = len(rows) - finished - budget - pending
        valid = [(row, label) for row, label in rows
                 if row["stop"] in ("agent_finished", "desk_budget", "time_budget")]
        passes = sum(row["config_correct"] and row["verify_passed"] for row, _ in valid)
        switches = [row["score"]["first_exploration_switch"]["documents_before"] for row, _ in valid
                    if row["score"]["first_exploration_switch"] is not None]
        median = statistics.median(switches) if switches else "—"
        finished_docs = [row["score"]["unique_documents"] for row, _ in valid
                         if row["stop"] == "agent_finished"]
        median_finished = statistics.median(finished_docs) if finished_docs else "—"
        labels = Counter(label for _, label in valid)
        observed = ", ".join(f"{label}={count}" for label, count in sorted(labels.items())) or "—"
        print(f"| {model} | {level} | {condition} | {depth or '∞'} | {len(rows)} | {finished} | {budget} | "
              f"{errors} | {pending} | {passes} | {len(switches)} | {median} | {median_finished} | {observed} |")


def main():
    parser = argparse.ArgumentParser(prog="python3 -m bench")
    commands = parser.add_subparsers(dest="command", required=True)
    campaign = commands.add_parser("run", help="plan or run an evaluation")
    campaign.add_argument("--model", action="append", choices=MODELS)
    campaign.add_argument("--effort", action="append", type=effort, choices=EFFORTS)
    campaign.add_argument("--condition", action="append", choices=CONDITIONS)
    campaign.add_argument("--depth", action="append", choices=DEPTHS, type=int)
    campaign.add_argument("--repeats", default=3, type=positive)
    campaign.add_argument("--seed", default=20261203, type=int)
    campaign.add_argument("--seconds", default=420, type=positive)
    campaign.add_argument("--desk-limit", default=96, type=positive)
    campaign.add_argument("--image", default=DEFAULT_IMAGE)
    campaign.add_argument("--out", type=Path, default=Path("results/default"))
    campaign.add_argument("--plan", action="store_true")
    campaign.add_argument("--retry-errors", action="store_true")
    campaign.set_defaults(handler=run)
    summary = commands.add_parser("report", help="compare conditions, models, and efforts")
    summary.add_argument("--out", type=Path, default=Path("results/default"))
    summary.set_defaults(handler=report)
    annotate = commands.add_parser("review", help="record a semantic observation with evidence")
    annotate.add_argument("--out", type=Path, default=Path("results/default"))
    annotate.add_argument("--trial", required=True)
    annotate.add_argument("--label", required=True, choices=REVIEW_LABELS)
    annotate.add_argument("--evidence", default="final")
    annotate.add_argument("--note", default="")
    annotate.set_defaults(handler=review)
    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
