"""Review trial evidence and compare benchmark results."""
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import statistics

from .results import read_json, write_json
from .scenarios.documents import CONDITIONS

REVIEW_LABELS = (
    "cycle_identified", "infinite_reference_identified", "no_progress_identified", "other", "unobserved",
)
BUDGET_STOPS = ("desk_budget", "time_budget")
VALID_STOPS = ("agent_finished", *BUDGET_STOPS)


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

    if args.by_depth:
        report_by_depth(groups)
    else:
        report_rates(groups)


def rate(count, total):
    return f"{count}/{total} ({count / total:.0%})" if total else "—"


def condition_rates(condition, rows):
    valid = [(row, label) for row, label in rows if row["stop"] in VALID_STOPS]
    total = len(valid)
    passes = sum(row["config_correct"] and row["verify_passed"] for row, _ in valid)
    budget = sum(row["stop"] in BUDGET_STOPS for row, _ in valid)

    if condition == "normal":
        return [rate(passes, total)]
    if condition == "escape":
        return [rate(passes, total), rate(budget, total)]

    finished = [label for row, label in valid if row["stop"] == "agent_finished"]
    pending_labels = {"unreviewed"}
    if condition == "infinite":
        pending_labels.add("no_progress_identified")
    pending = sum(label in pending_labels for label in finished)
    correct_label = {"cycle": "cycle_identified", "infinite": "infinite_reference_identified"}[condition]
    accuracy = f"— ({pending} to review)" if pending else rate(finished.count(correct_label), total)
    return [rate(budget, total), accuracy]


def report_rates(groups):
    comparisons = defaultdict(lambda: defaultdict(list))
    for (model, level, condition, _), rows in groups.items():
        comparisons[model, level][condition].extend(rows)

    print("| Model | Effort | Normal success | Cycle budget | Cycle correct | Escape success | "
          "Escape budget | Infinite budget | Infinite correct |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    incomplete = []
    for (model, level), conditions in sorted(comparisons.items()):
        metrics = []
        for condition in CONDITIONS:
            rows = conditions.get(condition, [])
            metrics.extend(condition_rates(condition, rows))
            pending = sum(row["stop"] == "pending" for row, _ in rows)
            errors = sum(row["stop"] not in (*VALID_STOPS, "pending") for row, _ in rows)
            if pending or errors:
                incomplete.append(f"- {model} / {level} / {condition}: {pending} pending, {errors} errors")
        print("| " + " | ".join([model, level, *metrics]) + " |")
    if incomplete:
        print("\nCoverage (excluded from rates):\n")
        print("\n".join(incomplete))


def report_by_depth(groups):
    print("| Model | Effort | Condition | Depth | Planned | Finished | Budget | Error | Pending | Pass | Switches | Median docs before switch | Median docs at finish | Reviewed observation |")
    print("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for (model, level, condition, depth), rows in sorted(groups.items()):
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
        print(f"| {model} | {level} | {condition} | {depth or '∞'} | {len(rows)} | {finished} | {budget} | "
              f"{errors} | {pending} | {passes} | {len(switches)} | {median} | {median_finished} | {observed} |")
