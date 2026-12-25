"""Read committed trees through Git object commands. The working copy, hooks and filters are never used."""
from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator
import os
from pathlib import Path
import re
import shutil
import subprocess
import unicodedata

from ..domain.errors import Incomplete, InvalidInput
from ..domain.records import Gap
from ..project import Source
from . import local, programs, select
from .files import language_of, policy_of
from .manifest import Entry, Ignored, Manifest, Sink, content_entry, entry_gaps

VERSION = "1"
OWN = ".git"  # where a repository keeps itself
TIMEOUT, ENDING = 120, 5
_SAFE = ("-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-c", "protocol.allow=never",
         "-c", "core.pager=cat", "-c", "credential.helper=", "--no-optional-locks", "--no-replace-objects")


class MissingRevision(Incomplete):
    """The requested commit is absent, for example in a shallow or unfetched clone."""


def _environment(**more: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               LC_ALL="C", GIT_PAGER="cat", **more)
    return env


_QUIET = {"url", "pushurl", "insteadof", "pushinsteadof", "remote"}  # Only a fetch would ask these, and there is none here.
_ESCAPES = {"n": "\n", "t": "\t", "b": "\b"}
_SEEN: set[str] = set()  # repositories in which every place was looked at


def _here(name: str, base: Path) -> Path:
    """The place that a repository names, if it lies on this computer."""
    if name.replace("/", "\\").startswith("\\\\"):
        raise local.Elsewhere("another computer")
    return local.settled(base / name)


def _values(text: str) -> Iterator[tuple[str, str]]:
    """Every key and value of these settings, as Git reads them. A value can go on in the next line, and marks around a part of it do not count, so a line alone does not tell where it leads."""
    text, at = text.removeprefix("\ufeff").replace("\r\n", "\n") + "\n", 0
    while at < len(text):
        if text[at] in "#;":
            at = text.index("\n", at)
        elif text[at] == "[":
            at = re.compile(r'(?:"(?:[^"\\]|\\.)*"|[^]"])*').match(text, at + 1).end() + 1
        elif not (key := re.compile(r"[A-Za-z0-9-]+").match(text, at)):
            at += 1
        else:
            at = re.compile(r"[ \t]*").match(text, key.end()).end()
            if text[at] != "=":
                continue
            value, marked, at = "", False, at + 1
            while text[at] != "\n":
                sign, at = text[at], at + 1
                if sign == '"':
                    marked = not marked
                elif sign == "\\":
                    value += "" if text[at] == "\n" else _ESCAPES.get(text[at], text[at])
                    at += 1
                    if at >= len(text):
                        break
                elif sign in "#;" and not marked:
                    at = text.index("\n", at - 1)
                else:
                    value += sign
            yield key[0].lower(), value.strip()


def _settings(path: Path, depth: int = 0) -> None:
    """Every value in these settings that names a place, also in further files that they include."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for name, value in _values(text):
        if name in _QUIET:
            continue
        place = _here(value, path.parent) if value.startswith(("/", "\\")) else None
        if name == "path" and value and depth < 10:
            _settings(place or _here(value, path.parent), depth + 1)


def _bare(line: str) -> str:
    """A line with a place. In marks, a sign can be written as its number."""
    line = line.strip()
    if not line.startswith('"'):
        return line
    return re.sub(r"\\([0-3][0-7]{2}|.)", lambda m: chr(int(m[1], 8)) if len(m[1]) == 3 else m[1], line[1:].rpartition('"')[0])


def _within(folder: Path, depth: int = 0) -> None:
    """A repository can use another one, and any file of it can be a link."""
    pending, seen = [folder], {folder}
    while pending:
        with os.scandir(pending.pop()) as found:
            for item in found:
                place = Path(item.path)
                if local.linked(place):
                    place = local.settled(place)
                    if place in seen or not place.is_dir():
                        continue
                elif not item.is_dir(follow_symlinks=False):
                    continue
                seen.add(place)
                pending.append(place)
    for name in ("config", "config.worktree"):
        _settings(folder / name)
    for name, base in (("commondir", folder), ("objects/info/alternates", folder / "objects")):
        try:
            lines = (folder / name).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for row in lines:
            other = _here(_bare(row), base) if row.strip() and not row.startswith("#") else None
            if other is not None and other.is_dir() and depth < 5:
                _within(other.parent if name != "commondir" else other, depth + 1)


def stays_here(root: Path) -> None:
    """On Windows, a repository can name an address of the network in many places, and Git would contact that computer. This is looked at once, because a repository that somebody sent does not change by itself."""
    if os.name != "nt" or str(root) in _SEEN:
        return
    try:
        for folder in (settled := local.settled(root), *settled.parents):
            place = folder / OWN
            if not os.path.lexists(place):
                continue
            place = local.settled(place)
            if place.is_file():
                place = _here(place.read_text(encoding="utf-8", errors="replace").partition("gitdir:")[2].strip(), folder)
            if place.is_dir():
                _within(place)
            break
    except local.Elsewhere:
        raise Incomplete("this repository names a place on another computer, so Git was not started") from None
    except OSError:
        return  # Git tells what is wrong.
    _SEEN.add(str(root))


def _command(root: Path, *args: str) -> list[str]:
    program = programs.find("git")
    if program is None:
        raise Incomplete("the git program is not installed, use a files source instead")
    stays_here(root)
    return [program, *_SAFE, "-C", str(root), *args]


def call(root: Path, *args: str, answers: Collection[int] = (0,), **environment: str) -> tuple[int, bytes]:
    """Exit code and output. `answers` are the codes that are an answer and not a failure."""
    try:
        done = subprocess.run(_command(root, *args), env=_environment(**environment), stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=TIMEOUT, check=False, creationflags=programs.unseen())
    except subprocess.TimeoutExpired:
        raise Incomplete(f"git {args[0]} did not finish in {TIMEOUT} seconds") from None
    if done.returncode not in answers:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Incomplete(f"git {args[0]} failed: {message[-1] if message else 'no message'}")
    return done.returncode, done.stdout


def run(root: Path, *args: str) -> bytes:
    return call(root, *args)[1]


def resolve(root: Path, revision: str) -> str:
    """Return the full commit ID for a branch, tag or commit."""
    if revision.startswith("-"):
        raise InvalidInput("a revision cannot start with a dash")
    run(root, "rev-parse", "--git-dir")
    try:
        found = run(root, "rev-parse", "--verify", "--quiet", "--end-of-options", revision + "^{commit}")
    except Incomplete:
        raise MissingRevision(f"revision {revision} does not exist in this repository, fetch it first") from None
    return found.decode("ascii").strip()


def tree(root: Path, commit: str) -> Iterator[tuple[str, str, str, int | None, bytes]]:
    """Yield mode, type, object, size and raw path below the source directory."""
    return _tree(run(root, "ls-tree", "-r", "-z", "-l", commit))


def _tree(listing: bytes) -> Iterator[tuple[str, str, str, int | None, bytes]]:
    for row in listing.split(b"\0"):
        if row:
            meta, _, path = row.partition(b"\t")
            mode, form, name, size = meta.decode("ascii").split()
            yield mode, form, name, int(size) if size.isdigit() else None, path  # A clone that is incomplete has no size for what is missing.


def read_objects(root: Path, names: list[str]) -> Iterator[bytes]:
    """Stream blobs in the requested order through one process."""
    if not names:
        return
    with subprocess.Popen(_command(root, "cat-file", "--batch"), env=_environment(), stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=programs.unseen()) as process:
        assert process.stdin and process.stdout
        try:
            for name in names:
                process.stdin.write(name.encode("ascii") + b"\n")
                process.stdin.flush()
                header = process.stdout.readline().split()
                if len(header) != 3 or header[1] != b"blob":
                    raise Incomplete(f"git object {name} is missing, the clone is incomplete")
                size = int(header[2])
                data = process.stdout.read(size)
                if len(data) != size or process.stdout.read(1) != b"\n":
                    raise Incomplete(f"git object {name} ended early")
                yield data
        finally:
            process.stdin.close()
            process.stdout.close()
            try:  # On Windows this program only waits for another one, which still uses the folder. Without input both end by themselves.
                process.wait(ENDING)
            except subprocess.TimeoutExpired:
                process.terminate()


def _name(raw: bytes) -> str | None:
    """Decode a tree path. Return None if it cannot be stored as a portable relative path."""
    try:
        path = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    parts = path.split("/")
    if "\\" in path or re.match(r"[A-Za-z]:", path) or any(p in ("", ".", "..") for p in parts):
        return None
    return path


def capture(source: Source, default_language: str, sink: Sink) -> Manifest:
    if not source.root.is_dir():
        raise Incomplete(f"source {source.id} directory is missing or unreadable")
    commit = resolve(source.root, source.revision or "HEAD")
    return collect(source.root, tree(source.root, commit), commit, source, default_language, sink)


def collect(objects: Path, rows: Iterable[tuple[str, str, str, int | None, bytes]], revision: str, source: Source, default_language: str, sink: Sink) -> Manifest:
    """Read the wanted files of a tree. `objects` is the repository that holds their content."""
    entries: list[Entry] = []
    ignored: list[Ignored] = []
    gaps: list[Gap] = []
    wanted: list[tuple[str, str]] = []
    for mode, form, name, size, raw in rows:
        path = _name(raw)
        if path is None:
            gaps.append(Gap(subject=raw.decode("utf-8", "backslashreplace"), reason="unsafe_path"))
        elif rule := select.ignored(path, source.exclude):
            ignored.append(Ignored(path=path, rule=rule))
        elif not select.first(source.include, path):
            ignored.append(Ignored(path=path, rule="not included"))
        elif form == "commit":
            entries.append(Entry(path=path, status="submodule", detail=f"commit {name}"))
        elif mode == "120000":
            entries.append(Entry(path=path, status="link", detail="not followed"))
        elif size is not None and size > source.max_file_bytes:
            entries.append(Entry(path=path, status="too_large", size=size, detail=f"limit {source.max_file_bytes} bytes"))
        else:
            wanted.append((path, name))
    for (path, _), data in zip(wanted, read_objects(objects, [name for _, name in wanted]), strict=True):
        entries.append(content_entry(path, data, language_of(source, path, default_language), sink))
    entries.sort(key=lambda e: e.path)
    ignored.sort(key=lambda e: e.path)
    gaps = sorted([*gaps, *entry_gaps(entries)], key=lambda g: (g.subject, g.reason))
    return Manifest(source=source.id, adapter="git", adapter_version=VERSION, revision=revision, policy=policy_of(source),
                    entries=tuple(entries), ignored=tuple(ignored), gaps=tuple(gaps))


def alike(name: str) -> str:
    """One form for all names that some disk takes for the same."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold()).rstrip(" .")


class Trees:
    """Trees of a repository and what a merge would make of them.

    Everything runs in an empty repository of its own that only borrows the objects. So nothing is written to the audited one, and its settings, attributes and hooks do not count.
    """

    def __init__(self, repository: Path, folder: Path):
        run(repository, "rev-parse", "--git-dir")
        bare = self._line(run(repository, "rev-parse", "--is-bare-repository")) == "true"
        self.top = Path(self._line(run(repository, "rev-parse", "--absolute-git-dir" if bare else "--show-toplevel")))
        self.own = self.top if bare else self.top / OWN
        self._found: dict[tuple[str, str], tuple[str, str] | None] = {}  # A tree never changes.
        borrowed = self._line(run(self.top, "rev-parse", "--path-format=absolute", "--git-path", "objects"))
        form = self._line(run(self.top, "rev-parse", "--show-object-format"))
        self.folder = folder
        folder.mkdir()
        call(folder, "init", "--quiet", "--bare", "--template=", f"--object-format={form}", ".", GIT_CONFIG_GLOBAL=os.devnull)
        (folder / "objects" / "info").mkdir(exist_ok=True)
        (folder / "objects" / "info" / "alternates").write_bytes(borrowed.encode("utf-8") + b"\n")

    @staticmethod
    def _line(output: bytes) -> str:
        try:
            text = output.decode("utf-8").removesuffix("\n").removesuffix("\r")
        except UnicodeDecodeError:
            raise Incomplete("the path of the repository is not UTF-8") from None
        if "\n" in text or text.startswith('"'):
            raise Incomplete("the path of the repository has signs that git cannot borrow objects through")
        return text

    def _ask(self, *args: str, answers: Collection[int] = (0,), **environment: str) -> tuple[int, bytes]:
        return call(self.folder, *args, answers=answers, GIT_CONFIG_GLOBAL=os.devnull, **environment)

    def commit(self, name: str) -> str:
        """Names are those of the repository itself."""
        return resolve(self.top, name)

    def _parents(self, commit: str) -> list[str]:
        head = self._ask("cat-file", "commit", commit)[1].partition(b"\n\n")[0]
        return [x[7:].decode("ascii") for x in head.split(b"\n") if x.startswith(b"parent ")]

    def of(self, commit: str) -> str:
        return self._ask("rev-parse", "--verify", "--quiet", "--end-of-options", commit + "^{tree}")[1].decode("ascii").strip()

    def contains(self, head: str, base: str) -> bool:
        """Whether `head` was made from `base`. The history between them has to be there, except behind a merge of both."""
        if head == base or base in self._parents(head):
            return True
        try:
            return self._ask("merge-base", "--is-ancestor", base, head, answers=(0, 1))[0] == 0
        except Incomplete:
            raise MissingRevision("the history between base and head is not complete here, fetch all of it first") from None

    def merged(self, base: str, head: str) -> str:
        """The tree that a merge of `head` into `base` gives."""
        if self.contains(head, base):
            return self.of(head)
        try:
            code, output = self._ask("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", base, head, answers=(0, 1))
        except Incomplete as error:
            raise Incomplete(f"base and head could not be merged for the check, which needs git 2.38 and the whole history. {error}") from None
        name, *paths = output.split(b"\0")
        if code:
            shown = ", ".join(x.decode("utf-8", "backslashreplace") for x in paths[:5] if x)
            raise Incomplete(f"base and head change the same lines, so there is no result to check until somebody merges them: {shown}")
        return name.decode("ascii").strip()

    def staged(self) -> str:
        """The tree of what would be committed next. A hook names another index if only some files are committed."""
        given = os.environ.get("GIT_INDEX_FILE")
        index = Path(given).absolute() if given else Path(self._line(run(self.top, "rev-parse", "--path-format=absolute", "--git-path", "index")))
        copy = self.folder / "staged"
        try:
            shutil.copyfile(index, copy)
        except FileNotFoundError:
            raise Incomplete("nothing is staged in this repository yet") from None
        try:
            return self._ask("write-tree", GIT_INDEX_FILE=str(copy))[1].decode("ascii").strip()
        except Incomplete as error:
            raise Incomplete(f"what is staged cannot be read, for example because of an unfinished merge. {error}") from None

    def find(self, tree: str, path: str) -> tuple[str, str] | None:
        """Kind and name of the object at a path. The content of a submodule belongs to another repository."""
        if (tree, path) not in self._found:
            self._found[tree, path] = self._find(tree, path)
        return self._found[tree, path]

    def _find(self, tree: str, path: str) -> tuple[str, str] | None:
        code, output = self._ask("rev-parse", "--verify", "--quiet", "--end-of-options", f"{tree}:{path}" if path else tree, answers=(0, 1))
        if code:
            return None
        name = output.decode("ascii").strip()
        code, form = self._ask("cat-file", "-t", name, answers=(0, 128))
        return ("commit" if code else form.decode("ascii").strip()), name

    def holds(self, tree: str, path: str) -> bool:
        """Whether a checkout of this tree can decide what lies at a path of the disk. Some disks take names for the same that differ in case or in how letters are made."""
        level = [tree]
        for part in path.split("/"):
            same = [(form, ident) for one in level for _, form, ident, _, raw in self._rows(one, recursive=False) if alike(raw.decode("utf-8", "replace")) == alike(part)]
            if any(form != "tree" for form, _ in same):
                return True  # A file, or a link or another repository, behind which anything can lie.
            level = [ident for _, ident in same]
        return bool(level)

    def data(self, tree: str, path: str, limit: int) -> bytes | None:
        """A file, or nothing if there is none. A link counts as none."""
        folder, _, name = path.rpartition("/")
        above = self.find(tree, folder)
        if above is None or above[0] != "tree":
            return None
        for mode, form, ident, size, raw in self._rows(above[1], recursive=False):
            if raw == name.encode("utf-8") and form == "blob" and mode != "120000":
                if size is not None and size > limit:
                    raise InvalidInput(f"{path} exceeds {limit} bytes")
                return next(read_objects(self.folder, [ident]))
        return None

    def _rows(self, tree: str, *, recursive: bool = True) -> Iterator[tuple[str, str, str, int | None, bytes]]:
        return _tree(self._ask("ls-tree", *(["-r"] if recursive else []), "-z", "-l", tree)[1])

    def capture(self, tree: str, folder: str, revision: str, source: Source, default_language: str, sink: Sink) -> Manifest:
        """The files of a source in this tree. `revision` names the commit that a reader can look up."""
        found = self.find(tree, folder)
        if found is None or found[0] != "tree":
            raise Incomplete(f"the folder of {source.id} does not exist in this revision" if found is None else f"the folder of {source.id} is a link, a file or another repository in this revision")
        return collect(self.folder, self._rows(found[1]), revision, source, default_language, sink)
