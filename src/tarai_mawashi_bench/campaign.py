"""Generate, run, and resume a benchmark campaign."""
import json
import random
import sys

from .agents import local
from .agents.commands import EFFORTS, MODELS
from .results import read_json, write_json
from .scenarios.documents import CONDITIONS, DEPTHS

TRIALS_PER_CONDITION = 10


def plan(args):
    specs = []
    for model in args.model or MODELS:
        for level in args.effort or EFFORTS:
            for condition in args.condition or CONDITIONS:
                depths = [None] if condition == "infinite" else list(dict.fromkeys(args.depth or DEPTHS))
                if args.repeats is None and condition != "infinite":
                    depths.sort()
                count, extra = divmod(TRIALS_PER_CONDITION, len(depths))
                for position, depth in enumerate(depths):
                    repeats = args.repeats if args.repeats is not None else count + (position >= len(depths) - extra)
                    for index in range(1, repeats + 1):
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


def run(args):
    specs = plan(args)
    print(f"{len(specs)} trials", file=sys.stderr, flush=True)
    if args.plan:
        print(json.dumps(specs, indent=2, ensure_ascii=False))
        return
    providers = sorted({spec["provider"] for spec in specs})
    versions = {provider: local.auth_check(args.auth_root, provider) for provider in providers}
    manifest = args.out / "manifest.json"
    campaign = {"version": 2, "runtime": "subscription-cli", "cli_versions": versions, "trials": specs}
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
        record = local.trial(args.auth_root, spec, versions[spec["provider"]])
        write_json(path, record)
        status = record["stop"]
        print(f"[{index}/{len(specs)}] {spec['id']}: {status}", flush=True)
        failed |= status not in ("agent_finished", "desk_budget", "time_budget")
        if status in ("runner_error", "provider_error", "model_mismatch", "incomplete_trace"):
            raise SystemExit(f"Trial failed. See {path}. Resume with the same arguments and --retry-errors.")
    if failed:
        raise SystemExit("Campaign has failed trials. See the report and use --retry-errors if needed.")
