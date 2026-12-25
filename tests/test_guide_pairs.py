"""Every guide for users has an English and an Arabic page, and both say the same as far as a program can see: headings, lines, blocks of code, literal words, numbers and links.

Whether the Arabic reads well is for a person. After a change of an English page, its Arabic page needs the same change in the same line. `python tests/test_walkthrough.py --write` carries the output of commands into both."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

import release
from support import wording

GUIDES = [ROOT / "README.md", *sorted(p for p in (ROOT / "docs").glob("*.md") if p.name not in release.FOR_BUILDERS and not p.name.endswith(".ar.md"))]
FENCE = re.compile(r"(`{3,})(\w*)")
CODE = re.compile(r"(?<!`)`[^`\n]+`(?!`)")
LINK = re.compile(r"\]\(([^)\s]+)\)")
NUMBER = re.compile(r"\d+(?:[.,:-]\d+)*")
# The reader of the window writes these in their own language: the two sentences of the first check, words for an agent, and names of folders.
OWN_BLOCKS = {"WINDOW.md": "text"}
OWN_WORDS = {  # In one line: what stands in English only, and what in Arabic only.
    "README.md": [("`Use KazProof to check my documents.`", "`استخدم KazProof لفحص مستنداتي.`")],
    "WINDOW.md": [
        ("`Library check`", "`فحص المكتبة`"), ("`archive` `Old versions`", "`أرشيف` `نسخ قديمة`"), ("`ar` `Arabic` `page.ar.docx`", "`en` `English` `page.en.docx`"), ("", "`عربي`"),
        ("`Use KazProof to judge the project “Today”.`", "`استخدم KazProof لتقييم المشروع «Today».`")]}
LISTED = "COMMANDS.md"  # It is written by a tool, and `test_own_guides.py` holds its sentences. The program writes few literal words as code.


def arabic(page: Path) -> Path:
    return page.with_name(page.name.replace(".md", ".ar.md"))


def lines(text: str) -> list[tuple[str, str]]:
    """Each line with the kind of block that it stands in, or with nothing."""
    found, open_, kind = [], "", ""
    for line in text.splitlines():
        fence = FENCE.match(line)
        if open_:
            found.append((kind, line))
            if line.rstrip() == open_:
                open_ = ""
        elif fence:
            open_, kind = fence[1], fence[2] or "plain"
            found.append((kind, line))
        else:
            found.append(("", line))
    return found


def headings(text: str) -> list[tuple[int, str]]:
    return [(len(m[1]), m[2]) for kind, line in lines(text) if not kind and (m := re.match(r"(#+) (.+)", line))]


def aim(link: str, page: Path) -> str:
    """What a link leads to, said without a language: the other language of a page, and the number of the heading."""
    path, _, anchor = link.partition("#")
    if "://" in link:
        return link
    target = (page.parent / path).resolve() if path else page
    name = path or "."
    if name.endswith(".ar.png"):
        name = name.replace(".ar.png", ".png")
    elif page.name.endswith(".ar.md") and target.suffix == ".md":  # An Arabic page leads to Arabic pages, as the English one leads to English pages.
        other = target.with_name(target.name.replace(".ar.md", ".md")) if target.name.endswith(".ar.md") else arabic(target)
        if path and other.is_file():
            name = str(Path(path).with_name(other.name)).replace("\\", "/")
    if not anchor:
        return name
    known = [release.anchor(h) for _, h in headings(target.read_text(encoding="utf-8"))]
    return f"{name}#{known.index(anchor) if anchor in known else 'nowhere'}"


def differences(english: str, other: str, page: Path) -> Iterator[str]:
    """What stands in one language only. The first line that differs in its form ends the comparison, because all lines after it are moved."""
    one, two, own = lines(english), lines(other), OWN_WORDS.get(page.name, ())
    if [level for level, _ in headings(english)] != [level for level, _ in headings(other)]:
        yield "headings"
    if len(one) != len(two):
        yield f"lines: {len(one)} and {len(two)}"
    for number, ((kind, left), (far, right)) in enumerate(zip(one, two), 1):
        if kind != far:
            yield f"{number}: code"
            return
        if kind:
            if left != right and kind != OWN_BLOCKS.get(page.name):
                yield f"{number}: code"
            continue
        form = [(bool(x), re.match(r"(?:#+|[-|]|\d+\.) |", x)[0], len(re.findall(r"(?<!\\)\|", x))) for x in (left, right)]
        if form[0] != form[1]:
            yield f"{number}: form"
            return
        words = [Counter(CODE.findall(line)) for line in (left, right)]
        only = tuple(" ".join(x) for x in (words[0] - words[1], words[1] - words[0]))
        if any(only) and only not in own and page.name != LISTED:
            yield f"{number}: words in code"
        if Counter(aim(x, page) for x in LINK.findall(left)) != Counter(aim(x, arabic(page)) for x in LINK.findall(right)):
            yield f"{number}: links"
        plain = [Counter(NUMBER.findall(LINK.sub("", CODE.sub("", line)))) for line in (left, right)]
        if plain[0] != plain[1] and page.name != LISTED:
            yield f"{number}: numbers"


class PairTests(unittest.TestCase):
    def test_every_guide_has_both_languages(self):
        self.assertGreater(len(GUIDES), 20)
        self.assertEqual([p.name for p in GUIDES if not arabic(p).is_file()], [])
        known = {arabic(p) for p in GUIDES}
        self.assertEqual([p.name for p in [*ROOT.glob("*.ar.md"), *(ROOT / "docs").glob("*.ar.md")] if p not in known], [], "an Arabic page without an English one")

    def test_both_languages_say_the_same(self):
        for page in GUIDES:
            with self.subTest(page.name):
                self.assertEqual([*differences(page.read_text(encoding="utf-8"), arabic(page).read_text(encoding="utf-8"), page)], [])

    def test_each_page_leads_to_the_other_language(self):
        for page in GUIDES:
            for one, other in ((page, arabic(page)), (arabic(page), page)):
                with self.subTest(one.name):
                    top = one.read_text(encoding="utf-8").splitlines()[:6]
                    self.assertTrue(top[0].startswith("# "))
                    self.assertTrue(any(re.fullmatch(rf"\[[^]]+\]\({re.escape(other.name)}\)", x) for x in top), top)

    def test_pictures_are_those_of_the_language(self):
        for page in GUIDES:
            for link in LINK.findall(arabic(page).read_text(encoding="utf-8")):
                if link.endswith(".png") and not link.endswith(".ar.png"):
                    self.assertFalse((page.parent / link.replace(".png", ".ar.png")).is_file(), f"{arabic(page).name}: {link}")

    def test_what_is_different_is_noticed(self):
        page = ROOT / "docs/AUDIT.md"
        english = "# One\n\n## Two\n\nRead [this](TEAM.md) and [that](#two), 30 days, `--as`.\n\n| a | b |\n| --- | --- |\n\n```console\n$ kazproof next\n```\n"
        same = "# واحد\n\n## اثنان\n\nاقرأ [هذا](TEAM.ar.md) و[ذاك](#اثنان)، 30 يومًا، `--as`.\n\n| أ | ب |\n| --- | --- |\n\n```console\n$ kazproof next\n```\n"
        self.assertNotEqual((ROOT / "docs/AUDIT.ar.md").read_text(encoding="utf-8"), same)
        found = lambda text: [*differences(english, text, page)]
        self.assertEqual(found(same.replace("](#اثنان)", "](TEAM.ar.md)")), ["5: links"])
        for old, new, told in (
                ("## اثنان", "### اثنان", "headings"), ("```\n", "```\n\nأكثر\n", "lines: 12 and 14"), ("$ kazproof next", "$ kazproof audit", "11: code"), ("```console", "```text", "10: code"),
                ("| أ | ب |", "| أ |", "7: form"), ("`--as`", "`--for`", "5: words in code"), ("30 يومًا", "31 يومًا", "5: numbers"), ("30 يومًا", "أيام", "5: numbers"),
                ("TEAM.ar.md", "TEAM.md", "5: links"), ("TEAM.ar.md", "JUDGE.ar.md", "5: links")):
            with self.subTest(new):
                changed = found(same.replace(old, new) if old != "```\n" else same + "\nأكثر\n")
                self.assertIn(told, changed)
                self.assertNotIn(told, found(same))

    def test_a_link_to_another_heading_is_noticed(self):
        team = ROOT / "docs/TEAM.md"
        first, second = ([release.anchor(h) for _, h in headings(p.read_text(encoding="utf-8"))][1:3] for p in (team, arabic(team)))
        page = ROOT / "docs/AUDIT.md"
        said = f"[x](TEAM.md#{first[0]})"
        self.assertEqual([*differences(said, f"[x](TEAM.ar.md#{second[0]})", page)], [])
        for wrong in (second[1], first[0], "nowhere"):
            self.assertEqual([*differences(said, f"[x](TEAM.ar.md#{wrong})", page)], ["1: links"], wrong)

    def test_the_words_of_the_arabic_pages(self):
        """The rules for the words of the window hold here too: one word for one idea, the usual spelling, and no promise that something is right."""
        for page in GUIDES:
            english = page.read_text(encoding="utf-8").splitlines()
            for number, (kind, line) in enumerate(lines(arabic(page).read_text(encoding="utf-8")), 1):
                said = re.sub(r"\*\*", "", LINK.sub("", CODE.sub("§", line)))
                if not kind:
                    with self.subTest(f"{arabic(page).name}:{number}"):
                        self.assertEqual([x for rule in (wording.avoided, wording.spelling, wording.promise) for x in rule("", "", said) if not ("مقطع" in x and "paragraph" in english[number - 1].lower())], [])
                        self.assertNotRegex(said, "[\u0621-\u064a] ?[,;?]|[\u0660-\u0669]|(?<!\\S)و\\s")


if __name__ == "__main__":
    unittest.main()
