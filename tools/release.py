"""Build a release from a commit and try it the way a stranger would. Nothing is sent anywhere, and nothing is published.

    python tools/release.py                           build, build again, build the previous state, and check everything
    python tools/release.py build --output FOLDER     only the files of a release
    python tools/release.py check FOLDER              only the checks. They need neither Git nor setuptools

A build needs Git, and pip 23 and setuptools 77 or later on this computer.
"""
from __future__ import annotations

import argparse
import ast
import base64
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
import getpass
import hashlib
from importlib import metadata
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

import guide
import setup_file
from kazproof.assist.redact import PATTERNS

PREVIOUS = "a02db72"  # The last state with an older format of the stored data. An upgrade starts there.
ABOUT, SUMS = "release.json", "SHA256SUMS"
FOR_BUILDERS = ("PLAN.md", "QUALITY.md", "DECISIONS.md", "DESIGN.md", "DEVELOP.md")  # They speak to those who build KazProof, and link to the register.
SAMPLES = (".md", ".html", ".css", ".toml", ".json", ".jsonl", ".csv", ".txt", ".py", ".po", ".docx", ".xlsx", ".pptx", ".pdf", ".png", ".patch", ".yml", ".yaml")
PAGE = (".html", ".css", ".js", ".json", ".svg", ".ico")  # the files of the window
PARTS = ("METADATA", "RECORD", "WHEEL", "entry_points.txt", "top_level.txt")
INVENTED = re.compile(r"/home/kim/|(?:[\w.-]+\.)?(?:example|invalid|test)\b|(?:[\w.-]+\.)?example\.(?:com|org|net)\b")  # people and places of the guides
HARMLESS = ("project.internal", "results.number.internal", "token = found[0]", "token = secrets.token_urlsafe(16)", "secret = secrets.token_urlsafe(32)")  # Looked at: words of the program that only look like a host or a key.
NAMES_OF_FORMATS = ("schemas.openxmlformats.org", "schemas.microsoft.com", "purl.org", "purl.oclc.org", "www.w3.org", "json.schemastore.org", "git-lfs.github.com", "127.0.0.1", "localhost")
MAKERS = {"kazproof/interfaces/window/needs.py": ("gitforwindows.org", "github.com", "git-scm.com", "tesseract-ocr.github.io", "www.docker.com", "docs.docker.com"),  # Public pages of the programs that a person can add, in the one file that names them.
          "kazproof/assist/known.py": ("opencode.ai",), "kazproof/interfaces/window/actions/judge.py": ("ADDRESS",)}  # The form of the settings of that program, and a word that a person replaces.
MODULE = re.compile(r"(?m)^from \.\.sources\.local import ")  # A module of the program. Anywhere else the same letters could be a computer.


class Failure(Exception):
    """A check that did not pass, in words for whoever builds the release."""


def need(condition: object, message: str) -> None:
    if not condition:
        raise Failure(message)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def environment(**more: str) -> dict[str, str]:
    """Without the settings of this computer that could change a build, or lend an installation the checkout."""
    kept = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PIP_", "PYTHON", "VIRTUAL_ENV", "KAZPROOF"))}
    return {**kept, "PIP_CONFIG_FILE": os.devnull, "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_CACHE_DIR": "1", "PYTHONDONTWRITEBYTECODE": "1", **more}


def call(*command: object, cwd: Path, code: int | tuple[int, ...] = 0, env: dict[str, str] | None = None) -> str:
    """The output, then the messages."""
    done = subprocess.run([str(x) for x in command], cwd=cwd, env=env or environment(), stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
    told = done.stdout.decode("utf-8").replace("\r\n", "\n") + done.stderr.decode("utf-8", "replace").replace("\r\n", "\n")
    need(done.returncode in (code if isinstance(code, tuple) else (code,)), f"{' '.join(map(str, command))}\nended with {done.returncode}:\n{told}")
    return told


def git(*arguments: str) -> bytes:
    done = subprocess.run(["git", "-c", "core.autocrlf=false", *arguments], cwd=ROOT, capture_output=True)
    need(done.returncode == 0, f"git {arguments[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


# Building ------------------------------------------------------------------------------------

def archive(members: dict[str, bytes], moment: int, before: bytes = b"") -> bytes:
    """The same bytes on every computer: sorted, with one time and one mode, and not compressed, because that differs between versions of zlib. `before` is what stands in the file before the archive."""
    buffer = io.BytesIO()
    buffer.write(before)
    date = datetime.fromtimestamp(moment, timezone.utc).timetuple()[:6]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as target:
        for name in sorted(members, key=lambda n: (".dist-info/" in n, n)):  # The description of a package comes last.
            entry = zipfile.ZipInfo(name, date)
            entry.create_system, entry.external_attr = 3, 0o100644 << 16
            target.writestr(entry, members[name])
    return buffer.getvalue()


def opened(path: Path) -> dict[str, bytes]:
    return held(path.read_bytes(), path.name)


def held(data: bytes, called: str = "the archive") -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        names = source.namelist()
        need(len(names) == len(set(names)), f"{called} holds a name twice")
        return {name: source.read(name) for name in names if not name.endswith("/")}


def tree(commit: str, target: Path) -> None:
    with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", commit))) as source:
        source.extractall(target, filter="data")


def build(revision: str, output: Path) -> dict:
    """The files of a release from a commit. What is not committed never gets into them."""
    commit = git("rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    moment = int(git("show", "-s", "--format=%ct", commit))
    need(not output.exists() or not any(output.iterdir()), f"{output} is not empty")
    with tempfile.TemporaryDirectory(prefix="kazproof-release-") as place:
        source, wheels = Path(place) / "source", Path(place) / "wheels"
        tree(commit, source)
        guides = {p.relative_to(source).as_posix(): p.read_bytes() for folder in ("docs", "examples") for p in sorted((source / folder).rglob("*")) if p.is_file() and not (folder == "docs" and p.name in FOR_BUILDERS)}
        call(sys.executable, "-I", "-B", "-m", "pip", "wheel", "--no-deps", "--no-index", "--no-build-isolation", "--wheel-dir", wheels, source, cwd=Path(place), env=environment(SOURCE_DATE_EPOCH=str(moment)))
        made, = wheels.glob("kazproof-*.whl")
        version = made.name.split("-")[1]
        files = {made.name: archive(opened(made), moment), f"kazproof-{version}-guides.zip": archive(guides, moment)}
        if (source / "src/kazproof/interfaces/window/setup.py").is_file():  # An older state has no setup for Windows.
            files[setup_file.name(version)] = setup_file.build(made.name, files[made.name], moment, commit)
    about = {
        "schema": 1, "name": "kazproof", "version": version, "commit": commit, "tree": git("rev-parse", f"{commit}^{{tree}}").decode().strip(),
        "committed": datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "requires": [], "published": False,
        "built_with": {"python": sys.version.split()[0], **{name: metadata.version(name) for name in ("pip", "setuptools")}},
        "files": {name: {"bytes": len(data), "sha256": sha256(data)} for name, data in files.items()},
    }
    files[ABOUT] = (json.dumps(about, indent=2, sort_keys=True) + "\n").encode()
    files[SUMS] = "".join(f"{sha256(files[name])}  {name}\n" for name in sorted(files)).encode()
    output.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (output / name).write_bytes(data)
    return about


# What is in it -------------------------------------------------------------------------------

def sums(release: Path) -> dict:
    listed = dict(reversed(line.split("  ")) for line in (release / SUMS).read_text(encoding="utf-8").splitlines())
    found = {p.name for p in release.iterdir()} - {SUMS}
    need(set(listed) == found, f"{SUMS} and the folder differ in {sorted(set(listed) ^ found)}")
    for name, digest in listed.items():
        need(sha256((release / name).read_bytes()) == digest, f"{name} has other content than {SUMS} says")
    about = json.loads((release / ABOUT).read_text(encoding="utf-8"))
    need(set(about["files"]) == found - {ABOUT}, f"{ABOUT} names other files than the folder holds")
    need(all(listed[name] == facts["sha256"] for name, facts in about["files"].items()), f"{ABOUT} and {SUMS} differ")
    return about


def package(release: Path, about: dict) -> str:
    """Only our own files, nothing that has to be installed as well, and a record that fits."""
    wheel = opened(release / f"kazproof-{about['version']}-py3-none-any.whl")
    info = f"kazproof-{about['version']}.dist-info/"
    code = {n: d for n, d in wheel.items() if n.startswith("kazproof/") and (n.endswith(".py") or n.startswith("kazproof/app/skill/") and n.endswith(".md") or n.startswith(setup_file.WINDOW + "web/") and n.endswith(PAGE))}
    need(not (other := set(wheel) - set(code) - {info + part for part in PARTS}), f"the package holds {sorted(other)}")
    recorded = {row.split(",")[0]: row.split(",")[1] for row in wheel[info + "RECORD"].decode().splitlines()}
    need(set(recorded) == set(wheel), "the RECORD names other files than the package holds")
    for name, data in wheel.items():
        need(name.endswith("/RECORD") or recorded[name] == "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode(), f"the RECORD does not fit {name}")
    head = wheel[info + "METADATA"].decode().split("\n\n")[0].splitlines()
    need(f"Version: {about['version']}" in head and "Requires-Python: >=3.11" in head, "the package describes another version")
    need(not [x for x in head if x.startswith("Requires-Dist")], "the package needs other packages")
    need("Classifier: Private :: Do Not Upload" in head, "a public index would accept this package")  # as long as nobody decided to publish it
    for name, data in code.items():
        for node in ast.walk(ast.parse(data)) if name.endswith(".py") else ():
            wanted = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and not node.level else []
            need(all(x.split(".")[0] in {*sys.stdlib_module_names, "kazproof"} for x in wanted), f"{name} imports {wanted}")
    return f"{len(code)} files of its own, no other packages"


def setup(release: Path, about: dict) -> str:
    """The setup for Windows holds the package of this release and nothing else that runs, and a person can read its script."""
    name = setup_file.name(about["version"])
    if name not in about["files"]:
        return "none, this state is older than it"
    data = (release / name).read_bytes()
    inside, wheel = held(data, name), f"kazproof-{about['version']}-py3-none-any.whl"
    package = opened(release / wheel)
    need(data.startswith(setup_file.script(about["version"]) + b"PK\x03\x04"), f"{name} begins with another script")
    need(inside.pop(f"package/{wheel}") == (release / wheel).read_bytes(), f"{name} holds another package")
    need(inside.pop("__main__.py") == setup_file.BEGIN.encode("ascii"), f"{name} begins in another way")
    need(json.loads(inside.pop("package/about.json")) == {"version": about["version"], "wheel": wheel, "commit": about["commit"]}, f"{name} describes another package")
    need(inside == {"package/KazProof.ico": package[setup_file.ICON], **{n: package[n] for n in setup_file.NEEDED}}, f"{name} holds other files than the package")
    return f"the package of this release, and {len(inside)} files of it for the setup itself"


def guides(release: Path, about: dict) -> str:
    """Pages and samples only, and no link that ends nowhere."""
    held = opened(release / f"kazproof-{about['version']}-guides.zip")
    for name in held:
        need(re.fullmatch(r"docs/(?:[A-Z-]+(?:\.ar)?\.md|images/[a-z-]+(?:\.ar)?\.png)", name) or name.startswith("examples/") and (name.endswith(SAMPLES) or name.endswith("/integrations/pre-commit")) and not re.search(r"(?:^|/)[._]", name), f"the guides hold {name}")
    folders = {"/".join(name.split("/")[:n]) for name in held for n in range(1, name.count("/") + 1)}
    links = 0
    for name, data in held.items():
        for link in re.findall(r"\]\(([^)\s]+)\)", data.decode("utf-8")) if name.startswith("docs/") and name.endswith(".md") else ():
            path, _, anchor = link.partition("#")
            if "://" not in link:
                aim = os.path.normpath(f"docs/{path}").replace("\\", "/") if path else name
                need(aim in held or aim in folders, f"{name} links to {link}, which is not in the guides")
                need(not anchor or anchor in anchors(held[aim].decode("utf-8")), f"{name} links to {link}, and there is no such heading")
                links += 1
    return f"{len(held)} files, {links} links lead to a place in them"


def anchor(heading: str) -> str:
    """The name that GitHub gives to a heading. Arabic vowel signs belong to it."""
    return re.sub(r"[^\w\- \u064b-\u0652\u0670]", "", re.sub(r"[`*]", "", heading).lower()).replace(" ", "-")


def anchors(page: str) -> set[str]:
    return {anchor(h) for h in re.findall(r"^#+ (.+)$", re.sub(r"^```.*?^```", "", page, flags=re.M | re.S), re.M)}


def people() -> set[str]:
    """Names that must not get out: of this computer, of its user, and of the authors of the history."""
    names = {socket.gethostname(), Path.home().name}
    try:
        names.add(getpass.getuser())
    except (KeyError, OSError, ImportError):  # a container without an entry for its user
        pass
    try:
        for line in set(git("log", "--format=%an%n%ae%n%cn%n%ce").decode("utf-8").splitlines()):
            names |= {line, *line.partition("@")[0].split()}
    except (Failure, OSError):  # without the repository
        pass
    return {n for n in names if len(n) > 3 and n.lower() not in ("root", "user", "claude", "noreply", "github")}


def disclosures(name: str, text: str, names: set[str]) -> Iterator[str]:
    if name.endswith(".py"):
        text = MODULE.sub("", text)
    for kind, pattern in PATTERNS:
        for match in pattern.finditer(text):
            if match[0] not in HARMLESS and not INVENTED.search(match[0]) and not name.endswith("assist/redact.py"):
                yield f"{name}: {kind} {match[0][:80]}"
    for match in re.finditer(r"https?://([\w.-]+)", text):
        if not INVENTED.fullmatch(match[1]) and match[1] not in NAMES_OF_FORMATS and not any(name.endswith(f"/{file}") and match[1] in hosts for file, hosts in MAKERS.items()):
            yield f"{name}: an address, {match[0]}"
    for person in names:
        if match := re.search(rf"(?i)(?<!\w){re.escape(person)}(?!\w)", text):
            yield f"{name}: a name, {match[0]}"


def private(release: Path, about: dict) -> str:
    """Files in other formats are read as well, by unpacking them."""
    found, read = [], 0
    names = people()

    def look(name: str, data: bytes) -> None:
        nonlocal read
        read += 1
        if data[:4] == b"PK\x03\x04" or name.endswith(".cmd"):
            if name.endswith(".cmd"):
                found.extend(disclosures(name, data.partition(b"PK\x03\x04")[0].decode("utf-8"), names))
            with zipfile.ZipFile(io.BytesIO(data)) as inner:
                for part in inner.namelist():
                    look(f"{name}/{part}", inner.read(part))
        else:
            found.extend(disclosures(name, data.decode("utf-8", "replace"), names))
    for file in sorted(release.iterdir()):
        look(file.name, file.read_bytes())
    need(not found, "private texts:\n  " + "\n  ".join(found[:40]))
    return f"{read} files read, for {len(names)} names of people and computers"


def origin(release: Path, about: dict) -> str:
    """Every file is the one of the commit that the release names."""
    try:
        git("cat-file", "-e", f"{about['commit']}^{{commit}}")
    except (Failure, OSError):
        return "not compared, the commit is not on this computer"
    need(git("rev-parse", f"{about['commit']}^{{tree}}").decode().strip() == about["tree"], "the tree is not that of the commit")
    with tempfile.TemporaryDirectory(prefix="kazproof-release-") as place:
        tree(about["commit"], Path(place))
        count = 0
        for file, inside in ((f"kazproof-{about['version']}-py3-none-any.whl", "src/"), (f"kazproof-{about['version']}-guides.zip", "")):
            for name, data in opened(release / file).items():
                if ".dist-info/" not in name:
                    need((Path(place) / inside / name).read_bytes() == data, f"{name} is not that of the commit")
                    count += 1
        packed = {n for n in opened(release / f"kazproof-{about['version']}-py3-none-any.whl") if n.endswith(".py")}
        need(packed == {p.relative_to(Path(place) / "src").as_posix() for p in (Path(place) / "src/kazproof").rglob("*.py")}, "the package misses a file of the commit")
    return f"{count} files are those of {about['commit'][:12]}"


# Using it ------------------------------------------------------------------------------------

class Installed:
    """An environment of its own, made with the lines of the first guide."""

    def __init__(self, folder: Path):
        self.folder = folder
        call(sys.executable, "-I", "-m", "venv", folder, cwd=folder.parent)
        self.bin = folder / ("Scripts" if os.name == "nt" else "bin")
        self.python = self.bin / ("python.exe" if os.name == "nt" else "python")
        self.program = self.bin / ("kazproof.exe" if os.name == "nt" else "kazproof")
        self.untouched = self.files()

    def files(self) -> set[str]:
        return {p.relative_to(self.folder).as_posix() for p in self.folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts}

    def install(self, release: Path, *options: str) -> None:
        wheel, = release.glob("kazproof-*.whl")
        call(self.python, "-m", "pip", "install", "--no-index", *options, wheel, cwd=self.folder)

    def run(self, *arguments: object, cwd: Path, code: int | tuple[int, ...] = 0) -> str:
        return call(self.program, *arguments, cwd=cwd, code=code)

    def json(self, *arguments: object, cwd: Path, code: int | tuple[int, ...] = (0, 1, 3)) -> dict:
        return json.loads(self.run(*arguments, "--json", cwd=cwd, code=code))


def smoke(here: Installed, samples: Path, about: dict, place: Path) -> str:
    outside = place / "somewhere else"
    outside.mkdir()
    version = here.run("--version", cwd=outside).strip()
    need(version == call(here.python, "-I", "-m", "kazproof", "--version", cwd=outside).strip() and about["version"] in version, f"the installed program says {version}")
    where = call(here.python, "-c", "import kazproof; print(kazproof.__file__)", cwd=outside).strip()
    need(Path(where).is_relative_to(here.folder), f"the program was loaded from {where}")
    here.run("invalid-command", cwd=outside, code=2)
    ledger = samples / "examples/retention"
    here.run("gate", ledger, cwd=outside, code=1)
    need(json.loads(here.run("verify", ledger, "--json", cwd=outside))["claims"] == 5, "the sample ledger is read in another way")
    need("guide.ar.md" in here.run("find", ledger, "الاحتفاظ", cwd=outside), "the Arabic search finds nothing")
    need(json.loads(here.run("doctor", samples / "examples/project.toml", "--json", cwd=outside))["access"]["network"] is False, "the network is open")
    here.run("agent", "skill", "--output", place / "skills", cwd=outside)
    need((place / "skills/kazproof/SKILL.md").is_file() and (place / "skills/kazproof/references/results.md").is_file(), "the instructions for agents are missing")
    need(not list(outside.iterdir()), "a command wrote into the folder in which it was started")
    return version


def play(here: Installed, samples: Path, page: str, place: Path) -> tuple[Path, int]:
    """Do what a guide says and compare every output with it."""
    root, count, known = samples, 0, {}
    for kind, body in guide.steps((samples / "docs" / page).read_text(encoding="utf-8")):
        if kind == "sh":
            copy, enter = (shlex.split(line) for line in body.splitlines())
            need(copy[:2] == ["cp", "-r"] and enter == ["cd", copy[3]], f"{page} begins in another way")
            root = place / copy[3]
            shutil.copytree(samples / copy[2], root)
        elif kind == "diff":
            guide.edit(root, body)
        else:
            text = []
            for line in body.splitlines():
                if line.startswith("$ "):
                    program, *arguments = shlex.split(line[2:])
                    told = call({"kazproof": here.program, "python": here.python}[program], *arguments, cwd=root, code=(0, 1, 2, 3)).rstrip()
                    text.append(f"{line}\n{told}\n" if told else f"{line}\n")
                    count += 1
            shown = guide.baselines(guide.daily(guide.slashes("\n".join(text))), known)
            need(shown == body, f"{page} shows\n{body}\nand the program says\n{shown}")
    return root, count


def standing(here: Installed, project: Path) -> dict:
    return here.json("watch", project / "project.toml", cwd=project)["result"]["standing"]


def contents(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file() and not {".kazproof", "reports", "__pycache__"} & set(p.relative_to(folder).parts)}


def restored(here: Installed, project: Path, place: Path) -> str:
    """A backup into a lost workspace, and an exchange file into another project."""
    before = standing(here, project)
    here.run("workspace", "backup", "project.toml", place / "saved", cwd=project)
    here.run("export", "project.toml", place / "exchange.zip", cwd=project)
    shutil.rmtree(project / ".kazproof")
    here.run("workspace", "restore", "project.toml", place / "saved", cwd=project)
    here.run("workspace", "check", "project.toml", "--saved", place / "saved", cwd=project)
    need(standing(here, project) == before, "a restored workspace gives another answer")
    other = place / "other"
    shutil.copytree(project, other, ignore=shutil.ignore_patterns(".kazproof"))
    here.run("init", "project.toml", cwd=other)
    here.run("import", "project.toml", place / "exchange.zip", cwd=other, code=(0, 3))
    here.run("workspace", "check", "project.toml", cwd=other)
    need(standing(here, other) == before, "an imported history gives another answer")
    return "backup and exchange file give the same answer"


def upgraded(release: Path, previous: Path, place: Path) -> str:
    """Install the previous state, work with it, upgrade, and go back."""
    old = place / "old guides"
    with zipfile.ZipFile(next(previous.glob("*-guides.zip"))) as source:
        source.extractall(old)
    here, project = Installed(place / "upgraded"), place / "older project"
    here.install(previous)
    first = here.run("--version", cwd=place).strip()
    shutil.copytree(old / "examples/sample-help", project)
    for step in (("init",), ("snapshot",), ("claims", "claims.toml"), ("audit",)):
        here.run(step[0], "project.toml", *step[1:], cwd=project, code=(0, 1, 3))
    before, files = standing(here, project), contents(project)
    here.run("workspace", "backup", "project.toml", place / "before", cwd=project)
    here.install(release, "--upgrade")
    second = here.run("--version", cwd=place).strip()
    need(first != second, f"both versions call themselves {first}, so nobody can tell them apart")
    told = here.run("watch", "project.toml", cwd=project, code=2)
    need("kazproof workspace upgrade" in told, f"the new program does not say what to do with the older data: {told}")
    here.run("workspace", "upgrade", "project.toml", cwd=project)
    here.run("workspace", "check", "project.toml", "--saved", place / "before", cwd=project)
    for step in ("snapshot", "watch"):
        here.run(step, "project.toml", cwd=project, code=(0, 1, 3))
    after = standing(here, project)
    need({k: after[k] for k in ("findings", "occurrences")} == {k: before[k] for k in ("findings", "occurrences")}, f"the upgrade changed the answer from {before} to {after}")
    here.install(previous, "--force-reinstall")
    told = here.run("watch", "project.toml", cwd=project, code=2)
    need("newer" in told, f"the older program does not refuse the newer data: {told}")
    shutil.rmtree(project / ".kazproof")
    here.run("workspace", "restore", "project.toml", place / "before", cwd=project)
    need(standing(here, project) == before, "after going back the answer is another one")
    need(contents(project) == files, "a command changed the project")
    return f"{first} to {second} and back"


def removed(here: Installed, project: Path) -> str:
    before = contents(project)
    call(here.python, "-m", "pip", "uninstall", "--yes", "kazproof", cwd=here.folder)
    need(here.files() == here.untouched, f"left behind: {sorted(here.files() ^ here.untouched)[:10]}")
    need(contents(project) == before and (project / ".kazproof").is_dir(), "the project was changed")
    return "nothing is left behind, the project and its history stay"


# Running -------------------------------------------------------------------------------------

class Checks:
    def __init__(self) -> None:
        self.failed = 0

    def __call__(self, title: str, action: Callable[[], object]) -> object:
        """A failed check does not hide the others."""
        start = time.perf_counter()
        try:
            result = action()
        except Exception as error:
            self.failed += 1
            print(f"FAILED  {title}  {error if isinstance(error, Failure) else repr(error)}", flush=True)
            return None
        print(f"ok  {title:<22} {time.perf_counter() - start:6.1f} s  {result if isinstance(result, str) else ''}".rstrip(), flush=True)
        return result


def check(release: Path, previous: Path | None, checks: Checks) -> None:
    about = checks("checksums", lambda: sums(release))
    if not about:
        return
    for title, action in (("package", package), ("setup for Windows", setup), ("guides", guides), ("private texts", private), ("origin", origin)):
        checks(title, lambda: action(release, about))
    with scratch() as place:
        samples, played = place / "guides", place / "played"
        with zipfile.ZipFile(release / f"kazproof-{about['version']}-guides.zip") as source:
            source.extractall(samples)
        played.mkdir()
        here = Installed(place / "installed")
        done = []
        checks("installation", lambda: here.install(release))
        checks("installed program", lambda: smoke(here, samples, about, place))
        checks("first guide", lambda: done.append(play(here, samples, "FIRST-STEPS.md", played)) or f"{done[0][1]} commands with the output of the page")
        if done:
            checks("restoration", lambda: restored(here, done[0][0], place))
            checks("removal", lambda: removed(here, done[0][0]))
        if previous:
            checks("upgrade and return", lambda: upgraded(release, previous, place))
        else:
            print("not checked: upgrade and return. Name the folder of an older release with --previous")


@contextmanager
def scratch() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="kazproof-release-", ignore_cleanup_errors=os.name == "nt") as place:
        yield Path(place).resolve()


def twice(first: Path, second: Path, about: dict) -> str:
    build(about["commit"], second)
    differing = [p.name for p in first.iterdir() if p.read_bytes() != (second / p.name).read_bytes()]
    need(not differing, f"a second build gives other bytes for {differing}")
    return f"{len(list(first.iterdir()))} files are the same"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    actions = parser.add_subparsers(dest="action")
    one = actions.add_parser("build", help="write the files of a release")
    one.add_argument("--output", type=Path, required=True)
    two = actions.add_parser("check", help="check the files of a release")
    two.add_argument("release", type=Path)
    two.add_argument("--previous", type=Path, help="the folder of an older release, for the upgrade")
    for p in (parser, one):
        p.add_argument("--commit", default="HEAD")
    parser.add_argument("--from", dest="older", default=PREVIOUS, help="the commit from which the upgrade starts")
    args, checks = parser.parse_args(argv), Checks()
    if args.action == "check":
        check(args.release.resolve(), args.previous and args.previous.resolve(), checks)
    else:
        if git("status", "--porcelain", "--untracked-files=no").strip():
            print("Changes that are not committed are not in the release.")
        if args.action == "build":
            about = checks("build", lambda: build(args.commit, args.output.resolve()))
        else:
            with scratch() as place:
                if about := checks("build", lambda: build(args.commit, place / "release")):
                    checks("same bytes again", lambda: twice(place / "release", place / "again", about))
                    older = checks("previous state", lambda: build(args.older, place / "previous"))
                    check(place / "release", place / "previous" if older else None, checks)
        if about:
            print(f"kazproof {about['version']} of {about['commit'][:12]}")
            for name, facts in about["files"].items():
                print(f"  {facts['sha256']}  {name}  {facts['bytes']:,} bytes")
    print("FAILED" if checks.failed else "OK")
    return 1 if checks.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
