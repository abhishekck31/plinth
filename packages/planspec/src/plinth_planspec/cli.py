"""``plinth-plan`` command: validate, summarise and draw plans from the shell."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import RateCard, estimate, estimate_csv, json_schema, render_svg, summarize, validate_data


def _load(path: str) -> object:
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="plinth-plan", description="Work with Plinth plan files.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="Check a plan and list problems.")
    v.add_argument("plan")
    v.add_argument("--json", action="store_true", help="Print the report as JSON.")
    s = sub.add_parser("summary", help="Room areas and counts.")
    s.add_argument("plan")
    e = sub.add_parser("estimate", help="Quantities and a priced estimate.")
    e.add_argument("plan")
    e.add_argument("--rates", help="A rate card JSON file (default: the built-in sample rates).")
    e.add_argument("--csv", action="store_true", help="Print CSV instead of JSON.")
    d = sub.add_parser("svg", help="Draw one level as SVG.")
    d.add_argument("plan")
    d.add_argument("--level")
    d.add_argument("-o", "--out")
    d.add_argument("--width", type=int, default=800)
    sub.add_parser("schema", help="Print the JSON Schema.")
    args = ap.parse_args(argv)

    if args.cmd == "schema":
        print(json.dumps(json_schema(), indent=2))
        return 0
    plan, report = validate_data(_load(args.plan))
    if args.cmd == "validate":
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            for i in report.issues:
                print(f"{i.severity.upper():8} {i.code:24} {i.path}: {i.message}")
            print("OK" if report.ok else f"{len(report.errors)} error(s)")
        return 0 if report.ok else 1
    if plan is None:
        for i in report.issues:
            print(f"{i.path}: {i.message}", file=sys.stderr)
        return 1
    if args.cmd == "summary":
        print(json.dumps(summarize(plan), indent=2))
        return 0
    if args.cmd == "estimate":
        rates = RateCard.model_validate(_load(args.rates)) if args.rates else None
        est = estimate(plan, rates)
        print(estimate_csv(est) if args.csv else json.dumps(est, indent=2), end="" if args.csv else "\n")
        return 0
    svg = render_svg(plan, args.level, width=args.width)
    if args.out:
        Path(args.out).write_text(svg, encoding="utf-8")
    else:
        print(svg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
