"""The part of SARIF 2.1.0 that KazProof writes, as the specification describes it. An unknown property, a wrong type or a broken reference is an error."""
from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any
from urllib.parse import unquote, urlsplit

STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z")


class Any_(dict):
    """A property bag: whatever a tool wants to say."""


MESSAGE = {"text!": str}
SPACE = {"uri": str, "uriBaseId": str, "index": int, "description": MESSAGE}
REGION = {"startLine": int, "startColumn": int, "endLine": int, "endColumn": int, "snippet": {"text": str}}
PLACE = {"id": int, "physicalLocation": {"artifactLocation": SPACE, "region": REGION}, "logicalLocations": [{"name": str, "fullyQualifiedName": str, "kind": str}], "message": MESSAGE, "properties": Any_}
RULE = {"id!": str, "name": str, "shortDescription": MESSAGE, "fullDescription": MESSAGE, "help": MESSAGE, "defaultConfiguration": {"level": ("none", "note", "warning", "error"), "enabled": bool}, "properties": Any_}
RESULT = {"ruleId": str, "ruleIndex": int, "kind": ("notApplicable", "pass", "fail", "review", "open", "informational"), "level": ("none", "note", "warning", "error"), "message!": MESSAGE, "locations": [PLACE], "relatedLocations": [PLACE],
          "partialFingerprints": Any_, "baselineState": ("new", "unchanged", "updated", "absent"), "suppressions": [{"kind!": ("inSource", "external"), "status": ("accepted", "underReview", "rejected"), "justification": str}], "properties": Any_}
RUN = {"tool!": {"driver!": {"name!": str, "version": str, "semanticVersion": str, "informationUri": str, "rules": [RULE], "properties": Any_}}, "automationDetails": {"id": str, "description": MESSAGE},
       "invocations": [{"executionSuccessful!": bool, "startTimeUtc": STAMP, "endTimeUtc": STAMP, "toolExecutionNotifications": [{"message!": MESSAGE, "level": ("none", "note", "warning", "error")}]}],
       "originalUriBaseIds": {"*": SPACE}, "columnKind": ("utf16CodeUnits", "unicodeCodePoints"), "language": re.compile(r"[a-zA-Z]{2}(-[a-zA-Z]{2})?"), "results": [RESULT], "properties": Any_}
LOG = {"$schema": str, "version!": ("2.1.0",), "runs!": [RUN]}


def _check(value: Any, form: Any, where: str) -> list[str]:
    if form is Any_:
        return [] if isinstance(value, Mapping) else [f"{where} is no object"]
    if isinstance(form, list):
        return [x for n, item in enumerate(value) for x in _check(item, form[0], f"{where}[{n}]")] if isinstance(value, list) else [f"{where} is no list"]
    if isinstance(form, tuple):
        return [] if value in form else [f"{where} is {value!r}"]
    if isinstance(form, re.Pattern):
        return [] if isinstance(value, str) and form.fullmatch(value) else [f"{where} is {value!r}"]
    if isinstance(form, dict):
        if not isinstance(value, Mapping):
            return [f"{where} is no object"]
        if "*" in form:
            return [x for k, item in value.items() for x in _check(item, form["*"], f"{where}.{k}")]
        known = {k.rstrip("!"): x for k, x in form.items()}
        return [f"{where}.{k} is missing" for k in form if k.endswith("!") and k[:-1] not in value] + [x for k, item in value.items() for x in (_check(item, known[k], f"{where}.{k}") if k in known else [f"{where}.{k} is unknown"])]
    return [] if isinstance(value, form) and not (form is int and isinstance(value, bool)) else [f"{where} is {value!r}"]


def problems(log: Any) -> list[str]:
    found = _check(log, LOG, "log")
    if found:
        return found
    for n, run in enumerate(log["runs"]):
        rules, bases = run["tool"]["driver"].get("rules", []), run.get("originalUriBaseIds", {})
        if len({x["id"] for x in rules}) != len(rules):
            found.append(f"run {n} names a rule twice")
        for at, result in enumerate(run.get("results", [])):
            where = f"run {n} result {at}"
            if "ruleIndex" in result and (result["ruleIndex"] >= len(rules) or rules[result["ruleIndex"]]["id"] != result["ruleId"]):
                found.append(f"{where} names another rule than its index")
            if result.get("kind", "fail") != "fail" and result.get("level", "none") != "none":
                found.append(f"{where} has a level, although nothing failed")
            related = [x.get("id") for x in result.get("relatedLocations", [])]
            if len(set(related)) != len(related):
                found.append(f"{where} repeats the number of a related place")
            text = result["message"]["text"]
            for target in re.findall(r"(?<!\\)\[[^\]]*\]\(([^)]*)\)", text):
                found.append(f"{where} has a link to {target}")
            if re.search(r"(?<!\{)\{(\{\{)*(?!\{)|(?<!\})\}(\}\})*(?!\})", text):
                found.append(f"{where} has a gap to fill in")
            if not text:
                found.append(f"{where} says nothing")
            for place in (*result.get("locations", []), *result.get("relatedLocations", [])):
                if not ({"physicalLocation", "logicalLocations"} & place.keys()):
                    found.append(f"{where} has a place that is nowhere")
                spot = place.get("physicalLocation", {}).get("artifactLocation", {})
                if "uri" in spot:
                    parts = urlsplit(spot["uri"])
                    if parts.scheme or parts.netloc or spot["uri"].startswith("/") or not re.fullmatch(r"[A-Za-z0-9._~%!$&'()*+,;=:@/-]+", spot["uri"]) or ".." in unquote(spot["uri"]).split("/"):
                        found.append(f"{where} has the address {spot['uri']}")
                    if spot.get("uriBaseId") not in bases:
                        found.append(f"{where} belongs to no folder")
                region = place.get("physicalLocation", {}).get("region", {})
                if region and not 1 <= region.get("startLine", 0) <= region.get("endLine", region.get("startLine", 0)):
                    found.append(f"{where} has the lines {region}")
    return found
