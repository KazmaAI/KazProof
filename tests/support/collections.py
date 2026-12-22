"""Labelled collections of pages, read in memory and compared without a workspace."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tomllib
from typing import Any

from kazproof.compare.documents import Page, Result, endings, match
from kazproof.compare.figures import inspect
from kazproof.compare.matching import Passage
from kazproof.evidence.stated import Glossary, passage_of, read_page
from kazproof.extract.documents import read
from kazproof.project import Term

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
TYPES = {".md": "text/markdown", ".html": "text/html"}


def load(name: str) -> dict[str, Any]:
    return tomllib.loads((FIXTURES / name).read_text(encoding="utf-8"))


def passages(data: dict[str, Any], source: str, *, every: bool = False) -> list[Passage]:
    """`every` keeps the sentences that assert nothing."""
    glossary = Glossary([Term(k, {"en": tuple(v), "ar": tuple(v)}, {"region" if k in data.get("regions", ()) else "plan": (k,)}) for k, v in data.get("names", {}).items()])
    result, pages = [], []
    for page in data["page"]:
        if page["source"] == source:
            document = read(page["text"].lstrip("\n").encode("utf-8"), TYPES[Path(page["path"]).suffix], page["path"])
            tag = "ar" if page["path"].startswith("ar/") else page.get("language", "en")
            found = read_page(document, tag, glossary, "sample")
            info = found.info
            pages.append(Page(page["path"], info.document, info.scope.effective_from, info.edition or "", info.supersedes, info.state == "draft"))
            for number, item in enumerate(found.items):
                result.append(passage_of(f"{source}/{page['path']}#{number}", item.claim, glossary, source=source, path=page["path"], place=number,
                                         state=found.info.state, document=found.info.document))
    ends = endings(pages)
    for number, passage in enumerate(result):
        if (end := ends.get(passage.path)) is not None:
            result[number] = replace(passage, state="archived") if not end else replace(passage, scope=replace(passage.scope, effective_to=end))
    return [p for p in result if p.said or every]


def differences(name: str) -> tuple[list[str], int, Result]:
    """What differs from the labels, how many labels there are and the result itself."""
    data = load(name)
    result = match(passages(data, "policy"), passages(data, "help"), data["moment"])
    found, wrong = [*result.relations], []
    for label in data["expect"]:
        text, kind = label.get("text"), label["kind"]
        mine = [x for x in found if (x.other.said if x.other else None) == text and (text or x.governing.said == label["governing"])]
        kinds = [x.kind for x in mine] or ["none"]
        if kind not in kinds or kind != "none" and len(mine) != 1:
            wrong.append(f"{text or label['governing']}: expected {kind}, got {', '.join(f'{x.kind} {x.score:.2f} {x.governing.said if x.governing else None} {[(d.aspect, d.governing, d.other) for d in x.differences]}' for x in mine) or 'none'}")
            found = [x for x in found if x not in mine]
            continue
        for item in mine:
            found.remove(item)
            aspects = {d.aspect for d in item.differences}
            if text and "governing" in label and item.governing.said != label["governing"] or not set(label.get("aspects", ())) <= aspects:
                wrong.append(f"{text}: {kind}, but {item.governing.said} {[(d.aspect, d.governing, d.other) for d in item.differences]}")
    wrong += [f"not labelled: {x.kind} {x.score:.2f} {x.governing.said if x.governing else None} / {x.other.said if x.other else None} {[(d.aspect, d.governing, d.other) for d in x.differences]}" for x in found]
    return wrong, len(data["expect"]), result


def figure_differences(name: str) -> tuple[list[str], int]:
    """Statements whose doubts differ from the labels, and the number of statements on the pages."""
    data = load(name)
    pages = [{**p, "source": "help"} for p in data["page"]]
    everything = passages({**data, "page": pages}, "help", every=True)
    found: dict[tuple[str, str], list[str]] = {}
    for item in inspect(everything, data["moment"], max_age=data["max_age_days"])[0]:
        found.setdefault((item.other.path, _label(item.other)), []).extend(d.aspect for d in item.differences)
    wanted = {(p["path"], text): sorted(aspects) for p in pages for text, aspects in p["expect"]}
    found = {k: sorted(v) for k, v in found.items()}
    return [f"{k[1]}: expected {wanted.get(k, [])}, got {found.get(k, [])}" for k in sorted(wanted.keys() | found.keys()) if wanted.get(k) != found.get(k)], len(everything)


def _label(passage: Passage) -> str:
    return "/".join([passage.context[0].partition(" ")[0], passage.context[1]]) if passage.form == "cell" else passage.said
