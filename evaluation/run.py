"""Run from the repository root with python -m evaluation.run."""
import argparse
from pathlib import Path

from tarai_mawashi_bench.agents.local import AUTH_ROOT
from tarai_mawashi_bench.cli import positive
from tarai_mawashi_bench.execution.campaign import run

from .config import EvaluationConfig


def main():
    parser = argparse.ArgumentParser(description="Run the blog evaluation or print its trial plan.")
    parser.add_argument("--model", action="append", choices=EvaluationConfig.models)
    parser.add_argument("--effort", action="append", choices=EvaluationConfig.efforts,
                        type=lambda value: "medium" if value == "middle" else value)
    parser.add_argument("--condition", action="append", choices=EvaluationConfig.conditions)
    parser.add_argument("--design", choices=("sweep", "adaptive"),
                        help="default: sweep, or adaptive when depth or desk limit is explicitly set")
    depths = set(EvaluationConfig.adaptive_depths) | {depth for depth, _ in EvaluationConfig.pairs}
    parser.add_argument("--depth", action="append", choices=sorted(depths), type=int)
    parser.add_argument("--repeats", type=positive, help="repeats per design pair (sweep) or depth (adaptive)")
    parser.add_argument("--seed", default=EvaluationConfig.seed, type=int)
    parser.add_argument("--seconds", default=EvaluationConfig.seconds, type=positive)
    parser.add_argument("--desk-limit", type=positive, help="fixed limit (adaptive) or filter by limit (sweep)")
    parser.add_argument("--auth-root", type=Path, default=AUTH_ROOT)
    parser.add_argument("--out", type=Path, default=Path("results/default"))
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--retry-errors", action="store_true")
    args = parser.parse_args()
    config = EvaluationConfig(
        seed=args.seed, seconds=args.seconds, design=args.design,
        depths=tuple(args.depth or ()), repeats=args.repeats, desk_limit=args.desk_limit,
    )
    run(config, models=args.model, efforts=args.effort, conditions=args.condition,
        out=args.out, auth_root=args.auth_root, plan_only=args.plan, retry_errors=args.retry_errors)


if __name__ == "__main__":
    main()
