"""An invented collection of any size with known truth: internal rules, help pages in two languages, settings and recorded claims. The same numbers always give the same bytes."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import cached_property
import json
from pathlib import Path
import random

RULES = 6  # sentences in one document or page
FAN_OUT = 25  # claims that rest on one setting
FOLDER = 200  # files in one folder

# English and Arabic words for the same things. Each sentence is made of one of each, so every subject occurs once.
THINGS = tuple(zip(
    "invoices parcels keys passports tickets drawings samples letters contracts photos maps badges lockers trailers bicycles tools uniforms recordings medals seeds "
    "coins fabrics lanterns paintings instruments tables chairs tents ropes barrels bottles baskets books helmets gloves boots cameras radios engines wheels "
    "windows doors carpets mirrors clocks vases statues masks puppets toys kites boats anchors nets saddles bells drums flutes violins candles".split(),
    "الفواتير الطرود المفاتيح الجوازات التذاكر الرسوم العينات الرسائل العقود الصور الخرائط الشارات الخزائن المقطورات الدراجات الأدوات الأزياء التسجيلات الميداليات البذور "
    "العملات الأقمشة الفوانيس اللوحات الآلات الطاولات الكراسي الخيام الحبال البراميل القوارير السلال الكتب الخوذات القفازات الأحذية الكاميرات المذياعات المحركات العجلات "
    "النوافذ الأبواب السجادات المرايا الساعات المزهريات التماثيل الأقنعة الدمى الألعاب الطائرات القوارب المراسي الشباك السروج الأجراس الطبول المزامير الكمنجات الشموع".split(), strict=True))
KINDS = tuple(zip("northern southern eastern western old new small large upper lower inner outer green red blue white quiet central royal public".split(),
                  "الشمالي الجنوبي الشرقي الغربي القديم الجديد الصغير الكبير العلوي السفلي الداخلي الخارجي الأخضر الأحمر الأزرق الأبيض الهادئ المركزي الملكي العام".split(), strict=True))
PLACES = tuple(zip("warehouse depot museum harbour library station theatre market workshop garden hospital school castle bridge tower mill stadium hotel airport quarry "
                   "bakery brewery chapel cinema courtyard dockyard factory farm gallery greenhouse kiosk laboratory lighthouse monastery observatory pavilion shipyard studio temple vineyard".split(),
                   "المستودع المخزن المتحف الميناء المكتب الموقف المسرح السوق المعمل البستان المستشفى المعهد الحصن الجسر البرج المطحن الملعب الفندق المطار المحجر "
                   "المخبز المصنع المعبد المعرض الفناء الحوض المشغل الحقل الرواق المشتل الكشك المختبر المنار الدير المرصد الجناح المرفأ الاستوديو الهيكل الكرم".split(), strict=True))
SAYS = (("{thing} of the {kind} {place} are kept for {n} days", "تُحفظ {thing} في {place} {kind} لمدة {n} يومًا"),
        ("{thing} of the {kind} {place} can be returned within {n} days", "يمكن إرجاع {thing} في {place} {kind} خلال {n} يومًا"),
        ("The {kind} {place} accepts at most {n} {thing} per month", "يقبل {place} {kind} {n} من {thing} كحد أقصى في الشهر"),
        ("{thing} of the {kind} {place} are inspected every {n} weeks", "تُفحص {thing} في {place} {kind} كل {n} أسابيع"),
        ("Repairs of {thing} in the {kind} {place} cost {n} EUR", "تبلغ كلفة إصلاح {thing} في {place} {kind} {n} يورو"),
        ("{thing} of the {kind} {place} must weigh less than {n} kilograms", "يجب أن يقل وزن {thing} في {place} {kind} عن {n} كيلوغرامًا"),
        ("Lost {thing} of the {kind} {place} are replaced within {n} hours", "تُستبدل {thing} المفقودة في {place} {kind} خلال {n} ساعة"),
        ("{thing} of the {kind} {place} are insured for {n} months", "تكون {thing} في {place} {kind} مؤمّنة لمدة {n} شهرًا"))
REWORDED = ("We keep {thing} of the {kind} {place} for {n} days", "You have {n} days to return {thing} of the {kind} {place}", "Every month at most {n} {thing} are accepted by the {kind} {place}",
            "Every {n} weeks we inspect {thing} of the {kind} {place}", "We repair {thing} in the {kind} {place} for {n} EUR", "The weight of {thing} of the {kind} {place} must be less than {n} kilograms",
            "Within {n} hours we replace lost {thing} of the {kind} {place}", "Our insurance for {thing} of the {kind} {place} lasts {n} months")  # as a help page says the same
BORROW = "Each member of the {kind} {place} can borrow up to {n} {thing}"  # A setting of the product decides about these sentences.
SUBJECTS = len(THINGS) * len(KINDS) * len(PLACES) * len(SAYS)


@dataclass(frozen=True)
class Library:
    """`wrong` is the share of sentences on help pages with another number than the rule, `loose` that of sentences that no rule covers, and `free` that of sentences with other words than the rule."""

    internal: int
    published: int
    seed: int = 1
    wrong: float = 0.05
    loose: float = 0.05
    free: float = 0.3
    twice: float = 0.01  # share of the documents whose last sentence repeats a rule of another one with another number
    terms: bool = False  # the project lists its own words in both languages
    spread: bool = False  # subjects from everywhere, so that few sentences resemble each other. Otherwise most things have a rule in most places.
    edits: frozenset[int] = frozenset()  # rules that got another number since then
    raised: frozenset[int] = frozenset()  # settings that got another value since then
    gone: frozenset[int] = frozenset()  # documents that no longer exist
    moved: frozenset[int] = frozenset()  # pages in another folder

    def __post_init__(self) -> None:
        if self.internal * RULES + self.published * RULES > SUBJECTS or self.published > self.internal:
            raise ValueError(f"at most {SUBJECTS:,} different sentences exist, and every page needs a document")

    @cached_property
    def _subjects(self) -> list[int]:
        """A subject for each rule, and then one for each place of a page in case that no rule covers it."""
        needed = (self.internal + self.published) * RULES
        return random.Random(f"{self.seed} subjects").sample(range(SUBJECTS if self.spread else min(SUBJECTS, needed * 5 // 4)), needed)

    def number(self, rule: int) -> int:
        """The number that a rule states. An edit changes it."""
        return 10 + random.Random(f"{self.seed} {rule}").randrange(80) + (100 if rule in self.edits else 0)

    def sentence(self, rule: int, number: int, language: int = 0, free: bool = False) -> str:
        at, say = divmod(self._subjects[rule], len(SAYS))
        at, thing = divmod(at, len(THINGS))
        place, kind = divmod(at, len(KINDS))
        said = (REWORDED[say] if free and not language else SAYS[say][language]).format(thing=THINGS[thing][language], kind=KINDS[kind][language], place=PLACES[place][language], n=number)
        return f"{said[0].upper()}{said[1:]}."

    @cached_property
    def echoes(self) -> dict[int, int]:
        """Documents that contradict another one, with the rule that they repeat."""
        chance = random.Random(f"{self.seed} echoes")
        return {n: chance.randrange(self.internal // 2) * RULES for n in sorted(chance.sample(range(self.internal // 2, self.internal), round(self.internal * self.twice)))}

    def document(self, number: int) -> str:
        rules = [self.sentence(x, self.number(x)) for x in range(number * RULES, number * RULES + RULES)]
        if (rule := self.echoes.get(number)) is not None:
            rules.append(self.sentence(rule, self.number(rule) + 300))
        return f"# Rules {number}\n\n" + "\n\n".join(rules) + "\n"

    @cached_property
    def pages(self) -> tuple[tuple[tuple[int, int, str], ...], ...]:
        """For each page its sentences as rule, number and what is true about them: `same`, `conflict` or `none`. A page follows one internal document. Its numbers are those from before the edits."""
        chance, before = random.Random(f"{self.seed} pages"), replace(self, edits=frozenset())
        found = []
        for page, source in enumerate(sorted(chance.sample(range(self.internal), self.published))):
            rows = []
            for place in range(RULES):
                rule, dice = source * RULES + place, chance.random()
                if dice < self.loose:
                    alone = self.internal * RULES + page * RULES + place
                    rows.append((alone, self.number(alone), "none"))
                else:
                    number = before.number(rule) + (200 if dice < self.loose + self.wrong else 0)
                    rows.append((rule, number, "none" if source in self.gone else "same" if number == self.number(rule) else "conflict"))
            found.append(tuple(rows))
        return tuple(found)

    def page(self, number: int, language: int = 0) -> str:
        rules = [self.sentence(rule, n, language, self.reworded(rule)) for rule, n, _ in self.pages[number]]
        return f"# {('Help', 'المساعدة')[language]} {number}\n\n" + "\n\n".join([*rules, *(() if language else (self.loan(number)[0],))]) + "\n"

    def loan(self, number: int) -> tuple[str, int, bool]:
        """The sentence of a page about a setting, the value it states, and whether that is right."""
        chance, at = random.Random(f"{self.seed} loan {number}"), number * 7 % (SUBJECTS // len(SAYS))
        at, thing = divmod(at, len(THINGS))
        place, kind = divmod(at, len(KINDS))
        told = 30 + number // FAN_OUT % 7 + (5 if chance.random() < self.wrong else 0)
        return BORROW.format(thing=THINGS[thing][0], kind=KINDS[kind][0], place=PLACES[place][0], n=told) + ".", told, told == self.settings[f"limit_{number // FAN_OUT}"]

    def reworded(self, rule: int) -> bool:
        return random.Random(f"{self.seed} {rule} words").random() < self.free

    @property
    def settings(self) -> dict[str, int]:
        """One setting decides about the claims of many pages."""
        return {f"limit_{x}": 30 + x % 7 + (1 if x in self.raised else 0) for x in range((self.published - 1) // FAN_OUT + 1)}

    @property
    def claims(self) -> str:
        """The sentences about settings, recorded by hand."""
        parts = ["schema = 1"]
        parts += [f'[[selectors]]\nid = "{name}"\nsource = "product"\npath = "settings.json"\nkey = "{name}"' for name in self.settings]
        for n in range(self.published):
            text, told, _ = self.loan(n)
            name = f"limit_{n // FAN_OUT}"
            parts.append(f'[[claims]]\nid = "loan-{n}"\ntext = "{text}"\nsubject = "loans.{name}"\noperator = "eq"\nvalue = {told}\nquestion = "behavior"\nevidence = ["{name}"]\n\n'
                         f'[[claims.occurrences]]\nsource = "help"\npath = "{self.place(n)}"')
        return "\n\n".join(parts) + "\n"

    @property
    def glossary(self) -> str:
        """Every noun and adjective of the collection, as somebody would list the words of an organization."""
        rows = [(f"{name}.{en}", (en, en.removesuffix("s")) if name == "thing" else (en,), ar) for name, table in (("thing", THINGS), ("kind", KINDS), ("place", PLACES)) for en, ar in table]
        return "".join(f'\n[[terms]]\nid = "{ident}"\nnames = {{ en = {json.dumps(names)}, ar = ["{ar}"] }}\n' for ident, names, ar in rows)

    def place(self, page: int, language: int = 0) -> str:
        """The path of a page below `help`. Every fifth page has an Arabic version, which never moves."""
        if language:
            return f"ar/{page // FOLDER:04}/page-{page:06}.md"
        return f"{'moved' if page in self.moved else format(page // FOLDER, '04')}/page-{page:06}.md"

    def files(self) -> Iterator[tuple[str, str]]:
        for n in range(self.internal):
            if n not in self.gone:
                yield f"internal/{n // FOLDER:04}/rules-{n:06}.md", self.document(n)
        for n in range(self.published):
            yield f"help/{self.place(n)}", self.page(n)
            if n % 5 == 0:
                yield f"help/{self.place(n, 1)}", self.page(n, 1)
        yield "product/settings.json", json.dumps(self.settings, indent=1) + "\n"
        yield "project.toml", PROJECT + (self.glossary if self.terms else "")
        yield "claims.toml", self.claims

    def write(self, root: Path) -> int:
        """Write what is new or different and remove pages that are gone. Returns the number of files that changed."""
        written, known = 0, {p for name in ("internal", "help") for p in (root / name).rglob("*.md")}
        for name, text in self.files():
            path = root / name
            known.discard(path)
            data = text.encode("utf-8")
            if not path.exists() or path.read_bytes() != data:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                written += 1
        for path in known:
            path.unlink()
        return written + len(known)


PROJECT = '''schema = 1
project = "large-library"
languages = ["en", "ar"]
as_of = "2027-07-01T00:00:00Z"

[[sources]]
id = "product"
kind = "files"
root = "product"
role = "behavior"

[[sources]]
id = "internal"
kind = "files"
root = "internal"
role = "obligation"
approval = "approved"
readers = ["staff"]

[[sources]]
id = "help"
kind = "files"
root = "help"
role = "publication"
owner = "writers"
locales = { ar = ["ar/**"] }

[[rules]]
id = "rules"
question = "obligation"
within = "all"
authority = ["internal"]
targets = ["help"]
require_approval = true
'''
