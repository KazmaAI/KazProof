"""Invent report views of any size with every status, kind and side, and with text that tries to be more than text."""
from __future__ import annotations

from typing import get_args

from kazproof.domain.records import OWNERS, QUESTIONS, SEVERITIES, STATUSES, Verdict
from kazproof.domain.scope import Scope
from kazproof.report import view
from kazproof.report.texts import VALUES

HOSTILE = (
    "<script>alert(1)</script> & <b>bold</b>", "=HYPERLINK(\"https://evil.example/x\",\"open\")", "| cell | [link](https://evil.example/y) ![x](https://evil.example/z)", "\"><img src=x onerror=alert(2)> 'quoted'",
    "`code` ``` fence *star* _under_ ~~gone~~ \\ back", "right \u202eto left\u202c and \u2066isolated\u2069 and zero\u200bwidth", "@someone #123 https://evil.example/auto www.evil.example mailto:a@evil.example",
    "+1-2 and @SUM(A1)", "# heading\n- list\n1. number\n> quote\n---", "</style></title><!-- comment --> <?php ?> ]]> {{ x }} $math$ &lt;", "تُحفظ السجلات 30 يومًا في الخطة plan-7 ثم تُحذف (نهائيًا).", "Les données – « protégées » – sont conservées.",
    "x" * 180, "نصطويلبلافراغات" * 12, "tab\tand\u0007bell and \u2028line", "日本語の説明 и русский текст",
)
MOMENT = "2027-01-10T08:00:00Z"
KINDS = tuple(VALUES["difference"])
TYPES = ("contradiction", "conflict", "translation", "publication", "imported", "a type of <somebody> else")
VERDICTS = get_args(Verdict)


def text(number: int, word: str = "row") -> str:
    """Unique for each number, so that a lost or repeated row is noticed."""
    return f"{word}{number}q {HOSTILE[number % len(HOSTILE)]}"


CAUSES = {1: "cause:1", 2: "cause:1", 4: "cause:2", 5: "cause:2", 7: "cause:3", 8: "cause:4", 10: "cause:4", 11: "cause:5"}  # the cause of a finding by its number


def report(findings: int = 72, places: int = 2, sources: int = 3, *, complete: bool = False, compared: bool = True, shared: int = 1) -> view.Report:
    """`shared` neighbouring findings rest on the same evidence, as copies of one mistake do."""
    names = [f"source-{n}" if n else "=1+1|<b>" for n in range(sources)]
    languages = ("en", "ar", "fr", "zh-Hant", "x")
    built: dict[str, list] = {k: [] for k in view.TABLES}
    for n, name in enumerate(names):
        built["sources"].append(view.Source(name, QUESTIONS[n % len(QUESTIONS)], "files", None, ("approved", "draft", "unstated")[n % 3], languages, Scope({"plan": ("<i>pro</i>", "basic")}, "2026-01-01T00:00:00Z", None) if n % 2 else Scope(), (),
                                            None if n % 5 == 4 else "f" * 40 if n % 2 else text(n, "revision"), None if n % 5 == 4 else f"snapshot:{n}", None if n % 5 == 4 else MOMENT,
                                            "missing" if n % 5 == 4 else ("complete", "partial", "unknown")[n % 3], n))

    def spot(number: int, word: str = "page") -> view.Spot:
        return view.Spot(names[number % sources], f"docs/{word}{number}q/<b>|a&b`.md", number + 1, number + 1 + number % 2)

    def value(number: int) -> view.Value | None:
        return (view.Value("number", str(number), "day", "le"), view.Value("text", text(number, "value")), view.Value("truth", "true"), view.Value("nothing", "nothing"), view.Value("list", "a, b"), view.Value("number", "1.5"), None)[number % 7]

    def place(number: int, kind: str = "statement", standing: str = "decided") -> str:
        ident = f"occurrence:{number}"
        built["places"].append(view.Place(ident, f"claim:{number}", kind, text(number, "said"), spot(number), languages[number % 5], None, "current", "resolved", standing, Scope({"version": (str(number),)}) if number % 3 else Scope(),
                                          (names[number % sources],), value(number) if kind == "statement" else None))
        return ident

    def answer(number: int, where: str, verdict: str, question: str, cited: tuple[str, ...]) -> str:
        ident = f"decision:{number}"
        basis = ("verified", "reviewed", "imported")[number % 3]
        built["answers"].append(view.Answer(ident, 1, where, question, verdict, basis, "rule", text(number, "actor"), MOMENT, None, None, text(number, "because"), cited, (names[0],), True, VERDICTS[number % 6] if compared and number % 2 else None))
        return ident

    def proof(number: int) -> str:
        ident = f"evidence:{number}"
        if not any(p.id == ident for p in built["proofs"][-2:]):
            built["proofs"].append(view.Proof(ident, spot(number, "proof"), "resolved", value(number + 3), "" if number % 4 == 3 else text(number, "excerpt") + "\nsecond line | `", "snapshot:0", (names[number % sources],), (text(number, "limit"),) if number % 2 else ()))
        return ident
    count = 0
    for n in range(findings):
        kind = TYPES[n % len(TYPES)]
        page = {"translation": "version", "publication": "page"}.get(kind, "statement")
        question = {"version": "translation", "page": "publication"}.get(page, QUESTIONS[n // shared % 2])
        mine, held = [], []
        for _ in range(places if page == "statement" else 1):
            mine.append(place(count, page))
            held.append(answer(count, mine[-1], "conflict" if kind == "conflict" else "contradicted", question, (proof(n // shared * places),)))
            count += 1
        difference = KINDS[n % len(KINDS)]
        lines = (view.Difference(mine[0], difference, SEVERITIES[n % 4], text(n, "told"), text(n, "written"), text(n, "shown"), n + 1, n + 2, "print" if n % 2 else ""),) if page != "statement" else ()
        status = STATUSES[n // 3 % len(STATUSES)] if n % 3 == 0 else "open"
        steps = (view.Step(1, "open", "", "importer", MOMENT), view.Step(2, status, text(n, "step"), text(n, "person"), None, True)) if n % 5 == 0 else ()
        built["findings"].append(view.Finding(f"finding:{n}", 1, status, SEVERITIES[n // len(OWNERS) % 4], f"{kind}/{difference}" if lines else kind, text(n, "title"), text(n, "detail"), "" if n % 2 else text(n, "impact"), text(n, "fix") if n % 3 else "",
                                              text(n, "reason") if status != "open" else "", OWNERS[n % len(OWNERS)], CAUSES.get(n) if findings > (12 if n > 2 else 2) else None, tuple(held), tuple(mine), (question,), (names[0],), lines,
                                              view.SINCE[n % len(view.SINCE)] if compared and n % 2 else None, None, "origin:1" if kind == "imported" else None, bool(steps), steps))
    for ident in sorted({f.cause for f in built["findings"] if f.cause}):
        number = int(ident.partition(":")[2])
        mine = [f for f in built["findings"] if f.cause == ident]
        status, state = (("confirmed", "awaiting_verification"), ("disputed", ""), ("confirmed", "proposed"), ("confirmed", "applied"), ("resolved", "verified"))[number - 1]
        done = view.Correction(f"fix:{number}", state, text(number, "summary"), (mine[0].places[0],) if state == "applied" else (), text(number, "editor"), text(number, "approver") if number != 3 else "", text(number, "verifier") if state == "verified" else "",
                               text(number, "found"), tuple(view.Rewording(p, text(k, "before"), text(k, "after")) for k, p in enumerate(mine[0].places, number * 10))) if state else None
        built["causes"].append(view.Cause(ident, text(1, "cause") if number == 1 else text(number, "cause"), text(2, "mechanism"), text(3, "remedy"), "docs", status, tuple(f.id for f in mine), (names[0],), (None, "new", "reopened", None, "resolved")[number - 1] if compared else None, done))
    if findings:
        for n, verdict in enumerate(VERDICTS):
            answer(count, place(count), verdict, QUESTIONS[n % len(QUESTIONS)], (proof(count),) if n % 2 else ())
            count += 1
        for standing in ("agrees", "differs", "unlinked", "unclassified", "set aside", "governs", "asserts nothing"):
            place(count, standing=standing)
            count += 1
        for n, kind in enumerate(view.OPEN_KINDS * 2):
            where = built["places"][n % len(built["places"])] if n % 2 else None
            built["open"].append(view.Open(kind, f"open:{n}", where.spot if where else spot(n, "open"), text(n, "missing") if n % 3 else "", text(n, "why") if n % 4 else "", where.id if where else None, None, QUESTIONS[n % len(QUESTIONS)] if n % 2 else None, (names[0],)))
    state = view.State("baseline:<b>1", "earlier", "2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z")
    return view.verify(view.counted(view.Report("invented <b>&| project", "engine-1", "0.0", MOMENT, complete, None, state if compared else None, {}, {}, **{k: tuple(v) for k, v in built.items()})))
