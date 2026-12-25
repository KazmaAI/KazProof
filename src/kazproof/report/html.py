"""Write a document as one HTML file that needs nothing else: no script, no network, no other file."""
from __future__ import annotations

from base64 import b64encode
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from html import escape
from io import BytesIO
import re
from typing import Any

from .document import Block, Card, Code, Document, Excerpt, Facts, Heading, Inline, Items, Mark, Name, Paragraph, Quote, Strong, Table, Tags, Text, direction, marked, reading
from .machine import visible

_TAG = re.compile(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*")
_PLAIN = str.maketrans({"\u200b": "[U+200B]", "\u2060": "[U+2060]"})
STYLE = """
:root{color-scheme:light dark;--ink:#1b1f24;--soft:#57606a;--line:#d5dae0;--page:#fff;--band:#f5f7f9;--link:#0a58a6;--mark:#fff3bf;
--critical:#8f1d1d;--high:#a4380b;--medium:#7a5200;--low:#3d5166;--good:#1c6b3a;--open:#5b3e96}
@media (prefers-color-scheme:dark){:root{--ink:#e6e9ed;--soft:#a3adb8;--line:#3a424c;--page:#15181c;--band:#1f242a;--link:#7db7f5;--mark:#4a3f10;
--critical:#ff9d9d;--high:#ffab80;--medium:#f0c060;--low:#a9c0d6;--good:#86d6a3;--open:#c7aefa}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 system-ui,"Segoe UI","Noto Sans","Noto Sans Arabic",Tahoma,sans-serif}
main,nav,header,footer{max-width:72rem;margin-inline:auto;padding-inline:1.25rem}
header{padding-block:1.5rem .25rem}main{padding-block-end:3rem}
h1{font-size:1.75rem;line-height:1.25;margin:0 0 .5rem;overflow-wrap:anywhere}
h2{font-size:1.3rem;margin:2.25rem 0 .6rem;padding-block-end:.25rem;border-block-end:1px solid var(--line)}
h3{font-size:1.08rem;margin:1.5rem 0 .4rem}h4{font-size:1em;margin:1.1rem 0 .3rem}
p{margin:.4rem 0;max-width:46rem}ul{padding-inline-start:1.3rem;max-width:46rem}
a{color:var(--link)}a:focus-visible,select:focus-visible,.wide:focus-visible{outline:3px solid var(--link);outline-offset:2px}
.skip{position:absolute;inset-inline-start:-99rem}.skip:focus{inset-inline-start:1rem;top:.5rem;background:var(--page);padding:.4rem}
.note{color:var(--soft)}.lead{font-size:1.1rem}
.warning{border-inline-start:4px solid var(--medium);padding-inline-start:.8rem}
nav ul{display:flex;flex-wrap:wrap;gap:.2rem 1.1rem;list-style:none;padding:0;margin:.4rem 0;max-width:none}
.wide{overflow-x:auto;margin:.7rem 0}
table{border-collapse:collapse;width:100%;font-size:.93em}
th,td{text-align:start;vertical-align:top;padding:.45rem .6rem;border-block-end:1px solid var(--line);min-width:4.5rem}
bdi{overflow-wrap:anywhere}
thead th{background:var(--band);font-weight:600}
.n{text-align:end;font-variant-numeric:tabular-nums;min-width:3.5rem}
.sum td{font-weight:600;border-block-start:2px solid var(--line)}
tr:target,article:target{background:var(--mark)}
code,pre{font:.88em/1.5 ui-monospace,Consolas,"DejaVu Sans Mono",monospace}
code{unicode-bidi:isolate;overflow-wrap:break-word}.long{overflow-wrap:anywhere}
pre{background:var(--band);padding:.6rem .8rem;overflow-x:auto;margin:.3rem 0;text-align:start;white-space:pre-wrap;overflow-wrap:anywhere}
dl{display:grid;grid-template-columns:minmax(8rem,14rem) 1fr;gap:.3rem 1rem;margin:.8rem 0}
dt{color:var(--soft)}dd{margin:0;overflow-wrap:anywhere}
.mark{font-weight:600;white-space:nowrap}
.critical{color:var(--critical)}.high{color:var(--high)}.medium{color:var(--medium)}.low{color:var(--low)}.good{color:var(--good)}.open{color:var(--open)}
article{border:1px solid var(--line);border-inline-start-width:5px;border-radius:6px;padding:.4rem 1rem .8rem;margin:1.1rem 0;color:var(--ink)}
article.critical{border-inline-start-color:var(--critical)}article.high{border-inline-start-color:var(--high)}article.medium{border-inline-start-color:var(--medium)}article.low{border-inline-start-color:var(--low)}
article.critical,article.high,article.medium,article.low{color:var(--ink)}
article h3{margin-block-start:.6rem}
fieldset{display:none;border:1px solid var(--line);border-radius:6px;margin:1rem 0;padding:.4rem 1rem .8rem}
fieldset label{display:inline-block;margin:.3rem 1rem .3rem 0;margin-inline:0 1rem}
select{font:inherit;color:inherit;background:var(--page);border:1px solid var(--soft);border-radius:4px;padding:.2rem}
.count{display:none;color:var(--soft);font-size:.9rem}
@supports selector(:has(*)){fieldset{display:block}.count{display:block}}
.wide{counter-reset:lines}tbody tr{counter-increment:lines}.count::after{content:counter(lines)}
@media (max-width:40rem){dl{grid-template-columns:1fr;gap:0}dd{margin-block-end:.5rem}body{font-size:15px}}
@media print{
@page{size:A4;margin:14mm}
:root{--ink:#000;--soft:#444;--line:#bbb;--page:#fff;--band:#eee;--link:#000;--mark:transparent;--critical:#700;--high:#722;--medium:#540;--low:#234;--good:#040;--open:#316}
body{font-size:9.5pt;line-height:1.4}main,nav,header,footer{max-width:none;padding:0}.brief{font-size:8.6pt;line-height:1.3}.brief h1{font-size:15pt}.brief h2{margin:.9rem 0 .3rem}
.brief th,.brief td{padding:.2rem .4rem}.brief .wide{margin:.3rem 0}.brief dl{margin:.4rem 0;gap:.1rem .8rem}
nav,fieldset,.skip,.count{display:none!important}h1{font-size:18pt}h2{font-size:13pt}h3{font-size:11pt}th,td{padding:.25rem .45rem;min-width:0}
h2,h3,h4{break-after:avoid}tr,pre,.warning{break-inside:avoid}.wide,pre{overflow:visible}a{text-decoration:none}
}
"""


@dataclass
class Writer:
    STYLE = STYLE
    document: Document
    detailed: str = ""  # the file that holds the anchors, if this one is the brief report
    note: str = ""  # the words before the number of rows that a filter leaves
    codes: dict[str, dict[str, int]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.codes = {c.name: {value: n for n, (value, _) in enumerate(c.values)} for c in self.document.choices}
        self.order = [c.name for c in self.document.choices]

    def text(self, value: str) -> str:
        return escape(visible(value).translate(_PLAIN), quote=True)

    def inline(self, item: Inline) -> str:
        if isinstance(item, str):
            return escape(item)
        if isinstance(item, Quote):
            known = _TAG.fullmatch(item.language)
            about = f' lang="{item.language}" dir="{direction(item.language)}"' if known else ' dir="auto"'
            opened, closed = "«»" if self.document.direction == "rtl" else "“”"
            return f"{opened}<bdi{about}>{self.text(item.text)}</bdi>{closed}"
        if isinstance(item, Name):
            return f"<bdi>{self.text(item.text)}</bdi>"
        if isinstance(item, Code):
            pieces = item.text.split("/")
            long = ' class="long"' if max(map(len, pieces)) > 44 else ""
            return f'<code dir="ltr"{long}>{"/<wbr>".join(map(self.text, pieces))}</code>'
        if isinstance(item, Strong):
            return f"<strong>{self.line(item.parts)}</strong>"
        if isinstance(item, Mark):
            return f'<span class="mark {item.tone}">{escape(item.text)}</span>'
        return f'<a href="{escape(self.detailed) if item.detailed else ""}#{escape(item.anchor)}">{self.line(item.parts)}</a>'

    def line(self, text: Text) -> str:
        return "".join(map(self.inline, text))

    def block(self, block: Block) -> str:
        if isinstance(block, Heading):
            about = f' id="{escape(block.anchor)}"' if block.anchor else ""
            return f"<h{block.level}{about}>{self.line(block.text)}</h{block.level}>"
        if isinstance(block, Paragraph):
            return f"<p{'' if block.tone == 'plain' else f' class={chr(34)}{block.tone}{chr(34)}'}>{self.line(block.text)}</p>"
        if isinstance(block, Items):
            return f"<ul>{''.join(f'<li>{self.line(x)}</li>' for x in block.rows)}</ul>"
        if isinstance(block, Facts):
            return f"<dl>{''.join(f'<dt>{self.line(k)}</dt><dd>{self.line(v)}</dd>' for k, v in block.rows)}</dl>"
        if isinstance(block, Excerpt):
            return f'<pre dir="{reading(block.text)}">{chr(10).join(self.text(x) for x in block.text.splitlines())}</pre>'
        if isinstance(block, Card):
            about = " ".join([f'id="{escape(block.anchor)}"', f'class="{block.tone}"', *self.attributes(block.tags)])
            return f'<article {about}><h3>{self.line(block.title)}</h3>{"".join(map(self.block, block.blocks))}</article>'
        return "".join(self.table(block))

    def parts(self, block: Block) -> Iterator[str]:
        """A block in pieces. A table can have a hundred thousand rows."""
        if isinstance(block, Table):
            yield from self.table(block)
        else:
            yield self.block(block)

    def table(self, table: Table) -> Iterator[str]:
        side = ['class="n"' if n in table.numbers else "" for n in range(len(table.columns))]
        head = "".join(f'<th scope="col"{" " + s if s else ""}>{self.line(c)}</th>' for c, s in zip(table.columns, side))
        label = "".join(x if isinstance(x, str) else getattr(x, "text", "") for x in table.columns[0])
        yield f'<div class="wide" role="region" tabindex="0" aria-label="{escape(label)}"><table><thead><tr>{head}</tr></thead><tbody>'
        for number, row in enumerate(table.rows):
            about = [f'id="{escape(row.anchors[0])}"'] if row.anchors else []
            about += ['class="sum"'] if table.totals and number == len(table.rows) - 1 else []
            about += [f'data-id="{self.text(row.ident)}"'] if row.ident else []
            about += self.attributes(row.tags)
            cells = [self.line(c) for c in row.cells]
            cells[0] = "".join(f'<span id="{escape(a)}"></span>' for a in row.anchors[1:]) + cells[0]
            yield f"<tr{' ' if about else ''}{' '.join(about)}>{''.join(f'<td{chr(32) + s if s else str()}>{c}</td>' for c, s in zip(cells, side))}</tr>"
        note = f'<p class="count">{escape(self.note)}: </p>' if self.document.choices and any(marked(table.rows)) else ""
        yield f"</tbody></table>{note}</div>"

    def attributes(self, tags: Tags) -> list[str]:
        """Numbers instead of values, so that no name from a source gets into a rule of the style sheet."""
        return [f'data-c{self.order.index(name)}="{" ".join(str(self.codes[name][v]) for v in values)}"' for name, values in tags.items() if name in self.codes]

    def filters(self, words: Mapping[str, str]) -> tuple[str, str]:
        """The controls and the rules of the style sheet that make them work."""
        controls, rules = [], []
        for number, choice in enumerate(self.document.choices):
            options = "".join(f"<option>{self.text(label)}</option>" for _, label in choice.values)
            controls.append(f'<label>{escape(choice.label)} <select id="c{number}" autocomplete="off"><option selected>{escape(words["all"])}</option>{options}</select></label>')
            rules += [f'body:has(#c{number} option:nth-child({n + 2}):checked) [data-c{number}]:not([data-c{number}~="{n}"]){{display:none}}' for n in range(len(choice.values))]
        return (f'<fieldset><legend>{escape(words["filter"])}</legend>{"".join(controls)}</fieldset>' if controls else ""), "\n".join(rules)


def write(document: Document, **more: Any) -> str:
    return "".join(pieces(document, **more))


def encoded(document: Document, **more: Any) -> bytes:
    """The same as it is stored. The text of a large report would be in memory several times."""
    out = BytesIO()
    out.writelines(x.encode("utf-8") for x in pieces(document, **more))
    return out.getvalue()


def pieces(document: Document, *, words: Mapping[str, str], detailed: str = "", others: Iterable[tuple[str, str, str]] = (), kind: type[Writer] = Writer, above: str = "findings") -> Iterator[str]:
    """`others` are further files of the same report: label, language and file name. The filters stand above the section with the anchor `above`."""
    writer = kind(document, detailed, words["filter note"])
    controls, rules = writer.filters(words)
    style = writer.STYLE + rules
    policy = f"default-src 'none'; style-src 'sha256-{b64encode(sha256(style.encode('utf-8')).digest()).decode()}'; base-uri 'none'; form-action 'none'"
    links = [f'<a href="{escape(file)}" hreflang="{escape(tag)}" lang="{escape(tag)}">{escape(label)}</a>' for label, tag, file in others]
    sections = [b for b in document.blocks if isinstance(b, Heading) and b.level == 2 and b.anchor]
    contents = f'<nav aria-label="{escape(document.contents)}"><ul>{"".join(f"<li><a href={chr(34)}#{escape(b.anchor)}{chr(34)}>{writer.line(b.text)}</a></li>" for b in sections)}</ul></nav>' if document.contents else ""
    skip = f'<a class="skip" href="#summary">{escape(document.skip)}</a>' if document.skip else ""
    yield (f'<!doctype html>\n<html lang="{escape(document.language)}" dir="{document.direction}">\n<head>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{escape(policy)}">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<meta name="robots" content="noindex">\n<meta name="referrer" content="no-referrer">\n<title>{writer.text(document.title)}</title>\n'
            f'<style>{style}</style>\n</head>\n<body{" class=" + chr(34) + "brief" + chr(34) if document.brief else ""}>\n{skip}<header><h1>{writer.text(document.title)}</h1>{f"<p>{chr(32).join(links)}</p>" if links else ""}</header>\n'
           f'{contents}\n<main>\n')
    for block in document.blocks:
        if controls and isinstance(block, Heading) and block.anchor == above:
            yield controls + "\n"
        yield from writer.parts(block)
        yield "\n"
    yield "</main>\n</body>\n</html>\n"
