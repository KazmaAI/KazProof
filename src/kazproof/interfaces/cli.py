"""Console adapter for the portable, read-only audit tools."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys

from .. import __version__
from ..app import find, focus, summary
from ..compare.pages import compare
from ..domain.ledger import Row
from ..observe.impact import Hunk, impact
from ..project import doctor
from ..sources.bundle import read_bundle


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="kazproof", description="Inspect local audit evidence.")
    root.add_argument("--version", action="version", version="%(prog)s " + __version__)
    commands = root.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("doctor", "validate a local project without acquiring sources"),
        ("verify", "check ledger consistency and any supplied file digests"),
        ("gate", "return 1 for open ledger issues or incomplete review"),
        ("find", "search claims, findings and facts"),
        ("focus", "inspect a page or the first partial coverage entry"),
        ("impact", "rank review candidates for explicit changed paths"),
        ("compare", "compare two UTF-8 files for line and number changes"),
    ):
        cmd = commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        cmd.add_argument("--json", action="store_true", help="return full results as JSON")
        if name == "doctor":
            cmd.add_argument("config", type=Path)
            cmd.add_argument("--state-dir", type=Path, help="absolute local state override")
        elif name == "compare":
            cmd.add_argument("left", type=Path)
            cmd.add_argument("right", type=Path)
        else:
            cmd.add_argument("folder", type=Path, help="local ledger directory")
        if name == "find":
            cmd.add_argument("query")
        if name == "focus":
            cmd.add_argument("doc", nargs="?")
        if name == "impact":
            cmd.add_argument("--change", action="append", default=[], metavar="PATH")
            cmd.add_argument("--lines", action="append", default=[], metavar="PATH:START,COUNT",
                             help="old-side changed lines, zero count indicates insertion")
            cmd.add_argument("--related-limit", type=int, default=5,
                             help="maximum related IDs in the text view only")
    return root


def run(args: argparse.Namespace) -> Row:
    if args.command == "doctor":
        return doctor(args.config, state_dir=args.state_dir)
    if args.command == "compare":
        return compare(args.left.read_text(encoding="utf-8-sig"),
                       args.right.read_text(encoding="utf-8-sig"))
    if args.command == "impact":
        if not args.change and not args.lines:
            raise ValueError("supply --change or --lines")
        if args.related_limit < 0:
            raise ValueError("related limit must be non-negative")
    bundle = read_bundle(args.folder)
    if args.command == "impact":
        return impact(bundle, args.change, [Hunk.parse(s) for s in args.lines])
    if args.command == "find":
        return find(bundle, args.query)
    if args.command == "focus":
        return focus(bundle, args.doc)
    return summary(bundle)


def render(args: argparse.Namespace, report: Row) -> str:
    if args.json:
        return json.dumps(report, sort_keys=True, ensure_ascii=False)
    if args.command in ("verify", "gate"):
        return "\n".join([
            f"Ledger  {report['gate']}    Manifest  {report['manifest']}",
            f"{report['checked']} checked, {report['partial']} partial, {report['claims']} claims",
            f"{report['open_findings']} open, {report['withdrawn']} withdrawn",
            f"Candidate groups  {len(report['groups'])}    Wording conflicts  {len(report['conflicts'])}",
            f"{len(report['missing_evidence'])} claims without evidence references",
            "Structural checks only. Claim accuracy requires independent review.",
        ])
    if args.command == "impact":
        lines = ["Review suggestions only. Inspect new promises separately."]
        for category in ("citation", "direct", "unmapped", "related"):
            ids = report[category]
            shown = ids[:args.related_limit] if category == "related" else ids
            lines.append(f"{category} ({len(ids)})")
            for key in shown:
                reasons = ", ".join(report["citation_matches"].get(key, []))
                label = f"{key}  {reasons}".rstrip()
                lines.append("  " + "".join(c if c.isprintable() else "?" for c in label))
            if len(shown) < len(ids):
                lines.append(f"  {len(ids) - len(shown)} more in --json")
        return "\n".join(lines)
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        report = run(args)
        output = render(args, report)
    except (ValueError, OSError, csv.Error) as exc:
        print(f"kazproof: {exc}", file=sys.stderr)
        return 2
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    print(output)
    return int(args.command == "gate" and report["gate"] == "PROVISIONAL")
