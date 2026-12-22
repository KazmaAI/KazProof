"""Command line of a fictional record keeper."""
import argparse
import os
import sys

from store.config import load
from store.defaults import FORMATS, MAX_ROWS, days_for


def common(parser):
    parser.add_argument("--state-dir", metavar="DIR", help="folder for local state")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")


def build():
    parser = argparse.ArgumentParser(prog="records", description="Keep and export records")
    parser.add_argument("--version", action="version", version="2.0")
    commands = parser.add_subparsers(dest="command", required=True)

    export = commands.add_parser("export", help="write records to a file", aliases=["dump"])
    export.add_argument("target", help="file to write")
    export.add_argument("--days", "-d", type=int, default=None, help="only records of the last days")
    export.add_argument("--format", choices=FORMATS, default="csv", help="file format")
    export.add_argument("--limit", type=int, default=MAX_ROWS, help="largest number of rows")
    export.add_argument("--compress", action="store_true", help="write a zip archive")
    common(export)
    export.set_defaults(run=run_export)

    purge = commands.add_parser("purge", help="delete old records")
    purge.add_argument("--before", required=True, metavar="DATE", help="delete records older than this date")
    choice = purge.add_mutually_exclusive_group()
    choice.add_argument("--dry-run", action="store_true", help="show what would be deleted")
    choice.add_argument("--yes", action="store_true", help="do not ask")
    purge.add_argument("--keep", type=int, default=0, help="number of records to keep")
    common(purge)
    purge.set_defaults(run=run_purge)

    clean = commands.add_parser("clean", help="remove temporary files")
    clean.add_argument("--plan", choices=["basic", "team"], default="basic")
    clean.add_argument("--keep-days", type=int, help="days to keep temporary files")
    clean.set_defaults(run=run_clean)

    serve = commands.add_parser("serve", help="answer requests")
    serve.add_argument("--port", type=int, default=int(os.environ.get("RECORDS_PORT", "8080")), help="port to listen on")
    serve.add_argument("--timeout", type=float, default=30, help="seconds to wait for a request")
    serve.add_argument("--plan", choices=["basic", "team"], default="basic")
    serve.add_argument("--trace", action="store_true", help="write a trace")
    serve.set_defaults(run=run_serve)
    return parser


def run_export(args):
    settings = load()
    days = args.days
    if days is None:
        days = os.environ.get("RECORDS_DAYS") or settings["retention"]["days"]
    if args.limit > 5000:
        raise SystemExit("--limit is at most 5000")
    return write(args.target, last(int(days)), args.format, args.limit, args.compress, args.json, args.state_dir)


def run_purge(args):
    return delete(args.before, args.keep, dry=args.dry_run, ask=not args.yes, json=args.json, state=args.state_dir)


def run_clean(args):
    keep = args.keep_days
    if keep is None:
        keep = 14 if args.plan == "basic" else 90
    return sweep(keep)


def run_serve(args):
    return listen(args.port, args.timeout, days_for(args.plan))


def main():
    args = build().parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
