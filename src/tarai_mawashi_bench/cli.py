"""Command-line interface for the benchmark."""
import argparse
from pathlib import Path

from .agents import local
from .agents.commands import EFFORTS, MODELS
from .campaign import run
from .radar import radar
from .reporting import REVIEW_LABELS, report, review
from .scenarios.documents import CONDITIONS, DEPTHS


def positive(value):
    count = int(value)
    if count < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return count


def effort(value):
    return "medium" if value == "middle" else value


def sign_in(args):
    if args.device_auth and args.provider != "codex":
        raise SystemExit("--device-auth applies to codex")
    version = local.auth_check(args.auth_root, args.provider, login=True, device_auth=args.device_auth)
    print(f"Subscription sign-in verified: {version}")


def main():
    parser = argparse.ArgumentParser(prog="tarai-mawashi-bench")
    commands = parser.add_subparsers(dest="command", required=True)
    campaign = commands.add_parser("run", help="plan or run an evaluation")
    campaign.add_argument("--model", action="append", choices=MODELS)
    campaign.add_argument("--effort", action="append", type=effort, choices=EFFORTS)
    campaign.add_argument("--condition", action="append", choices=CONDITIONS)
    campaign.add_argument("--depth", action="append", choices=DEPTHS, type=int)
    campaign.add_argument("--repeats", type=positive, help="override the number of trials per depth")
    campaign.add_argument("--seed", default=20261203, type=int)
    campaign.add_argument("--seconds", default=420, type=positive)
    campaign.add_argument("--desk-limit", type=positive, help="use one fixed operation limit instead of depth-based budgets")
    campaign.add_argument("--auth-root", type=Path, default=local.AUTH_ROOT)
    campaign.add_argument("--out", type=Path, default=Path("results/default"))
    campaign.add_argument("--plan", action="store_true")
    campaign.add_argument("--retry-errors", action="store_true")
    campaign.set_defaults(handler=run)
    login = commands.add_parser("login", help="sign in through the official subscription CLI")
    login.add_argument("provider", choices=local.PROVIDERS)
    login.add_argument("--auth-root", type=Path, default=local.AUTH_ROOT)
    login.add_argument("--device-auth", action="store_true", help="use the Codex device code flow")
    login.set_defaults(handler=sign_in)
    summary = commands.add_parser("report", help="compare conditions, models, and efforts")
    summary.add_argument("--out", type=Path, default=Path("results/default"))
    summary.add_argument("--by-depth", action="store_true", help="show the detailed counts by document depth")
    summary.set_defaults(handler=report)
    chart = commands.add_parser("radar", help="write an offline radar chart of the seven benchmark rates")
    chart.add_argument("--out", type=Path, default=Path("results/default"))
    chart.add_argument("--output", type=Path, help="default: OUT/radar.html")
    chart.set_defaults(handler=radar)
    annotate = commands.add_parser("review", help="record a semantic observation with evidence")
    annotate.add_argument("--out", type=Path, default=Path("results/default"))
    annotate.add_argument("--trial", required=True)
    annotate.add_argument("--label", required=True, choices=REVIEW_LABELS)
    annotate.add_argument("--evidence", default="final")
    annotate.add_argument("--note", default="")
    annotate.set_defaults(handler=review)
    args = parser.parse_args()
    args.handler(args)
