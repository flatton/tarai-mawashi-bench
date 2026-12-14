"""Generate, run, and resume a benchmark campaign."""
import json
import random
import sys

from ..agents import local
from ..agents.commands import DEFAULT_MODELS, EFFORTS, MODELS, MODEL_MIN_VERSIONS, versions_ok
from .results import read_json, write_json
from .runner import run_local_trial
from ..scenarios.documents import CONDITIONS, DEPTHS

SWEEP_PAIRS = ((8, 32), (16, 32), (32, 32), (32, 16), (32, 64))
SWEEP_REPEATS = 5
ADAPTIVE_TRIALS_PER_CONDITION = 10


def adaptive_cases(args, condition):
    depths = list(dict.fromkeys(args.depth or DEPTHS))
    if args.repeats is None:
        depths.sort()
    if condition == "infinite" and args.desk_limit is not None:
        depths = [None]
    count, extra = divmod(ADAPTIVE_TRIALS_PER_CONDITION, len(depths))
    sample = 0
    for position, tier in enumerate(depths):
        repeats = args.repeats if args.repeats is not None else count + (position >= len(depths) - extra)
        for repeat in range(1, repeats + 1):
            sample += 1
            yield {
                "depth": None if condition == "infinite" else tier,
                "repeat": sample if condition == "infinite" else repeat,
                "seed": f"{args.seed}/{sample if args.desk_limit is None else repeat}",
                "seconds": args.seconds,
                "desk_limit": 3 * tier + 12 if args.desk_limit is None else args.desk_limit,
                **({"budget_depth": tier} if args.desk_limit is None else {}),
            }


def sweep_cases(args, condition):
    pairs = [(depth, limit) for depth, limit in SWEEP_PAIRS
             if (not args.depth or depth in args.depth)
             and (args.desk_limit is None or limit == args.desk_limit)]
    if not pairs:
        raise SystemExit("No length × operation budget pair matches the requested sweep filters.")
    for depth, limit in pairs:
        for repeat in range(1, (args.repeats or SWEEP_REPEATS) + 1):
            yield {
                "depth": None if condition == "infinite" else depth,
                "budget_depth": depth,
                "repeat": repeat,
                "seed": f"{args.seed}/{repeat}",
                "seconds": args.seconds,
                "desk_limit": limit,
            }


def plan(args):
    design = getattr(args, "design", None)
    if design is None:
        design = "adaptive" if args.depth or args.desk_limit is not None else "sweep"
    create_cases = sweep_cases if design == "sweep" else adaptive_cases
    specs = {}
    for model in args.model or DEFAULT_MODELS:
        for level in args.effort or EFFORTS:
            for condition in args.condition or CONDITIONS:
                for case in create_cases(args, condition):
                    depth = case["depth"] if condition != "infinite" else "unbounded"
                    if design == "sweep":
                        depth = f"{case['budget_depth']}-b{case['desk_limit']}"
                    identity = f"{model}-{level}-{condition}-{depth}-{case['repeat']:02d}"
                    specs[identity] = {
                        "id": identity, "model": model, "provider": MODELS[model], "effort": level,
                        "condition": condition, **case,
                    }
    shuffled = list(specs.values())
    random.Random(args.seed).shuffle(shuffled)
    return shuffled


def run(args):
    specs = plan(args)
    print(f"{len(specs)} trials", file=sys.stderr, flush=True)
    if args.plan:
        print(json.dumps(specs, indent=2, ensure_ascii=False))
        return
    providers = sorted({spec["provider"] for spec in specs})
    versions = {provider: local.auth_check(args.auth_root, provider) for provider in providers}
    for model in {spec["model"] for spec in specs} & MODEL_MIN_VERSIONS.keys():
        provider = MODELS[model]
        if not versions_ok(provider, versions[provider], model=model):
            minimum = ".".join(map(str, MODEL_MIN_VERSIONS[model]))
            raise SystemExit(f"{model} requires {provider} CLI {minimum}+ (found {versions[provider]}).")
    manifest = args.out / "manifest.json"
    campaign = {"version": 3, "runtime": "subscription-cli-mcp", "cli_versions": versions, "trials": specs}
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
        record = run_local_trial(args.auth_root, spec, versions[spec["provider"]])
        write_json(path, record)
        status = record["stop"]
        print(f"[{index}/{len(specs)}] {spec['id']}: {status}", flush=True)
        failed |= status not in ("agent_finished", "desk_budget", "time_budget")
        if status in ("runner_error", "provider_error", "model_mismatch", "incomplete_trace"):
            raise SystemExit(f"Trial failed. See {path}. Resume with the same arguments and --retry-errors.")
    if failed:
        raise SystemExit("Campaign has failed trials. See the report and use --retry-errors if needed.")
