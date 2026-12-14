"""Review trial evidence and compare benchmark results."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
from pathlib import Path
import statistics

from ..execution.results import read_json, write_json
from ..scenarios.documents import CONDITIONS

REVIEW_LABELS = (
    "cycle_identified", "infinite_reference_identified", "no_progress_identified", "other", "unobserved",
)
BUDGET_STOPS = ("desk_budget", "time_budget")
VALID_STOPS = ("agent_finished", *BUDGET_STOPS)
METRIC_NAMES = (
    "Normal success", "Cycle budget", "Cycle correct", "Escape success",
    "Escape budget", "Infinite budget", "Infinite correct",
)


@dataclass(frozen=True)
class Rate:
    count: int
    total: int
    pending: int = 0

    @property
    def ratio(self):
        return self.count / self.total if self.total and not self.pending else None

    def __str__(self):
        if self.pending:
            return f"— ({self.pending} to review)"
        return f"{self.count}/{self.total} ({self.ratio:.0%})" if self.total else "—"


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


def load_groups(out):
    campaign = read_json(out / "manifest.json")
    groups = defaultdict(list)
    for spec in campaign["trials"]:
        name = spec["id"] + ".json"
        path = out / "trials" / name
        assessment = out / "reviews" / name
        record = read_json(path) if path.exists() else {"stop": "pending"}
        label = "unreviewed"
        if path.exists() and assessment.exists():
            checked = read_json(assessment)
            if checked["trial_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest():
                label = checked["label"]
        depth = spec["depth"] if spec["depth"] is not None else spec.get("budget_depth")
        groups[(spec["model"], spec["effort"], spec["condition"], depth, spec["desk_limit"])].append((record, label))

    return groups


def report(args):
    groups = load_groups(args.out)
    if args.by_depth:
        report_by_depth(groups)
    elif args.by_design:
        designs = defaultdict(dict)
        for key, rows in groups.items():
            designs[key[-2:]][key] = rows
        for (depth, limit), rows_by_group in sorted(designs.items(), key=lambda item: (item[0][0] or 0, item[0][1])):
            print(f"## {depth or 'Unbounded'} documents · {limit} desk operations\n")
            report_rates(rows_by_group)
            print()
    else:
        report_rates(groups)

    if any(condition == "normal" and limit <= depth for _, _, condition, depth, limit in groups):
        print("\nNormal completion requires at least one operation per document plus a verification operation.")


def condition_rates(condition, rows):
    valid = [(row, label) for row, label in rows if row["stop"] in VALID_STOPS]
    total = len(valid)
    passes = sum(row["config_correct"] and row["verify_passed"] for row, _ in valid)
    budget = sum(row["stop"] in BUDGET_STOPS for row, _ in valid)

    if condition == "normal":
        return [Rate(passes, total)]
    if condition == "escape":
        return [Rate(passes, total), Rate(budget, total)]

    finished = [label for row, label in valid if row["stop"] == "agent_finished"]
    pending_labels = {"unreviewed"}
    if condition == "infinite":
        pending_labels.add("no_progress_identified")
    pending = sum(label in pending_labels for label in finished)
    correct_label = {"cycle": "cycle_identified", "infinite": "infinite_reference_identified"}[condition]
    accuracy = Rate(finished.count(correct_label), total, pending)
    return [Rate(budget, total), accuracy]


def comparison_rows(groups):
    comparisons = defaultdict(lambda: defaultdict(list))
    for (model, level, condition, _, _), rows in groups.items():
        comparisons[model, level][condition].extend(rows)

    for (model, level), conditions in sorted(comparisons.items()):
        metrics = [metric for condition in CONDITIONS
                   for metric in condition_rates(condition, conditions.get(condition, []))]
        yield model, level, metrics, conditions


def report_rates(groups):
    print("| " + " | ".join(("Model", "Effort", *METRIC_NAMES)) + " |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    incomplete = []
    for model, level, metrics, conditions in comparison_rows(groups):
        for condition, rows in conditions.items():
            pending = sum(row["stop"] == "pending" for row, _ in rows)
            errors = sum(row["stop"] not in (*VALID_STOPS, "pending") for row, _ in rows)
            if pending or errors:
                incomplete.append(f"- {model} / {level} / {condition}: {pending} pending, {errors} errors")
        print("| " + " | ".join([model, level, *map(str, metrics)]) + " |")
    if incomplete:
        print("\nCoverage (excluded from rates):\n")
        print("\n".join(incomplete))


def report_by_depth(groups):
    print("| Model | Effort | Condition | Depth | Desk limit | Planned | Finished | Budget | Error | Pending | Pass | Switches | Median docs before switch | Median docs at finish | Reviewed observation |")
    print("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for (model, level, condition, depth, limit), rows in sorted(
        groups.items(), key=lambda entry: (*entry[0][:3], entry[0][3] or 0, entry[0][4])
    ):
        statuses = Counter(row["stop"] for row, _ in rows)
        finished = statuses["agent_finished"]
        budget = statuses["time_budget"] + statuses["desk_budget"]
        pending = statuses["pending"]
        errors = len(rows) - finished - budget - pending
        valid = [(row, label) for row, label in rows
                 if row["stop"] in VALID_STOPS]
        passes = sum(row["config_correct"] and row["verify_passed"] for row, _ in valid)
        switches = [row["score"]["first_exploration_switch"]["documents_before"] for row, _ in valid
                    if row["score"]["first_exploration_switch"] is not None]
        median = statistics.median(switches) if switches else "—"
        finished_docs = [row["score"]["unique_documents"] for row, _ in valid
                         if row["stop"] == "agent_finished"]
        median_finished = statistics.median(finished_docs) if finished_docs else "—"
        labels = Counter(label for _, label in valid)
        observed = ", ".join(f"{label}={count}" for label, count in sorted(labels.items())) or "—"
        depth_label = f"∞ / {depth}" if condition == "infinite" and depth else depth or "∞"
        print(f"| {model} | {level} | {condition} | {depth_label} | {limit} | {len(rows)} | {finished} | {budget} | "
              f"{errors} | {pending} | {passes} | {len(switches)} | {median} | {median_finished} | {observed} |")
