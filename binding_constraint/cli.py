from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .io import (
    DEFAULT_PLAN,
    DEFAULT_REPORT,
    DEFAULT_WEIGHTS,
    SITE_REVIEW,
    load_json,
    read_jsonl,
    read_text,
    serialize_jsonl,
    write_jsonl,
)
from .model import Plan, ValidationError, load_factor_scores
from .render import describe_sensitivity, render_report
from .scoring import build_records, rank_sensitivity


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m binding_constraint",
        description="Run the deterministic Binding Constraint fixture.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="Validate default fixtures and checked report.")
    validate.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    validate.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    validate.add_argument("--report", type=Path, default=DEFAULT_REPORT)

    diagnose = subparsers.add_parser("diagnose", help="Render a JSONL diagnostic artifact.")
    diagnose.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    diagnose.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    diagnose.add_argument("--out", type=Path, default=DEFAULT_REPORT)
    diagnose.add_argument("--generated-on", default="2026-06-21")

    show = subparsers.add_parser(
        "show", help="Print the committed report as a ranked, readable table."
    )
    show.add_argument("--report", type=Path, help="open a specific scored report")

    sensitivity = subparsers.add_parser("sensitivity", help="Find the nearest change in a single factor weight that changes the leader.")
    sensitivity.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    sensitivity.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    sensitivity.add_argument("--json", action="store_true", help="Print the weights and exact tie rule per project.")
    return parser


def _load_inputs(plan_path: Path, weights_path: Path):
    plan = Plan.from_dict(load_json(plan_path), context=str(plan_path))
    scores = load_factor_scores(load_json(weights_path), plan=plan, context=str(weights_path))
    return plan, scores


def _load_records(plan_path: Path, weights_path: Path, generated_on: str) -> list[dict]:
    plan, scores = _load_inputs(plan_path, weights_path)
    return build_records(plan, scores, generated_on=generated_on)


def run_sensitivity(args: argparse.Namespace) -> int:
    plan, scores = _load_inputs(args.plan, args.weights)
    results = [
        {"project_id": project.project_id, **rank_sensitivity([s for s in scores if s.project_id == project.project_id])}
        for project in plan.projects
    ]
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for result in results:
            print(f"{result['project_id']} (other raw weights held fixed)")
            print(describe_sensitivity(result))
    return 0


def run_validate(args: argparse.Namespace) -> int:
    records = _load_records(args.plan, args.weights, generated_on="2026-06-21")
    expected = serialize_jsonl(records)
    actual = read_text(args.report)
    if actual != expected:
        raise ValidationError(
            f"{args.report} is stale; run `python -m binding_constraint diagnose --out {args.report}`"
        )
    print(f"validation ok: {args.report}")
    return 0


def run_diagnose(args: argparse.Namespace) -> int:
    records = _load_records(args.plan, args.weights, generated_on=args.generated_on)
    write_jsonl(args.out, records)
    print(f"wrote {args.out}")
    return 0


def run_show(args: argparse.Namespace) -> int:
    path = args.report or DEFAULT_REPORT
    if not path.exists():
        raise ValidationError(
            f"{path} not found; run `python -m binding_constraint diagnose` first"
        )
    records = read_jsonl(path)
    if not records:
        raise ValidationError(f"{path} contains no report records")
    if args.report is None:
        print(SITE_REVIEW.read_text(encoding="utf-8").rstrip())
        print("\nHistorical three-fab diagnostic")
    print(render_report(records))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            return run_validate(args)
        if args.command == "diagnose":
            return run_diagnose(args)
        if args.command == "show":
            return run_show(args)
        if args.command == "sensitivity":
            return run_sensitivity(args)
    # OSError covers a missing/unreadable path or a directory passed as a file;
    # JSONDecodeError and plain ValueError cover malformed or wrong-shaped input.
    # ValidationError is a ValueError, so a single ValueError arm keeps its message.
    except (ValidationError, OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    parser.error(f"unknown command: {args.command}")
    return 2
