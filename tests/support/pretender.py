"""Acts like one of the known AI programs, without any intelligence. `kazproof.assist.known` says how the real ones are asked.

It is started as `python pretender.py OPTIONS`. The file `mode` beside it says how it behaves, and each start leaves one file `seen-*.json` there.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
NAMES = ("claude", "grok", "opencode")


def judged(material: str) -> str:
    """An answer about the package of the judge, or about anything else."""
    if material.startswith("package: "):
        name = material.split("\n", 1)[0].removeprefix("package: ")
        return json.dumps({"package": name, "wrong": []} if name.startswith("across@") else {"package": name, "wrong": [], "supported": [], "partial": [], "no_claim": re.findall(r"(?m)^\[(Q\d+)\]", material), "undecided": [], "look": []})
    items = json.loads(material).get("items", [])
    return json.dumps({"answers": [{"id": x["id"], "reason": "Nothing in it can be wrong.", "verdict": "no_claim", "proof": [], "change": "none", "severity": "none", "cause": "", "parts": []} for x in items]})


def slipped(material: str) -> str:
    """The old period of the page is found, with a wrong quotation at first and with both letters where one is expected."""
    told, old = json.loads(judged(material)), re.findall(r'(?m)^\[(Q\d+)\] \S+ "[^"]*30 days', material)
    if old and "supported" in told:
        told["no_claim"] = [q for q in told["no_claim"] if q not in old]
        told["wrong"] = [{"q": old, "verdict": "contradicted", "reason": "The rules allow 14 days.", "proof": [{"file": "rules/rules.md", "line": 0, "quote": f"within {14 if 'not taken:' in material else 15} days"}], "change": "A and B", "severity": "High", "cause": "old period"}]
    return json.dumps(told)


def main() -> None:
    words, mode = sys.argv[1:], (HERE / "mode").read_text(encoding="utf-8").split()
    if words == ["--version"]:
        print("9.8.7 (Pretender)")
        return
    name, how = mode[0], mode[1] if len(mode) > 1 else ""
    of = lambda flag: words[words.index(flag) + 1]  # noqa: E731
    given = sys.stdin.buffer.read().decode("utf-8")
    material = given or Path(of("--prompt-file")).read_text(encoding="utf-8")
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""), "opencode", "opencode.json")
    instructions = json.loads(config.read_text(encoding="utf-8"))["agent"]["judge"]["prompt"] if name == "opencode" else Path(of("--system-prompt-file")).read_text(encoding="utf-8")
    (HERE / f"seen-{os.getpid()}.json").write_text(json.dumps({"words": words, "folder": os.getcwd(), "inside": os.listdir(), "env": dict(os.environ), "material": material, "instructions": instructions, "at": time.time()}), encoding="utf-8")
    if how == "slow":
        time.sleep(60)
    if how == "wait":
        time.sleep(1)
    asked = of("-m" if name != "claude" else "--model")
    model = "another-model" if how == "other" else asked + ("-build" if name == "grok" else "")
    text = {"around": f"Here is an example: {{\"answers\": 1}} and now the answer.\n```json\n{judged(material)}\n```\nDone.", "none": "I would rather talk about the weather.", "slip": slipped(material), "words": judged(material).replace("Nothing in it can be wrong.", "Usage limit reached is what the page says. Not logged in.")}.get(how, judged(material))
    problem = {"limit": {"claude": "You've hit your session limit · resets 3:30pm", "grok": "Usage limit reached for this week", "opencode": "Free usage limit reached. Connect a provider."},
               "out": {"claude": "Not logged in · Please run /login", "grok": "Not signed in. To authenticate without a browser, run:\n  grok login --device-code", "opencode": "Invalid API key"},
               "model": {"claude": f"There's an issue with the selected model ({asked}). It may not exist or you may not have access to it.", "grok": f"Couldn't set model '{asked}': Invalid params: \"unknown model id\".", "opencode": f"Model unavailable: {asked}"},
               "busy": dict.fromkeys(NAMES, "API Error: 529 Overloaded"), "odd": dict.fromkeys(NAMES, "Something in /home/kim/secret-place broke for kim@example.com")}.get(how, {}).get(name, "")
    if how == "large":
        sys.stdout.write("x" * (20 * 1024 * 1024))
        return
    if how == "crash":
        sys.exit("error: unknown option '--system-prompt-file'")
    if name == "opencode":
        rows = [{"type": "error", "error": {"message": problem}}] if problem else [{"type": "step_start", "part": {}}, *([{"type": "tool_use", "part": {"tool": "bash"}}] if how == "tools" else []), {"type": "text", "part": {"text": text}},
                                                                                  {"type": "step_finish", "part": {"reason": "stop", "tokens": {"input": 100, "output": 20, "reasoning": 5, "cache": {"read": 7, "write": 0}}}}]
    else:
        rows = [{"type": "system", "subtype": "init", "tools": ["Bash", "Read"] if how == "tools" else [], "mcp_servers": [{"name": "mail"}] if how == "server" else [], "cwd": os.getcwd()},
                {"type": "result", "subtype": "success" if not problem or name == "claude" else "error_during_execution", "is_error": bool(problem), "stop_reason": "max_tokens" if how == "cut" else "end_turn", "session_id": "private-number", "modelUsage": {} if problem else {"small": {"outputTokens": 3}, model: {"outputTokens": 20}},
                 **({"result": problem or text} if name == "claude" or not problem else {"errors": [problem]}), "usage": {"input_tokens": 0 if problem else 100, "cache_read_input_tokens": 0 if problem else 7, "output_tokens": 0 if problem else 25}}]
        rows = rows[1:] if how == "silent" else rows
    print("A remark before it")
    print("\n".join(json.dumps(x) for x in rows))
    sys.exit(1 if problem else 0)


if __name__ == "__main__":
    main()
