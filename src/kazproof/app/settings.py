"""Show and change the project file for people who do not know its form. It is checked before anything is written, and what stood there before is kept."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import stat
import tomllib
from typing import Any

from ..domain.errors import Conflict, InvalidInput, KazProofError, NotFound
from ..domain.wire import digest_bytes, utc_text
from ..extract.rewrite import edited
from ..permissions import Permissions, ending, load_permissions
from ..project import LIMIT, Project, parse_project
from ..storage import database
from ..storage.blobs import write_atomic
from ..storage.store import Clock, Store, system_clock
from . import pairs
from .outcome import Outcome, count, table
from .workspace import made, open_store

BOM = b"\xef\xbb\xbf"
NOTE = b"# Earlier versions of the project file. KazProof keeps them when it changes the file.\n*\n"
LISTED = 100  # earlier versions that are shown
_KEPT = re.compile(r"(\d{8}T\d{6}Z)-([0-9a-f]{12})\.toml")
# What the next check does differently, by the part of the project that changed.
EFFECTS = {
    "repaired": "The file can be read again, so checks are possible again.",
    "words": "It compares pages in different languages again, with the new words.",
    "sources": "It reads the sources as they are described now, also pages again whose language is another one now. Pages that do not belong to them any more no longer count, and new ones are read.",
    "languages": "It reads the pages again whose language is another one now. Some can be compared then that were left out until now, and others no longer count.",
    "rules": "It decides by the new rules, so answers can change although no document did.",
    "moment": "It evaluates everything for another time, so other editions and permissions can count.",
    "age": "It judges the age of measured figures by the new limit.",
    "gate": "It counts by the new limits for proposed changes. What is found stays the same.",
    "comparisons": "It compares sites, versions, public names, tables and examples as they are described now.",
    "places": "It looks for the history and the reports in the folders that are named now. What lies in the former ones stays there and is not moved.",
}
PARTS = {"words": ("terms",), "sources": ("sources",), "languages": ("languages",), "rules": ("rules",), "moment": ("as_of",), "age": ("max_age_days",), "gate": ("gate", "change"),
         "comparisons": ("registries", "internal", "references", "examples", "sites", "translations"), "places": ("state", "reports")}


def show(config: Path, *, permissions: Path | None = None, earlier: str | None = None, clock: Clock = system_clock) -> Outcome:
    """The file as it stands, also if it is damaged. `earlier` names a former version, which is only shown."""
    path = _place(config)
    raw = _read(path) if earlier is None else _read(_kept(path, earlier))
    result: dict[str, Any] = {"file": path.name, "digest": digest_bytes(raw), "problem": "", "text": _text(raw), "earlier": [{"name": x.name, "at": _time(x)} for x in _versions(path)][:LISTED], "folder": _folder(path).name}
    try:
        project = checked(raw, path.parent)
    except InvalidInput as error:
        return Outcome("settings show", {**result, "problem": str(error), "data": None}, [f"{path.name} cannot be used: {error}"], "findings")
    result |= {"project": project.project, "data": tomllib.loads(raw.decode("utf-8-sig")), "folders": {s.id: s.root.is_dir() for s in project.sources if s.root is not None and s.root != path.parent}, "asks": asks(project)}
    lines = table([("Project", project.project), ("Languages", ", ".join(project.languages)), ("Evaluated for", f"{project.as_of:%Y-%m-%dT%H:%M:%SZ}"), ("Sources", len(project.sources)), ("Rules", len(project.rules)), ("Words", len(project.terms))])
    lines += [f"{name} is no folder yet" for name, there in result["folders"].items() if not there]
    lines += ["", *_told(result["asks"])]
    if permissions is not None:
        try:
            result["allowed"] = _allowed(load_permissions(permissions, project.project, path.parent), clock())
        except KazProofError as error:  # The project file is fine, so it is shown all the same.
            result |= {"allowed": {}, "refused": str(error)}
            return Outcome("settings show", result, [*lines, "", f"{permissions.name} cannot be used, so nothing is allowed: {error}"], "findings")
        lines += ["", f"{permissions.name} allows", *(f"  {kind} {', '.join(row['sources']) or row['name']} until {row['until'] or 'further notice'}{' (ended)' if row['ended'] else ''}" for kind, rows in result["allowed"].items() for row in rows)]
    lines += ["", f"{count(len(result['earlier']), 'earlier version')} in {result['folder']}"] if result["earlier"] else []
    return Outcome("settings show", result, lines)


def change(config: Path, *, new: Path | None = None, edits: str | None = None, was: str | None = None, dry_run: bool = False, clock: Clock = system_clock) -> Outcome:
    """Put a new file in place of the old one, or change single values. Nothing is written that could not be read as a project afterwards."""
    if (new is None) == (edits is None):
        raise InvalidInput("name a complete new file with --with, or single changes with --edit")
    path = _place(config)
    raw = _unchanged(path, was)
    after = _with_breaks(raw, _read(new)) if new is not None else _changed(raw, edits or "")
    return _changing(path, raw, after, dry_run, clock)


def _unchanged(path: Path, was: str | None) -> bytes:
    raw = _read(path)
    if was is not None and was != digest_bytes(raw):
        raise Conflict(f"{path.name} was changed since you opened it. Nothing was written, so the other change is still there")
    return raw


def _changing(path: Path, raw: bytes, after: bytes, dry_run: bool, clock: Clock) -> Outcome:
    former = _former(raw, path.parent)
    project = checked(after, path.parent)
    _same_history(project)
    effects = _effects(former, project)
    result: dict[str, Any] = {"file": path.name, "was": digest_bytes(raw), "digest": digest_bytes(after), "changed": after != raw, "written": False, "effects": effects, "kept": None}
    if after == raw:
        return Outcome("settings change", result, [f"{path.name} says this already. Nothing was written."])
    if not dry_run:
        result |= {"written": True, "kept": _write(path, raw, after, clock)}
    lines = [f"{path.name} can be read as a project. Nothing was written." if dry_run else f"Changed {path.name}. The version before is {result['kept']}"]
    return Outcome("settings change", result, [*lines, "The next check:", *(f"  {EFFECTS[x]}" for x in effects)] if effects else [*lines, "The next check does the same as before."])


def pair(config: Path, *, permissions: Path | None = None, state_dir: Path | None = None, take: bool = False, apart: bool = False, edits: str | None = None, was: str | None = None, dry_run: bool = False, clock: Clock = system_clock) -> Outcome:
    """Which pages are versions of each other: what the file says, and what the names tell besides. `edits` shows what a change would cover. Only `take` and `apart` write something, and they are answers of a person."""
    if take + apart + (edits is not None) > 1:
        raise InvalidInput("choose one of --take, --none and --edit")
    path = _place(config)
    raw = _unchanged(path, was)
    allowed = load_permissions(permissions, checked(raw, path.parent).project, path.parent) if permissions else None

    def seen(text: bytes) -> Project:
        return replace(checked(text, path.parent), permissions=allowed, **({"state": state_dir} if state_dir else {}))
    project = seen(raw)
    if made(project):
        with open_store(project, clock=clock) as store:
            names = pairs.names_of(project, clock, store)
    else:
        names = pairs.names_of(project, clock)
    found = pairs.proposed(project, names) if len(project.languages) > 1 else pairs.naming.Found()
    changes = pairs.edits_of(project, names, found)
    after = _changed(raw, json.dumps(changes)) if changes else raw
    now, would = pairs.told(project, names), pairs.told(seen(after), names)
    result: dict[str, Any] = {"file": path.name, "digest": digest_bytes(raw), "project": project.project, "now": now, "found": {"translations": found.rows, "edits": changes, **would} if found.rows else None, "first": "", "orders": {}, "written": False}
    if len(project.languages) > 1 and not project.apart:
        orders, covers = pairs.orders(project, names), sum(x["paired"] for x in would["languages"])
        result |= {"orders": orders, "first": best if (best := pairs.better(orders, project.languages[0])) and orders[best] > covers else ""}
    if edits is not None:
        whole = [*_steps(edits), *pairs.missing_locales(seen(_changed(raw, edits)), names)]
        tried = pairs.told(seen(_changed(raw, json.dumps(whole))), names)
        return Outcome("settings pairs", {**result, "tried": {"edits": whole, **tried}}, pairs.lines_of(*_both(tried)))
    if take or apart:
        if take and not found.rows:
            raise InvalidInput("by their names no further page belongs to a page in another language. Nothing was written")
        if apart:
            gone = [{"at": f"translations[{n}]", "remove": True} for n in range(len(project.translations))]
            without = _changed(raw, json.dumps(gone)) if gone else raw
            after = without if project.apart else _changed(without, json.dumps([{"at": "translations", "to": []}]))
        done = _changing(path, raw, after, dry_run, clock)
        return replace(done, command="settings pairs", result={**result, **done.result}, lines=[*(pairs.lines_of(*_both(would)) if take else ["No page counts as the version of another one"]), "", *done.lines])
    lines = [_standing(project, now), *pairs.lines_of(*_both(now))]
    if found.rows:
        lines += ["", "By their names these belong together" + (" too" if project.translations else ""), *pairs.lines_of(*_both(would)), "Compare them with each other with --take, or say with --none that they do not belong together"]
    if result["first"]:
        lines.append(f"{pairs.better_line(result['orders'], project.languages[0], result['first'])}. Change it with kazproof settings languages --main {result['first']}")
    lines += [f"Not every name was read in {x}" for x in now["more"]] + [f"The names in {x} are not known. Name the permission file with --permissions, or capture it first" for x in now["unknown"]]
    return Outcome("settings pairs", result, lines)


def _both(found: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    return found["languages"], found["rows"]


def _standing(project: Project, now: Mapping[str, Any]) -> str:
    if len(project.languages) < 2:
        return f"All pages are in {project.languages[0]}"
    if project.apart:
        return "Somebody said that no page is the version of another one"
    if not project.translations:
        return "No page is compared with a page in another language" + ("" if now["languages"] else ", and none in another language was found")
    return "Compared with each other"


# The file ----------------------------------------------------------------------------------

def _place(config: Path) -> Path:
    if config.drive.startswith("\\"):
        raise InvalidInput("expected local project file")
    try:
        return config.resolve(strict=True)
    except (OSError, RuntimeError):
        raise InvalidInput(f"there is no project file {config.name}") from None


def _read(path: Path) -> bytes:
    try:
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    except OSError as error:
        raise InvalidInput(f"cannot read {path.name} ({error.strerror or error})") from None
    if len(raw) > LIMIT:
        raise InvalidInput(f"{path.name} exceeds 256 KiB")
    return raw


def _text(raw: bytes) -> str | None:
    """The words of the file, or nothing if it is no text."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def checked(raw: bytes, base: Path) -> Project:
    """The project, or what is wrong with the file and in which line."""
    try:
        tomllib.loads(raw.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise InvalidInput("the file is no text in UTF-8") from None
    except RecursionError:
        raise InvalidInput("the file holds too many brackets in each other") from None
    except ValueError as error:
        raise InvalidInput(f"the file has a mistake: {error}") from None
    return parse_project(raw, base)


def _former(raw: bytes, base: Path) -> Project | None:
    try:
        return checked(raw, base)
    except InvalidInput:
        return None


def _steps(edits: str) -> list[Any]:
    try:
        steps = json.loads(edits)
    except (ValueError, RecursionError):
        raise InvalidInput("--edit expects a list of changes as JSON") from None
    if not isinstance(steps, list) or not steps:
        raise InvalidInput("--edit expects a list of changes as JSON")
    return steps


def _changed(raw: bytes, edits: str) -> bytes:
    steps = _steps(edits)
    text = _text(raw)
    try:
        data = tomllib.loads(text or "")
    except ValueError:
        text = None
    if text is None:
        raise InvalidInput("the file is damaged, so single values cannot be changed. Correct its text first")
    return (BOM if raw.startswith(BOM) else b"") + edited(text, [_named(x, data) for x in steps]).encode("utf-8")


def _named(step: Any, data: dict[str, Any]) -> Any:
    """A new row gets an ID from its words if it has none."""
    row = step.get("add") if isinstance(step, dict) else None
    if not isinstance(row, dict) or "id" in row or not isinstance(step.get("at"), str):
        return step
    rows = data.get(step["at"], [])
    taken = {str(x.get("id", "")).casefold() for x in rows if isinstance(x, dict)} if isinstance(rows, list) else set()
    names = row.get("names")
    words = [w for x in names.values() if isinstance(x, list) for w in x if isinstance(w, str)] if isinstance(names, dict) else []
    stem = next((found for w in words if w.isascii() and (found := re.sub(r"[^a-z0-9]+", "-", w.casefold()).strip("-")[:60])), re.sub(r"[^a-z0-9]+", "", step["at"].casefold()).removesuffix("s") or "row")
    ident = stem
    number = 2
    while ident in taken:
        ident, number = f"{stem}-{number}", number + 1
    data.setdefault(step["at"], []).append({"id": ident})  # The next new row sees it.
    return {**step, "add": {"id": ident, **row}}


def _with_breaks(raw: bytes, new: bytes) -> bytes:
    """Many editors know one kind of line break only. Lines that stayed keep theirs, and new ones get the usual one of the file."""
    if b"\r\n" not in raw or b"\r\n" in new:
        return _marked(raw, new)
    before, after = raw.removeprefix(BOM).split(b"\n"), new.removeprefix(BOM).split(b"\n")
    usual = b"\r" if 2 * sum(x.endswith(b"\r") for x in before) >= len(before) - 1 else b""
    ends = [usual] * len(after)
    for start, begin, size in SequenceMatcher(None, [x.removesuffix(b"\r") for x in before], after).get_matching_blocks():
        ends[begin:begin + size] = [b"\r" if x.endswith(b"\r") else b"" if n < len(before) - 1 else usual for n, x in enumerate(before[start:start + size], start)]
    ends[-1] = b""  # Nothing ends behind the last line.
    return _marked(raw, b"\n".join(x + end for x, end in zip(after, ends)))


def _marked(raw: bytes, new: bytes) -> bytes:
    return BOM + new if raw.startswith(BOM) and not new.startswith(BOM) else new


# Earlier versions --------------------------------------------------------------------------

def _folder(path: Path) -> Path:
    """Beside the file, so that it is found without KazProof and also if there is no history yet."""
    return path.with_name(f"{path.stem}.earlier")


def _versions(path: Path) -> list[Path]:
    """Newest first."""
    folder = _folder(path)
    return sorted((x for x in folder.iterdir() if _KEPT.fullmatch(x.name)), reverse=True) if folder.is_dir() else []


def _time(version: Path) -> str:
    return f"{datetime.strptime(version.name[:16], '%Y%m%dT%H%M%SZ'):%Y-%m-%dT%H:%M:%SZ}"


def _kept(path: Path, name: str) -> Path:
    found = next((x for x in _versions(path) if x.name == name), None)
    if found is None:
        raise NotFound(f"there is no earlier version {name}")
    return found


def _write(path: Path, raw: bytes, after: bytes, clock: Clock) -> str:
    """Keep what stood there and put the new file in its place. Of two that do this at once, the later one is told."""
    folder = _folder(path)
    folder.mkdir(exist_ok=True)
    if folder.resolve() != folder:  # A project can come from anybody, so it never leads out of its own folder.
        raise Conflict(f"{folder.name} is a link, so earlier versions cannot be kept in it. Nothing was written")
    held = database.hold(folder / "change.lock", 10)
    if held is None:
        raise Conflict(f"{path.name} is being changed by somebody else. Nothing was written, try again")
    try:
        if _read(path) != raw:
            raise Conflict(f"{path.name} was changed by somebody else at the same time. Nothing was written")
        if not (folder / ".gitignore").exists():
            write_atomic(folder / ".gitignore", NOTE)
        kept = folder / f"{re.sub(r'[^0-9TZ]', '', utc_text(clock()))}-{digest_bytes(raw)[:12]}.toml"
        write_atomic(kept, raw)
        mode = stat.S_IMODE(path.stat().st_mode)
        write_atomic(path, after)
        path.chmod(mode)
        return f"{folder.name}/{kept.name}"
    finally:
        held.close()


# What it means -----------------------------------------------------------------------------

def _effects(former: Project | None, project: Project) -> list[str]:
    if former is None:
        return ["repaired"]
    old, new = (replace(x, translations=tuple(replace(t, terms=()) for t in x.translations)) for x in (former, project))  # The words stand in both.
    return [name for name, parts in PARTS.items() if any(getattr(old, p) != getattr(new, p) for p in parts)]


def _same_history(project: Project) -> None:
    """The history knows the name of its project. With another one no command would work any more."""
    if not (project.state / database.FILE).is_file():
        return
    try:
        with Store.open(project.state, readonly=True) as store:
            name = store.project
    except KazProofError:  # What is wrong with the history is told by the commands that need it.
        return
    if name != project.project:
        raise Conflict(f"the history in {project.state.name} belongs to the project {name}. With the name {project.project} no check could go on, so nothing was written")


def asks(project: Project) -> dict[str, list[Any]]:
    """What the project describes and cannot allow itself. Nothing of it happens without a permission file."""
    return {"network": [{"source": s.id, "address": s.address} for s in project.sources if s.address], "folders": [s.id for s in project.sources if s.elsewhere], "programs": [s.id for s in project.sources if s.by_program],
            "pictures": [s.id for s in project.sources if s.scans], "examples": [x.id for x in project.examples]}


def _told(asked: Mapping[str, list[Any]]) -> list[str]:
    said = {"network": "asking the addresses of", "folders": "reading a folder outside of the project for", "programs": "asking a program for the documents of", "pictures": "recognizing text in pictures of", "examples": "executing the examples"}
    found = [f"Needs a permission: {said[k]} {', '.join(x['source'] if isinstance(x, dict) else x for x in rows)}" for k, rows in asked.items() if rows]
    return found or ["Needs no permission. It reads folders of the project and nothing else"]


def _allowed(given: Permissions, now: datetime) -> dict[str, list[dict[str, Any]]]:
    """The permissions in one form, whatever they are about."""
    def row(rule: Any, name: str, sources: tuple[str, ...], **more: Any) -> dict[str, Any]:
        return {"name": name, "sources": list(sources), "until": ending(rule.until) if rule.until else None, "ended": rule.until is not None and now >= rule.until, **more}
    found = {
        "network": [row(x, x.source, (x.source,), places=list(x.origins), private=x.private, ignore_robots=x.ignore_robots) for x in given.network],
        "folders": [row(x, x.source, (x.source,), places=[str(x.path)]) for x in given.folders],
        "programs": [row(x, x.name, (x.source,), places=[x.command[0]]) for x in given.connections],
        "pictures": [row(x, x.name, x.sources, places=[x.command[0]]) for x in given.recognition],
        "examples": [row(x, x.name, x.sources, places=[x.program], examples=list(x.examples)) for x in given.execution],
        "models": [row(x, x.name, x.sources, places=[x.address or (x.command[0] if x.command else "")], model=x.model) for x in given.assistance],
        "sharing": [row(x, x.audience, x.sources, places=[], title=x.title, show=list(x.show)) for x in given.sharing],
    }
    return {k: rows for k, rows in found.items() if rows}
