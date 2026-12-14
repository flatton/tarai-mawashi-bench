"""Generate, run, and resume a benchmark campaign."""
import json
import random
import sys

from ..agents import local
from .config import BaseEvaluationConfig
from .results import read_json, write_json
from .runner import run_local_trial


def plan(config: BaseEvaluationConfig, *, models=None, efforts=None, conditions=None):
    if models is None:
        models = [name for name, model in config.models.items() if model.enabled_by_default]
    cases = {condition: list(config.cases(condition)) for condition in conditions or config.conditions}
    specs = {}
    for name in models:
        provider = config.models[name].provider
        if provider not in local.PROVIDERS:
            raise ValueError(f"Unsupported CLI: {provider}")
        for level in efforts or config.efforts:
            for condition, tasks in cases.items():
                for task in tasks:
                    identity = f"{name}-{level}-{condition}-{task.label}-{task.repeat:02d}"
                    spec = {
                        "id": identity, "model": name, "provider": provider, "effort": level,
                        "condition": condition, "depth": task.depth,
                        "repeat": task.repeat, "seed": task.seed, "seconds": config.seconds,
                        "desk_limit": task.desk_limit,
                    }
                    if task.budget_depth is not None:
                        spec["budget_depth"] = task.budget_depth
                    if identity in specs and specs[identity] != spec:
                        raise ValueError(f"Conflicting trial ID: {identity}")
                    specs[identity] = spec
    if not specs:
        raise ValueError("Evaluation produced no trials.")
    shuffled = list(specs.values())
    random.Random(config.seed).shuffle(shuffled)
    return shuffled


def run(config: BaseEvaluationConfig, *, out, auth_root=local.AUTH_ROOT, models=None, efforts=None,
        conditions=None, plan_only=False, retry_errors=False):
    specs = plan(config, models=models, efforts=efforts, conditions=conditions)
    print(f"{len(specs)} trials", file=sys.stderr, flush=True)
    if plan_only:
        print(json.dumps(specs, indent=2, ensure_ascii=False))
        return
    required = {}
    for name in {spec["model"] for spec in specs}:
        model = config.models[name]
        required[model.provider] = max(required.get(model.provider, ()), model.minimum_version)
    versions = {provider: local.auth_check(auth_root, provider, minimum=minimum)
                for provider, minimum in sorted(required.items())}
    manifest = out / "manifest.json"
    campaign = {"version": 3, "runtime": "subscription-cli-mcp", "cli_versions": versions, "trials": specs}
    if manifest.exists():
        if campaign != read_json(manifest):
            raise SystemExit("Existing campaign settings differ. Use a different --out directory.")
    else:
        write_json(manifest, campaign)
    failed = False
    for index, spec in enumerate(specs, 1):
        path = out / "trials" / (spec["id"] + ".json")
        if path.exists():
            status = read_json(path)["stop"]
            if not retry_errors or status in ("agent_finished", "desk_budget", "time_budget"):
                failed |= status not in ("agent_finished", "desk_budget", "time_budget")
                continue
        record = run_local_trial(auth_root, spec, versions[spec["provider"]])
        write_json(path, record)
        status = record["stop"]
        print(f"[{index}/{len(specs)}] {spec['id']}: {status}", flush=True)
        failed |= status not in ("agent_finished", "desk_budget", "time_budget")
        if status in ("runner_error", "provider_error", "model_mismatch", "incomplete_trace"):
            raise SystemExit(f"Trial failed. See {path}. Resume with the same arguments and --retry-errors.")
    if failed:
        raise SystemExit("Campaign has failed trials. See the report and use --retry-errors if needed.")
