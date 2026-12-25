"""Console bindings for workspace use cases. Each handler only parses, calls the app and returns an Outcome."""
from __future__ import annotations

import argparse
from pathlib import Path

from ..app import answering, approving, assisting, auditing, authoring, baselines, capture, changing, commenting, comparing, connectors, dashboard, earlier, executing, extracting, fixing, grouping, importing, inbox, judge_code, judge_queue, judge_run, judge_seen, judging, keeping, listing, observing, overview, permitting, present, prompting, reading, recalling, referencing, releasing, reporting, reviewing, searching, settings, showing, sites, skills, starting, surface, tongues, tracing, translations, trialing, upcoming, verifying, viewing, workspace
from ..app.outcome import Outcome, quoted
from ..assist import known
from ..domain import records as r
from ..domain.errors import InvalidInput, NotPermitted
from ..domain.people import person
from ..permissions import EFFORTS, load_permissions
from ..project import load_project
from ..report.view import SINCE
from ..storage.database import explaining


def _common(cmd: argparse.ArgumentParser, *, config: bool = True) -> argparse.ArgumentParser:
    if config:
        cmd.add_argument("config", type=Path, help="project configuration file")
        cmd.add_argument("--state-dir", type=Path, metavar="PATH", help="absolute local state override")
    cmd.add_argument("--json", action="store_true", help="return the full result as JSON")
    return cmd


def _add(group, name: str, text: str, handler, *, config: bool = True, shared: bool = False) -> argparse.ArgumentParser:
    """`shared` commands only read, so they can also show what somebody else may read."""
    cmd = group.add_parser(name, help=text, description=text, allow_abbrev=False)
    cmd.set_defaults(handler=handler)
    if shared:
        _as(cmd)
    return _common(cmd, config=config)


def _alone(group, name: str, text: str, handler) -> argparse.ArgumentParser:
    """It works with the project file and needs no state."""
    cmd = _add(group, name, text, handler, config=False)
    cmd.add_argument("config", type=Path, help="project configuration file")
    return cmd


def _as(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--as", dest="shown_to", action="append", default=[], metavar="NAME", help="show only what this person or group may read, repeatable. Everything is evaluated without the rest")


def _gate(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--gate-only", action="store_true", help="exit with 1 only if a limit in the [gate] table is exceeded. Without limits this only gives advice")


def _moment(cmd: argparse.ArgumentParser, *, actor: bool = True) -> None:
    cmd.add_argument("--as-of", metavar="TIME", help="evaluation time in UTC, or now. Default is as_of from the configuration")
    if actor:
        cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")


def _decided(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who decides")


def _seen(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--seen", action="append", default=[], metavar="ID@REVISION", help="what you looked at, as review show names it, repeatable. If somebody changed it since, or named other evidence for a statement among it, nothing is recorded")


def _read(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--revision", type=int, metavar="N", help="the revision that you have read. If the correction has another one by now, nothing is decided")


def _described(cmd: argparse.ArgumentParser) -> None:
    """The words of a cause."""
    cmd.add_argument("--title", metavar="TEXT", help="a short name for it")
    cmd.add_argument("--mechanism", metavar="TEXT", help="how the findings came about")
    cmd.add_argument("--remedy", metavar="TEXT", help="what settles all of them")
    cmd.add_argument("--owner", choices=r.OWNERS, help="who has to act. Default is taken from the findings or causes")
    _decided(cmd)


def _spoken(value: str) -> tuple[str, str, str]:
    """A document with its language. A path can hold an equals sign, a language cannot."""
    document, _, tag = value.rpartition("=")
    source, _, path = document.partition("/")
    if not (source and path and tag):
        raise InvalidInput(f"expected SOURCE/PATH=LANGUAGE, not {value}")
    return source, path, tag


def _lines(value: str) -> tuple[int, ...]:
    first, _, last = value.partition("-")
    try:
        return int(first), int(last or first)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected one line or FIRST-LAST, not {value}") from None


def _pairs(values: list[str], option: str) -> dict[str, str]:
    result = {}
    for value in values:
        left, sep, right = value.partition("=")
        if not (sep and left and right) or left in result:
            raise InvalidInput(f"{option} expects unique NAME=VALUE pairs")
        result[left] = right
    return result


def workspace_impact(args: argparse.Namespace) -> Outcome:
    if args.change or args.lines:
        raise InvalidInput("--change and --lines describe a ledger directory, a project configuration is compared with its sources")
    return observing.observe(args.folder, as_of=args.as_of, capture=not args.no_snapshot, permissions=args.permissions, full=args.full, record=False, keep=not args.keep_nothing, limit=args.limit, state_dir=args.state_dir)


def captures(cmd: argparse.ArgumentParser, told: str) -> None:
    """For each command that reads the sources first."""
    cmd.add_argument("--no-snapshot", action="store_true", help=told)
    _permissions(cmd)


ELSEWHERE = "says where folders outside of the project lie, so that nothing is written among their documents"


def _permissions(cmd: argparse.ArgumentParser, told: str = "what this run may do beyond reading local files, such as asking a published site") -> None:
    cmd.add_argument("--permissions", type=Path, metavar="FILE", help=f"{told}. The file lies outside of the project")


def _allows(cmd: argparse.ArgumentParser) -> None:
    """For commands that only work with what is stored. They need no permission, but a person or an agent gives every command of a project the same options."""
    cmd.add_argument("--permissions", dest="spare_permissions", type=Path, metavar="FILE", help="the permission file of the project. This command needs nothing from it and only looks whether it fits, so that every command can have the same options. The file lies outside of the project")
    act = cmd.get_default("handler")

    def handler(args: argparse.Namespace) -> Outcome:
        if args.spare_permissions is not None:
            load_permissions(args.spare_permissions, load_project(args.config).project, args.config.absolute().parent)
        return act(args)
    cmd.set_defaults(handler=handler)


def _assistance(cmd: argparse.ArgumentParser, *, purpose: bool = True) -> None:
    _permissions(cmd, "names the models that may be asked, what they may see and what they may use")
    cmd.add_argument("--provider", metavar="NAME", help="which of the permitted models, if there are several")
    if purpose:
        cmd.add_argument("--purpose", choices=["judge", "classify"], default="judge", help="judge: look at the evidence of a statement. classify: say what a sentence is that no rule recognized")
        cmd.add_argument("--limit", type=_most, default=assisting.SHOWN, metavar="N", help="most requests of this run")
        cmd.add_argument("--again", action="store_true", help="also ask what this model already answered")
        rest = cmd.add_argument("id", nargs="*", help="claims, occurrences or decisions, instead of everything that waits")
        cmd.set_defaults(rest=rest)


def _typed(args: argparse.Namespace) -> str:
    """The project file as the person named it, so that the commands of an answer work in the same folder."""
    return getattr(args, "typed", None) or quoted(args.config)


def _most(value: str) -> int:
    if not value.isdecimal() or not 0 < int(value) <= 100_000:
        raise argparse.ArgumentTypeError("expected a number from 1 to 100000")
    return int(value)


def _rows(value: str) -> int:
    if not value.isdecimal() or not 0 < int(value) <= 500:
        raise argparse.ArgumentTypeError(f"expected a number from 1 to {listing.MOST}")
    return int(value)


def _paged(cmd: argparse.ArgumentParser, told: str, shown: int | None) -> None:
    cmd.add_argument("--find", default="", metavar="TEXT", help=f"{told}. Case, vowel marks and the forms of a letter do not matter")
    cmd.add_argument("--limit", type=_rows, default=shown, metavar="N", help=f"show at most this many rows, 1 to {listing.MOST}. Default is {shown or 'all of them'}")
    cmd.add_argument("--skip", type=int, default=0, metavar="N", help="number of rows to leave out before them")


def _now(cmd: argparse.ArgumentParser) -> None:
    _permissions(cmd, "with --now: names the folders outside of the project that may be looked at")
    cmd.add_argument("--now", action="store_true", help="also look at the files as they are now, and tell which of them differ from the last capture. Nothing is stored")


def _number(value: str) -> int:
    if not (value.isdecimal() and value.isascii()) or len(value) > 9:
        raise argparse.ArgumentTypeError("expected a number")
    return int(value)


def compare_options(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--rule", help="project: only this rule")
    cmd.add_argument("--relation", action="append", default=[], choices=(*comparing.WORK, "agrees", "same"), help="project: list this kind, repeatable. Default is everything that needs a person")
    captures(cmd, "project: compare the snapshots that already exist")
    cmd.add_argument("--state-dir", type=Path, metavar="PATH", help="project: absolute local state override")
    _moment(cmd)


def compare_uses_project(args: argparse.Namespace) -> bool:
    return bool(args.rule or args.relation or args.no_snapshot or args.permissions or args.state_dir or args.as_of)


def workspace_compare(args: argparse.Namespace) -> Outcome:
    if args.right is not None:
        raise InvalidInput("name two files to compare their lines, or one project configuration to compare its documents")
    return comparing.compare(args.left, as_of=args.as_of, capture=not args.no_snapshot, permissions=args.permissions, rule=args.rule, relations=args.relation, state_dir=args.state_dir, actor=args.actor)


def _package(a: argparse.Namespace) -> Outcome:
    done = judging.ahead(a.config, limit=judging.SHOWN if a.limit is None else a.limit, kind=a.kind, typed=_typed(a), state_dir=a.state_dir) if a.items or a.limit is not None else judging.page(a.config, kind=a.kind, share=a.share, brief=a.brief, only=a.page, files=a.files, seen=a.seen, typed=_typed(a), state_dir=a.state_dir)
    return judging.put(done, a.config, a.output, state_dir=a.state_dir) if a.output else done


def register(commands) -> None:
    cmd = _add(commands, "new", "make a folder with a project file for a first check",
               lambda a: starting.prepare(a.folder, name=a.name, languages=tuple(a.language), governing=a.governing, documents=a.documents, deciding=a.decided_by, permissions=a.permissions, pair=None if a.pairs is None else a.pairs == "yes", without=a.exclude, example=a.example, dry_run=a.dry_run, actor=a.actor), config=False)
    cmd.add_argument("folder", type=Path, help="a folder that does not exist yet")
    cmd.add_argument("--governing", action="store_true", help="also a folder for documents that decide what is right, such as a policy")
    cmd.add_argument("--documents", action="append", default=[], type=starting.placed, metavar="PATH", help="a folder with documents to check that stays where it is, repeatable. Write ar=PATH if everything in it is in this language")
    cmd.add_argument("--decided-by", action="append", default=[], type=starting.placed, metavar="PATH", help="the same for a folder with documents that decide what is right, such as a policy, repeatable")
    cmd.add_argument("--exclude", action="append", default=[], type=Path, metavar="PATH", help="leave out this folder in one of them, such as an archive or drafts, repeatable")
    cmd.add_argument("--permissions", type=Path, metavar="FILE", help="a new permission file outside of the project, which says where --documents and --decided-by lie. Later commands need it")
    cmd.add_argument("--language", action="append", default=[], metavar="TAG", help="language of the documents such as en or ar, the main one first, repeatable")
    cmd.add_argument("--pairs", choices=("yes", "no"), help="yes compares pages in two languages that belong together by their names, no says that none do. Without it --dry-run shows which ones they are, and nothing pairs them")
    cmd.add_argument("--name", help="name of the project, otherwise made from the name of the folder")
    cmd.add_argument("--example", action="store_true", help="fill the folder with an invented library, to try everything without documents of your own")
    cmd.add_argument("--dry-run", action="store_true", help="check everything and say what would be made, without writing")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="name recorded in the event history")

    cmd = _add(commands, "permit", "say in a permission file where the sources outside of the project lie", lambda a: starting.permit(a.config, {k: Path(v) for k, v in _pairs(a.folder, "--folder").items()}, a.permissions))
    cmd.add_argument("--folder", action="append", default=[], metavar="SOURCE=PATH", help="the folder of a source with elsewhere = true, repeatable")
    cmd.add_argument("--permissions", type=Path, required=True, metavar="FILE", help="the permission file. A new one is made, and in an existing one everything else stays as it is. The file lies outside of the project")

    cmd = _add(commands, "init", "create or confirm the local workspace without reading sources",
               lambda a: workspace.init(a.config, aside=a.aside, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    cmd.add_argument("--aside", action="store_true", help="begin anew although there is a state, for one that nothing can be done with any more. It is kept beside the new one")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="name recorded in the event history")

    group = commands.add_parser("workspace", help="check, repair, back up, restore or upgrade the local state",
                                description="Maintain the local state.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "check", "verify history, references and content", lambda a: workspace.check(a.config, saved=a.saved, state_dir=a.state_dir))
    cmd.add_argument("--saved", type=Path, metavar="COPY", help="an earlier backup. The history has to go on from where it ends")
    _add(group, "status", "tell in which form the stored state is, how large, and what can be removed. For the result of the last check use kazproof status", lambda a: keeping.status(a.config, state_dir=a.state_dir))
    cmd = _add(group, "tidy", "remove former states, old databases, copies for others or half finished folders, by the names that status tells", lambda a: keeping.tidy(a.config, a.names, state_dir=a.state_dir))
    rest = cmd.add_argument("names", nargs="*", metavar="NAME", help="what to remove, at least one")
    cmd.set_defaults(rest=rest)
    _add(group, "rebuild", "write the indexes again from the history", lambda a: workspace.rebuild(a.config, state_dir=a.state_dir))
    _add(group, "upgrade", "migrate the state format after a backup",
         lambda a: workspace.upgrade(a.config, state_dir=a.state_dir))
    cmd = _add(group, "backup", "write a verified copy to a new directory",
               lambda a: workspace.back_up(a.config, a.target, state_dir=a.state_dir, permissions=a.permissions))
    cmd.add_argument("target", type=Path, help="new directory for the copy")
    _permissions(cmd, ELSEWHERE)
    cmd = _add(group, "restore", "rebuild missing state from a backup",
               lambda a: workspace.recover(a.config, a.source, aside=a.aside, state_dir=a.state_dir))
    cmd.add_argument("source", type=Path, help="directory of a backup")
    cmd.add_argument("--aside", action="store_true", help="put the backup in the place of the present state, which is kept beside it. Without this option a restore replaces nothing")
    cmd = _add(group, "saved", "tell what a backup holds, whether it is complete, and what came later here", lambda a: workspace.saved(a.config, a.source, state_dir=a.state_dir))
    cmd.add_argument("source", type=Path, help="directory of a backup")
    cmd = _add(group, "repair", "bring missing or altered content back from a backup. The history is not touched", lambda a: workspace.repair(a.config, a.source, state_dir=a.state_dir))
    cmd.add_argument("source", type=Path, help="directory of a backup")
    cmd = _add(group, "swap", "put a former state back that made room for another one, and keep the present one in the same way", lambda a: workspace.swap(a.config, a.name, state_dir=a.state_dir))
    cmd.add_argument("name", help="name of the former state, as status tells it")

    cmd = _add(commands, "snapshot", "capture configured sources as immutable revisions",
               lambda a: capture.snapshot(a.config, a.source, state_dir=a.state_dir, actor=a.actor, permissions=a.permissions, retry=a.retry, full=a.full))
    cmd.add_argument("--source", action="append", default=[], metavar="ID", help="limit to a source, repeatable")
    cmd.add_argument("--full", action="store_true", help="other systems: list every document again, although the changes would be enough")
    cmd.add_argument("--retry", action="store_true", help="published sites: only ask for pages that the last capture did not get, and keep the others")
    _permissions(cmd)
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(commands, "sources", "list each source as a whole, with its newest capture and gaps. For single files and what became of them use kazproof documents",
               lambda a: capture.list_sources(a.config, a.source, entries=a.entries, state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("--source", action="append", default=[], metavar="ID", help="only this source, repeatable")
    cmd.add_argument("--entries", action="store_true", help="with --json: every file as it was captured, every ignored path and every gap. What was read from a file tells kazproof documents")

    group = commands.add_parser("connector", help="look after sources that lie in another system",
                                description="Sources of the kind feed. The documents themselves come in with kazproof snapshot.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "status", "show how far each scope is known, without asking the other system", lambda a: connectors.status(a.config, a.source, state_dir=a.state_dir))
    cmd.add_argument("--source", action="append", default=[], metavar="ID", help="only this source, repeatable")
    cmd = _add(group, "check", "try with real requests whether a connector keeps the rules that a capture relies on. Nothing is recorded",
               lambda a: connectors.check(a.config, a.source, permissions=a.permissions, scopes=a.scope, limit=a.limit, pages=a.pages, state_dir=a.state_dir))
    cmd.add_argument("source", help="configured source of the kind feed")
    _permissions(cmd, "names the program that may be asked")
    cmd.add_argument("--scope", action="append", default=[], metavar="NAME", help="try only this scope, repeatable")
    cmd.add_argument("--limit", type=int, default=500, metavar="N", help="documents to ask for in one page")
    cmd.add_argument("--pages", type=int, default=200, metavar="N", help="most pages of one list, a longer one is not tried to its end")

    cmd = _add(commands, "extract", "read pages into statements and keep earlier evidence and decisions",
               lambda a: extracting.extract(a.config, a.source, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--source", action="append", default=[], metavar="ID", help="read this source, repeatable. Default is every publication, translation and obligation")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(commands, "read", "show what was read out of a captured file, with the place of every part and what is missing",
               lambda a: reading.read(a.config, a.source, a.path, limit=a.limit, skip=a.skip, state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("source", help="configured source")
    cmd.add_argument("path", help="path of the file inside of the source")
    cmd.add_argument("--limit", type=int, default=reading.SHOWN, metavar="N", help="number of parts to show, 200 without this")
    cmd.add_argument("--skip", type=int, default=0, metavar="N", help="number of parts to leave out before them")
    cmd = _add(commands, "documents", "list single files with what became of each: read, read in part, refused with the reason, or changed since. For the captures of whole sources use kazproof sources",
               lambda a: listing.documents(a.config, source=a.source, path=a.path, states=a.state, find=a.find, limit=a.limit, skip=a.skip, compare=a.now, permissions=a.permissions, state_dir=a.state_dir))
    cmd.add_argument("--state", action="append", default=[], choices=(*listing.STATES, listing.CHANGED, listing.OPEN), help="only files with this state, repeatable. open: something waits for a person there. Default is every document")
    cmd.add_argument("--source", metavar="ID", help="only this source")
    cmd.add_argument("--path", metavar="PAGE", help="only this file, or every file below this folder")
    _paged(cmd, "only files with these words in their path", listing.PAGE)
    _now(cmd)
    cmd = _add(commands, "statements", "list the recorded statements of a page or source with their meaning, and what waits for a person there",
               lambda a: listing.statements(a.config, source=a.source, path=a.path, disposition=a.disposition, lacking=a.lacking, find=a.find, limit=a.limit, skip=a.skip, state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("--source", metavar="ID", help="only statements in this source")
    cmd.add_argument("--path", metavar="PAGE", help="only statements on this page, or on every page below this folder")
    cmd.add_argument("--disposition", choices=["checkable", "procedure", "narrative", "example", "unclassified"], help="only statements of this kind")
    cmd.add_argument("--lacking", choices=auditing.LACKING, help="only statements that kept the last check incomplete. evidence: they need some, and nothing was found that speaks of them. agrees: a document that decides says the same, and nobody confirmed it. proof: their evidence does not show enough")
    _paged(cmd, "only statements with these words", None)
    cmd = _add(commands, "claims", "record hand-written claims, evidence selectors and their locations",
               lambda a: authoring.record_claims(a.config, a.claims, name=a.name, dry_run=a.dry_run, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("claims", type=Path, help="TOML file with claims and selectors")
    cmd.add_argument("--name", help="origin name, default is the file name without its extension")
    cmd.add_argument("--dry-run", action="store_true", help="check the file without writing")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(commands, "inventory", "list public commands, options and registry names that no document describes",
               lambda a: surface.inventory(a.config, capture=not a.no_snapshot, permissions=a.permissions, status=a.status, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--status", action="append", default=[], choices=surface.STATES, help="list the names with this status, repeatable")
    captures(cmd, "use the snapshots that already exist")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(commands, "site", "compare the written pages with a captured site",
               lambda a: sites.site(a.config, a.site, capture=not a.no_snapshot, permissions=a.permissions, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--site", action="append", default=[], metavar="ID", help="compare only this site, repeatable")
    captures(cmd, "use the snapshots that already exist")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(commands, "translations", "compare pages and program texts with their versions in other languages",
               lambda a: translations.translations(a.config, a.translation, languages=a.language, capture=not a.no_snapshot, permissions=a.permissions, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--translation", action="append", default=[], metavar="ID", help="compare only this translation, repeatable")
    cmd.add_argument("--language", action="append", default=[], metavar="TAG", help="compare only versions in this language, repeatable")
    captures(cmd, "use the snapshots that already exist")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(commands, "status", "tell when the last check ran, what waits, what changed since the check before, what was not read, and what to do next. For the stored state itself use kazproof workspace status",
               lambda a: overview.status(a.config, compare=a.now, permissions=a.permissions, state_dir=a.state_dir))
    _now(cmd)
    cmd = _add(commands, "audit", "capture sources, evaluate every linked statement and record decisions",
               lambda a: auditing.audit(a.config, as_of=a.as_of, capture=not a.no_snapshot, permissions=a.permissions, state_dir=a.state_dir, actor=a.actor))
    captures(cmd, "evaluate the snapshots that already exist")
    _moment(cmd)
    cmd = _add(commands, "watch", "capture sources once, recheck what changed and record the result",
               lambda a: observing.observe(a.config, as_of=a.as_of, capture=not a.no_snapshot, permissions=a.permissions, full=a.full, state_dir=a.state_dir, actor=a.actor))
    captures(cmd, "compare the snapshots that already exist")
    cmd.add_argument("--full", action="store_true", help="recheck everything and still report only differences")
    _moment(cmd)
    cmd = _add(commands, "resume", "continue an interrupted audit or watch",
               lambda a: observing.resume(a.config, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    group = commands.add_parser("review", help="list open review work and record a person's decision",
                                description="Decide what no rule can decide.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "list", "show statements that wait for a person", lambda a: reviewing.queue(a.config, state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd = _add(group, "search", "find review work by its kind, state, document, language or words",
               lambda a: searching.search(a.config, kinds=a.kind, severities=a.severity, states=searching.STATES if "all" in a.state else a.state, owners=a.owner, sources=a.source, documents=a.document, languages=a.language, judged_by=a.judged, text=a.text,
                                          skip=a.skip, limit=a.limit, around=a.around, state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("--kind", action="append", default=[], choices=(*searching.KINDS, *comparing.WORK), help="only this kind, repeatable. A finding is a statement that its evidence contradicts")
    cmd.add_argument("--state", action="append", default=[], choices=(*searching.STATES, "all"), help="only what is in this state, repeatable. Default is what waits")
    cmd.add_argument("--severity", action="append", default=[], choices=r.SEVERITIES, help="only findings that are this grave, repeatable")
    cmd.add_argument("--owner", action="append", default=[], choices=r.OWNERS, help="only findings on which this side has to act, repeatable")
    cmd.add_argument("--source", action="append", default=[], metavar="ID", help="only what concerns this source, repeatable")
    cmd.add_argument("--document", action="append", default=[], metavar="SOURCE/PATH", help="only what concerns this document, on either side, repeatable")
    cmd.add_argument("--language", action="append", default=[], metavar="TAG", help="only statements in this language, repeatable")
    cmd.add_argument("--judged", action="append", default=[], choices=searching.JUDGED, help="only this, repeatable, in every state. waiting: only rules have looked. ai: the AI judge said it. disagree: it said the opposite of the rules. nothing: it found nothing that decides it. person: a person said it")
    cmd.add_argument("--text", default="", metavar="WORDS", help="only what holds all of these words, in the statements, the places or the reasons")
    cmd.add_argument("--skip", type=_number, default=0, metavar="N", help="leave out the first ones")
    cmd.add_argument("--limit", type=_number, default=searching.SHOWN, metavar="N", help=f"how many to show, at most {searching.MOST}")
    cmd.add_argument("--around", metavar="ID", help="also tell where this one stands, and which ones are before and after it")
    cmd = _add(group, "show", "show one piece of review work with both sides, the reason, the possible answers and its history", lambda a: showing.show(a.config, a.id, actor=a.actor, state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("id", help="finding, comparison, decision, statement or recheck, as review search and next name it")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who would answer. Some answers need another person than the one before")
    cmd = _add(group, "earlier", "list the findings of an earlier audit by their own numbers, with what became of the sentence of each", lambda a: earlier.listing(a.config, audit=a.audit, became=a.became, answer=a.answer, text=a.text, skip=a.skip, limit=a.limit, state_dir=a.state_dir))
    _allows(cmd)
    cmd.add_argument("--audit", metavar="NAME", help="only findings of this earlier audit")
    cmd.add_argument("--became", action="append", default=[], choices=present.BECAME, help="only these, repeatable. stands: the sentence is still there. changed: the page does not have it now. gone: the page is not there. unread: nobody can tell")
    cmd.add_argument("--answer", action="append", default=[], choices=earlier.ANSWERS, help="only these, repeatable, by what the AI judge or a person says about the sentence of today. wrong: it is wrong. unsure: the documents do not tell. right: it is not wrong. nobody: nobody has judged it")
    cmd.add_argument("--text", default="", metavar="WORDS", help="only what holds all of these words, such as an old number")
    cmd.add_argument("--skip", type=_number, default=0, metavar="N", help="leave out the first ones")
    cmd.add_argument("--limit", type=_number, default=earlier.SHOWN, metavar="N", help=f"how many to show, at most {earlier.MOST}")
    cmd = _add(group, "decide", "record a decision on the current evidence of a claim or one of its places",
               lambda a: reviewing.decide(a.config, a.id, verdict=a.verdict, reason=a.reason, question=a.question, as_of=a.as_of,
                                          seen=a.seen, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    _seen(cmd)
    cmd.add_argument("id", help="claim, occurrence, decision or finding. A finding about two pages answers for its difference only")
    cmd.add_argument("--verdict", required=True, choices=["supported", "contradicted", "insufficient", "conflict", "partial", "no_claim"], help="what the evidence says about the statement. no_claim: nothing in it can be right or wrong")
    cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
    cmd.add_argument("--question", choices=["behavior", "obligation", "publication", "measurement", "translation"], help="which question is answered, needed if several are open")
    cmd.add_argument("--as-of", metavar="TIME", help="evaluation time in UTC, or now. Default is as_of from the configuration")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who decides")
    for verb, text, accept in (("accept", "confirm that two statements are about the same subject, so that the governing one decides from then on", True),
                               ("dismiss", "set a difference between documents aside until one of its statements changes", False)):
        cmd = _add(group, verb, text, lambda a, accept=accept: comparing.answer(a.config, a.id, accept=accept, reason=a.reason, actor=a.actor, relations=a.relation, rule=a.rule,
                                                                               seen=a.seen, state_dir=a.state_dir))
        _allows(cmd)
        _seen(cmd)
        rest = cmd.add_argument("id", nargs="*", help="comparison")
        cmd.set_defaults(rest=rest)
        cmd.add_argument("--relation", action="append", default=[], choices=comparing.PAIRED if accept else (*comparing.WORK, "agrees", "same"), help="all open comparisons of this kind, repeatable")
        cmd.add_argument("--rule", help="with --relation, only comparisons under this rule")
        cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
        cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who decides")
    cmd = _add(group, "classify", "say whether a statement needs evidence, such as after a reading left it open",
               lambda a: reviewing.classify(a.config, a.id, disposition=a.disposition, reason=a.reason, seen=a.seen, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    _seen(cmd)
    cmd.add_argument("id", nargs="+", help="claim or occurrence")
    cmd.add_argument("--as", dest="disposition", required=True, choices=["checkable", "procedure", "narrative", "example"], help="checkable statements need evidence, the others do not")
    cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who decides")
    cmd = _add(group, "link", "say which evidence answers a question about statements",
               lambda a: reviewing.link(a.config, a.ids, source=a.source, path=a.path, key=a.key, lines=a.lines, quote=a.quote, at=a.at, option=a.option, symbol=a.symbol, run=a.run, limit=a.limit, question=a.question, context=a.context,
                                        reason=a.reason, seen=a.seen, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    _seen(cmd)
    cmd.add_argument("ids", nargs="+", metavar="id", help="claim or occurrence, or a finding or cause for all of its statements")
    cmd.add_argument("--source", required=True, metavar="ID", help="source that holds the evidence")
    cmd.add_argument("--path", help="file in that source")
    where = cmd.add_mutually_exclusive_group()
    where.add_argument("--key", help="key of a structured file, such as limits.rows")
    where.add_argument("--symbol", metavar="NAME", help="function, class or constant of a Python file")
    where.add_argument("--run", metavar="NAME", help="recorded test or measurement of a results file")
    where.add_argument("--lines", type=_lines, default=(), metavar="FIRST-LAST", help="lines of the file, such as 12-14")
    where.add_argument("--quote", metavar="TEXT", help="exact text in the file")
    where.add_argument("--option", metavar="COMMAND", help="command or option of a program, such as 'records export --days'")
    cmd.add_argument("--at", metavar="PLACE", help="with --quote: where the words stand, as kazproof read names the place, if the file holds the same words in several places. This is also the way for Word and PDF files, which have no lines")
    cmd.add_argument("--limit", choices=["maximum", "minimum"], help="what the value of --key or --symbol is, if its name does not say so")
    cmd.add_argument("--question", default="behavior", choices=["behavior", "obligation", "publication", "measurement"], help="which question the evidence answers")
    cmd.add_argument("--context", action="store_true", help="show it to reviewers, but do not decide with it")
    cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who decides")
    cmd = _add(group, "unlink", "say that linked evidence does not answer the question",
               lambda a: reviewing.unlink(a.config, a.id, question=a.question, selector=a.selector, reason=a.reason, seen=a.seen, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    _seen(cmd)
    cmd.add_argument("id", help="claim or occurrence")
    cmd.add_argument("--question", choices=["behavior", "obligation", "publication", "measurement"], help="only the evidence for this question")
    cmd.add_argument("--selector", metavar="ID", help="only this piece of evidence, as shown by kazproof explain")
    cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who decides")
    cmd = _add(group, "remove", "confirm that a statement which is no longer found was removed on purpose",
               lambda a: reviewing.remove(a.config, a.id, reason=a.reason, seen=a.seen, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    _seen(cmd)
    cmd.add_argument("id", nargs="+", help="claim or occurrence")
    cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who confirms it")
    cmd = _add(group, "triage", "decide who acts on a finding, how grave it is or whether it can wait",
               lambda a: reviewing.triage(a.config, a.id, status=a.status, owner=a.owner, severity=a.severity, impact=a.impact, until=a.until, reason=a.reason, seen=a.seen, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    _seen(cmd)
    cmd.add_argument("id", nargs="+", help="finding, or a cause for all of its findings")
    cmd.add_argument("--status", choices=["open", "triaged", "deferred", "accepted"], help="deferred work stays open, an accepted finding is an exception")
    cmd.add_argument("--owner", choices=r.OWNERS, help="who has to act")
    cmd.add_argument("--severity", choices=r.SEVERITIES, help="how grave the mistake is")
    cmd.add_argument("--impact", metavar="TEXT", help="what the mistake does to readers")
    cmd.add_argument("--until", metavar="TIME", help="when an accepted or deferred finding opens again, needed for accepted ones")
    _decided(cmd)
    cmd = _add(group, "withdraw", "say that a finding was wrong, after another person looked at its evidence with review decide",
               lambda a: reviewing.withdraw(a.config, a.id, reason=a.reason, seen=a.seen, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    _seen(cmd)
    cmd.add_argument("id", nargs="+", help="finding, or a cause for all of its findings")
    _decided(cmd)

    group = commands.add_parser("judge", help="let an AI agent judge what the rules find, with proof that is checked", description="let an AI agent judge what the rules find, with proof that is checked").add_subparsers(dest="action", required=True)
    cmd = _add(group, "next", "hand out the next package: one page with its versions in other languages, what decides, and its sentences as a numbered list, the gravest page first",
               _package)
    cmd.add_argument("--share", metavar="K/N", help="only pages of the K-th of N parts, such as 2/4, for several agents side by side. The parts stay the same while others judge")
    cmd.add_argument("--brief", action="store_true", help="without the instructions, for an agent that has read them")
    cmd.add_argument("--seen", metavar="MARK", help="leave out the documents that decide, if they still have this mark. The package before names it")
    cmd.add_argument("--output", type=Path, metavar="FILE", help="write the package into this file instead, for a program that cuts long outputs. Only a file with an earlier package is replaced")
    cmd.add_argument("--page", metavar="SOURCE/PATH", help="only this page, whatever comes first")
    cmd.add_argument("--with", dest="files", nargs="+", metavar="SOURCE/PATH", help=f"for --page: these files of ALL FILES as a whole in place of those that KazProof chose, at most {judge_code.AGAIN}")
    cmd.add_argument("--items", action="store_true", help="for programs: one object for each question with everything beside it, instead of the page as one text")
    cmd.add_argument("--limit", type=int, metavar="N", help=f"for programs: questions of one package, at most {judging.MOST}. Default is {judging.SHOWN}")
    cmd.add_argument("--kind", choices=judge_queue.KINDS, help="only this kind. contradiction: rules say it is wrong. pair: two texts differ. open: no rule could decide. unlinked: nothing was found that decides it. agreement: rules say it is right. across: which undecided sentences contradict each other, after everything else")
    cmd = _add(group, "record", "check the answers of an agent and keep those that stand up to it. Repeating a file changes nothing",
               lambda a: judging.record(a.config, a.file, answers=a.answers, agent=a.agent, state_dir=a.state_dir))
    rest = cmd.add_argument("file", type=Path, nargs="?", help="file with the answer about the page as JSON, or with one object for each question. - reads the standard input")
    cmd.set_defaults(rest=rest)
    cmd.add_argument("--answers", metavar="JSON", help="the answers themselves instead of a file")
    cmd.add_argument("--agent", default=judging.AGENT, metavar="NAME", help="name of the agent and model that judged, for the history")
    _add(group, "status", "tell what was judged and by whom, what waits, what was refused, and where a person or the rules say something else", lambda a: judging.status(a.config, state_dir=a.state_dir))
    cmd = _add(group, "answers", "list what the judge said by its cause, the gravest first, with the sentence, the proof and what the rules had said", lambda a: judge_seen.answers(a.config, which=a.which, skip=a.skip, limit=a.limit, state_dir=a.state_dir))
    cmd.add_argument("--which", choices=judge_seen.KINDS, default="wrong", help="only answers of this kind. disagree is where the rules had said the opposite, and overruled where a person did. Default is wrong")
    cmd.add_argument("--skip", type=int, default=0, metavar="N", help="causes before this part of the list")
    cmd.add_argument("--limit", type=int, default=judge_seen.SHOWN, metavar="N", help=f"causes in this part, at most {judge_seen.MOST}. Default is {judge_seen.SHOWN}")
    _add(group, "programs", "list the AI programs of this computer that can judge. Nothing is sent", lambda a: permitting.programs(), config=False)
    cmd = _add(group, "allow", "let an AI program of this computer judge this project, and say what it may see and how much it may use. Nothing is sent yet", lambda a: permitting.allow(a.config, program=a.program, model=a.model, effort=a.effort, requests=a.requests, until=a.until, sources=a.source, hide=a.hide,
                                                                                                                                                            permissions=a.permissions or _own_place(a.config), state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--program", required=True, choices=known.NAMES, help="the program, as kazproof judge programs names it")
    cmd.add_argument("--model", metavar="NAME", help="the model. Default is the first one that kazproof judge programs names")
    cmd.add_argument("--effort", choices=EFFORTS, help="how long the model thinks. More takes longer and uses more of your plan")
    cmd.add_argument("--requests", type=_most, default=permitting.REQUESTS, metavar="N", help=f"most requests from now on. Each one holds one page. A page with code can need a second one, and a page with a refused answer gets one more. Default is {permitting.REQUESTS}")
    cmd.add_argument("--until", metavar="DATE", help=f"the last day, such as 2027-08-31. Default is {permitting.DAYS} days from now")
    cmd.add_argument("--source", action="append", default=[], metavar="NAME", help="a source that it may see, repeatable. Default is every source of the project")
    cmd.add_argument("--hide", action="append", default=[], metavar="WORD", help="a name that nobody outside may read, repeatable. It is taken out of every text")
    _permissions(cmd, "the permission file to write. Default is the one that the window uses for this project. Everything else in it stays")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who allows it")
    cmd = _add(group, "forbid", "take the permission of such a program back. What it judged is kept", lambda a: permitting.forbid(a.config, program=a.program, permissions=a.permissions or _own_place(a.config)))
    cmd.add_argument("--program", required=True, choices=known.NAMES, help="the program")
    _permissions(cmd, "the permission file to change. Default is the one that the window uses for this project")
    cmd = _add(group, "run", "let a permitted model judge. It gets the same pages, and its answers pass the same checks",
               lambda a: judge_run.run(a.config, permissions=_own_permission(a), provider=a.provider, limit=a.limit, jobs=a.jobs, kind=a.kind, dry_run=a.dry_run, state_dir=a.state_dir, actor=a.actor))
    _assistance(cmd, purpose=False)
    cmd.add_argument("--limit", type=_most, default=judge_run.REQUESTS, metavar="N", help=f"most pages of this run. A page with code can need a second request, a page with a refused answer gets one more, and the last one compares all pages. Default is {judge_run.REQUESTS}")
    cmd.add_argument("--jobs", type=int, default=judge_run.JOBS, metavar="N", help=f"requests at the same time, at most {judge_run.MOST_JOBS}. The limits of the permission hold for all of them together. Default is {judge_run.JOBS}")
    cmd.add_argument("--kind", choices=judge_queue.KINDS, help="only this kind")
    cmd.add_argument("--dry-run", action="store_true", help="show word by word what would be sent. Nothing is")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    for word, text in (("on", "let the judge have the last word after the rules. Its former verdicts count again, as far as nothing changed since"), ("off", "let rules and people decide alone. The verdicts of the judge are kept and stop counting")):
        cmd = _add(group, word, text, lambda a, on=word == "on": judging.switch(a.config, on, state_dir=a.state_dir, actor=a.actor))
        cmd.add_argument("--actor", default="operator", metavar="NAME", help="who switches, for the history")
    group = commands.add_parser("assist", help="let a permitted model suggest answers for statements that wait for a person",
                                description="let a permitted model suggest answers for statements that wait for a person").add_subparsers(dest="action", required=True)
    cmd = _add(group, "check", "ask one question about an invented product, to see whether a provider answers", lambda a: assisting.check(a.config, permissions=a.permissions, provider=a.provider, state_dir=a.state_dir, actor=a.actor))
    _assistance(cmd, purpose=False)
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(group, "show", "show word by word what would be sent, and what it could cost. Nothing is sent",
               lambda a: assisting.show(a.config, purpose=a.purpose, permissions=a.permissions, provider=a.provider, idents=a.id, again=a.again, limit=a.limit, as_of=a.as_of, state_dir=a.state_dir))
    _assistance(cmd)
    _moment(cmd, actor=False)
    cmd = _add(group, "run", "ask, and keep every answer as a suggestion that decides nothing",
               lambda a: assisting.run(a.config, purpose=a.purpose, permissions=a.permissions, provider=a.provider, idents=a.id, again=a.again, limit=a.limit, as_of=a.as_of, state_dir=a.state_dir, actor=a.actor))
    _assistance(cmd)
    _moment(cmd)
    cmd = _add(group, "list", "show suggestions, and statements for which no usable answer came", lambda a: assisting.listing(a.config, old=a.all, state_dir=a.state_dir))
    cmd.add_argument("--all", action="store_true", help="also those that a person settled or that are out of date")
    cmd = _add(group, "accept", "take suggestions over as your own decision, if nothing speaks against them", lambda a: answering.accept(a.config, a.id, reason=a.reason, actor=a.actor, as_of=a.as_of, state_dir=a.state_dir))
    cmd.add_argument("id", nargs="+", help="suggestions")
    _moment(cmd, actor=False)
    _decided(cmd)
    cmd = _add(group, "dismiss", "set suggestions aside. The statements go on waiting for a person", lambda a: answering.dismiss(a.config, a.id, reason=a.reason, actor=a.actor, state_dir=a.state_dir))
    cmd.add_argument("id", nargs="+", help="suggestions")
    _decided(cmd)
    cmd = _add(group, "usage", "show every request that was sent, what it used and what is left", lambda a: assisting.usage(a.config, permissions=a.permissions, state_dir=a.state_dir))
    _permissions(cmd, "also show what is left of the limits in this file")

    group = commands.add_parser("trial", help="try a model with cases whose right answers were settled before",
                                description="Try a model with cases whose right answers were settled before. A result never closes a finding.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "lock", "settle cases and labels before a model is asked, and part them", lambda a: trialing.lock(a.cases, output=a.output, labels=a.labels, seed=a.seed), config=False)
    cmd.add_argument("cases", type=Path, help="TOML file with cases and their labels")
    cmd.add_argument("--output", type=Path, required=True, metavar="FOLDER", help="new folder for the cases without their labels")
    cmd.add_argument("--labels", type=Path, required=True, metavar="FILE", help="new file for the labels, outside of that folder. Nobody and nothing that answers may read it")
    cmd.add_argument("--seed", metavar="TEXT", help="decides the order of the cases. Default is a random one, which is kept with the labels")
    cmd = _add(group, "run", "ask every case once, without the labels",
               lambda a: trialing.run(a.config, packet=a.packet, output=a.output, permissions=a.permissions, provider=a.provider, limit=a.limit, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--packet", type=Path, required=True, metavar="FOLDER", help="cases as kazproof trial lock wrote them")
    cmd.add_argument("--output", type=Path, required=True, metavar="FILE", help="file for the answers. If it exists already, the run goes on")
    cmd.add_argument("--limit", type=_most, metavar="N", help="most cases of this run")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    _assistance(cmd, purpose=False)
    cmd = _add(group, "score", "compare the answers with the labels, and say what the model may be used for",
               lambda a: trialing.score(a.config, packet=a.packet, labels=a.labels, answers=a.answers, output=a.output, state_dir=a.state_dir))
    cmd.add_argument("--packet", type=Path, required=True, metavar="FOLDER", help="cases as kazproof trial lock wrote them")
    cmd.add_argument("--labels", type=Path, required=True, metavar="FILE", help="the right answers that were put aside when the cases were locked")
    cmd.add_argument("--answers", type=Path, required=True, metavar="FILE", help="file that kazproof trial run wrote")
    cmd.add_argument("--output", type=Path, metavar="FILE", help="new file for the result as JSON")

    group = commands.add_parser("example", help="execute permitted examples of a page in an isolated place",
                                description="Execute permitted examples of a page in an isolated place. Nothing else in KazProof executes what a document says.").add_subparsers(dest="action", required=True)
    _add(group, "list", "show the examples of the project and how their last run ended", lambda a: executing.listing(a.config, state_dir=a.state_dir))
    cmd = _add(group, "show", "show word by word what would be executed. Nothing is", lambda a: executing.show(a.config, a.id, permissions=a.permissions, place=a.place, state_dir=a.state_dir))
    cmd.add_argument("id", help="example")
    _permissions(cmd, "also tell whether this file allows it")
    cmd.add_argument("--place", metavar="NAME", help="which place of the permission file. Needed if it has several")
    cmd = _add(group, "run", "execute examples as they stand in the last captures, each with its planted mistakes",
               lambda a: executing.run(a.config, a.id, permissions=a.permissions, place=a.place, receipts=a.receipts, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--place", metavar="NAME", help="which place of the permission file. Needed if it has several")
    cmd.add_argument("--receipts", type=Path, metavar="FILE", help="also write the results as recorded runs, which a source can hold as evidence")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    _permissions(cmd)
    rest = cmd.add_argument("id", nargs="*", help="examples, instead of all that the permission file allows")
    cmd.set_defaults(rest=rest)

    group = commands.add_parser("group", help="decide which findings have one cause and who has to act",
                                description="Work on causes. No finding is closed here.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "list", "show causes, and proposals for findings without one", lambda a: grouping.listing(a.config, old=a.all, state_dir=a.state_dir), shared=True)
    cmd.add_argument("--all", action="store_true", help="also show causes that were merged, split, withdrawn or resolved")
    cmd = _add(group, "show", "show a cause or a proposal with each finding, its places and its history", lambda a: grouping.show(a.config, a.id, state_dir=a.state_dir), shared=True)
    cmd.add_argument("id", help="cause or proposal")
    cmd = _add(group, "confirm", "record a proposed cause, or one that you see in findings of your choice",
               lambda a: grouping.confirm(a.config, a.id, name=a.title, mechanism=a.mechanism, remedy=a.remedy, owner=a.owner, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", nargs="+", help="proposal, or findings that have one cause")
    _described(cmd)
    cmd = _add(group, "join", "add findings to a cause", lambda a: grouping.join(a.config, a.id, a.finding, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="cause")
    cmd.add_argument("finding", nargs="+", help="finding, or a proposal for all of its findings")
    _decided(cmd)
    cmd = _add(group, "merge", "make one cause of several, which stay in the history",
               lambda a: grouping.merge(a.config, a.id, name=a.title, mechanism=a.mechanism, remedy=a.remedy, owner=a.owner, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", nargs="+", help="cause")
    _described(cmd)
    cmd = _add(group, "split", "make two causes of one, which stays in the history",
               lambda a: grouping.split(a.config, a.id, a.finding, name=a.title, mechanism=a.mechanism, remedy=a.remedy, owner=a.owner, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="cause")
    cmd.add_argument("finding", nargs="+", help="findings that have a cause of their own, described by the options")
    _described(cmd)
    cmd = _add(group, "withdraw", "say that findings have no common cause. They stay open", lambda a: grouping.withdraw(a.config, a.id, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="cause")
    _decided(cmd)
    cmd = _add(group, "dispute", "say that somebody else has to act", lambda a: grouping.dispute(a.config, a.id, owner=a.owner, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="cause")
    cmd.add_argument("--owner", required=True, choices=r.SIDES, help="who has to act")
    _decided(cmd)
    cmd = _add(group, "assign", "decide who has to act, also to end a dispute", lambda a: grouping.assign(a.config, a.id, owner=a.owner, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="cause")
    cmd.add_argument("--owner", required=True, choices=r.SIDES, help="who has to act")
    _decided(cmd)
    group = commands.add_parser("fix", help="propose a correction for a cause, try it and let somebody else approve it",
                                description="Work on corrections. A source is never changed, a patch is a file for you.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "list", "show corrections, and causes without one", lambda a: fixing.listing(a.config, old=a.all, state_dir=a.state_dir), shared=True)
    cmd.add_argument("--all", action="store_true", help="also show corrections that were rejected or verified")
    cmd = _add(group, "show", "show what a correction changes at every place, and its history", lambda a: fixing.show(a.config, a.id, output=a.output, state_dir=a.state_dir), shared=True)
    cmd.add_argument("id", help="correction, or its cause")
    cmd.add_argument("--output", type=Path, metavar="FOLDER", help="write the patches there")
    cmd = _add(group, "propose", "write the correction that the evidence asks for and try it on a copy of the state",
               lambda a: fixing.propose(a.config, a.id, summary=a.summary, patches={n: Path(p) for n, p in _pairs(a.patch, "--patch").items()}, words=_pairs(a.words, "--words"), claims=a.claims, output=a.output, dry_run=a.dry_run, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="confirmed cause")
    cmd.add_argument("--summary", default="", metavar="TEXT", help="what the correction does. Default is the remedy of the cause")
    cmd.add_argument("--patch", action="append", default=[], metavar="SOURCE=FILE", help="a patch that you wrote for a source, repeatable")
    cmd.add_argument("--words", action="append", default=[], metavar="PLACE=TEXT", help="your own words for one place, with its markup as fix show gives it in passage, repeatable. The rules write the others")
    cmd.add_argument("--claims", type=Path, metavar="FILE", help="also write a patch for this file of claims")
    cmd.add_argument("--output", type=Path, metavar="FOLDER", help="write the patches there")
    cmd.add_argument("--dry-run", action="store_true", help="show the correction without recording it")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who answers for the words")
    cmd = _add(group, "approve", "agree with a proposal that somebody else wrote", lambda a: fixing.approve(a.config, a.id, reason=a.reason, revision=a.revision, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="correction, or its cause")
    _read(cmd)
    _decided(cmd)
    cmd = _add(group, "reject", "give a correction up, so that its findings wait for another one", lambda a: fixing.reject(a.config, a.id, reason=a.reason, revision=a.revision, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="correction, or its cause")
    _read(cmd)
    _decided(cmd)
    cmd = _add(group, "applied", "look at the sources again after somebody changed them, and record the correction",
               lambda a: verifying.applied(a.config, a.id, summary=a.summary, as_of=a.as_of, permissions=a.permissions, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="approved correction, or a confirmed cause that somebody corrected without a proposal")
    cmd.add_argument("--summary", default="", metavar="TEXT", help="what was changed. Default is the summary of the proposal, or the remedy of the cause")
    cmd.add_argument("--as-of", metavar="TIME", help="evaluation time in UTC, or now. Default is the time of the last evaluation")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who answers for the words, if they are not the approved ones")
    _permissions(cmd)
    cmd = _add(group, "verify", "judge the new state and the former one again, and close the findings if every place is right",
               lambda a: verifying.verify(a.config, a.id, reason=a.reason, inspected=a.inspected, as_of=a.as_of, permissions=a.permissions, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("id", help="correction, or its cause")
    cmd.add_argument("--inspected", action="append", default=[], metavar="ID", help="a place that you read because no rule can judge it, repeatable")
    cmd.add_argument("--as-of", metavar="TIME", help="evaluation time in UTC, or now. Default is the time of the last evaluation")
    cmd.add_argument("--reason", required=True, metavar="TEXT", help="why, for the history")
    cmd.add_argument("--actor", required=True, metavar="NAME", help="the person who verifies. Whoever wrote a part of the correction cannot do that")
    _permissions(cmd)
    cmd = _add(commands, "reference", "compare generated tables in the pages with the product, and write a patch for those that differ",
               lambda a: referencing.references(a.config, a.names, output=a.output, edited=a.edited, state_dir=a.state_dir))
    rest = cmd.add_argument("names", nargs="*", metavar="reference", help="only these references of the project file")
    cmd.set_defaults(rest=rest)
    cmd.add_argument("--edited", action="store_true", help="also replace a table that somebody changed by hand")
    cmd.add_argument("--output", type=Path, metavar="FOLDER", help="write the patches there")
    cmd = _add(commands, "next", "show the next pieces of work with their evidence, the gravest first",
               lambda a: upcoming.upcoming(a.config, limit=a.limit, after=a.after, kinds=a.kind, typed=_typed(a), state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("--limit", type=int, default=upcoming.SHOWN, metavar="N", help=f"pieces shown at once, at most {upcoming.MOST}. Default is {upcoming.SHOWN}")
    cmd.add_argument("--after", metavar="ID", help="go on after this piece")
    cmd.add_argument("--kind", action="append", default=[], choices=upcoming.KINDS, help="only this kind, repeatable")
    cmd = _add(commands, "inbox", "show everything that waits for somebody, by the people who own it", lambda a: inbox.inbox(a.config, owner=a.owner, typed=_typed(a), state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("--owner", metavar="NAME", help="only what waits for this owner of sources, this side or this person")
    cmd = _add(commands, "dashboard", "write one page about the state, the work that waits and the history",
               lambda a: dashboard.dashboard(a.config, output=a.output, languages=a.languages, show=a.open, state_dir=a.state_dir), shared=True)
    cmd.add_argument("--output", type=Path, metavar="DIR", help="folder for the files. Default is dashboard in the reports folder of the project")
    cmd.add_argument("--in", dest="languages", action="append", default=[], choices=reporting.LANGUAGES, help="language of the page, repeatable. Default is en")
    cmd.add_argument("--open", action="store_true", help="show the page in your browser")
    cmd = _add(commands, "explain", "show passages, evidence, alternatives and history of one statement",
               lambda a: auditing.explain(a.config, a.id, as_of=a.as_of, state_dir=a.state_dir), shared=True)
    _allows(cmd)
    cmd.add_argument("id", help="claim, occurrence, decision or finding")
    _moment(cmd, actor=False)
    cmd = _add(commands, "report", "write the result of the last evaluation, or of a baseline, for people and programs",
               lambda a: reporting.report(a.config, output=a.output, formats=a.format, languages=a.words, selection={k: getattr(a, k) for k in reporting.PROPERTIES}, ident=a.baseline, since=a.compared_with, audience=a.audience, fonts=a.font, permissions=a.permissions or None,
                                          state_dir=a.state_dir), shared=True)
    cmd.add_argument("--font", action="append", default=[], type=Path, metavar="FILE", help="a TrueType font for PDF, used before those of this computer. May be repeated")
    cmd.add_argument("--for", dest="audience", metavar="AUDIENCE", help="write only what the permission file lets this audience see. Needs --output")
    _permissions(cmd, "says what each audience may see, used with --for")
    cmd.set_defaults(permissions=False)  # Not None: only a report for others takes one, so the window must not add that of the project by itself.
    cmd.add_argument("--format", action="append", default=[], choices=reporting.FORMATS, help="kind of file, repeatable. Default is html if a folder is named, otherwise only a summary is shown")
    cmd.add_argument("--in", dest="words", action="append", default=[], choices=reporting.LANGUAGES, help="language of the files that people read, repeatable. Default is en")
    cmd.add_argument("--output", type=Path, metavar="DIR", help="folder for the files, default is the reports folder of the project")
    cmd.add_argument("--baseline", metavar="ID", help="show the state that this baseline keeps instead of the newest one")
    cmd.add_argument("--compared-with", metavar="ID", help="baseline to compare with, or none. Default is the newest one before the state that is shown")
    cmd.add_argument("--severity", action="append", default=[], choices=r.SEVERITIES, help="only these findings, repeatable")
    cmd.add_argument("--owner", action="append", default=[], choices=r.OWNERS, help="only findings for this side, repeatable")
    cmd.add_argument("--status", action="append", default=[], choices=r.STATUSES, help="only findings with this status, repeatable")
    cmd.add_argument("--since", action="append", default=[], choices=SINCE, help="only findings that changed like this after the earlier state, repeatable")
    cmd.add_argument("--question", action="append", default=[], choices=r.QUESTIONS, help="only what concerns this question, repeatable")
    cmd.add_argument("--source", action="append", default=[], metavar="ID", help="only what stands in this source, repeatable")
    cmd.add_argument("--language", action="append", default=[], metavar="TAG", help="only what is written in this language, repeatable")
    group = commands.add_parser("baseline", help="freeze, verify, list or promote a complete audit state",
                                description="Keep reproducible audit states.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "freeze", "bind snapshots, policy, statements and decisions to one manifest",
               lambda a: baselines.freeze(a.config, as_of=a.as_of, reason=a.reason, state_dir=a.state_dir, actor=a.actor))
    cmd.add_argument("--reason", default="", metavar="TEXT", help="why this state is kept, for the history")
    _moment(cmd)
    cmd = _add(group, "verify", "check every member and decide every statement again from the frozen content",
               lambda a: baselines.verify(a.config, a.id, state_dir=a.state_dir))
    rest = cmd.add_argument("id", nargs="?", help="baseline ID, or approved for the approval that counts now. Default is the newest state")
    cmd.set_defaults(rest=rest)
    cmd = _add(group, "compare", "show what is new since an approved state, and compare it with the limits of the project",
               lambda a: releasing.compare(a.config, a.id, earlier=a.earlier, gate_only=a.gate_only, limit=a.limit, state_dir=a.state_dir))
    rest = cmd.add_argument("id", nargs="?", help="baseline ID, default is the last evaluation")
    cmd.set_defaults(rest=rest)
    cmd.add_argument("--with", dest="earlier", default="approved", metavar="BASELINE", help="the earlier state. Default is approved, which is the approval that counts now")
    cmd.add_argument("--limit", type=int, metavar="NUMBER", help="show at most this many entries of each list, 1 to 100")
    _gate(cmd)
    _add(group, "list", "list baselines and approvals", lambda a: baselines.listing(a.config, state_dir=a.state_dir), shared=True)
    cmd = _add(group, "promote", "approve a verified baseline with nothing open, with its exceptions, or for a limited time",
               lambda a: approving.promote(a.config, a.id, approver=a.approver, label=a.label, until=a.until, reason=a.reason, state_dir=a.state_dir))
    rest = cmd.add_argument("id", nargs="?", help="baseline ID, default is the newest state")
    cmd.set_defaults(rest=rest)
    cmd.add_argument("--approver", required=True, help="a person who neither froze the baseline nor worked on its corrections or exceptions")
    cmd.add_argument("--label", choices=approving.LABELS, default=approving.LABELS[0], help="clean needs that nothing is open, exceptions that nothing except accepted findings is, provisional names what is. Default is clean")
    cmd.add_argument("--until", metavar="TIME", help="end of the approval, not for clean. Default for exceptions is the end of the first one")
    cmd.add_argument("--reason", default="", metavar="TEXT", help="needed for provisional")
    cmd = _add(group, "rollback", "take the newest approval back, so that the one before counts again",
               lambda a: approving.rollback(a.config, a.id, reason=a.reason, actor=a.actor, state_dir=a.state_dir))
    rest = cmd.add_argument("id", nargs="?", help="the approval to return to, default is the one before")
    cmd.set_defaults(rest=rest)
    _decided(cmd)
    cmd = _add(commands, "uses", "show what depends on a file, statement or piece of evidence",
               lambda a: tracing.uses(a.config, a.item, related=a.related, limit=a.limit, state_dir=a.state_dir), shared=True)
    cmd.add_argument("item", metavar="ITEM", help="SOURCE/PATH or a record ID")
    cmd.add_argument("--limit", type=int, metavar="N", help="only the first N, the nearest first, and how many there are besides")
    cmd.add_argument("--related", action="store_true", help="follow copies, translations, shared topics and causes too")
    group = commands.add_parser("change", help="check what a proposed change does to the documents, before anybody accepts it",
                                description="Commands for changes in a Git repository.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "check", "compare a change, or what is staged, with its base by the rules of the base",
               lambda a: changing.check(a.file, base=a.base, head=a.head, staged=a.staged, policy=a.policy, repository=a.repository, state_dir=a.state_dir, output=a.output, formats=a.format, languages=a.words,
                                        audience=a.audience, permissions=a.permissions, as_of=a.as_of, limit=a.limit, gate_only=a.gate_only), config=False)
    cmd.add_argument("file", metavar="PROJECT", help="the project file by its path in the repository, such as docs/project.toml")
    cmd.add_argument("--base", metavar="REVISION", help="branch, tag or commit that the change is made for. Its project file and claims count. Default with --staged is HEAD")
    what = cmd.add_mutually_exclusive_group()
    what.add_argument("--head", default="HEAD", metavar="REVISION", help="newest commit of the change. Default is HEAD")
    what.add_argument("--staged", action="store_true", help="check what is staged for the next commit")
    cmd.add_argument("--policy", metavar="REVISION", help="take the project file and claims from this revision. Only name one that you trust. Default is the revision of --base")
    cmd.add_argument("--repository", type=Path, default=".", metavar="FOLDER", help="a folder of the repository. Default is the present one")
    cmd.add_argument("--state-dir", type=Path, metavar="PATH", help="start from this workspace with its decisions, which is only read. Without it everything is built from the base")
    cmd.add_argument("--output", type=Path, metavar="FOLDER", help="write the result and a short note here")
    cmd.add_argument("--format", action="append", default=[], choices=reporting.FORMATS, help="also write a whole report of this kind, repeatable")
    cmd.add_argument("--in", dest="words", action="append", default=[], choices=reporting.LANGUAGES, help="language of the note and the report, repeatable. Default is English")
    cmd.add_argument("--for", dest="audience", metavar="AUDIENCE", help="leave out what the permission file does not allow this audience to see")
    cmd.add_argument("--permissions", type=Path, metavar="FILE", help="permission file, outside of the repository")
    cmd.add_argument("--limit", type=int, metavar="NUMBER", help="show at most this many entries of each list, 1 to 100. Files hold all of them")
    _gate(cmd)
    _moment(cmd, actor=False)
    cmd = _add(group, "comment", "say whether the note about a change belongs in a new comment, an earlier one or nowhere. Nothing is sent",
               lambda a: commenting.comment(a.folder, comments=a.comments, author=a.author, head=a.head, language=a.words), config=False)
    cmd.add_argument("folder", type=Path, help="folder that change check wrote")
    cmd.add_argument("--comments", type=Path, required=True, metavar="FILE", help="the comments that are there now, as JSON from the service")
    cmd.add_argument("--author", required=True, metavar="NAME", help="the account that writes the notes. Notes of others are ignored")
    cmd.add_argument("--head", required=True, metavar="COMMIT", help="the newest commit of the change now, as the service names it")
    cmd.add_argument("--in", dest="words", choices=reporting.LANGUAGES, help="language of the note. Default is English if there is one")
    cmd = _add(commands, "import", "stage, reconcile and activate an earlier audit or a portable export",
               lambda a: importing.run_import(a.config, a.archive, mapping=_pairs(a.map, "--map"), name=a.name, dry_run=a.dry_run,
                                              keep_local=a.keep_local, state_dir=a.state_dir, actor=a.actor))
    _allows(cmd)
    cmd.add_argument("archive", type=Path, help="directory or ZIP file, opened read-only")
    cmd.add_argument("--map", action="append", default=[], metavar="NAME=SOURCE",
                     help="which source holds the documents, the evidence or a citation prefix of the earlier audit, repeatable. Use Help/=guide for all paths that begin with Help/, if the source holds them without it, and Help/=guide/old/ if they lie in a folder of the source")
    cmd.add_argument("--name", default="ledger", help="namespace for a flat ledger that does not name itself")
    cmd.add_argument("--dry-run", action="store_true", help="check and reconcile without writing")
    cmd.add_argument("--keep-local", action="store_true", help="skip records that were reviewed here since the last import")
    cmd.add_argument("--actor", default="operator", metavar="NAME", help="who runs this, for the history")
    cmd = _add(commands, "export", "write all history and content to one portable ZIP file",
               lambda a: importing.export(a.config, a.target, state_dir=a.state_dir, permissions=a.permissions))
    cmd.add_argument("target", type=Path, help="new ZIP file")
    _permissions(cmd, ELSEWHERE)
    group = commands.add_parser("settings", help="show or change the project file without an editor",
                                description="The project file says what is checked. It is checked itself before anything is written.").add_subparsers(dest="action", required=True)
    cmd = _alone(group, "show", "show what the project file says, what it cannot allow itself and which earlier versions are kept", lambda a: settings.show(a.config, permissions=a.permissions, earlier=a.earlier))
    _permissions(cmd, "also show what this file allows")
    cmd.add_argument("--earlier", metavar="NAME", help="show this earlier version. The file stays as it is")
    cmd = _alone(group, "change", "change the project file and keep the version before. Notes, order and line breaks stay", lambda a: settings.change(a.config, new=a.new, edits=a.edit, was=a.was, dry_run=a.dry_run))
    cmd.add_argument("--with", dest="new", type=Path, metavar="FILE", help="a complete new project file, which is checked and copied")
    cmd.add_argument("--edit", metavar="JSON", help="single changes as a list, such as [{\"at\": \"terms[0]\", \"remove\": true}]. The others have \"to\" with a new value or \"add\" with a new row")
    cmd.add_argument("--was", metavar="DIGEST", help="only if the file still has this digest, which settings show tells with --json")
    cmd.add_argument("--dry-run", action="store_true", help="check the change and say what it means, without writing")

    cmd = _add(group, "pairs", "show which pages are compared with their version in another language, and which ones belong together by the names of their files", lambda a: settings.pair(a.config, permissions=a.permissions, state_dir=a.state_dir, take=a.take, apart=a.none, edits=a.edit, was=a.was, dry_run=a.dry_run))
    _permissions(cmd, "says where the folders outside of the project lie")
    cmd.add_argument("--take", action="store_true", help="compare the pages with each other that belong together by their names. This changes the project file")
    cmd.add_argument("--none", action="store_true", help="say that no page is the version of another one. This changes the project file too")
    cmd.add_argument("--edit", metavar="JSON", help="show what a change would cover, without writing. The form is the one of settings change")
    cmd.add_argument("--was", metavar="DIGEST", help="only if the project file still has this digest")
    cmd.add_argument("--dry-run", action="store_true", help="with --take or --none, check everything without writing")
    cmd = _add(group, "languages", "show documents that KazProof took for another language than theirs, and with which main language most pages find their counterpart", lambda a: tongues.languages(a.config, permissions=a.permissions, state_dir=a.state_dir, read=[_spoken(x) for x in a.read], main=a.main, order=a.order, was=a.was, dry_run=a.dry_run))
    _permissions(cmd, "says where the folders outside of the project lie")
    cmd.add_argument("--read", action="append", default=[], metavar="SOURCE/PATH=TAG", help="read this document in this language from now on, repeatable. This changes the project file")
    cmd.add_argument("--main", metavar="TAG", help="make this the main language, in which every document without a sign is read. The former one keeps the documents whose names tell it. This changes the project file too")
    cmd.add_argument("--order", action="append", default=[], metavar="TAG", help="with --main: all languages of the project, if some are new or leave, repeatable")
    cmd.add_argument("--was", metavar="DIGEST", help="only if the project file still has this digest")
    cmd.add_argument("--dry-run", action="store_true", help="with --read or --main: only say what would change")

    group = commands.add_parser("agent", help="let an agent read the same results, without any right to change something",
                                description="Connect agents that work beside this workspace.").add_subparsers(dest="action", required=True)
    cmd = _add(group, "serve", "answer an agent over standard input and output (Model Context Protocol) until it disconnects", None)
    _as(cmd)
    cmd = _add(group, "skill", "teach your agents to use KazProof, so that one sentence to them is enough", _skill, config=False)
    one = cmd.add_mutually_exclusive_group()
    one.add_argument("--output", type=Path, metavar="FOLDER", help="put the folder kazproof here. Without it, it goes to .claude/skills and .agents/skills in your home folder, where Claude and most other agents look for skills")
    one.add_argument("--state", action="store_true", help="only tell whether your agents have it")
    one.add_argument("--remove", action="store_true", help="take out of your home folder what this command wrote there. A file that somebody changed stays")
    _add(group, "projects", "list the projects that you opened in the window, for an agent that was told only a name", _known, config=False)
    group = group.add_parser("prompt", help="print a text that a person pastes into an agent of their choice",
                             description="Print a text for an agent. It is sent to nobody, and no agent is started.").add_subparsers(dest="prompt", required=True)
    cmd = _add(group, "install", "print the prompt with which an agent installs KazProof from the files of a release", lambda a: prompting.install(a.folder, language=a.words), config=False)
    cmd.add_argument("folder", type=Path, nargs="?", help="folder with the files of a release on this computer. Without it the prompt has marked places to fill in")
    _worded(cmd)
    cmd = _add(group, "work", "print the prompt with which an agent checks documents and explains the result", _prompt_work, config=False)
    cmd.add_argument("project", type=Path, nargs="?", help="project file. Leave it out and name folders with --documents for a new check")
    cmd.add_argument("--task", choices=prompting.TASKS, default="first", help="first: a first check. explain: what the last check found and what waits for a person. earlier: take over an earlier audit, first as a trial run")
    cmd.add_argument("--documents", type=starting.placed, action="append", default=[], metavar="PATH", help="a folder with documents to check, repeatable. Write ar=PATH if everything in it is in this language and its name does not say so")
    cmd.add_argument("--decided-by", type=starting.placed, action="append", default=[], metavar="PATH", help="a folder with documents that decide what is right, repeatable")
    cmd.add_argument("--language", action="append", default=[], metavar="TAG", help="language of the documents such as en or ar, the main one first, repeatable")
    cmd.add_argument("--place", type=Path, metavar="FOLDER", help="the new folder that the agent makes for the check of --documents")
    cmd.add_argument("--earlier", type=Path, metavar="PATH", help="folder or ZIP file of the earlier audit, for --task earlier")
    _permissions(cmd, "the permission file that the commands of the prompt name. Default is the one that the window uses for this project")
    _worded(cmd)
    cmd = _add(commands, "access", "show who may read which sources, and the copies that were made for others", lambda a: viewing.access(a.config, a.who, clear=a.clear, state_dir=a.state_dir))
    rest = cmd.add_argument("who", nargs="*", metavar="NAME", help="show what these people or groups may read together")
    cmd.set_defaults(rest=rest)
    cmd.add_argument("--clear", action="store_true", help="remove all copies. They are made again when somebody uses --as")
    cmd = _add(commands, "runs", "list work that took a while, such as checks and imports, with its beginning and end. For single changes use kazproof history", lambda a: recalling.runs(a.config, a.id, before=a.before, limit=a.limit, state_dir=a.state_dir))
    rest = cmd.add_argument("id", nargs="?", help="show this run and all changes that were stored between its beginning and its end, also by others")
    cmd.set_defaults(rest=rest)
    cmd.add_argument("--limit", type=int, metavar="N", help=f"only the newest N, 1 to {recalling.MOST}")
    cmd.add_argument("--before", metavar="ID", help="only what began before this run")
    cmd = _add(commands, "history", "list every stored change with its person, time and reason, the newest first. For whole checks and imports use kazproof runs", lambda a: recalling.history(a.config, a.number, before=a.before, limit=a.limit, state_dir=a.state_dir))
    rest = cmd.add_argument("number", nargs="?", type=int, help="show this single change and the records that it wrote")
    cmd.set_defaults(rest=rest)
    cmd.add_argument("--limit", type=int, default=recalling.SHOWN, metavar="N", help=f"at most N changes, 1 to {recalling.MOST}. Default is {recalling.SHOWN}")
    cmd.add_argument("--before", type=int, metavar="NUMBER", help="only changes before this one")
    group = commands.add_parser("setup", help="show how KazProof was installed on this computer, and add or remove what starts it",
                                description="What starts KazProof on this computer.").add_subparsers(dest="action", required=True)
    _add(group, "show", "show how KazProof was installed here, where it lies and what starts it", _setup, config=False)
    for word, text in (("add", "put KazProof into the Start menu or on the desktop of Windows, or make the command kazproof work everywhere"), ("remove", "take one of these away again. KazProof itself stays")):
        cmd = _add(group, word, text, _setup, config=False)
        cmd.add_argument("what", choices=("start-menu", "desktop", "command"), help="what to change, for this account only")
    _mark_decisions(commands)


def _mark_decisions(group) -> None:
    """A command that cannot do without a name records what a person answers for. `_execute` refuses it for the name of agents."""
    for cmd in group.choices.values():
        for one in cmd._actions:
            if isinstance(one, argparse._SubParsersAction):
                _mark_decisions(one)
            elif one.required and one.dest in ("actor", "approver"):
                cmd.set_defaults(decides=one.dest)


def _worded(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--in", dest="words", choices=prompting.LANGUAGES, default="en", help="language of the prompt. The agent answers in the language of the person")


def _own_place(project: Path) -> Path:
    """Where the window keeps what this person allows this project."""
    from .window import home
    return home.Home(home.folder()).permissions_place(project)


def _own_permission(args: argparse.Namespace) -> Path | None:
    if place := args.permissions or (own if (own := _own_place(args.config)).is_file() else None):
        return place
    if load_project(args.config, state_dir=args.state_dir).judge:
        raise NotPermitted(permitting.NOBODY)
    return None  # The run says that the judge is off.


def _prompt_work(args: argparse.Namespace) -> Outcome:
    """The permission file lies where the window looks for it, so that the person can open the project there without being asked again."""
    from .window import home, installed
    own, allowed = home.Home(home.folder()), args.permissions
    if allowed is None and args.project:
        allowed = own.permissions(args.project)
    elif allowed is None and args.place:
        allowed = own.permissions_place(args.place.absolute() / starting.FILE)
    return prompting.work(args.project, task=args.task, documents=args.documents, deciding=args.decided_by, languages=args.language, place=args.place, earlier=args.earlier,
                          permissions=allowed, program=installed.python(), language=args.words)


def _skill(args: argparse.Namespace) -> Outcome:
    from .window import installed
    if args.output:
        return skills.write(args.output)
    there = installed.python()
    program = prompting.begun(there) if there else None
    return (skills.state if args.state else skills.remove if args.remove else skills.install)(program)


def _known(args: argparse.Namespace) -> Outcome:
    """What the window remembers of this person. An agent gets the project file and never has to search a disk for it."""
    from .window import home
    found = [{"name": x["name"], "file": x["path"], "problem": x["problem"]} for x in home.Home(home.folder()).projects()]
    return Outcome("agent projects", {"projects": found}, [f"{x['name']}  {x['file']}{'  ' + x['problem'] if x['problem'] else ''}" for x in found] or ["No project was opened in the window yet"])


def _setup(args: argparse.Namespace) -> Outcome:
    from .window import installed
    return installed.show() if args.action == "show" else getattr(installed, args.action)(args.what)


def execute(args: argparse.Namespace) -> Outcome:
    with explaining():
        return _execute(args)


def _execute(args: argparse.Namespace) -> Outcome:
    if getattr(args, "decides", None) and person(getattr(args, args.decides) or "") == prompting.ACTOR:
        raise NotPermitted(f"the name {prompting.ACTOR} stands for a program in the history, and only a person decides. Nothing was recorded. The person runs this command with their own name")
    if not getattr(args, "shown_to", None):
        return args.handler(args)
    args.state_dir = viewing.prepared(args.config, args.shown_to, state_dir=args.state_dir)
    outcome = args.handler(args)
    outcome.shown_to = tuple(sorted(set(args.shown_to)))
    outcome.lines = [f"Only what may be read by {', '.join(outcome.shown_to)}", *outcome.lines]
    return outcome
