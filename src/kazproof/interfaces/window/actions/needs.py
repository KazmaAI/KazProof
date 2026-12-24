"""Actions of the area `needs`: what KazProof can use on this computer, and how a person gets it."""
from __future__ import annotations

from collections.abc import Mapping
import time
from typing import Any

from ....app.outcome import Outcome
from ....app.waiting import stopped
from ....domain.errors import Cancelled, Incomplete, NotPermitted
from .. import needs
from . import Action, Context, words

NOW: dict[str, Any] = {}  # the installation under way. There is one at most, because the window does one piece of work after the other
LAST: dict[str, dict[str, Any]] = {}  # how the last one of each part ended, for a page that was loaded again


def _list(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    told = needs.look(needs.Computer())
    there = {x["id"] for x in told["parts"] if x["state"] != needs.NOT_SET_UP}
    ended = {k: v for k, v in list(LAST.items()) if v["found"] == (k in there)}  # Otherwise something changed since then.
    for part in there:  # Good news is told once. A failure stays until the part is there.
        LAST.pop(part, None)
    return {**told, "now": _now(context, given), "ended": ended}


def _now(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    told = dict(NOW)
    return {"part": told["part"], "step": told["step"], "said": told["said"], "seconds": round(time.monotonic() - told["began"])} if told else {}


def _short(context: Context, given: Mapping[str, Any]) -> Mapping[str, Any]:
    """`text` names a sentence of this area, so that any page can show it with `app.t(text, values)`."""
    left = needs.glance(needs.Computer())
    return {"text": "needs.short.some" if left else "needs.short.all", "values": {"count": len(left)}, "tone": "off" if left else "ok", "missing": left}


def _install(context: Context, given: Mapping[str, Any]) -> Outcome:
    if not given["terms"]:
        raise NotPermitted("nothing was installed. Accept the terms of the program first, nobody can do that for you")
    began, part = time.monotonic(), given["part"]

    def tell(step: str, said: str) -> None:
        NOW.update(part=part, step=step, said=said, began=began)
    LAST.pop(part, None)
    try:
        told = LAST[part] = needs.install(needs.Computer(), part, tell, stopped)
    except Cancelled:
        LAST[part] = {"part": part, "end": "stopped", "found": False, "ready": False, "code": "", "said": ""}
        raise
    finally:
        NOW.clear()
    if not told["found"]:
        raise Incomplete(f"{part} is not there after the installation ({told['end']})")
    return Outcome("needs install", told, [f"{part} is there ({told['end']})"])


ACTIONS = (
    Action("needs.list", "Programs that KazProof can use, with their state. Looking changes nothing", {}, _list),
    Action("needs.short", "One sentence about them for another page, without starting a program", {}, _short),
    Action("needs.now", "The installation under way, or nothing", {}, _now),
    Action("needs.install", "Install one part of the list with winget, after its command and its terms were shown",
           {"part": {**words("the part"), "enum": list(needs.PACKAGES)}, "terms": {"type": "boolean", "description": "the person accepts the terms of the program"}}, _install, ("part", "terms"), long=True),
)
