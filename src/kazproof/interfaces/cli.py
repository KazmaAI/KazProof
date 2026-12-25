"""Console adapter for the portable, read-only audit tools."""
from __future__ import annotations

import argparse
import csv
from functools import partial
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time
from typing import TYPE_CHECKING, Any, NoReturn

from .. import __version__
from ..app import find, focus, summary
from ..app.outcome import Outcome, printable
from ..app.workspace import open_store
from ..compare.pages import compare
from ..domain.errors import Conflict, InvalidInput, KazProofError
from ..domain.ledger import Row
from ..observe.impact import Hunk, impact
from ..project import doctor, load_project
from . import agent, commands as workspace_commands
from .progress import Progress
from ..sources.bundle import read_bundle

if TYPE_CHECKING:
    from .window.home import Home

LATE = 25.0  # seconds until a window that did not come is replaced by the usual browser


class Told(argparse.ArgumentParser):
    """The same commands for a button or an agent. Words that do not fit are a mistake in the request, so the reason is an answer. Nothing is printed, because the words come from the request."""

    def error(self, message: str) -> NoReturn:
        raise InvalidInput(message)


def parser(kind: type[argparse.ArgumentParser] = argparse.ArgumentParser) -> argparse.ArgumentParser:
    root = kind(prog="kazproof", description="Inspect local audit evidence.")
    root.add_argument("--version", action="version", version="%(prog)s " + __version__)
    commands = root.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("doctor", "validate a local project without acquiring sources"),
        ("verify", "check ledger consistency and any supplied file digests"),
        ("gate", "return 1 for open ledger issues or incomplete review"),
        ("find", "search claims, findings and facts"),
        ("focus", "inspect a page or the first partial coverage entry"),
        ("impact", "show what changed sources affect, or rank review candidates of a ledger for explicit paths"),
        ("compare", "compare governing documents with the pages they govern, or two UTF-8 files for line and number changes"),
    ):
        cmd = commands.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        cmd.add_argument("--json", action="store_true", help="return full results as JSON")
        if name == "doctor":
            cmd.add_argument("config", type=Path, help="project configuration file")
            cmd.add_argument("--state-dir", type=Path, metavar="PATH", help="absolute local state override")
            cmd.add_argument("--permissions", type=Path, metavar="FILE", help="also check this permission file and show what it allows")
        elif name == "compare":
            cmd.add_argument("left", type=Path, help="project configuration, or the first of two files")
            rest = cmd.add_argument("right", type=Path, nargs="?", help="the second file. Leave it out for a project")
            cmd.set_defaults(rest=rest)
            workspace_commands.compare_options(cmd)
        else:
            cmd.add_argument("folder", type=Path, help="local ledger directory" + (" or project configuration" if name == "impact" else ""))
        if name == "find":
            cmd.add_argument("query", help="ID or text to look for")
        if name == "focus":
            rest = cmd.add_argument("doc", nargs="?", help="page to inspect. Default is the first that was only read in part")
            cmd.set_defaults(rest=rest)
        if name == "impact":
            cmd.add_argument("--change", action="append", default=[], metavar="PATH", help="ledger: a file that changed, repeatable")
            cmd.add_argument("--lines", action="append", default=[], metavar="PATH:START,COUNT",
                             help="ledger: changed lines of the former file, where a count of 0 is an insertion, repeatable")
            cmd.add_argument("--related-limit", type=int, default=5,
                             help="ledger: most related IDs that the text view shows")
            cmd.add_argument("--as-of", metavar="TIME", help="project: evaluation time in UTC, or now")
            workspace_commands.captures(cmd, "project: compare the snapshots that already exist")
            cmd.add_argument("--keep-nothing", action="store_true", help="project: do not even keep the new captures")
            cmd.add_argument("--limit", type=int, metavar="N", help="project: only the first N entries of each list, the gravest first, and how many there are besides")
            cmd.add_argument("--full", action="store_true", help="project: recheck everything")
            cmd.add_argument("--state-dir", type=Path, metavar="PATH", help="project: absolute local state override")
    workspace_commands.register(commands)
    text = "open the window of KazProof in the browser, only for this computer"
    cmd = commands.add_parser("app", help=text, description=text, allow_abbrev=False)
    cmd.add_argument("project", type=Path, nargs="?", help="project file to open first. Default is the list of projects")
    cmd.add_argument("--port", type=int, default=0, metavar="N", help="port on this computer. Default is a free one")
    either = cmd.add_mutually_exclusive_group()
    either.add_argument("--window", action="store_true", help="open it as a window of its own, with an installed Chrome or Edge. Without one of them it opens in the usual browser")
    either.add_argument("--no-browser", action="store_true", help="only print the address. It opens the window once. For another time, run this command again in a second terminal: it then prints a new address, which waits two minutes")
    cmd.add_argument("--idle", type=float, metavar="MINUTES", help="end by itself if the page was closed for so long and no work is left. Without it the window stays until Ctrl+C")
    return root


def run(args: argparse.Namespace) -> Row:
    if args.command == "doctor":
        return doctor(args.config, state_dir=args.state_dir, permissions=args.permissions)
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


def emit(text: str) -> bool:
    """Whether everything was written. A program that reads the output can stop early, and a disk can be full. A result that nobody got must not look like one."""
    try:
        if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
            sys.stdout.reconfigure(encoding="utf-8")
        print(text, flush=True)
        return True
    except OSError as error:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # Python would try to write the rest once more at the end.
        print(f"kazproof: the output could not be written completely ({error.strerror or error}). What the command did is kept", file=sys.stderr)
        return False


def workspace_main(args: argparse.Namespace) -> int:
    """Exit codes: 0 complete, 1 findings, 2 invalid input, 3 incomplete, 4 internal, 130 cancelled."""
    try:
        with Progress():
            outcome = workspace_commands.execute(args)
    except KazProofError as error:
        print("\n".join(map(printable, f"kazproof: {error}".splitlines())), file=sys.stderr)
        return error.exit_code
    except KeyboardInterrupt:
        print("kazproof: cancelled, committed progress is kept", file=sys.stderr)
        return 130
    except OSError as error:
        print(printable(f"kazproof: {error.strerror or error} ({Path(error.filename).name if error.filename else 'file'})"), file=sys.stderr)
        return 2
    except Exception as error:  # Any other failure is a defect and must never look like a pass.
        print(printable(f"kazproof: internal failure, {type(error).__name__}: {error}"), file=sys.stderr)
        return 4
    if not emit(json.dumps(outcome.envelope(), ensure_ascii=False, sort_keys=True) if args.json else "\n".join(map(printable, outcome.lines))):
        return 2
    if outcome.opens:
        show(outcome.opens)
    return outcome.exit_code


def show(path: Path) -> None:
    """Open a file that was just written, in the browser of this person. Only because they asked with --open."""
    show_address(path.resolve().as_uri(), path.name)


def show_address(address: str, told: str = "the address") -> bool:
    import webbrowser
    if done := webbrowser.open(address):
        return done
    print(printable(f"kazproof: no browser could be started, open {told} yourself"), file=sys.stderr)
    return False


def parse(root: argparse.ArgumentParser, argv: list[str] | None) -> argparse.Namespace:
    """Names can also stand after an option. Python 3.11 does not count them if there may be none, so they are added here."""
    args, left = root.parse_known_args(argv)
    if left:
        rest = getattr(args, "rest", None)
        if rest is None or getattr(args, rest.dest) or rest.nargs == "?" and len(left) > 1 or any(x.startswith("-") and x != "-" for x in left):
            root.error(f"unrecognized arguments: {' '.join(left)}")
        found = []
        for x in left:
            try:
                found.append(rest.type(x) if rest.type else x)
            except argparse.ArgumentTypeError as problem:
                root.error(f"argument {rest.metavar or rest.dest}: {problem}")
            except (TypeError, ValueError):
                root.error(f"argument {rest.metavar or rest.dest}: invalid {getattr(rest.type, '__name__', 'text')} value: {x!r}")
        setattr(args, rest.dest, found if rest.nargs == "*" else found[0])
    return args


def resolve(argv: list[str] | None, kind: type[argparse.ArgumentParser] = argparse.ArgumentParser) -> argparse.Namespace:
    """The command that these words mean. Two of them work with a ledger or with a project."""
    args = parse(parser(kind), argv)
    if args.command == "impact" and args.folder.is_file():
        args.handler = workspace_commands.workspace_impact
    if args.command == "compare" and (args.right is None or workspace_commands.compare_uses_project(args)):
        args.handler = workspace_commands.workspace_compare
    return args


def serve(args: argparse.Namespace) -> int:
    """Every tool of an agent is a command for this one project, with the same words as in the console."""
    project = [str(args.config), *(["--state-dir", str(args.state_dir)] if args.state_dir else [])]

    def run(words: list[str]) -> Outcome:
        depth = 2 if words[0] == "judge" else 1
        asked = resolve([*words[:depth], *project, *words[depth:], *(x for name in args.shown_to for x in ("--as", name))], Told)
        asked.typed = args.config.name  # An agent needs no folder of this computer.
        return workspace_commands.execute(asked)
    try:
        project_ = load_project(args.config, state_dir=args.state_dir)
        with open_store(project_):
            pass  # A project that cannot be read is told at once and not to the agent.
        agent.serve(run, limited=bool(args.shown_to), judge=project_.judge)
    except KazProofError as error:
        print(printable(f"kazproof: {error}"), file=sys.stderr)
        return error.exit_code
    except KeyboardInterrupt:
        return 130
    return 0


def pressed(own: Home, project: Path | None, words: list[str]) -> Outcome:
    """What a button does: a command with the same words as in the console. What this person allowed the project is added to a command that asks for it and was given nothing else."""
    from .window.actions import PROJECT
    if PROJECT not in words:
        return workspace_commands.execute(resolve(words, Told))
    if project is None:
        raise InvalidInput("open a project first")
    args = resolve([str(project) if w == PROJECT else w for w in words], Told)
    if getattr(args, "permissions", "") is None:
        args.permissions = own.permissions(project)
    return workspace_commands.execute(args)


def window(args: argparse.Namespace) -> int:
    """Every button is a command for a project, see `pressed`."""
    from .window import home, program, server
    from .window.computer import here

    place, computer = home.folder(), here()

    def bring(address: str, facts: dict[str, Any]) -> bool:
        """Open the window of its own or the usual browser, and note which program shows it."""
        if args.window and (number := program.own_window(computer, address)):
            program.note(place, **{**facts, "opened": time.time(), "browsers": [*facts.get("browsers", []), number][-9:]})  # A browser that runs already takes the page over, and the new number is gone.
            return True
        if not show_address(address) and args.window:
            raise InvalidInput("no browser could be started")  # Whoever asked for a window may see no console.
        return False

    def show(address: str) -> None:
        if args.window:  # Whoever opens the address first gets the key. Whoever started this can be an agent, or a program that keeps what is printed.
            emit("KazProof opens its window. Press Ctrl+C here to end it.\nIf no window comes, kazproof app --no-browser prints an address. Whoever opens it first works in your name, so do not pass it on.")
        else:
            emit(f"KazProof is open at {address}\nThis address works once and only on this computer. kazproof app --no-browser in a second terminal prints a new one. Press Ctrl+C here to end it.")
        facts = {"port": served.port, "secret": served.secret}
        program.note(place, **facts, opened=time.time() if args.window else 0)
        if not args.no_browser and bring(served.address(page), facts):
            late = threading.Timer(LATE, lambda: served.entered or show_address(served.address(page)))  # An installed browser can still refuse to open a window.
            late.daemon = True
            late.start()

    def again(project: Path | None) -> int:
        """KazProof runs already. This start only brings its window, and ends."""
        found = program.running(place, partial(server.knock, direct=args.no_browser), str(project) if project else "")
        if found is None:
            raise Conflict("KazProof runs already and gives no answer. Wait two minutes and start it again. If that does not help, sign out of the computer and in again")
        address, facts = found
        emit(f"KazProof is open already at {address}\nThis address works once and for two minutes, and only on this computer." if args.no_browser else "KazProof is open already, its window comes up")
        if not args.no_browser and not (args.window and not project and program.forward(place)):
            bring(address, program.noted(place) or facts)
        return 0
    only = program.Only(place)
    try:
        project = args.project.absolute() if args.project else None
        if project:
            load_project(project)
        if not only.take():
            return again(project)
        own = home.Home(place)
        page = f"/project/{own.remember(project)['id']}" if project else "/"
        threading.Thread(target=own.clear_up, name="kazproof-clear", daemon=True).start()  # A large state takes a moment, and nobody has to wait for it.
        served = server.Window(own, partial(pressed, own))
        server.serve(served, port=args.port, page=page, show=show, idle=args.idle * 60 if args.idle else None, tell=emit)
    except KazProofError as error:
        print(printable(f"kazproof: {error}"), file=sys.stderr)
        return error.exit_code
    except OSError as error:
        print(printable(f"kazproof: the window could not be opened ({error.strerror or error})"), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0  # This is how a person closes it.
    finally:
        only.give_back()
    return 0


def _stop_in_order() -> None:
    """A service that cancels a job sends a signal that would end the program at once. It then ends as it does after Ctrl+C, so that temporary folders are removed."""
    if threading.current_thread() is threading.main_thread():
        for name in ("SIGTERM", "SIGBREAK"):  # The second one is that of Windows.
            if (number := getattr(signal, name, None)) is not None and signal.getsignal(number) is signal.SIG_DFL:
                signal.signal(number, signal.default_int_handler)


def main(argv: list[str] | None = None) -> int:
    _stop_in_order()
    args = resolve(argv)
    if args.command == "agent" and args.action == "serve":
        return serve(args)
    if args.command == "app":
        return window(args)
    if hasattr(args, "handler"):
        return workspace_main(args)
    try:
        report = run(args)
        output = render(args, report)
    except (ValueError, OSError, csv.Error) as exc:
        print("\n".join(map(printable, f"kazproof: {exc}".splitlines())), file=sys.stderr)
        return 2
    if not emit(output):
        return 2
    return int(args.command == "gate" and report["gate"] == "PROVISIONAL")
