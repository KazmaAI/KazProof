"""Build a written source and a rendered site in memory, and compare them."""
from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
import tomllib
from typing import Any

from kazproof.domain.wire import digest_bytes
from kazproof.evidence.past import Past
from kazproof.evidence.points import Examined
from kazproof.evidence.site import Publication
from kazproof.evidence.view import View
from kazproof.sources.manifest import Manifest, content_entry
from kazproof.sources.routes import Route, Site

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ROUTES = (Route("{lang}/index.md", "{lang}/index.html"), Route("{lang}/{page}.md", "{lang}/{page}/index.html"))


def capture(source: str, files: Mapping[str, str | bytes], blobs: dict[str, bytes], revision: str = "r1") -> Manifest:
    def keep(data: bytes) -> str:
        blobs[digest_bytes(data)] = data
        return digest_bytes(data)
    entries = [content_entry(p, x.encode("utf-8") if isinstance(x, str) else x, p.partition("/")[0] if p[:3] in ("en/", "ar/", "fr/") else "en", keep) for p, x in sorted(files.items())]
    return Manifest(source=source, adapter="files", adapter_version="1", revision=revision, policy={}, entries=tuple(entries))


def publication(written: Mapping[str, str], shown: Mapping[str, str], *, before: list[Mapping[str, str]] = [], languages: tuple[str, ...] = ("en", "ar"), **options: Any) -> Publication:
    """`before` lists earlier states of the written files, the oldest first."""
    blobs: dict[str, bytes] = {}
    history = [capture("docs", x, blobs, f"r{n}") for n, x in enumerate([*before, written], 1)]
    past = Past()
    for number, manifest in enumerate(history):
        past.add(f"snapshot:{number}", number, manifest)
    site = Site("help", "docs", "site", options.pop("routes", ROUTES), **options)
    return Publication(site, View("source:docs", "snapshot:docs", history[-1], blobs.__getitem__), View("source:site", "snapshot:site", capture("site", shown, blobs), blobs.__getitem__),
                       languages, lambda: past)


def page(body: str, language: str = "en", title: str = "", head: str = "", styles: str = "") -> str:
    if body.lstrip().lower().startswith("<!doctype"):
        return body
    direction = ' dir="rtl"' if language == "ar" else ""
    return (f'<!doctype html>\n<html lang="{language}"{direction}><head><meta charset="utf-8"><title>{title}</title>{head}<style>{styles}</style></head>\n'
            f'<body>\n<header><a href="/{language}/">Home</a></header>\n<main>\n{body}\n</main>\n<footer>Built with care</footer></body></html>\n')


def told(found: Examined) -> list[str]:
    return [f"{'open ' if p.open else ''}{p.severity} {p.kind}: {p.told}" for p in found.points]


def examined(case: Mapping[str, Any]) -> Examined:
    language = case.get("lang", "en")
    name = next((x.lstrip("# ") for x in case["written"].splitlines() if x.startswith("# ")), "Page")
    written = {f"{language}/index.md": "# Home\n", f"{language}/page.md": case["written"], **{f"i18n/{k}.json": json.dumps(v, ensure_ascii=False) for k, v in case.get("strings", {}).items()}, **case.get("files", {})}
    shown = {f"{language}/index.html": page("<h1>Home</h1>", language, "Home"),
             f"{language}/page/index.html": page(case["shown"], language, case.get("title", name), case.get("head", ""), case.get("styles", "")), **case.get("site", {})}
    options = {k: tuple(v) if isinstance(v, list) else v for k, v in case.get("options", {}).items()}
    before = [{**written, f"{language}/page.md": case["before"]}] if "before" in case else []
    return publication(written, shown, before=before, strings=("i18n/{lang}.json",), **options).examine(f"{language}/page.md")


def matches(wanted: list[str], found: list[str]) -> tuple[list[str], list[str]]:
    """Labels that nothing fulfils and points that no label expects. A label is a kind and a part of the text."""
    left, missed = list(found), []
    for label in wanted:
        kind, _, part = label.partition(": ")
        hit = next((x for x in left if x.partition(": ")[0] == kind and part in x.partition(": ")[2]), None)
        if hit is None:
            missed.append(label)
        else:
            left.remove(hit)
    return missed, left


def differences(name: str) -> tuple[list[tuple[str, list[str], list[str]]], int, int]:
    """Cases that come out differently, the number of cases and the number of labels."""
    cases = tomllib.loads((FIXTURES / name).read_text(encoding="utf-8"))["case"]
    wrong = []
    for case in cases:
        missed, extra = matches(case.get("finds", []), told(examined(case)))
        if missed or extra:
            wrong.append((case["name"], missed, extra))
    return wrong, len(cases), sum(len(c.get("finds", [])) for c in cases)
