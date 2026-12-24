"""Build and install only in temporary locations. Requires local setuptools and pip."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def verify(temp: Path) -> None:
    build = temp / "source"
    build.mkdir()
    for filename in ("pyproject.toml", "README.md"):
        shutil.copyfile(ROOT / filename, build / filename)
    shutil.copytree(ROOT / "src", build / "src", ignore=shutil.ignore_patterns("*.egg-info", "__pycache__"))
    wheelhouse = temp / "wheels"
    runtime = temp / "outside checkout"
    runtime.mkdir()
    sample = temp / "demo"
    shutil.copytree(ROOT / "examples/retention", sample)
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("PIP_", "PYTHON", "VIRTUAL_ENV"))}
    env.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_NO_CACHE_DIR="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")

    def run(*args, expected=0):
        result = subprocess.run(args, cwd=runtime, env=env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=120)
        if result.returncode != expected:
            raise RuntimeError(f"Exit {result.returncode} for {args!r}\n{result.stdout}\n{result.stderr}")
        return result.stdout

    pip = (sys.executable, "-I", "-B", "-m", "pip")
    run(*pip, "wheel", "--no-deps", "--no-index", "--no-build-isolation",
        "--wheel-dir", wheelhouse, build)
    wheel, = wheelhouse.glob("kazproof-*.whl")
    with zipfile.ZipFile(wheel) as archive:
        for name in archive.namelist():
            if name.startswith("kazproof/") and (name.endswith(".py") or name.startswith("kazproof/app/skill/") and name.endswith(".md")):
                continue
            if name.split("/")[0].endswith(".dist-info"):
                continue
            raise RuntimeError(f"Unexpected wheel member {name}")

    location = temp / "venv"
    venv.EnvBuilder(with_pip=False).create(location)
    windows = os.name == "nt"
    scripts = location / ("Scripts" if windows else "bin")
    python = scripts / ("python.exe" if windows else "python")
    exe = scripts / ("kazproof.exe" if windows else "kazproof")
    run(*pip, "--python", python, "install", "--no-index", "--no-deps", wheel)
    version = run(exe, "--version").strip()
    if version != run(python, "-I", "-B", "-m", "kazproof", "--version").strip():
        raise RuntimeError("Installed entry points disagree")
    if "impact" not in run(exe, "--help"):
        raise RuntimeError("Missing help")
    run(exe, "invalid-command", expected=2)
    config = temp / "project.toml"
    shutil.copyfile(ROOT / "examples/project.toml", config)
    if json.loads(run(exe, "doctor", config, "--json"))["access"]["network"] is not False:
        raise RuntimeError("Unexpected doctor policy")
    run(exe, "gate", sample, expected=1)
    result = json.loads(run(exe, "verify", sample, "--json"))
    impacted = json.loads(run(exe, "impact", sample, "--lines", "settings.toml:2,1", "--json"))
    if result["claims"] != 5 or len(impacted["citation"]) != 1:
        raise RuntimeError("Unexpected demo results")
    if "guide.ar.md" not in run(exe, "find", sample, "الاحتفاظ"):
        raise RuntimeError("Arabic search failed")
    workspace_journey(run, exe, temp)
    run(exe, "agent", "skill", "--output", temp / "skills")
    if not (temp / "skills/kazproof/SKILL.md").is_file() or not (temp / "skills/kazproof/references/results.md").is_file():
        raise RuntimeError("The instructions for agents are not in the package")
    if list(runtime.iterdir()):
        raise RuntimeError("CLI modified the caller's working directory")
    print(f"OK  {wheel.name}  {version}  offline install and external CLI smoke passed")


def workspace_journey(run, exe, temp: Path) -> None:
    """Initialize twice, check, back up and restore outside the checkout. Inputs must stay byte identical."""
    project = temp / "customer project"
    (project / "approved").mkdir(parents=True)
    (project / "rendered").mkdir()
    (project / "approved/policy.md").write_text("Keep data for 30 days.\n", encoding="utf-8")
    shutil.copyfile(ROOT / "examples/project.toml", project / "project.toml")
    before = {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()}
    config, state = project / "project.toml", temp / "external state"

    def call(*args):
        return json.loads(run(exe, *args, "--state-dir", state, "--json"))["result"]
    if [call("init", config)["created"], call("init", config)["created"]] != [True, False]:
        raise RuntimeError("Repeated init is not safe")
    call("workspace", "backup", config, temp / "copy")
    shutil.rmtree(state)
    if call("workspace", "restore", config, temp / "copy")["events"] != 1 or call("workspace", "check", config)["problems"]:
        raise RuntimeError("Restored workspace is not sound")
    after = {p.relative_to(project): p.read_bytes() for p in project.rglob("*") if p.is_file()}
    if after != before:
        raise RuntimeError("A command changed the project")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="kazproof-wheel-") as scratch:
        verify(Path(scratch))
