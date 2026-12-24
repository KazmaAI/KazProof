"""Compare what is new with the limits that a project sets. A limit changes no result. It only says whether a job may go on."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from ..project import Gate
from ..report import view
from ..report.change import QUIET

NONE, OFF, UNDECIDED, FAILED, PASSED = "not_configured", "off", "undecided", "failed", "passed"
STATES = (PASSED, FAILED, UNDECIDED, OFF, NONE)


def judge(gate: Gate | None, findings: Iterable[view.Finding], questions: Iterable[view.Open], tables: int | None, *, complete: bool) -> dict[str, Any]:
    """`tables` is nothing where generated tables are not compared. A check that is not complete is no pass, whatever it found so far."""
    if gate is None:
        return {"state": NONE}
    found: Counter[str] = Counter(f.severity for f in findings)
    found["questions"] = sum(o.kind not in QUIET for o in questions)
    limits = [{"what": name, "allowed": allowed, "found": found[name]} for name, allowed in gate.new]
    if gate.questions is not None:
        limits.append({"what": "questions", "allowed": gate.questions, "found": found["questions"]})
    if gate.tables is not None and tables is not None:
        limits.append({"what": "tables", "allowed": gate.tables, "found": tables})
    apart = ["tables"] if gate.tables is not None and tables is None else []
    if not limits:  # Nothing that could be exceeded is no pass.
        return {"state": NONE, "not_compared": apart}
    named = {x["what"] for x in limits}
    free = {name: n for name, n in (*found.items(), ("tables", tables or 0)) if n and name not in named}
    failed = any(x["found"] > x["allowed"] for x in limits)
    state = OFF if not gate.enabled else UNDECIDED if not complete else FAILED if failed else PASSED
    return {"state": state, "limits": limits, "without_limit": free, "not_compared": apart}


def fails(result: Mapping[str, Any], weighty: bool, only: bool) -> bool:
    """Whether exit code 1 is due. With limits they decide. Without them everything that needs attention counts, unless only a gate may stop a job."""
    if result["state"] in (PASSED, FAILED):
        return result["state"] == FAILED
    return weighty and not only


def lines(result: Mapping[str, Any], file: str, only: bool) -> list[str]:
    """What an audience may see is the state alone."""
    state = result["state"]
    apart = ["  The limit for tables counts only where a change is checked"] if result.get("not_compared") else []
    if state == NONE:
        return [f"Gate: none. {file} sets no limits{' that count here' if apart else ''}, so this only gives advice", *apart] if only or apart else []
    told = {PASSED: "passed", FAILED: "failed", UNDECIDED: "not decided, because the check is not complete", OFF: f"off, because {file} says enabled = false"}[state]
    if "limits" not in result:
        return [f"Gate: {told}"]
    row = lambda x: f"{x['what']} {x['found']} (at most {x['allowed']}{', too many' if x['found'] > x['allowed'] else ''})"  # noqa: E731
    more = [f"  Without a limit: {', '.join(f'{k} {n}' for k, n in result['without_limit'].items())}"] if result["without_limit"] else []
    return [f"Gate: {told}", f"  {', '.join(map(row, result['limits']))}", *more, *apart]
