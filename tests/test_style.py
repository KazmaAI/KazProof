"""Text that style sheets hide, by width, print and setting."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kazproof.extract.css import hidden, read_sheet, screens
from kazproof.extract.html import Page


def seen(styles: str, body: str, medium: str = "") -> dict[str, str]:
    """What is hidden, as text of the element and condition."""
    page = Page(f"<html><body>{body}</body></html>")
    found = {}
    for item in hidden(page, [read_sheet(styles, "a.css", medium)]):
        text = page.source[item.start:item.end]
        name = text[text.index(">") + 1:text.rindex("<")]
        found[name] = "on demand" if item.on_demand else "always" if item.always else screens(item.widths) or item.other or f"unsure {item.unsure}"
    return found


class HiddenTests(unittest.TestCase):
    def check(self, styles: str, body: str, wanted: dict[str, str], medium: str = "") -> None:
        with self.subTest(styles=styles):
            self.assertEqual(seen(styles, body, medium), wanted)

    def test_widths(self):
        body = "<p class=a>one</p><p>two</p>"
        self.check(".a{color:red}", body, {})
        self.check(".a{display:none}", body, {"one": "always"})
        self.check("@media (max-width: 600px){.a{display:none}}", body, {"one": "on screens up to 600 px"})
        self.check("@media screen and (min-width: 37.5em) and (max-width: 900px){.a{display:none}}", body, {"one": "on screens from 600 to 900 px"})
        self.check("@media (400px <= width < 700px){.a{display:none}}", body, {"one": "on screens from 400 to 699 px"})
        self.check("@media (width >= 700px){.a{display:none}}", body, {"one": "on screens from 700 px"})
        self.check(".a{display:none} @media (min-width:768px){.a{display:block}}", body, {"one": "on screens up to 767 px"})
        self.check(".a{display:none} @media (min-width:0){.a{display:block}}", body, {})
        self.check("@media (max-width: 600px), (min-width: 1200px){.a{visibility:hidden}}", body, {"one": "on screens up to 600 px and on screens from 1200 px"})
        self.check(".a{display:none}", body, {"one": "on screens up to 500 px"}, medium="(max-width:500px)")

    def test_print_and_settings(self):
        body = "<p class=a>one</p>"
        self.check("@media print{.a{display:none}}", body, {"one": "in print"})
        self.check("@media not print{.a{display:none}}", body, {"one": "always"})
        self.check(".a{display:none} @media print{.a{display:block}}", body, {"one": "always"})
        self.check("@media (prefers-color-scheme: dark){.a{display:none}}", body, {"one": "when prefers-color-scheme: dark"})
        self.check(".a{display:none}", body, {}, medium="print and (max-width: 0) and (min-width: 1px)")

    def test_which_rule_wins(self):
        body = '<div id=x><p class="a b">one</p></div>'
        self.check(".a{display:none} .b{display:block}", body, {})
        self.check(".b{display:block} .a{display:none}", body, {"one": "always"})
        self.check("#x .a{display:none} .b{display:block}", body, {"one": "always"})
        self.check(".a{display:none!important} #x .b{display:block}", body, {"one": "always"})
        self.check(".a{display:none}", '<p class=a style="display:block">one</p>', {})
        self.check(".a{display:none!important}", '<p class=a style="display:block">one</p>', {"one": "always"})
        self.check(".a{display:none!important}", '<p class=a style="display:block!important">one</p>', {})

    def test_selectors(self):
        body = '<ul class=l><li>1</li><li data-k="v w">2</li><li class=c>3</li></ul><p class="md:hidden">4</p>'
        for selector, wanted in {".l > li:first-child": "1", "li + li.c": "3", "li ~ .c": "3", '[data-k~="w"]': "2", "[data-k^=v]": "2", ".l li:last-child": "3", "ul li:not(.c):not([data-k])": "1",
                                 ":is(.x, .c)": "3", r".md\:hidden": "4", "p:where(.md\\:hidden)": "4", "html body p": "4"}.items():
            self.check(f"{selector}{{display:none}}", body, {wanted: "always"})
        self.check("li + li.c{display:none}", '<ul><li class=c>1</li><li>2</li><li>3</li><li class=c>4</li></ul>', {"4": "always"})
        self.check(".x + p{display:none}", "<i class=x>0</i><p>1</p><p>2</p>", {"1": "always"})
        for selector in (".l > p", "li + p", "[data-k=v]", "ul:first-child > .x", "p li"):
            self.check(f"{selector}{{display:none}}", body, {})

    def test_what_needs_a_reader_is_a_doubt(self):
        self.check("li:nth-child(2){display:none}", "<ul><li>1</li></ul>", {"1": "unsure :nth-child(2)"})
        self.check("p:hover{display:none} p::after{display:none}", "<p>1</p>", {})
        self.check("div:has(p){display:none}", "<div>1</div>", {"1": "unsure :has(p)"})
        self.check("p:nth-child(2){display:block} p{display:none}", "<p>1</p>", {"1": "always"})
        self.check("p{display:none} p:nth-child(2){display:block}", "<p>1</p>", {"1": "always"})

    def test_rules_in_rules(self):
        body = "<div class=a>x<p class=b>1</p></div><p class=b>2</p>"
        self.check(".a { color: red; .b { display: none; } }", body, {"1": "always"})
        self.check(".a { & > .b { display: none } }", body, {"1": "always"})
        self.check(".b { .a & { display: none } }", body, {"1": "always"})
        self.check(".a { @media (max-width: 500px) { .b { display: none } } }", body, {"1": "on screens up to 500 px"})
        self.check("p { @media (max-width: 500px) { display: none } }", "<p>1</p>", {"1": "on screens up to 500 px"})
        self.check(".b { display: none; &:hover { display: block } }", "<p class=b>1</p>", {"1": "always"})

    def test_parts_that_open_on_demand(self):
        body = "<button aria-controls=t>o</button><div id=t class=p>1</div><div role=tabpanel class=p>2</div><div class=p>3</div>"
        self.check(".p{display:none}", body, {"1": "on demand", "2": "on demand", "3": "always"})

    def test_text_that_only_looks_like_a_rule(self):
        self.check('/* .a{display:none} */ .b::before{content:"}.a{display:none}"} @font-face{src:url(x)}', "<p class=a>1</p>", {})
        self.check("@import url(other.css);\n.a{display:none}", "<p class=a>1</p>", {"1": "always"})
        self.assertEqual(read_sheet('@import "x.css"; @import url(y.css) print;', "a.css").imports, ["x.css", "y.css"])

    def test_place_of_a_rule(self):
        sheet = read_sheet("/* one\ntwo */\n@media print {\n  .a,\n  .b { display: none }\n}\n", "a.css", first=10)
        self.assertEqual([(x.origin, x.selector) for x in sheet.rules], [("a.css:13", ".a"), ("a.css:13", ".b")])

    def test_broken_sheets_end(self):
        for text in (".a{display:none", "}}}.a{display:none}", "@media", "@media (", ".a{", "/*", '"', ".a{display:none;;}{}", "@media print{.a{display:none", "@{.a{display:none}}", "@ media{}"):
            with self.subTest(text=text):
                seen(text, "<p class=a>1</p>")


if __name__ == "__main__":
    unittest.main()
