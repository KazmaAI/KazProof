"""Where something stands, in words that a reader understands. What is stored stays the exact place, and only what is shown changes.

The readers in `extract` write these places: `:12` and `:12-14` for lines, `page 3 box 60 62 535 405`, `word/document.xml /body/p[6]`, `page 2 ppt/slides/slide2.xml /cSld/…`, `Prices!B7`, and several of them with `; ` between.
A place that is not known here gives nothing, and then the stored one is shown.
"""
from __future__ import annotations

import re

_LINES = re.compile(r"(?::|line )(\d+)(?:-(\d+))?")
_PART = re.compile(r"""(?P<paged>(?:page|slide)\ (?P<page>\d+)(?:\ |(?=;\ |$)))?
    (?: (?P<box>box(?:\ -?\d+){4})
      | (?P<sheet>'(?:[^']|'')+'|[^\s!';]+)!(?P<first>[A-Z]{1,3}\d+)(?::(?P<last>[A-Z]{1,3}\d+))?(?:\ (?P<drawn>xl/[^\s;]+))?(?:\ /[^\s;]+)?
      | (?P<file>(?:word|ppt|xl)/[^\s;]+\.xml)(?:\ (?P<path>/[^\s;]+))?
      | (?P<whole>the\ file) | and\ (?P<more>\d+)\ more )?""", re.X)
_STEP = re.compile(r"/(@?[A-Za-z]\w*)(?:\[(\d+)\])?")
_FILES = re.compile(r"\.(?:docx|docm|dotx|dotm|pptx|pptm|ppsx|ppsm|potx|potm|xlsx|xlsm|xltx|xltm|pdf|png|jpe?g|tiff?|webp|bmp|gif|hocr|html?)(?= )", re.I)
_COMMA = {"en": ", ", "ar": "، "}
WORDS = {
    "line": ("line {}", "السطر {}"), "lines": ("lines {} to {}", "الأسطر من {} إلى {}"), "page": ("page {}", "الصفحة {}"), "slide": ("slide {}", "الشريحة {}"),
    "sheet": ("sheet {}", "ورقة العمل {}"), "cell": ("cell {}", "الخلية {}"), "cells": ("cells {} to {}", "الخلايا من {} إلى {}"),
    "paragraph": ("paragraph {}", "الفقرة {}"), "table": ("table {}", "الجدول {}"), "row": ("row {}", "الصف {}"), "column": ("cell {}", "الخلية {}"), "control": ("content control {}", "عنصر التحكم بالمحتوى {}"),
    "box": ("text box {}", "مربع النص {}"), "a box": ("text box", "مربع نص"), "picture": ("picture", "صورة"), "chart": ("chart", "مخطط بياني"), "diagram": ("diagram", "رسم تخطيطي"), "formula": ("formula", "معادلة"),
    "footnote": ("a footnote", "حاشية سفلية"), "endnote": ("an endnote", "حاشية ختامية"), "header": ("a header", "رأس الصفحة"), "footer": ("a footer", "تذييل الصفحة"),
    "document": ("the whole document", "المستند كله"), "file": ("the whole file", "الملف كله"), "part": ("a part of the file", "جزء من الملف"), "area": ("a part of the picture", "جزء من الصورة"), "more": ("more places: {}", "مواضع أخرى: {}"),
}


def _say(language: str, key: str, *values: object) -> str:
    return WORDS[key][language == "ar"].format(*values)


def _apart(text: str, language: str) -> str:
    """Names and cells between Arabic words keep their own direction."""
    return f"\u2068{text}\u2069" if language == "ar" else text


def _steps(path: str, language: str) -> list[str]:
    """The way through a part of an Office file, as far as somebody who has the file open can follow it."""
    found: list[str] = []
    steps = [(name, int(number or 1)) for name, number in _STEP.findall(path)]
    names = [name for name, _ in steps]
    for at, (name, number) in enumerate(steps):
        inside = names[:at]
        if name == "p":
            if number > 1 or "tc" not in inside and "footnote" not in inside and "endnote" not in inside:
                found.append(_say(language, "paragraph", number))
        elif name in ("tbl", "tr", "tc"):
            found.append(_say(language, {"tbl": "table", "tr": "row", "tc": "column"}[name], number))
        elif name == "sdt" and inside == ["body"]:
            found.append(_say(language, "control", number))
        elif name == "sp" and "spTree" in inside:
            found.append(_say(language, "box", number))
        elif name in ("txbxContent", "footnote", "endnote", "chart", "relIds", "oMath", "pic", "docPr", "imagedata"):
            found.append(_say(language, {"txbxContent": "a box", "relIds": "diagram", "oMath": "formula", "pic": "picture", "docPr": "picture", "imagedata": "picture"}.get(name, name)))
    return found


def _office(file: str, path: str, language: str) -> list[str]:
    name = file.rpartition("/")[2]
    if "/diagrams/" in file:
        return [_say(language, "diagram")]
    if path and (said := _steps(path, language)):
        return said
    if file.startswith("ppt/slides/") or name == "presentation.xml":
        return []  # The number of the slide says it.
    kind = re.match(r"header|footer", name)
    return [_say(language, kind[0] if kind else "document" if name == "document.xml" and not path else "part")]


def inside(text: str, language: str) -> str | None:
    """A place in a file, such as `page 3 box 60 62 535 405` as `page 3`, or nothing if it is not known."""
    if match := _LINES.fullmatch(text):
        return _say(language, "lines", *match.groups()) if match[2] else _say(language, "line", match[1])
    found, at, page = [], 0, ""
    while True:
        match = _PART.match(text, at)
        if match is None or match.end() == at:
            return None
        page, said = match["page"] or page, []
        file, more = match["file"] or "", match["more"]
        if page and not more:
            said.append(_say(language, "slide" if file.startswith("ppt/") or text.startswith("slide ") else "page", page))
        if more:
            said.append(_say(language, "more", more))
        elif match["whole"]:
            said.append(_say(language, "file"))
        elif match["sheet"]:
            name = match["sheet"][1:-1].replace("''", "'") if match["sheet"][0] == "'" else match["sheet"]
            said.append(_say(language, "sheet", _apart(name, language)))
            said.append(_say(language, "cells", *(_apart(x, language) for x in (match["first"], match["last"]))) if match["last"] else _say(language, "cell", _apart(match["first"], language)))
            if match["drawn"]:
                said.append(_say(language, "diagram" if "/diagrams/" in match["drawn"] else "a box"))
        elif file:
            said += _office(file, match["path"] or "", language)
        elif match["box"] and not page:
            said.append(_say(language, "area"))
        if not said:
            return None
        found.append(_COMMA[language].join(said))
        at = match.end()
        if at == len(text):
            return ("؛ " if language == "ar" else "; ").join(dict.fromkeys(found))
        if not text.startswith("; ", at):
            return None
        at += 2


def split(label: str, language: str) -> tuple[str, str] | None:
    """The document and the words for the place in it, from a whole place such as `help/loans.docx word/document.xml /body/p[6]`."""
    if (said := inside(label, language)) is not None:
        return "", said
    if "://" in label or "\n" in label:
        return None
    if (match := re.search(r":\d+(?:-\d+)?$", label)) and re.search(r"/|\.[A-Za-z]\w*$", label[:match.start()]):
        return label[:match.start()], inside(match[0], language) or ""
    for match in _FILES.finditer(label):
        if (said := inside(label[match.end() + 1:], language)) is not None:
            return label[:match.end()], said
    return None
