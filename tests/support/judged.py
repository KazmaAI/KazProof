"""A stand-in for the answers of the AI judge, for the look and the states of the pages. What the commands really answer is tested with the commands."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kazproof.app.outcome import Outcome
from kazproof.interfaces.window.actions import Action
from kazproof.interfaces.window.server import Window

NOW, EARLIER = "2099-01-01T10:00:00Z", "2099-01-01T09:00:00Z"
AGENT = {"name": "Claude", "answers": 12, "last": "2099-01-01T09:59:30Z"}
MODEL = {"name": "helper", "model": "invented-1", "address": "https://models.example", "sources": ["help", "policy"], "until": "2099-08-31", "ended": False, "cost": "5.00", "spent": "0.12", "currency": "USD", "calls": 90, "retention": "Nothing is kept.", "agreed": "", "terms": "a"}
PROGRAMS = {"programs": [{"name": "claude", "title": "Claude Code", "maker": "Anthropic", "state": "ready", "version": "9.8.7", "models": ["claude-opus-5-6", "claude-haiku-5-5"], "efforts": ["low", "medium", "high"], "effort": "medium", "why": ""},
                         {"name": "grok", "title": "Grok Build", "maker": "xAI", "state": "ready", "version": "9.8.7", "models": ["grok-4.7"], "efforts": ["low", "medium"], "effort": "medium", "why": ""},
                         {"name": "codex", "title": "Codex", "maker": "OpenAI", "state": "untried", "version": "", "models": [], "efforts": [], "effort": "", "why": "it has no option that takes away all of its tools"}],
            "chosen": "claude", "former": None, "sources": ["help", "policy"], "requests": 200, "days": 90}
NO_PROGRAMS = {**PROGRAMS, "programs": [{**x, "state": "untried" if x["name"] == "codex" else "missing"} for x in PROGRAMS["programs"]], "chosen": None}
ALLOWED = {**MODEL, "name": "claude", "program": "claude", "title": "Claude Code", "receiver": "Anthropic", "model": "claude-opus-5-6", "effort": "medium", "address": "", "currency": "", "agreed": "2099-01-01T08:00:00Z"}
STATES: dict[str, dict[str, Any]] = {
    "never": {"checked": False, "left": 0},
    "off": {"on": False},
    "ready": {},
    "working": {"judged": 12, "left": 378, "last": AGENT["last"], "agents": [AGENT]},
    "two": {"judged": 20, "left": 370, "last": AGENT["last"], "agents": [AGENT, {"name": "Codex", "answers": 8, "last": "2099-01-01T09:58:00Z"}]},
    "halted": {"judged": 12, "left": 378, "last": EARLIER, "agents": [{**AGENT, "last": EARLIER}]},
    "refused": {"judged": 12, "left": 378, "last": AGENT["last"], "agents": [AGENT], "refused": {"count": 2, "reasons": ["the quoted words do not stand at help/en/loans.md:5"]}},
    "changed": {"judged": 380, "left": 10, "last": EARLIER, "since": "2099-01-01T09:30:00Z", "agents": [{**AGENT, "answers": 390, "last": EARLIER}], "changed": 10},
    "done": {"judged": 390, "left": 0, "last": EARLIER, "agents": [{**AGENT, "answers": 390, "last": EARLIER}]},
    "nothing": {"left": 0},
}


def status(name: str, **more: Any) -> dict[str, Any]:
    told = {"on": True, "checked": True, "outdated": False, "judged": 0, "left": 390, "changed": 0, "refused": {"count": 0, "reasons": []}, "last": None, "since": "2099-01-01T08:00:00Z", "at": NOW, "agents": [], "models": [], "answers": {}} | STATES[name]
    if told["judged"]:
        told["answers"] = {"wrong": 9, "true": 210, "unrelated": 40, "noclaim": 12, "nothing": 30, "partial": 4, "disagree": 18, "overruled": 2}
    return told | more


def answer(**more: Any) -> dict[str, Any]:
    return {"id": "decision:1", "piece": "decision/1", "seen": [], "verdict": "contradicted", "severity": "High", "change": "page", "correct": "help/en/loans.md", "cause": "The help names the former loan period", "reason": "The rules allow 21 days, and the page promises 30.", "agent": "Claude", "at": EARLIER,
            "place": "help/en/loans.md:5", "file": "help/en/loans.md", "line": 5, "language": "en", "text": "Return a book within 30 days.", "pieces": [{"text": "Return a book within ", "marked": False}, {"text": "30 days", "marked": True}, {"text": ".", "marked": False}],
            "proof": [{"file": "policy/lending.md", "line": 3, "place": "policy/lending.md:3", "language": "en", "text": "A book is returned within 21 days.", "pieces": [{"text": "A book is returned within ", "marked": False}, {"text": "21 days", "marked": True}, {"text": ".", "marked": False}]}],
            "looked": [], "parts": [], "rules": {"says": "conflict", "why": "", "by": "rules"}, "person": None, "agree": "confirm", **more}


def groups(which: str) -> dict[str, Any]:
    if which != "wrong":
        one = answer(verdict={"true": "supported", "unrelated": "unrelated", "noclaim": "no_claim", "nothing": "insufficient"}.get(which, "supported"), severity="", change="none", cause="", person={"by": "Rana", "verdict": "supported", "reason": "Two editions"} if which == "overruled" else None, looked=["help/en", "policy"] if which == "nothing" else [])
        return {"which": which, "causes": 1, "settled": 0, "places": 1, "groups": [{"cause": "", "severity": "", "places": 1, "settled": 0, "shown": [one]}]}
    arabic = answer(id="decision:2", piece="decision/2", place="help/ar/loans.md:3", file="help/ar/loans.md", line=3, language="ar", text="أعد الكتاب خلال 30 يومًا.", pieces=[], verdict="different", severity="Medium", correct="help/ar/loans.md", cause="", reason="The Arabic page names another number.", rules={"says": "supported", "why": "", "by": "rules"})
    return {"which": which, "causes": 3, "settled": 1, "places": 10, "groups": [{"cause": answer()["cause"], "severity": "High", "places": 8, "settled": 0, "shown": [answer(), answer(id="decision:3", piece="decision/3", place="help/en/faq.md:9", line=9)]}, {"cause": "", "severity": "Medium", "places": 1, "settled": 0, "shown": [arabic]}, {"cause": "wrong fee", "severity": "Critical", "places": 1, "settled": 1, "shown": [answer(id="decision:4", piece="decision/4", severity="Critical", cause="wrong fee", person={"by": "Rana", "verdict": "", "reason": "I agree with the AI."}, agree="")]}]}


def stand_in(window: Window, state: str, programs: Mapping[str, Any] = PROGRAMS, **more: Any) -> dict[str, Any]:
    """The page then sees this state. The returned object can be changed while the page is open."""
    told = status(state, **more)
    said: dict[str, Any] = {"judge.status": lambda g: told, "judge.text": lambda g: Outcome("agent prompt", {"text": f"# Judge what KazProof found\n\n({g['language']})"}), "judge.answers": lambda g: groups(g["which"]), "judge.agreed": lambda g: {}, "judge.programs": lambda g: programs, "judge.first": lambda g: {"text": f"{g['program']} {g['model']}"}, "judge.preview": lambda g: {"text": '{\n "statement": "Return a book within 30 days."\n}'},
                            "judge.run": lambda g: Outcome("judge run", {"stored": 12, "stopped": "the limit of requests is reached", "left": {"total": told["left"]}, "usage": None, "kept_back": []}),
                            "judge.models": lambda g: {"models": told["models"], "place": "C:/Users/kim/permissions/1.toml", "lines": '[[assistance]]\nname = "helper"'}}
    for name, call in said.items():
        old = window.actions[name]
        window.actions[name] = Action(name, old.about, old.properties, lambda context, given, call=call: _plain(call(given)), old.needs, old.long)
    return told


def _plain(value: Mapping[str, Any] | Outcome) -> Mapping[str, Any] | Outcome:
    return value if isinstance(value, Outcome) else dict(value)
