"""Check what a proposed change does to the documents, before anybody accepts it.

The change is data. Rules, claims and permissions come from its base, because a change must not decide how it is judged. Nothing of the change is executed, and nothing is written to the repository.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import datetime
import json
from pathlib import Path, PurePosixPath
import tempfile
from typing import Any

from ..domain import records as r
from ..domain.errors import Cancelled, InvalidInput, NotPermitted
from ..domain.wire import digest, plain
from ..evidence.authored import LIMIT as CLAIMS_LIMIT
from ..permissions import load_permissions
from ..project import LIMIT, Project, Source, parse_project
from ..report import change as note, sarif, view
from ..report.share import share
from ..report.texts import LANGUAGES
from ..sources import git
from ..sources.manifest import Manifest, Sink
from ..storage import leftover
from ..storage.folder import replace_all
from ..storage.store import Clock, Store, system_clock
from . import authoring, comparing, differing, extracting, gating, referencing
from .auditing import ENGINE, examined
from .baselines import keep
from .capture import current_view, latest_snapshot, source_record, take
from .observing import LISTS, Seen, effects
from .outcome import Outcome, count, shown_at, unread_line
from .policy import moment_of, policy_digest
from .reporting import WRITERS, newest, project_view
from .workspace import open_store

FILES, RESULT = "kazproof.change-files", "change.json"
ACTOR = "kazproof-change"
GAPS = 10
PARTS = ("new", "changed", "settled", "questions", "tables")


def marker(project: str) -> str:
    """The first line of every note, by which a later one finds it. It does not tell the name of the project."""
    return f"<!-- kazproof:change {digest(['note', project])[:16]} -->"


def _overlaps(one: str, other: str) -> bool:
    """Whether one path of the repository is the other or lies in it."""
    a, b = ([git.alike(x) for x in p.split("/")] for p in (one, other))
    return not one or not other or a[:len(b)] == b[:len(a)]


def _posix(path: str) -> str:
    """A path in the repository, whatever the console of this computer writes between folders."""
    parts = PurePosixPath(path.replace("\\", "/")).parts
    if not parts or path.startswith(("/", "\\")) or ".." in parts or ":" in path:
        raise InvalidInput("name the project file by its path from the top folder of the repository, such as docs/project.toml")
    return "/".join(parts)


class Change:
    """Two trees of one repository, and the project as its trusted revision describes it."""

    def __init__(self, folder: Path, file: str, *, repository: Path, base: str | None, head: str, staged: bool, policy: str | None):
        self.file, self.trees = _posix(file), git.Trees(repository, folder / "objects")
        trees = self.trees
        self.names = {"base": base or "HEAD", "head": None if staged else head}
        self.base = trees.commit(self.names["base"])
        self.head = None if staged else trees.commit(head)
        self.before = trees.of(self.base)
        self.after = trees.staged() if self.head is None else trees.merged(self.base, self.head)
        self.merged = self.head is not None and self.after != trees.of(self.head)
        self.rules = trees.commit(policy) if policy else self.base
        self.ruled = trees.of(self.rules)
        self.policy_name = policy or self.names["base"]
        raw = trees.data(self.ruled, self.file, LIMIT)
        if raw is None:
            raise InvalidInput(f"{self.file} does not exist in {self.policy_name}. If the change adds it, name a revision that has it with --policy")
        self.top = folder / "tree"  # It is never written. The paths of the project file are only names in the repository.
        self.project = parse_project(raw, self.top.joinpath(*PurePosixPath(self.file).parts[:-1]), state_dir=folder / "state")
        self.roots = {s.id: "".join(f"{x}/" for x in s.root.relative_to(self.top).parts) for s in self.project.sources if not s.ages}
        above = self.file.rpartition("/")[0]
        self.claims = {f"{above}/{x}" if above else x: x for x in self.project.change.claims}

    def edited(self) -> tuple[str, ...]:
        """Files with rules that would be different with the change."""
        return tuple(x for x in (self.file, *self.claims) if self.trees.find(self.ruled, x) != self.trees.find(self.after, x))

    def reader(self, store: Store, tree: str, commit: str) -> Callable[[Source, Sink], Manifest | None]:
        def read(source: Source, sink: Sink) -> Manifest | None:
            folder, language = self.roots[source.id].rstrip("/"), self.project.languages[0]
            if source.revision not in (None, "HEAD"):  # An earlier state of the product or its documents. The change does not alter it.
                pinned = self.trees.commit(source.revision)
                return self.trees.capture(self.trees.of(pinned), folder, pinned, source, language, sink)
            if not any((found := self.trees.find(x, folder)) and found[0] == "tree" for x in (self.before, self.after)) and latest_snapshot(store, r.named_id("source", source.id)):
                return None  # The repository does not hold it, such as a site that is built elsewhere.
            return self.trees.capture(tree, folder, commit, source, language, sink)
        return read

    def refuse_planted(self, path: Path, what: str) -> None:
        """Nothing that the change could have put there is read as a state or written over."""
        trees = [self.before, self.after, *([self.trees.of(self.head)] if self.head else [])]
        for place in {self._inside(path.absolute()), self._inside(path.resolve())} - {None}:
            if not place or _overlaps(place, git.OWN) or self.trees.own == self.trees.top:
                raise InvalidInput(f"{what} cannot be {'the top of the repository' if not place else 'where git keeps its own files'}, name a folder of its own")
            if any(self.trees.holds(tree, place) for tree in trees):
                raise NotPermitted(f"{what} {place} is part of the repository itself, so the change could decide what it holds. Name a folder that is not committed")
            if any(_overlaps(place, x.rstrip("/")) for x in self.roots.values()):
                raise InvalidInput(f"{what} {place} overlaps with a source")

    def _inside(self, here: Path) -> str | None:
        """The path from the top of the repository, or nothing if it lies elsewhere."""
        inside: list[str] = []
        while not here.exists() or not here.samefile(self.trees.top):
            if here.parent == here:
                return None
            inside.append(here.name)
            here = here.parent
        return "/".join(reversed(inside))

    def moved(self) -> Iterable[dict[str, Any]]:
        """Names that mean something else by now. The result then speaks about what was there before."""
        now = {"base": self.trees.commit(self.names["base"]), **({"head": self.trees.commit(self.names["head"])} if self.head else {})}
        for role, commit, old in (("base", now["base"], self.base), ("head", now.get("head"), self.head)):
            if commit != old:
                yield {"source": "", "subject": self.names[role], "reason": f"stale_{role}", "detail": f"it was {old[:12]} when the check began and is {commit[:12]} now, check again"}
        if self.head is None and self.trees.staged() != self.after:
            yield {"source": "", "subject": "staged files", "reason": "stale_head", "detail": "something else was staged during the check, check again"}


def _learn(store: Store, change: Change, moment: str) -> list[dict[str, Any]]:
    """What a person would have done with the base: read its pages, record its claims and compare its documents. Returns claims that do not fit the base."""
    project, unplaced = change.project, []
    wanted = project.change.extract if project.change.extract is not None else [s.id for s in project.sources if s.role in extracting.ROLES]
    chosen = [s for s in project.sources if s.id in wanted]
    with store.change("sources", actor=ACTOR, reason="Configured sources") as saved:
        for source in chosen:
            saved.save(source_record(project, source))
    extracting.refresh(store, project, [r.named_id("source", s.id) for s in chosen], actor=ACTOR)
    for path, name in change.claims.items():
        raw = change.trees.data(change.ruled, path, CLAIMS_LIMIT)
        if raw is None:
            raise InvalidInput(f"{path} does not exist in {change.policy_name}, but change.claims names it")
        problems = authoring.record(store, project, raw, name=Path(name).stem, file=name, actor=ACTOR)[2]
        unplaced += [{"claims": path, "place": x["path"], "status": x["status"], "reason": x["reason"]} for x in problems]
    if project.change.compare:
        comparing.refresh(store, project, moment, actor=ACTOR)
    return unplaced


def _tables(store: Store, project: Project) -> dict[tuple[str, str], dict[str, Any]]:
    """Generated tables that do not say what the product does, with their place in the order of the page."""
    views = {s.id: v for s in project.sources if (v := current_view(store, r.named_id("source", s.id)))}
    if not project.references or len(views) < len(project.sources):
        return {}
    rows = referencing.examine(project, views, {x.id: x for x in project.references})[1]
    return {(x["place"], x["reference"] or x["reason"]): x for x in rows if x["state"] != "current"}


def _cut(result: dict[str, Any], limit: int | None) -> dict[str, Any]:
    result = differing.cut(result, (*PARTS, "unplaced"), limit)
    return {**result, "effects": differing.cut(result["effects"], LISTS, limit)} if limit and "effects" in result else result


def _lines(result: dict[str, Any], change: Change, missing: list[dict[str, Any]], hides_owners: bool, only: bool) -> list[str]:
    where = lambda role: f"{result[role]['commit'][:12]}" + (f" ({result[role]['name']})" if result[role]["name"] != result[role]["commit"] else "")  # noqa: E731
    head = "what is staged" if change.head is None else f"{'the merge of ' if change.merged else ''}{where('head')}"
    lines = [f"Compared {where('base')} with {head}", f"The rules are those of {change.file} in {change.rules[:12]}" + ("" if change.rules == change.base else ", which is not the base")]
    if result["policy"]["changed"]:
        lines.append(f"The change also edits {', '.join(result['policy']['changed'])}. That did not count for this check")
    lines += ["", *differing.lines(result, hides_owners)]
    if result["tables"]:
        lines += [f"Generated tables to renew: {differing.total(result, 'tables')}", *(f"  {x['place']}:{x['line']}  {x['reference'] or 'a marker'} {referencing.TOLD[x['state']]}" for x in result["tables"][:differing.SHOWN])]
    lines.append(f"Found before this change: {differing.counts(result['existing'])}")
    if result["unplaced"]:
        lines += [f"Not checked, because the base itself does not fit its claims: {differing.total(result, 'unplaced')}", *(f"  {x['claims']}  {x['place']}  {x['reason']}" for x in result["unplaced"][:GAPS])]
    if result["audience"] is not None:
        lines.append(f"Shown is only what {result['audience']} may see. The exit code also counts the rest")
    lines += [*differing.shortened(result), *gating.lines(result["gate"], change.file, only)]
    return lines + [unread_line(x) for x in missing[:GAPS]]


def check(file: str, *, base: str | None = None, head: str = "HEAD", staged: bool = False, policy: str | None = None, repository: Path = Path(), state_dir: Path | None = None, output: Path | None = None,
          formats: Iterable[str] = (), languages: Iterable[str] = (), audience: str | None = None, permissions: Path | None = None, as_of: str | None = None, limit: int | None = None, gate_only: bool = False,
          clock: Clock = system_clock) -> Outcome:
    """Everything happens in a temporary folder that is removed at the end, also after an interruption. The files of the result are written last and all at once."""
    if base is None and not staged:
        raise InvalidInput("name the branch or commit that the change is made for with --base, or use --staged")
    if limit is not None and not 1 <= limit <= 100:
        raise InvalidInput("--limit expects a number from 1 to 100")
    if (audience is None) != (permissions is None):
        raise InvalidInput("--for and --permissions belong together, the permission file says what the audience may see")
    chosen, tongues = tuple(dict.fromkeys(formats)), tuple(dict.fromkeys(languages)) or LANGUAGES[:1]
    if chosen and output is None:
        raise InvalidInput("name the folder for the files with --output")
    aside = tempfile.TemporaryDirectory(prefix=leftover.begins("change"))
    try:
        done = _check(Path(aside.name).resolve(), file, base=base, head=head, staged=staged, policy=policy, repository=repository, state_dir=state_dir, output=output, chosen=chosen, tongues=tongues,
                      audience=audience, permissions=permissions, as_of=as_of, limit=limit, only=gate_only, clock=clock)
    except KeyboardInterrupt:
        raise Cancelled("the check was stopped, nothing was written") from None
    finally:
        removed = _remove(aside)
    if not removed:
        done.lines += ["", f"The temporary folder {aside.name} is still in use by another program. Remove it later"]
    return done


def _remove(aside: tempfile.TemporaryDirectory[str]) -> bool:
    """A folder that another program still holds must not take the place of the result or of the real error."""
    try:
        aside.cleanup()
    except OSError:
        return False
    return True


def _check(folder: Path, file: str, *, base: str | None, head: str, staged: bool, policy: str | None, repository: Path, state_dir: Path | None, output: Path | None, chosen: tuple[str, ...], tongues: tuple[str, ...],
           audience: str | None, permissions: Path | None, as_of: str | None, limit: int | None, only: bool, clock: Clock) -> Outcome:
    change = Change(folder, file, repository=repository, base=base, head=head, staged=staged, policy=policy)
    project = change.project
    if output is not None:
        change.refuse_planted(output, "the output folder")
    rule = load_permissions(permissions, project.project, change.trees.top).to_share(audience, clock()) if permissions is not None and audience is not None else None
    moment = moment_of(project, as_of, clock)
    at = datetime.fromisoformat(moment)  # Everything happens at the moment that the answers are about, so a repetition writes the same files.
    if state_dir is not None:
        change.refuse_planted(state_dir, "the state in")
        with open_store(replace(project, state=state_dir), clock=clock) as given:
            store = given.fork(folder / "state", lambda: at)
    else:
        store = Store.create(folder / "state", project.project, actor=ACTOR, clock=lambda: at)
    with store:
        given_at = store.last_event()[1] if state_dir is not None else None
        take(store, project, project.sources, actor=ACTOR, read=change.reader(store, change.before, change.base))
        unplaced = [] if state_dir is not None else _learn(store, change, moment)
        effects(store, project, moment, [], actor=ACTOR)
        frozen = keep(store, project, moment, reason=f"The state of {change.base}", actor=ACTOR)[0]
        earlier, outdated = differing.remembered(newest(store, project)), _tables(store, project)
        reports = take(store, project, project.sources, actor=ACTOR, read=change.reader(store, change.after, change.head if change.head and not change.merged else change.after))
        seen = effects(store, project, moment, reports, actor=ACTOR)
        whole = project_view(store, project, folder=PurePosixPath(change.file).parent.name or change.trees.top.name, since=frozen.id)
        tables = [x for k, x in _tables(store, project).items() if k not in outdated]
    never = [{"source": name, "subject": "*", "reason": "never_read", "detail": "no statement of its pages is known, so nothing could be checked"} for name in seen.result["never_read"]] if not examined(seen.result["standing"]) else []
    missing = [*seen.missing, *change.moved(), *never]
    fresh = differing.different(whole, earlier)
    gate = gating.judge(project.gate, differing.introduced(fresh, earlier), fresh.open, len(tables), complete=seen.complete and not missing)
    fails = gating.fails(gate, bool(tables) or differing.weighty(fresh), only)  # What an audience does not see counts as well.
    if rule is not None:
        readers = [(s.id, s.readers) for s in project.sources]
        whole, fresh = (share(x, rule, readers) for x in (whole, fresh))
    result, about = _result(change, seen, whole, fresh, tables if rule is None else [], gate if rule is None else {"state": gate["state"]}, missing, unplaced, moment, given_at, rule is not None)
    short = _cut(result, limit)
    lines = _lines(short, change, missing if rule is None else [], whole.hides("owners"), only)
    done = Outcome("change check", short, lines, "findings" if fails else "ok", completeness="complete" if about.complete else "partial",
                   revisions={"base": change.base, **({"head": change.head} if change.head else {})}, diagnostics=missing if rule is None else [])
    if output is None:
        return done
    files = {f"comment.{x}.md": f"{marker(project.project)}\n\n{note.write(fresh, about, x)}" for x in tongues}
    for form in chosen:
        files |= {"report.sarif": sarif.write(whole, change.roots)} if form == "sarif" else WRITERS[form](whole, tongues, ())
    done.artifacts = sorted((*files, RESULT))
    full = replace(done, result=result, lines=[])
    files[RESULT] = json.dumps({**full.envelope(), "exit_code": full.exit_code}, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
    replace_all(output.absolute(), FILES, {k: x if isinstance(x, bytes) else x.encode("utf-8") for k, x in files.items()}, {"change": result["id"], "note": marker(project.project)})
    done.lines += ["", f"Wrote {count(len(files), 'file')} to {shown_at(output)}"]
    return done


def _result(change: Change, seen: Seen, whole: view.Report, fresh: view.Report, tables: list[dict[str, Any]], gate: dict[str, Any], missing: list[dict[str, Any]], unplaced: list[dict[str, Any]], moment: str, state: str | None, shared: bool) -> tuple[dict[str, Any], note.Checked]:
    project, changed = change.project, change.edited()
    complete = seen.complete and not missing
    limited = sorted(s.id for s in project.sources if s.readers) if not shared else []
    found = differing.wire(whole, fresh, change.roots)
    result = {
        "id": "change:" + digest([ENGINE, project.project, policy_digest(project), plain(project.gate), change.base, change.head, change.after, change.rules, moment, state, whole.shared])[:24],
        "base": {"name": change.names["base"], "commit": change.base}, "head": {"name": change.names["head"], "commit": change.head}, "tree": change.after, "merged": change.merged,
        "policy": {"file": change.file, "commit": change.rules, "changed": list(changed)}, "state": "given" if state else "built from the base", "moment": moment,
        **found, "unplaced": [] if shared else unplaced,
        "gate": gate, "tables": tables, "audience": whole.shared.audience if whole.shared else None, "comment": {"allowed": project.change.comment, "limited": limited},
        **({} if shared else {"effects": seen.result})}
    gaps = () if shared else tuple((f"{x['source']} {x['subject']}".strip(), x["detail"] or x["reason"]) for x in missing)
    return result, note.Checked(base=change.base, head=change.head or "", merged=change.merged, policy=change.rules, changed=changed, complete=complete, gaps=gaps, existing=found["existing"], unplaced=len(unplaced),
                                tables=tuple(f"{x['place']}:{x['line']}" for x in tables), roots=change.roots, gate=gate["state"], limits=tuple((x["what"], x["found"], x["allowed"]) for x in gate.get("limits", ())))
