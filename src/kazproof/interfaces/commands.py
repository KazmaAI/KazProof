"""Console bindings for workspace use cases. Each handler only parses, calls the app and returns an Outcome."""
from __future__ import annotations

import argparse
from pathlib import Path

from ..app import capture, workspace
from ..app.outcome import Outcome


def _common(cmd: argparse.ArgumentParser, *, config: bool = True) -> argparse.ArgumentParser:
    if config:
        cmd.add_argument("config", type=Path, help="project configuration file")
        cmd.add_argument("--state-dir", type=Path, help="absolute local state override")
    cmd.add_argument("--json", action="store_true", help="return the full result as JSON")
    return cmd


def _add(group, name: str, text: str, handler, *, config: bool = True) -> argparse.ArgumentParser:
    cmd = group.add_parser(name, help=text, description=text, allow_abbrev=False)
    cmd.set_defaults(handler=handler)
    return _common(cmd, config=config)


def register(commands) -> None:
    cmd = _add(commands, "init", "create or confirm the local workspace without reading sources",
               lambda a: workspace.init(a.config, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--actor", default="operator", help="name recorded in the event history")

    group = commands.add_parser("workspace", help="check, back up, restore or upgrade the local state",
                                description="Maintain the local state.").add_subparsers(dest="action", required=True)
    _add(group, "check", "verify history, references and content", lambda a: workspace.check(a.config, state_dir=a.state_dir))
    _add(group, "upgrade", "migrate the state format after a backup",
         lambda a: workspace.upgrade(a.config, state_dir=a.state_dir))
    cmd = _add(group, "backup", "write a verified copy to a new directory",
               lambda a: workspace.back_up(a.config, a.target, state_dir=a.state_dir))
    cmd.add_argument("target", type=Path)
    cmd = _add(group, "restore", "rebuild missing state from a backup",
               lambda a: workspace.recover(a.config, a.source, state_dir=a.state_dir))
    cmd.add_argument("source", type=Path)

    cmd = _add(commands, "snapshot", "capture configured sources as immutable revisions",
               lambda a: capture.snapshot(a.config, a.source, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--source", action="append", default=[], metavar="ID", help="limit to a source, repeatable")
    cmd.add_argument("--actor", default="operator")
    cmd = _add(commands, "sources", "list sources with their newest capture and gaps",
               lambda a: capture.list_sources(a.config, a.source, entries=a.entries, state_dir=a.state_dir))
    cmd.add_argument("--source", action="append", default=[], metavar="ID")
    cmd.add_argument("--entries", action="store_true", help="include every file, ignored path and gap in the JSON result")


def execute(args: argparse.Namespace) -> Outcome:
    return args.handler(args)
