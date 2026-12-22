"""English."""
from . import Language, register

_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}

EN = register(Language(
    tag="en",
    units={**{w: u for u, words in {
        "millisecond": "ms millisecond milliseconds msec", "second": "s sec secs second seconds", "minute": "min mins minute minutes",
        "hour": "h hr hrs hour hours", "day": "d day days", "week": "week weeks wk wks", "month": "month months mo", "year": "year years yr yrs",
        "byte": "b byte bytes", "kilobyte": "kb kilobyte kilobytes", "megabyte": "mb megabyte megabytes", "gigabyte": "gb gigabyte gigabytes",
        "terabyte": "tb terabyte terabytes", "kibibyte": "kib", "mebibyte": "mib", "gibibyte": "gib", "tebibyte": "tib",
        "percent": "percent pct", "user": "user users", "seat": "seat seats", "project": "project projects", "file": "file files",
        "request": "request requests", "page": "page pages", "test": "test tests", "time": "time times", "item": "item items",
        "character": "character characters", "row": "row rows", "copy": "copy copies", "device": "device devices", "member": "member members",
        "administrator": "administrator administrators admin admins", "attempt": "attempt attempts", "version": "",
        "USD": "dollar dollars usd", "EUR": "euro euros eur", "GBP": "pound pounds gbp", "SAR": "riyal riyals sar", "AED": "dirham dirhams aed",
    }.items() for w in words.split()}},
    numbers={"zero": 0, **_ONES, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
             "seventeen": 17, "eighteen": 18, "nineteen": 19, **_TENS,
             **{f"{t}-{o}": tv + ov for t, tv in _TENS.items() for o, ov in _ONES.items()}},
    scales={"hundred": 100, "thousand": 1000, "k": 1000, "million": 10**6, "m": 10**6, "billion": 10**9, "bn": 10**9},
    comparators=(("no more than", "le"), ("not more than", "le"), ("at most", "le"), ("up to", "le"), ("a maximum of", "le"), ("maximum", "le"),
                 ("within", "le"), ("no less than", "ge"), ("not less than", "ge"), ("no fewer than", "ge"), ("at least", "ge"),
                 ("a minimum of", "ge"), ("minimum", "ge"), ("or more", "ge"), ("or less", "le"), ("or fewer", "le"), ("more than", "gt"),
                 ("greater than", "gt"), ("over", "gt"), ("exceeds", "gt"), ("fewer than", "lt"), ("less than", "lt"), ("under", "lt"),
                 ("below", "lt"), ("about", "approx"), ("around", "approx"), ("approximately", "approx"), ("roughly", "approx"),
                 ("nearly", "approx"), ("almost", "approx")),
    postfix=frozenset({"or more", "or less", "or fewer", "at most", "at least", "maximum", "minimum"}),
    months={m: i for i, names in enumerate(("january jan", "february feb", "march mar", "april apr", "may", "june jun", "july jul",
                                            "august aug", "september sep sept", "october oct", "november nov", "december dec"), 1)
            for m in names.split()},
    modality=((r"\b(?:must|shall|may|can|should|will) not\b|\bcannot\b|\bcan't\b|\bmustn't\b|\bnever\b|\bprohibited\b|\bnot (?:allowed|permitted)\b|\bforbidden\b", "must_not"),
              (r"\b(?:must|shall|required to|have to|has to|need to|needs to|is required|are required|mandatory)\b", "must"),
              (r"\b(?:should|recommended|ought to)\b", "should"), (r"\b(?:may|optional|optionally|might|is allowed to|are allowed to|is permitted to|are permitted to)\b", "may"),
              (r"\b(?:can|able to|lets you|allows you)\b", "can"), (r"\b(?:will|going to)\b", "will")),
    negation=r"\b(?:not|no|never|none|neither|nor|without|cannot)\b|n't\b",
    quantifiers=((r"\bonly\b|\bexclusively\b|\bsolely\b", "only"), (r"\b(?:all|every|each|any|always|everyone|anyone|everybody)\b", "all"),
                 (r"\b(?:some|several|certain|sometimes|many|most)\b", "some"), (r"\b(?:no|none|never|nobody|no one)\b", "none")),
    conditions=r"\b(?:only if|only when|only for|if|when|whenever|while|provided that|as long as|once|after|before|until|for|on|with)\b",
    exceptions=r"\b(?:except(?: for| when| if| that)?|unless|excluding|other than|apart from|but not)\b",
    conjunction=r",?\s+(?:and|but|while|whereas)\s+|;\s+",
    sequence=r"^(?:first|second|third|next|then|finally|lastly|after that|afterwards)\b",
    stop=frozenset("a an the of to in on at by for with from as is are was were be been it its this that these those and or you your we our they their "
                   "he she his her which who whom do does did has have had will would can could may might must shall should not no if when "
                   "than then so such into over under per each".split()),
    abbreviations=frozenset("e.g i.e etc vs mr mrs dr no fig approx inc ltd st sec min max dept est jan feb mar apr jun jul aug sep sept oct nov dec".split()),
    booleans={"true": True, "yes": True, "on": True, "enabled": True, "enable": True, "false": False, "no": False, "off": False,
              "disabled": False, "disable": False},
    synonyms={w: stem for stem, words in {
        "administrator": "admin admins administrators", "delete": "deleted deletes deleting remove removes removed removing erase erased erases deletion removal",
        "keep": "keeps kept retain retains retained retention stored store stores preserve preserved", "export": "exports exported exporting",
        "download": "downloads downloaded", "user": "users", "record": "records", "file": "files", "customer": "customers client clients",
        "refund": "refunds refunded", "cancel": "cancels cancelled canceled cancellation", "price": "prices pricing cost costs costing",
        "day": "days", "month": "months monthly", "year": "years yearly annual annually", "hour": "hours", "minute": "minutes", "week": "weeks weekly",
        "plan": "plans", "project": "projects", "support": "supports supported supporting", "answer": "answers answered reply replies respond responds response",
        "backup": "backups", "invite": "invites invited invitation", "member": "members", "require": "requires required requirement needs need",
        "allow": "allows allowed permit permits permitted", "change": "changes changed changing", "create": "creates created creating",
        "contact": "contacts contacted", "request": "requests requested",
    }.items() for w in words.split()},
))
