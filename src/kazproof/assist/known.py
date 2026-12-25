"""AI programs that a person may have on this computer, and how each one is asked so that it reads one text and writes one.

None of them gets a tool, a file, the web, or the settings, instructions and memory of this person. It starts in an empty folder.
The texts go in through a file or the standard input, because every program of the computer can read a command line.
Whoever adds a program here tries it first and looks at what it says about its tools. `untried` says why one is not offered.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

from ..permissions import EFFORTS
from ..sources import programs
from .contract import tokens

INSTRUCTIONS, MATERIAL = "instructions.txt", "question.txt"
ROADS = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS")  # how this computer reaches the internet, in both spellings


@dataclass(frozen=True)
class Place:
    """Three folders for one question. The program starts in `run`, which is empty."""

    run: Path
    given: Path
    own: Path  # instead of the home of this person, for a program that would read its settings there


@dataclass(frozen=True)
class Call:
    options: tuple[str, ...]
    env: Mapping[str, str] = field(default_factory=dict)
    data: bytes = b""  # for the standard input


@dataclass(frozen=True)
class Said:
    """What a program wrote, whichever program it was."""

    text: str = ""
    model: str = ""  # that answered, if the program says it
    input_tokens: int | None = None
    output_tokens: int | None = None
    ended: str = ""  # why the answer ended, if it is not whole
    problem: str = ""  # its own words about why there is no answer
    tools: tuple[str, ...] | None = None  # that it offered to the model. None if it does not say


@dataclass(frozen=True)
class Known:
    name: str
    title: str
    maker: str  # who gets the texts
    login: str  # what this person types to sign in
    models: tuple[str, ...]  # that are offered, the first one if nobody chooses
    efforts: tuple[str, ...] = ()
    effort: str = ""
    places: tuple[str, ...] = ()  # where its installer puts it, seen from the home of this person
    shims: tuple[str, ...] = ()  # the program behind a script in PATH that only a shell could start
    untried: str = ""

    def call(self, place: Place, model: str, effort: str, answer: int) -> Call:
        raise NotImplementedError

    def read(self, out: bytes) -> Said | None:
        """None if this is nothing that the program writes."""
        raise NotImplementedError

    def receiver(self, model: str) -> str:
        return self.maker

    def find(self) -> str | None:
        """The whole path of the program, or nothing."""
        if found := programs.find(self.name):
            return found
        end = ".exe" if sys.platform == "win32" else ""
        shims = [os.path.join(folder, x) for folder in os.get_exec_path() if os.path.isabs(folder) for x in self.shims] if end else []
        usual = [os.path.join(Path.home(), x + end) for x in self.places] + ([] if end else [f"{x}/{self.name}" for x in ("/opt/homebrew/bin", "/usr/local/bin")])  # A window that no terminal started knows less of PATH.
        return next((os.path.normpath(x) for x in (*shims, *usual) if os.path.isfile(x) and os.access(x, os.X_OK)), None)


def _rows(out: bytes) -> list[dict[str, Any]]:
    """One JSON object in each line. Other lines are remarks."""
    rows = []
    for line in out.decode("utf-8", "replace").splitlines():
        if line.lstrip().startswith("{"):
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):
                continue
            rows += [row] if isinstance(row, dict) else []
    return rows


def _table(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def _word(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _sum(used: Mapping[str, Any], *names: str) -> int | None:
    found = [tokens(used.get(n)) for n in names if n == names[0] or used.get(n) is not None]
    return None if None in found else sum(found)


def _stream(out: bytes) -> Said | None:
    """The lines that Claude Code writes, and others in the same form: a beginning that names the tools, and a result."""
    rows = _rows(out)
    begin = next((x for x in rows if x.get("type") == "system" and x.get("subtype") == "init"), None)
    end = next((x for x in reversed(rows) if x.get("type") == "result"), None)
    if end is None:
        return None
    offered = None
    if begin is not None and isinstance(begin.get("tools"), list):
        servers = begin.get("mcp_servers") if isinstance(begin.get("mcp_servers"), list) else []
        offered = tuple(str(x)[:60] for x in begin["tools"]) + tuple(f"server {_word(_table(x).get('name'))[:60]}" for x in servers)
    used, by = _table(end.get("usage")), {k: _table(v) for k, v in _table(end.get("modelUsage")).items()}
    model = max(by, key=lambda k: tokens(by[k].get("outputTokens")) or 0) if by else ""  # A small one can have helped.
    common = dict(model=model, input_tokens=_sum(used, "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"), output_tokens=tokens(used.get("output_tokens")), tools=offered)
    if end.get("is_error") is True or end.get("subtype") != "success":
        errors = [x for x in end["errors"] if isinstance(x, str)] if isinstance(end.get("errors"), list) else []
        return Said(problem=_word(end.get("result")) or " ".join(errors) or _word(end.get("subtype")) or "no reason", **common)
    why = _word(end.get("stop_reason"))
    return Said(_word(end.get("result")), ended="" if why in ("end_turn", "stop_sequence", "") else why, **common)


class Claude(Known):
    def call(self, place: Place, model: str, effort: str, answer: int) -> Call:
        options = ("-p", "--model", model, *(("--effort", effort) if effort else ()), "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--system-prompt-file", str(place.given / INSTRUCTIONS), "--output-format", "stream-json", "--verbose")
        # It stays in the home of this person, because it keeps the sign-in there. The first line below leaves out everything else that lies there.
        env = {"CLAUDE_CODE_SAFE_MODE": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(answer),
               **{k: v for k in ("CLAUDE_CONFIG_DIR",) if (v := os.environ.get(k))}}
        return Call(options, env, (place.given / MATERIAL).read_bytes())

    def read(self, out: bytes) -> Said | None:
        return _stream(out)


class Grok(Known):
    # An empty list for `--tools` leaves all of them there. So each one is taken away by its name, and what the program says about its tools is read before its answer.
    TOOLS = ("run_terminal_cmd", "run_terminal_command", "read_file", "search_replace", "write", "list_dir", "grep", "todo_write", "kill_task", "kill_command_or_subagent", "get_task_output", "get_command_or_subagent_output", "wait_tasks", "wait_commands_or_subagents",
             "scheduler_create", "scheduler_delete", "scheduler_list", "monitor", "search_tool", "use_tool", "workflow", "enter_plan_mode", "exit_plan_mode", "ask_user_question", "send_feedback", "image_gen", "image_edit", "image_to_video", "reference_to_video", "web_search", "web_fetch", "lsp", "task", "Agent")
    NEVER = ("Bash", "Read", "Grep", "Edit", "Write", "WebFetch", "MCPTool")  # refused if a tool of another name came along

    def call(self, place: Place, model: str, effort: str, answer: int) -> Call:
        home = place.own / "grok"
        home.mkdir()
        for name in ("bundled", "docs"):
            (home / name).touch()  # A file where it would unpack 15 MB of skills for programmers, and tell the model about them.
        sign_in = os.environ.get("GROK_AUTH_PATH") or os.path.join(os.environ.get("GROK_HOME") or Path.home() / ".grok", "auth.json")
        options = ("--prompt-file", str(place.given / MATERIAL), "--system-prompt-file", str(place.given / INSTRUCTIONS), "-m", model, *(("--reasoning-effort", effort) if effort else ()), "--disallowed-tools", ",".join(self.TOOLS), *(x for rule in self.NEVER for x in ("--deny", rule)),
                   "--no-memory", "--disable-web-search", "--no-subagents", "--no-plan", "--max-turns", "1", "--output-format", "streaming-messages-json")
        return Call(options, {"HOME": str(place.own), "USERPROFILE": str(place.own), "GROK_HOME": str(home), "GROK_AUTH_PATH": sign_in, "GROK_DISABLE_AUTOUPDATER": "1"})

    def read(self, out: bytes) -> Said | None:
        return _stream(out)


class OpenCode(Known):
    CONFIG = {"$schema": "https://opencode.ai/config.json", "share": "disabled", "autoupdate": False, "snapshot": False}

    def receiver(self, model: str) -> str:
        return "nobody, this model runs on this computer" if model.startswith("ollama/") else self.maker

    def call(self, place: Place, model: str, effort: str, answer: int) -> Call:
        folder = place.own / "config" / "opencode"
        folder.mkdir(parents=True)
        judge = {"mode": "primary", "prompt": (place.given / INSTRUCTIONS).read_text(encoding="utf-8"), "tools": {"*": False}, "permission": {"*": "deny"}}
        (folder / "opencode.json").write_text(json.dumps({**self.CONFIG, "agent": {"judge": judge}}), encoding="utf-8")
        env = {"HOME": str(place.own), "USERPROFILE": str(place.own), **{f"XDG_{x.upper()}_HOME": str(place.own / x) for x in ("config", "data", "state", "cache")}, "OPENCODE_DISABLE_CLAUDE_CODE": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1"}
        return Call(("run", "--standalone", "--agent", "judge", "-m", model, "--title", "judge", "--format", "json"), env, (place.given / MATERIAL).read_bytes())

    def read(self, out: bytes) -> Said | None:
        rows = [(x.get("type"), _table(x.get("part")), x) for x in _rows(out)]
        if not rows:
            return None
        if broken := next((x for kind, _, x in rows if kind == "error"), None):
            return Said(problem=_word(_table(broken["error"]).get("message")) or "no reason") if isinstance(broken.get("error"), dict) else Said(problem="no reason")
        ends = [_table(part.get("tokens")) for kind, part, _ in rows if kind == "step_finish"]
        if not ends:
            return None
        read = [_sum({**x, **{f"cache_{k}": v for k, v in _table(x.get("cache")).items()}}, "input", "cache_read", "cache_write") for x in ends]
        wrote = [_sum(x, "output", "reasoning") for x in ends]
        why = _word([part.get("reason") for kind, part, _ in rows if kind == "step_finish"][-1])
        return Said("".join(_word(part.get("text")) for kind, part, _ in rows if kind == "text"), "", None if None in read else sum(read), None if None in wrote else sum(wrote), "" if why in ("stop", "") else why,
                    tools=tuple(_word(part.get("tool"))[:60] or "a tool" for kind, part, _ in rows if kind in ("tool", "tool_use")))  # It names none of its own accord. The rule above allows none, and one that is used all the same is seen here.


ALL: tuple[Known, ...] = (
    Claude("claude", "Claude Code", "Anthropic", "claude", ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"), EFFORTS, "medium", (".local/bin/claude",)),
    Grok("grok", "Grok Build", "xAI", "grok login", ("grok-4.7",), ("low", "medium", "high"), "medium", (".grok/bin/grok",)),
    OpenCode("opencode", "OpenCode", "OpenCode, and whoever made the free model", "opencode auth login", ("opencode/deepseek-v4.1-flash-free", "opencode/mimo-v2.6-flash-free", "opencode/hy4-flash-free"), places=(".opencode/bin/opencode",), shims=("node_modules/@opencode/cli/bin/opencode.exe",),
             untried="its free models gave no answer yet when it was tried without tools and files"),
    Known("codex", "Codex", "OpenAI", "codex login", (), places=("AppData/Local/Programs/OpenAI/Codex/bin/codex",), untried="it has no option that takes away all of its tools"),
    Known("gemini", "Gemini CLI", "Google", "gemini", (), untried="nobody has tried yet whether it works without tools and files"),
)
BY_NAME = {x.name: x for x in ALL}
NAMES = ("claude", "grok", "opencode", "codex", "gemini")  # in the order of ALL, written out for whoever reads the commands without running them


# What a program says instead of an answer ---------------------------------------------------------

LATER = "Then start the judge again. It goes on where it stopped"
_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in (  # The first one that fits counts.
    ("busy", r"temporarily limiting|not your usage limit|overloaded"),
    ("declined", r"can(?:'|no)t help with (?:that|this) request|usage policy"),
    ("signed out", r"not (?:logged|signed) in|run /login|(?:grok|auth|codex) login|(?:invalid|incorrect) api key|oauth token|session expired|authentication[ _](?:failed|error)|failed to authenticate|unauthori[sz]ed|\b401\b"),
    ("limit", r"hit your[\w' ]{0,40} limit|(?:usage|session|spend|weekly|monthly|daily|free)[\w -]{0,30}limit|limit (?:is |was )?reached|usage credits|credit balance|insufficient[ _-]?(?:quota|balance|credit)|quota"),
    ("model", r"unknown model|model unavailable|model not found|(?:issue with|set) (?:the )?(?:selected )?model|model[^.\n]{0,80}(?:does not|doesn't|may not) exist"),
    ("busy", r"rate[ -]?limit|too many requests|\b(?:429|500|502|503|504|529)\b|ENOTFOUND|ECONN\w+|ETIMEDOUT|connection (?:error|refused|reset)|(?:could not|couldn't|unable to|failed to) (?:connect|reach)|network"),
    ("option", r"(?:unknown|unexpected|unrecognized|invalid)[\w ]{0,12} (?:option|argument|flag)|unrecognized flag"),
))


def kind_of(words: str) -> str:
    return next((kind for kind, pattern in _KINDS if pattern.search(words)), "")


def sentence(known: Known, kind: str, model: str, words: str) -> str:
    """What happened and what this person can do. `words` are those of the program, shortened and without anything private."""
    said = f" ({words})" if words else ""
    return {
        "limit": f"the limit of your plan for {known.title} is reached{said}. Wait until it is free again, or allow another program. {LATER}",
        "signed out": f"{known.title} is not signed in on this computer. Type {known.login} in a terminal and sign in. {LATER}",
        "model": f"{known.title} does not know the model {model}, or your plan does not include it. Allow another model. {LATER}",
        "option": f"this version of {known.title} does not know an option that KazProof needs{said}. Update {known.title}. {LATER}",
        "declined": f"{known.maker} declined this text",
        "busy": f"{known.title} could not reach its service, or the service is busy{said}",
    }[kind]


def listed(names: Iterable[str]) -> str:
    names = list(names)
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")
