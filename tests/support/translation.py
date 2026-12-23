"""Build originals and their versions in memory, and compare them."""
from __future__ import annotations

from collections.abc import Mapping
import json
import posixpath
import re
import tomllib
from typing import Any

from kazproof.compare.catalogs import compare_catalogs
from kazproof.evidence.past import Past
from kazproof.evidence.points import Examined
from kazproof.evidence.translation import Translated
from kazproof.evidence.view import View
from kazproof.extract.catalogs import read_messages
from kazproof.sources.manifest import media_type
from kazproof.sources.translations import Exemption, Labels, Term, Translation, Way

from .site import FIXTURES, capture, matches, told

SAME = Way("{lang}/{page}.md", "{lang}/{page}.md")
Files = Mapping[str, str | bytes]


def translated(docs: Files | list[Files], versions: Files | list[Files] | None = None, *, labels: Files | None = None, **options: Any) -> Translated:
    """A list of states tells the history, the present one last. Without `versions` both languages are in one source."""
    blobs: dict[str, bytes] = {}

    def side(name: str, states: Files | list[Files]) -> tuple[View, Past]:
        history, past = [capture(name, x, blobs, f"r{n}") for n, x in enumerate(states if isinstance(states, list) else [states], 1)], Past()
        for number, manifest in enumerate(history, 1):
            past.add(f"snapshot:{number}", number, manifest)
        return View(f"source:{name}", f"snapshot:{name}", history[-1], blobs.__getitem__), past
    known = {"docs": side("docs", docs), **({"versions": side("versions", versions)} if versions is not None else {}), **({"app": side("app", labels)} if labels is not None else {})}
    languages = options.pop("languages", ("ar",))
    spec = Translation("t", "docs", "versions" if versions is not None else "docs", options.pop("original", "en"), languages, options.pop("known", languages),
                       options.pop("pages", (SAME,)), labels=options.pop("shown", (Labels("app", "strings/{lang}.json"),) if labels is not None else ()), **options)
    return Translated(spec, known["docs"][0], known[spec.versions][0], {"app": known["app"][0]} if labels is not None else {}, lambda source: known[source.partition(":")[2]][1])


def _terms(case: Mapping[str, Any]) -> tuple[Term, ...]:
    lists = lambda table: {k: tuple(v) for k, v in table.items()}  # noqa: E731
    return tuple(Term(k, lists(v["names"]), lists(v.get("scope", {})), lists(v.get("avoid", {})), v.get("gender", {})) for k, v in case.get("terms", {}).items())


def examined(case: Mapping[str, Any]) -> Examined:
    """A labelled page. Pages that it links to exist in both languages."""
    one = case.get("from", "en")
    two = case.get("to", "ar" if one == "en" else "en")
    linked = {posixpath.normpath(posixpath.join(tag, x)).partition("/")[2] for tag, text in ((one, case["original"]), (two, case["version"])) for x in re.findall(r"\]\(([^)#:?]+\.md)", text)}
    docs = {f"{tag}/{name}": f"# {name}\n" for tag in (one, two) for name in linked if name} | {f"{one}/page.md": case["original"], f"{two}/page.md": case["version"]}
    states: list[Files] = [*([{**docs, f"{one}/page.md": case["before"]}] if "before" in case else []), docs]
    labels = {f"strings/{tag}.json": json.dumps(case["labels"].get(tag, {}), ensure_ascii=False) for tag in (one, two)} if "labels" in case else None
    rules = tuple(Exemption(**{k: tuple(v) if isinstance(v, list) else v for k, v in x.items()}) for x in case.get("exceptions", ()))
    return translated(states, labels=labels, languages=(two,), original=one, terms=_terms(case), exceptions=rules).page(f"{two}/page.md")


def parts(*names: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Labelled English pages with their Arabic version as sections of a longer page, first the right ones, then those with defects."""
    lower = lambda text: re.sub(r"^#(?=#* )", "##", text.strip(), flags=re.M)  # noqa: E731
    right, wrong = [], []
    for case in (c for name in names for c in tomllib.loads((FIXTURES / name).read_text(encoding="utf-8"))["case"]):
        pair = lower(case["original"]), lower(case["version"])
        if (case.get("from", "en"), case.get("to", "ar")) == ("en", "ar") and not {"exceptions", "terms", "labels", "before"} & case.keys() and all(x.startswith("## ") for x in pair):
            (wrong if case.get("finds") else right).append(pair)
    return right, wrong


def together(sections: list[tuple[str, str]], order: list[int] | None = None) -> list[str]:
    """What is told about a page of these sections. `order` is the one of the version."""
    return told(examined({"original": "# Page\n\n" + "\n\n".join(x for x, _ in sections) + "\n",
                          "version": "# صفحة\n\n" + "\n\n".join(sections[n][1] for n in order or range(len(sections))) + "\n"}))


def catalogs(case: Mapping[str, Any]) -> Examined:
    """A labelled pair of catalogs."""
    one = case.get("from", "en")
    two = case.get("to", "ar" if one == "en" else "en")
    names = [case.get("file", "{lang}.json").replace("{lang}", tag) for tag in (one, two)]
    left, right = (read_messages((x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)).encode(), name, media_type(name), tag) for x, name, tag in ((case["original"], names[0], one), (case["version"], names[1], two)))
    return Examined(compare_catalogs(left, right, (one, two), name=names[1]).points)


def differences(name: str, read: Any = examined) -> tuple[list[tuple[str, list[str], list[str]]], int, int]:
    """Cases that come out differently, the number of cases and the number of labels."""
    cases = tomllib.loads((FIXTURES / name).read_text(encoding="utf-8"))["case"]
    wrong = []
    for case in cases:
        missed, extra = matches(case.get("finds", []), told(read(case)))
        if missed or extra:
            wrong.append((case["name"], missed, extra))
    return wrong, len(cases), sum(len(c.get("finds", [])) for c in cases)
