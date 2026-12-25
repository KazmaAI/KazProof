"""Where the window does what a command does. The program names commands in its sentences, and somebody in front of the window cannot type one.

A command that only the terminal has is missing here on purpose, so its sentences keep it. `tests/test_pages.py` holds the names against the texts of the window.
"""
from __future__ import annotations

import re

from .texts import VALUES

# The page, as `VALUES["window"]` calls it, and the button there. Without a button the page itself shows what is meant.
CHECK, REVIEW, CORRECT, APPROVE, CARE, REPORTS = ("check", "Check now"), "review", "correct", "approve", "care", "reports"
COMMANDS: dict[str, tuple[str, str]] = {
    "watch or kazproof audit": CHECK, "watch": CHECK, "audit": CHECK, "snapshot": CHECK, "extract": CHECK, "compare": CHECK, "resume": ("check", "Continue"),
    "review triage --status accepted": (REVIEW, "Accept for a time"), "review triage": (REVIEW, ""), "review withdraw": (REVIEW, "Withdraw the finding"), "review dismiss": (REVIEW, "Dismiss the difference"), "review accept": (REVIEW, "Confirm the difference"),
    "review remove": (REVIEW, "Confirm the removal"), "review link": (REVIEW, "Name the evidence"), "review decide": (REVIEW, ""), "review classify": (REVIEW, ""), "review search": (REVIEW, ""), "review show": (REVIEW, ""), "claims": (REVIEW, "Name the evidence"), "next": (REVIEW, ""), "inbox": (REVIEW, ""),
    "group confirm": (CORRECT, "Confirm the cause"), "group join": (CORRECT, "Add to this cause"), "group assign": (CORRECT, ""), "group list": (CORRECT, ""), "fix approve": (CORRECT, "Approve the correction"), "fix reject": (CORRECT, "Reject the correction"),
    "fix applied": (CORRECT, "Read the documents again"), "fix verify": (CORRECT, "Verify the correction"), "fix show": (CORRECT, ""), "fix propose": (CORRECT, ""),
    "baseline freeze": (APPROVE, "Freeze this state"), "baseline promote": (APPROVE, "Approve this state"), "baseline rollback": (APPROVE, "Take back the approval"), "baseline verify": (APPROVE, "Show what is open"), "baseline list": (APPROVE, ""),
    "workspace status": (CARE, ""), "workspace swap": (CARE, "Use it again"), "workspace restore --aside": (CARE, "Restore a backup"), "workspace restore": (CARE, "Restore a backup"), "workspace upgrade": (CARE, "Convert the data"), "workspace check": (CARE, "Check the stored data"),
    "workspace rebuild": (CARE, "Write the lists again"), "workspace repair": (CARE, "Take the files"), "workspace backup": (CARE, "Make a backup"), "init --aside": (CARE, "Start again"), "init": CHECK,
    "report": (REPORTS, ""), "dashboard": (REPORTS, ""), "new folder": ("new", ""), "settings pairs": ("settings", "Documents in two languages"),
}
# What to do on a page without a button of its own that could be named.
DO = {"review decide": "decide on {page}", "review classify": "classify it on {page}", "group assign": "decide on {page}", "review triage": "decide on {page}"}
OPTIONS = {"Name one with --at, as kazproof read shows it, or longer words": ("review", "Choose one of the places on {page}, or name longer words"), "name it with --permissions": ("settings", "give it on {page}"), "Name a permission file with --permissions": ("settings", "Give it on {page}"), "Name a TrueType font with --font": ("needs", "Install one. {page} says how")}
_NAMES = "|".join(map(re.escape, sorted(COMMANDS, key=len, reverse=True)))
_COMMAND = re.compile(rf"(?P<lead>(?:\b(?:use|run|repeat|continue with|look with|with|that) )?)kazproof (?P<name>{_NAMES})(?![\w-])", re.IGNORECASE)


def _page(name: str) -> str:
    return VALUES["window"][name][0].partition(" on ")[2] or VALUES["window"][name][0]  # The words for a check name the button already.


def _said(found: re.Match[str]) -> str:
    lead, name = found["lead"].strip(), found["name"].lower()
    place, button = COMMANDS[name]
    page = _page(place)
    way = f"“{button}” on {page}" if button else page
    if lead in ("", "that"):  # The command is what the sentence is about.
        return "that a check" if lead and COMMANDS[name] == CHECK else f"{lead} {way}".strip()
    if lead == "with":
        return f"with {way}" if button else f"on {page}"
    said = DO[name].format(page=page) if name in DO else f"choose {way}" if button else f"open {way}"
    return said[0].upper() + said[1:] if lead[0].isupper() else said


def windowed(text: str) -> str:
    """A sentence of the program that names the button or the page of the window in place of a command, and in place of an option that only the terminal has."""
    for option, (place, said) in OPTIONS.items():
        text = text.replace(option, said.format(page=_page(place)))
    return _COMMAND.sub(_said, text).replace(". the page", ". The page")


def pages(text: str) -> tuple[str, ...]:
    """The pages of the window that do what the commands in this text do, by their names in `VALUES["window"]`."""
    return tuple(dict.fromkeys(COMMANDS[found["name"].lower()][0] for found in _COMMAND.finditer(text)))
