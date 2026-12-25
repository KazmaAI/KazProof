"""English."""
from collections.abc import Iterator
import re

from . import Language, Measures, Usage, register
from .en_grammar import check

_VERBS = """accept access add affect allow ban disallow answer appear apply archive ask assign authorize back backup begin belong bill block buy call cancel change charge check
    choose clear click close compare complete compress configure confirm connect contact contain continue contract copy cost count cover create customize decide default
    delete deliver depend describe disable discard display double download edit enable encrypt end ensure enter erase exceed exclude execute expire export extend fail
    filter find finish follow force generate get give go grant guarantee handle happen help hide hold ignore import include increase inform install invite invoice issue
    join keep leave let limit link list load lock lose mail maintain make manage mark match mean merge migrate miss mount move need notify occur offer omit open
    operate override overwrite own pass pause pay perform permit persist prevent print process prohibit protect provide publish purge query queue read reboot receive
    recommend record recover redirect reduce refer refresh refund register reject release remain remove rename renew repeat replace reply report request require reset
    resolve respond restart restore restrict resume retain retry return revert review revoke roll rotate round run save scale schedule search see select send separate
    serve set share ship show sign skip sort split start state stay stop store submit subscribe support suspend switch sync take test transfer trigger try turn type
    undo unlock update upgrade upload use validate verify view visit wait want warn work wrap write
    adjust analyze attach become bring calculate capture cite collect combine commit communicate concern consider consist construct convert correspond correct
    define detect determine differ distinguish drop embed emit establish evaluate execute explain expose fall favor fetch fill fit format identify illustrate implement
    imply indicate inherit inspect integrate interpret invoke isolate launch lead listen locate look measure mention modify monitor name obtain organize originate parse
    point possess prefer prepare preserve present proceed produce propose qualify raise reach rely represent reserve restate reuse scan search sit solve specify stand
    strip suggest supply target terminate track translate treat vary wish""".split()
_PAST = """began begun bought built chosen done found gave given got gone held kept left lost made meant met paid ran read rolled saw seen sent shown shipped split stood
    stopped submitted taken told took understood went withdrawn written wrote cancelled canceled permitted omitted transferred referred occurred""".split()


def _stems(groups: dict[str, str]) -> dict[str, str]:
    """Each listed word and every form of a known verb with its stem. Listed words win."""
    result = {w: stem for stem, words in groups.items() for w in (stem, *words.split())}
    for verb in _VERBS:
        base = verb[:-1] if verb[-1] == "e" and verb[-2:] != "ee" else verb
        doubled = verb + verb[-1]
        for form in (*_forms(verb), base + "ing", doubled + "ed", doubled + "ing"):
            result.setdefault(form, result.get(verb, verb))
    for form, verb in _IRREGULAR.items():
        result.setdefault(form, result.get(verb, verb))
    return result


def _forms(verb: str) -> tuple[str, ...]:
    third = verb + "es" if verb.endswith(("s", "x", "ch", "sh", "o")) else verb[:-1] + "ies" if verb[-1] == "y" and verb[-2] not in "aeou" else verb + "s"
    past = verb + "d" if verb[-1] == "e" else verb[:-1] + "ied" if verb[-1] == "y" and verb[-2] not in "aeou" else verb + "ed"
    return verb, third, past


_IRREGULAR = {"began": "begin", "begun": "begin", "bought": "buy", "built": "build", "chosen": "choose", "done": "do", "found": "find", "gave": "give", "given": "give", "got": "get",
              "gone": "go", "went": "go", "held": "hold", "kept": "keep", "left": "leave", "lost": "lose", "made": "make", "meant": "mean", "met": "meet", "paid": "pay", "ran": "run",
              "saw": "see", "seen": "see", "sent": "send", "shown": "show", "stood": "stand", "taken": "take", "took": "take", "told": "tell", "understood": "understand",
              "withdrawn": "withdraw", "written": "write", "wrote": "write", "said": "say", "sold": "sell", "won": "win", "worn": "wear", "broken": "break"}
_BEING = "(?:is|are|be|was|were|been|being|stays?|remains?|kept|left|keeps?|leaves?)(?: (?:\\w+ly|always|still|not|never|also))*"
_AUXILIARY = "(?:is|are|was|were|has|have|had|does|do|did|can|could|will|would|may|might|shall|should|must|cannot|can't|won't|isn't|aren't|doesn't|don't|didn't)"
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_RATIO = r"\d+(?:[.,]\d+)?\s?(?:%|percent\b)"
_SMALL = "one|two|three|four|five|six|seven|eight|nine|ten"
_MORE = "faster|slower|quicker|more|less|fewer|higher|lower|better|cheaper|smaller|larger|shorter|longer|increase|decrease|reduction|improvement|drop|growth|gain"
_MOVED = "reduces?|reduced|cuts?|increases?|increased|improves?|improved|raises?|raised|lowers?|lowered|boosts?|boosted|drops?|dropped|falls?|fell|rises?|rose|grows?|grew|shrinks?|shrank|decreases?|decreased"
_MAY = r"(?<!\d )(?<!\bin )(?<!\bof )(?<!\bby )(?<!\bsince )(?<!\buntil )(?<!\bfrom )(?<!\bto )(?<!\bearly )(?<!\blate )\bmay\b(?! \d)"  # not the month
# `Once` as a word for `as soon as`, before a clause or a participle. `Once a year` says how often, and `once.` how many times.
_SPAN = r"(?:(?:business|working|school|calendar) )?(?:second|minute|hour|day|night|morning|evening|week|weekend|fortnight|month|quarter|season|term|semester|shift|year|decade|lifetime)s?"
_ONCE = (rf"(?<!\bwas )(?<!\bwere )(?<!\bat )(?<!\bonly )(?<!\bjust )(?<!\bleast )(?<!\bmost )(?<!\beven )once(?! (?:an?|every|each|per) (?:(?:\w+|\d+) )?{_SPAN}\b)(?= (?:you|we|they|he|she|it|i|the|this|that|these|those|your|our|their|its|his|her|all|an?|every|each|both|any|one)\b"
         rf"| (?:\w+ed|{'|'.join(_PAST)})\b| (?!(?:in|on|for|at|to|and|or|more|again|only|during|within|with|by|too|before|after|from|per)\b)\w+ (?:\w+ )?{_AUXILIARY}\b)|(?:^|(?<=[.;:] ))once(?= (?!(?:again|more|only|daily|weekly|monthly|yearly|annually)\b)\w+,)")  # `Once inside, take off your shoes.`
_VAGUE = r"(?:before|ever|usual|normal|others?|other \w+|competitors|the competition|any)\b"

# Whatever is more of something than another thing, except words that only look like it. `Newer` is less for an age and more for a version, so nobody can tell.
_LESSER = "short|small|low|earli|young|thin|light|narrow|cold|cool|slow|cheap|clos|near|soon|quiet|weak|dark|few|poor|dri".replace("|", "er|") + "er|less \\w+"
_GREATER = r"(?!(?:oth|rath|eith|neith|wheth|toge\w+|new|bett|ev|nev|furth|ov|und|aft|numb|ord|us|own|memb|custom)er\b)[a-z]{2,}er|more \w+"
# `Never drive faster than 40` and `cannot stay longer than 3 hours` give a bound. What stands between has to be a verb: `We do not take bags heavier than 10 kg` tells of bags.
_NOR = r"(?:(?:do|does|did|is|are|was|were|has|have|had|can|ca|will|wo|would) ?)?(?:not|n't|never)(?: be)? (?!(?:an?|the|any|every|all|only|be|for|if|to|in|on|at|with|by|as|so|much|[a-z]+er|[a-z]+s)\b)[a-z]+(?<!ss)"
_ORDINALS = {w: n for n, w in enumerate("""first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth
    nineteenth twentieth""".split(), 1)} | {t[:-1] + "ieth": n for t, n in _TENS.items()}
_ORDINALS |= {f"{t}-{w}": n + _ORDINALS[w] for t, n in _TENS.items() for w in list(_ORDINALS)[:9]}

_FEE = r"(?:charges?|costs?|fees?)"
_EXTRA = r"(?:extra |additional |further |added )?"
_IDLE = (r"(?:spaces?|seats?|rooms?|places?|tables?|beds?|slots?|lines?|hands?|colleagues?|doctors?|nurses?|staff|agents?|advis[eo]rs?|exits?|doors?|paths?|lanes?|ways?|memory|disks?|storage|spots?|times?|appointments?|people|person|courts?|pitch(?:es)?|machines?|desks?|computers?|(?:dr|mr|mrs|ms|prof)\.? [\w'-]+"
         r"|one|he|she|they|you|we|i|somebody|someone|nobody|anybody|everybody|everyone)")  # what is free because nobody uses it
_WAIT = r"(?:until|till|as soon as|when|whenever|once|if|while|in case|whether)"
_VACANT = rf"\b{_WAIT}\b[^.;:!?,]*$|\b{_IDLE} (?:(?:will|can|may|must|should|has|have) )?$"
_BEHIND = r"(?=\s*(?:[.,;:!?)]|$)|\s(?:for|within|during|in(?! (?:an?|\d+|a few|one|two|three|five|ten) )|on|up to|after|before|with|and|or|but|to (?:all|every\w*|any\w*|members|customers|children|students|visitors))\b)"
# These words deny a cost, and the sentence denies nothing.
_COSTLESS = (rf"(?:^|(?<=[.,;:] )|\band )no {_EXTRA}{_FEE}(?= (?:appl(?:y|ies)|for|on|to|(?:is|are|will be) (?:charged|due|taken|added|payable|required))\b|\W*$)|\bdo(?:es)? not charge (?:for|extra|anything|(?:a|any) {_EXTRA}{_FEE})\b|\b(?:charges|fees) do not apply\b"
             rf"|\b(?:at|with|for|is|are|has|have|charges?) no {_EXTRA}{_FEE}\b(?! \w*(?:limit|cent|type|code|item))|\bwithout (?:any )?{_EXTRA}(?:charge|cost|fees?)\b"
             r"|\b(?:costs?|charges?|charged|pays?|paid) (?:(?:you|them|us|him|her|absolutely) )*nothing\b(?! but\b)|\bnothing to pay\b")
_PRICED = ((rf"{_COSTLESS}|\bfree of (?:any |all )?{_EXTRA}{_FEE}\b|\bfor free\b(?! \w+(?:s|ing)\b)"
            rf"|\b(?P<said>(?:is|are|was|were|be|been|remains?|(?:is|are|was|were)n't) (?:(?:always|also|entirely|completely|totally|still|not|never) )*(?P<worth>free)){_BEHIND}"
            rf"|\b(?:travels?|rides?|enters?|goes?|visits?|eats?|parks?|ships?|shipped|delivered|admitted|admission|entry|entrance|delivery|shipping|parking) free{_BEHIND}|(?:^|(?<=: ))free(?:\W*$|(?= (?:over|above|under|up to|for|with|within)\b))", "0"),
           (r"\b(?:at )?half(?:[ -]price|(?: of)? (?:the|its|their|your|this|that) (?:(?:full|normal|regular|usual|ticket) )?(?:price|fare|fee|cost))\b", "0.5"),
           (r"\b(?:at )?(?:the )?(?:full|whole|entire) (?:price|fare|fee)\b(?! (?:is|was|of)\b|\s*:)", "1"))


def _countable(word: str, number: int, behind: str) -> bool:
    """`Team 8 people` counts them, and `room 12 guests` names their room. English has a verb between a thing and how many it holds, except at the end of a short label."""
    return (word.endswith("s") and not word.endswith(("ss", "us", "is")) or word in _MANY) and word not in _EVERY_VERB and re.match(r"\s*(?:[.,;)]|$)", behind) is not None


_MANY = frozenset("people children men women staff feet mice teeth geese".split())
_EVERY_VERB = frozenset(f for v in _VERBS for f in _forms(v))

_DENIED = r"(?:cannot|(?:is|are|was|were|has|have|had|does|do|did|ca|could|wo|would|must|should)n't|not|never|no longer|no one|nobody|nothing|no)"
_ABOUT = r"(?:an?|the|any|every|each|all|some|this|these|those|your|our|their|its|his|her|my|for|of|to|in|on|at|with|from|by|about|like|into|one|two|three|four|five|\d+)"
# `that` tells of the thing before it if this is a thing, and not of what somebody says, knows or makes sure of.
_THING = re.compile(rf"(?:\b{_ABOUT} (?:(?!(?:i|we|you|they|he|she|it|not|to)\b)[\w'-]+ ){{0,2}}(?!(?:fact|sure|certain|clear|true|way|{_ABOUT}|{_AUXILIARY})\b)[\w'-]+|^\W*(?!(?:remember|notice|this|means)\b)[\w'-]*(?:[^su]s|people|children|staff)|\b(?:those|people|persons?|things?|anything|something|everything|items?|ones?|children|staff))\s+$")
_IS_ONE = re.compile(r"\b(?:is|are|was|were)(?: (?:\w+ly|also|still|only))?(?: (?:an?|the|one|some|many|several|no|\d+))?(?: (?!(?:about|for|in|on|of|at|with|from|to|like|by)\b)[\w'-]+){1,3}\s+$")
_OWNER = r"(?:(?:you|we|they|he|she|it|i|somebody|someone|people|(?:the|your|our|their|an?) [a-z]+) )?"
_FIRST = re.compile(rf"(?:that|which|who|whom|whose \w+)\s+{_OWNER}(?:(?:{_AUXILIARY}|be|been|being|yet|still|also|ever|\w+ly)\s+)*(?:{_DENIED}(?!\w)(?: ever| yet)?|(?!{_AUXILIARY}\b)[a-z]+ (?:no|nothing|nobody)\b(?! (?:longer|later|more|less|fewer)\b)(?=.* {_AUXILIARY} ))")
_WHO = re.compile(r"(?<!, )(?<!\w)(?:that|which|who|whom|whose)(?!\w)")
_BARE = re.compile(rf"(?:^|[,;:] )\W*(?!(?:on|in|at|for|from|with|to|by|after|before|during|of|here|there|today|often|then|so|and|or|but|if|when)\b)(?:(?:an?|the|any|every|each|all) )?(?:[\w'-]+ )?(?!(?:{_AUXILIARY}|be|been|and|or|but|that|if|when|so)\b)[\w'-]+ (?P<deny>(?:nobody|no one|(?:the|your|our|their) [a-z]+ (?:did|does|do|has|have) not) (?!{_AUXILIARY}\b)[a-z]+)(?=.* {_AUXILIARY} )")
# `Items you do not need can be returned`, and not `This year you do not pay for what is included`.
_YOURS = re.compile(rf"^\W*(?:(?:any|all|the|every|each) )?(?!(?:{_SPAN}|{_AUXILIARY}|if|when|what|here|there|today|often|so|and|or|but|on|in|at|for|from|with|by|as|because|although|remember|please)\b)[\w'-]+ (?P<deny>(?:you|we|they|i|he|she) (?:do|does|did|have|has) not [a-z]+)(?=(?: \w+){{0,4}} {_AUXILIARY} )")
_FREELY = re.compile(rf"^\W*(?:what|whatever|whoever|whichever [\w'-]+) {_OWNER}(?:(?:{_AUXILIARY}|be|been|yet|\w+ly) )*(?P<deny>{_DENIED})(?!\w)(?=.*\w \w)(?!(?: \w+)*\?)")
_LEFT = re.compile(rf"(?<!\w)(?!(?:{_AUXILIARY}|be|been|being|and|or|but|if|when|it|they|you|we|he|she|i|to|also|still|always|\w+ly)\b)[a-z'-]+ (?P<deny>not)(?= (?:yet )?(?!allowed|permitted|included|supported|required|needed)(?:\w+ed|{'|'.join(_PAST)})\b.* {_AUXILIARY} )")


# What somebody says is no thing with a clause of its own: `the rule says that you may not smoke`. Where such a word can be both, as `reports`, the denial counts.
_SAY = ("(?:say|state|claim|regret|mean|show|think|believe|hope|know|note|explain|confirm|promise|argue|complain|decide|agree|insist|find|see|assume|expect|feel|fear|learn|hear|report|write|read|add|warn|suggest|demand|require|ensure|guarantee"
        "|mention|remind|remember|stress|declare|announce|stipulate|provide|accept|admit|answer|repeat|reply|tell|recommend|notice|understand|worry|rule|decree|order|prescribe)")
_SAYS = re.compile(rf"\b(?:{_SAY}(?:s|es)|(?:[\w'-]*[^\Ws]s|people|we|you|they|i) {_SAY}|[a-z]{{2,}}ed|said|told|wrote|found|knew|thought|meant|felt|understood|heard|saw)\s+$")


_ALONE = frozenset("it you we they he she i somebody someone nobody everybody everyone anybody anyone nothing".split())
_LEADS = frozenset("the a an no your our their its his her all every each any this these those that which who whom whose what how why where when if whether than as so because and or but not of to in on at by for from with without into over under about before after until till up only both very more less".split())
_NEEDS = frozenset(re.sub(r"[(?:)]", "", _AUXILIARY).split("|"))


def _resumes(mark: str, rest: str) -> int:
    """`If you are late | you cannot enter`. A new subject with its verb behind a complete clause begins the main clause."""
    found = [*re.finditer(r"[\w'-]+", rest)]
    words = [m[0] for m in found]
    for at in range(2, len(words) - 1):
        known, word, after = words[:at], words[at], words[at + 1]
        complete = mark == "without" or any(w in _NEEDS for w in known[1:]) or known[0] in _ALONE and known[1] in _EVERY_VERB or known[0] in _LEADS and any(w in _EVERY_VERB for w in known[2:])
        if not complete or known[-1] in _LEADS or known[-1] in _NEEDS or re.fullmatch(rf"{_SAY}s?", known[-1]):
            continue
        if word in _ALONE and (after in _NEEDS or after in _EVERY_VERB) or word in ("do", "never", "don't", "please") and (word != "do" or after == "not"):
            return found[at].start()
        if word in _LEADS and word not in ("not", "that") and (verb := next((n for n in range(at + 2, min(at + 5, len(words))) if words[n] in _NEEDS), None)) and not any(w in _LEADS or w in _ALONE for w in words[at + 1:verb]):
            return found[at].start()
    return 0


def _object(before: str) -> bool:
    """`We keep cards that nobody collected`: several things behind a verb or at the beginning. In `the author claims that nobody came` the word before is no verb."""
    words = re.findall(r"[\w'-]+", before)
    return len(words) > 1 and (words[-2] in _EVERY_VERB or len(words) < 4) and words[-1] not in _EVERY_VERB and re.fullmatch(r"[\w'-]*[^su]s|people|children|staff", words[-1]) is not None


def _relatives(plain: str) -> Iterator[tuple[int, int]]:
    """`That has not been used`, `nobody uses` and `not paid` behind the thing that they describe. Only the first verb of such a clause is certain to belong to it, unless the main verb stands before it and none follows."""
    for match in _WHO.finditer(plain):
        if match[0] == "that" and (_SAYS.search(plain[:match.start()]) or not _THING.search(plain[:match.start()]) and not _object(plain[:match.start()])):
            continue
        first = _FIRST.match(plain, match.start())
        if first and _IS_ONE.search(plain[:match.start()]) and not re.search(rf"\b{_AUXILIARY}\b", re.sub(rf"^ {_AUXILIARY}\b", "", re.split(r"[.,;:!?]", plain[first.end():])[0])):
            continue  # `A gold ticket is a ticket that cannot be refunded` says so of the gold ticket.
        if first:
            yield first.span()
        rest = re.compile(r"[^.,;:!?\u2013\u2014()\0]*?(?=\bbut\b|[.,;:!?\u2013\u2014()\0]|$)").match(plain, first.end() if first else match.end())
        if re.search(rf"\b(?:{_AUXILIARY}|(?:we|you|they|i|he|she) [a-z]+|(?<=[a-z] )[a-z]+(?:[^s]s|ed))\b(?= .*\w)", plain[:match.start()]) and not re.search(rf"(?<!\band )(?<!\bor )\b{_AUXILIARY}\b", rest[0]):
            yield match.start(), rest.end()
    for pattern in (_BARE, _LEFT, _YOURS, _FREELY):
        for match in pattern.finditer(plain):
            yield match.span("deny")


_PAPER = r"(?:page|document|policy|list|price list|version|edition|text|notice|guide|handbook|agreement|leaflet|article|copy|schedule|timetable|rules|regulations|instructions|terms|prices|fees|opening hours|conditions|guidelines)"
_OVER = r"(?:no longer (?:appl(?:y|ies)|valid|in force|in effect|in use|applicable|current|up to date|maintained)|not (?:valid|in force) any ?more|withdrawn|superseded|archived|obsolete|outdated|out of date|retired|expired|revoked|repealed)"
_TAIL = r"(?=\W*$|,| (?:on|since|by|from|as of|with|and|in) )"
_THIS = rf"(?:(?:this|these|the whole) {_PAPER}|everything (?:here|on this page|below|in this {_PAPER})|this)"
_SPEAKS = ((rf"^{_OVER}{_TAIL}|^replaced (?:on|since|in) \d|^(?:replaced|superseded) by (?:the |our |a )?(?:\w+ ){{0,3}}{_PAPER}\b|^{_THIS} (?:(?:is|are|was|were|has been|have been|has|have) )?(?:now |already )?(?:{_OVER}{_TAIL}|replaced (?:on|by|since|in|with)\b)"
            rf"|^{_THIS} (?:is|are) (?:only )?(?:history|the past|an archive|part of (?:the|our) archive)\b|^archive(?=[.:]\s*$)|^(?:it|this {_PAPER}) (?:does not|doesn't|no longer) (?:say|says|show|shows|tell|tells) what (?:applies|holds|is valid|is in force)(?=\W*$| (?:today|now|currently|any ?more|at (?:present|the moment))\b)"
            rf"|^{_THIS} (?:was|were) (?:only )?(?:valid|in force|in effect) (?:from|until|till|up to|between)\b"
            rf"|^(?:{_THIS} (?:is |are )?)?kept (?:only )?(?:for|in) (?:the|our) (?:archives?|records|history)\b|^we keep (?:it|this {_PAPER}) (?:only )?for (?:the|our) (?:archives?|records|history)\b", "archived"),
           (rf"^(?:first |early |preliminary )?draft(?: version)?(?=\W*$|[,;]| for (?:the|our|a) | of \d|\s?[\u2013\u2014-] )|^preliminary (?:version|edition)(?=\W*$|[,;])|^proposal(?=\W*$|[,;] )|^{_THIS} (?:is|are) (?:only |still |just )?(?:an? )?(?:first |early |internal )?(?:drafts?|proposals?|suggestions?)\b|^not (?:yet )?(?:decided|approved|in force|adopted)(?=\W*$|[,;]| (?:by|for|and|on|since|until|in|yet)\b)"
            rf"|^nobody has (?:yet )?(?:approved|decided|checked) (?:on )?this {_PAPER}\b|^{_THIS} (?:is|are|has|have) not (?:yet )?(?:been )?(?:decided|approved|in force|adopted)\b", "draft"))
_STATUS = {"draft": "draft", "proposed": "draft", "proposal": "draft", "not approved": "draft", "not decided": "draft", "in preparation": "draft", "work in progress": "draft",
           **dict.fromkeys(("archived", "archive", "deprecated", "superseded", "obsolete", "retired", "withdrawn", "replaced", "expired", "revoked", "repealed", "outdated", "out of date", "no longer valid", "no longer in force", "not in force", "history"), "archived")}

_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_FORMER = (rf"^(?:until|till|up to|before) (?:the (?:end|beginning|middle) of |early |late )?(?:\d{{1,2}} )?(?:{_MONTH} )?(?:19|20)\d\d\b|^(?:before|previously|formerly|originally|earlier),|^(?:previously|formerly|originally|in the past(?! (?:\w+ )?(?:year|month|week|day|decade|quarter)s?\b)|back then)\b"
           r"|^(?:at first,|(?:many |some |a few |\w+ )?(?:years|decades) ago\b|long ago\b)|\b(?:in those days|back then|at that time|at the time|in the old days)\b|\bbefore (?:this|that|the) change\b",
           rf"^(?!if\b)(?!.*\b(?:that|which|who|whose)\b)[^,;:]*\b(?:was|were|had|cost) [^,;:]*\b(?:before|until|till|up to) (?:the (?:end|beginning|middle) of )?(?:{_MONTH} )?(?:19|20)\d\d\W*$"
           r"|^(?:an?|the|our) (?:old|older|earlier|former|outdated|previous) (?:\w+ ){1,5}(?:said|stated|showed|claimed|promised) that\b"
           rf"|^(?:it|they|we|you|he|she|there|this|that) used to \w+|(?<!\bis )(?<!\bare )(?<!\bbe )(?<!\bget )\bused to (?:be|have|cost|last|take|apply|open|close|end|expire|need|require|hold)\b(?!.*\b{_AUXILIARY}\b)",
           r"\b(?:is|are|has|have|does|do|can|will|must|may|should|shall|now|today|currently|applies|costs|lasts|keeps|holds|takes)\b")
_WAS = rf"\b(?:was|were|had|did|took|cost|came|went|began|gave|kept|paid|held|ran|got|let|sold|bought|{'|'.join(_PAST)})\b|(?<!\bis )(?<!\bare )(?<!\bbe )(?<!\bbeen )(?<!\bbeing )\b\w{{2,}}ed\b"

EN = register(Language(
    tag="en", name="English", letters=r"[A-Za-z]",
    units={**{w: u for u, words in {
        "millisecond": "ms millisecond milliseconds msec", "second": "s sec secs second seconds", "minute": "min mins minute minutes",
        "hour": "h hr hrs hour hours", "day": "d day days", "week": "week weeks wk wks", "month": "month months mo", "year": "year years yr yrs",
        "byte": "b byte bytes", "kilobyte": "kb kilobyte kilobytes", "megabyte": "mb megabyte megabytes", "gigabyte": "gb gigabyte gigabytes",
        "terabyte": "tb terabyte terabytes", "kibibyte": "kib", "mebibyte": "mib", "gibibyte": "gib", "tebibyte": "tib",
        "milligram": "mg milligram milligrams", "gram": "g gram grams", "oz": "oz ounce ounces", "lb": "lb lbs", "milliliter": "ml milliliter milliliters millilitre millilitres",
        "liter": "l liter liters litre litres", "inch": "inch inches", "foot": "ft foot feet", "mile": "mile miles", "kilogram": "kg kilogram kilograms kilo kilos",
        "millimeter": "mm millimeter millimeters millimetre millimetres", "centimeter": "cm centimeter centimeters centimetre centimetres",
        "meter": "meter meters metre metres", "kilometer": "km kilometer kilometers kilometre kilometres",
        "percent": "percent pct", "user": "user users", "seat": "seat seats", "project": "project projects", "file": "file files",
        "request": "request requests", "page": "page pages", "test": "test tests", "time": "time times", "item": "item items",
        "character": "character characters", "row": "row rows", "copy": "copy copies", "device": "device devices", "member": "member members",
        "administrator": "administrator administrators admin admins", "attempt": "attempt attempts", "version": "",
        "USD": "dollar dollars usd", "EUR": "euro euros eur", "pound": "pound pounds", "GBP": "gbp", "riyal": "riyal riyals", "dirham": "dirham dirhams", "dinar": "dinar dinars", "SAR": "sar", "AED": "aed",
    }.items() for w in words.split()}},
    per=r"\bper\b|/|\beach\b", rated=r"per|for each|for every", repeated=r"each|every", briefly=r"an?",
    recurring={"hourly": "hour", "daily": "day", "nightly": "day", "weekly": "week", "monthly": "month", "quarterly": "quarter", "yearly": "year", "annually": "year", "annual": "year"},
    often={"once": 1, "twice": 2}, tally=rf"(?<!\bat )(?<!\bfor )(?<!\ball )(?<!\bwas )(?<!\bwere )(?!{_ONCE})\b(?:once|twice)\b(?! (?:more|again|too|upon|or twice|as|the|that|this|your|our|its|their|daily|weekly|monthly)\b)", moments={"night": "day", "morning": "day", "evening": "day", "weekday": "workday", "weekend": "week", "quarter": "quarter"}, alternate="other|second(?= (?:day|week|month|year))",
    parts={"half": 2, "quarter": 4}, partitive=r"(?:of )?an? ",
    weekdays={w: n for n, w in enumerate(_WEEKDAYS)}, weekday=rf"\b(?P<day>{'|'.join(_WEEKDAYS)})s?\b", capital=True,
    morning=r"a\.?\s?m\b\.?|in the morning", evening=r"p\.?\s?m\b\.?|in the (?:afternoon|evening)", night=r"at night", clock=r"(?P<hour>\w+)(?P<more>(?!))?(?P<part>(?!))? o'?clock",
    sooner=(r"(?<!not )(?<!never )before|prior to|(?<!no )(?<!not )earlier than|(?:not|never) after|(?:no|not) later than", r"(?<!not )until|(?<!not )till|by|through|up to"),
    later=(r"(?<!not )(?<!never )after|following|(?<!no )(?<!not )later than|(?:not|never) before|(?:no|not) earlier than", r"from|since|as of|not (?:until|till)|(?:starting|beginning)(?: on| at| from)?|effective(?: from)?"),
    reckoned=(r"before|prior to|ahead of", r"after|from|following|since"), beside=r"(?:the|on|at) ",
    zone=r"\b(?P<zone>GMT|UTC|CET|CEST|EST|EDT|CST|CDT|PST|PDT|BST|AST)\b|(?<=\w )(?P<place>[A-Z][a-z]+(?: [A-Z][a-z]+)?)(?: standard| local)? time\b", ending=r"(?:end|last day) of(?: the)?", opening=r"(?:start|beginning|first(?: day)?) of(?: the)?", aside=r"under|over|below|above|beyond",
    nonstop=r"\b(?:(?:24|twenty-four) hours (?:a|per|every|each) day|24 ?/ ?7|a?round the clock|day and night)\b(?:,? (?:and )?(?:7|seven) days a week\b)?",
    midnight=r"midnight", noon=r"noon|midday", ratio=r"scale|ratio|aspect|odds",
    compound=((r"\u00b0\s?c|\u2103|degrees? (?:celsius|centigrade)", "celsius"), (r"\u00b0\s?f|\u2109|degrees? fahrenheit", "fahrenheit")), duals={"fortnight": "week"},
    numbered={w: n for n in ("""room ward line bus tram train flight gate floor level building block hall house apartment suite office desk counter window table locker aisle bay dock platform track terminal station route road exit door zone area
        sector district lane pier depot warehouse plant site unit branch class grade group team phase stage step chapter section article clause paragraph appendix annex figure lesson module volume tier channel camera pump tank machine
        engine lift elevator pool court field pitch cabin berth carriage car vehicle truck cell bed studio lab laboratory shelf rack slot""".split()) for w, n in ((n, n), (n + "s", n + "+"))}, numbering=r"no\.?|number|nr\.?|#",
    lasting=r"lasts?|lasted|takes?|took|within|for(?: up to| at least| at most| more than| less than)?|after|(?:up to|at least|at most|more than|less than|longer than|shorter than)", lone=r"an? ", dated=r"\w+ or two\b|an? \w+ or two\b|an? second \w",
    workdays=r"(?:business|working|work)[ -]?days?|weekdays", workhours=r"(?:business|working|work|office)[ -]?hours?",
    numbers={"zero": 0, **_ONES, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
             "seventeen": 17, "eighteen": 18, "nineteen": 19, **_TENS,
             **{f"{t}-{o}": tv + ov for t, tv in _TENS.items() for o, ov in _ONES.items()}},
    joint="and", half=r"\s+and\s+a\s+half(?!\w)", added=((r"\s+and\s+a\s+half(?!\w)", "0.5"), (r"\s+and\s+(?:a|one)\s+quarter(?!\w)", "0.25"), (r"\s+and\s+three\s+quarters(?!\w)", "0.75")),
    portion=r"(?<![\w-])(?:(?P<three>three[ -]quarters)|(?:a |one )?(?P<part>half|quarter))(?: of)? an? (?P<unit>[a-z]+)(?![\w-])", sole=r"(?<![\w-])(?<!half )(?<!half of )(?<!quarter of )(?<!quarters of )an? (?P<unit>[a-z]+)(?= and )",
    priced=_PRICED, vacant=_VACANT, countable=_countable, age=rf"\b(?:child(?:ren)?|kids?|bab(?:y|ies)|people|persons?|passengers?|patients?|visitors?|guests?|students?|pupils?|teenagers?|youths?|minors|boys?|girls?|adults?|members?|customers?|nobody|no one|any(?:one|body)|every(?:one|body)|those|all)(?: (?:who|that) (?:is|are))?(?: not)? (?:aged )?(?:under|over|below|above|younger than|older than)(?: the age of)? $|\b(?:ages?|aged|ages? of|(?:not )?(?:older|younger) than|the age of|up to the age of)(?: (?:under|over|from|between|at least|at most|up to|below|above))? $",
    scales={"hundred": 100, "thousand": 1000, "k": 1000, "million": 10**6, "m": 10**6, "billion": 10**9, "bn": 10**9},
    comparators=(("no more than", "le"), ("not more than", "le"), ("at most", "le"), ("up to", "le"), ("a maximum of", "le"), ("maximum", "le"),
                 ("within", "le"), ("no less than", "ge"), ("not less than", "ge"), ("no fewer than", "ge"), ("at least", "ge"),
                 ("a minimum of", "ge"), ("minimum", "ge"), ("or more", "ge"), ("or less", "le"), ("or fewer", "le"), ("more than", "gt"),
                 ("greater than", "gt"), ("over", "gt"), ("exceeds", "gt"), ("exceed", "gt"), ("exceeding", "gt"), ("fewer than", "lt"), ("less than", "lt"), ("under", "lt"),
                 ("below", "lt"), ("above", "gt"), ("about", "approx"), ("around", "approx"), ("approximately", "approx"), ("roughly", "approx"),
                 ("nearly", "approx"), ("almost", "approx")),
    postfix=frozenset({"or more", "or less", "or fewer", "at most", "at least", "maximum", "minimum"}),
    bounds=((r"(?:not|never|cannot|n't|no)(?: be| become| get)? (?:more|longer|larger|greater|higher|later|bigger) than", "le"),
            (r"(?:not|never|cannot|n't|no)(?: be| become| get)? (?:less|shorter|smaller|lower|fewer|earlier) than", "ge"),
            (r"(?:not|never|cannot|n't) (?:exceed|(?:be )?(?:raised|set|increased|go|grow|pushed) (?:above|over|beyond|past|higher than))", "le"),
            (r"(?:not|never|cannot|n't) (?:be )?(?:lowered|set|reduced|go|fall|drop) (?:below|under|lower than)", "ge"), (rf"(?:not|never|no)(?: be| become| get)? (?:{_LESSER}) than", "ge"), (rf"(?:not|never|no)(?: be| become| get)? (?:{_GREATER}) than", "le"),
            (rf"{_NOR} (?:less|fewer|{_LESSER}) than", "ge"), (rf"{_NOR} (?:more|{_GREATER}) than", "le"), (rf"(?:{_LESSER}) than", "lt"), (rf"(?:{_GREATER}) than", "gt"),
            (r"(?:limited to|limit (?:is|of)|limits? are|capped at|maximum (?:is|of)|max(?:\.| is)?)", "le"), (r"(?:minimum (?:is|of)|min(?:\.| is)?|starting (?:at|from)|starts at)", "ge")),
    unlimited=r"\bunlimited\b|\bwithout (?:a |any )?limits?\b|\bno limits?\b|\bforever\b|\bindefinitely\b",
    months={m: i for i, names in enumerate(("january jan", "february feb", "march mar", "april apr", "may", "june jun", "july jul",
                                            "august aug", "september sep sept", "october oct", "november nov", "december dec"), 1)
            for m in names.split()},
    modality=((r"\b(?:must|shall|may) not\b|\bcannot\b|\bcan(?: not|'t)\b|\bmustn't\b|\b(?:prohibited|forbidden|banned|disallowed)\b|\bnot (?:be )?(?:allowed|permitted)\b", "must_not"),
              (r"\b(?:must|shall|required|have to|has to|needs?|mandatory|obligatory)\b", "must"),
              (r"\b(?:should|recommended|ought to|we recommend)\b", "should"),
              (rf"{_MAY}|\b(?:optional|optionally|voluntary|voluntarily|might|(?:is|are) (?:allowed|permitted) to)\b", "may"),
              (r"\b(?:can|able to|lets you|allows you)\b", "can"), (r"\b(?:will|won't|going to)\b", "will")),
    negation=r"\b(?:not|no|never|none|nobody|nothing(?! but\b)|neither|nor|cannot|nowhere|unavailable|unsupported)\b|n't\b|\b(?:refrain|abstain)(?:s|ed|ing)? from\b", abstains=r"\b(?:go|goes|going|gone|went|do|stay|stays|remain|remains) without\b|\bfasts?(?= (?:for|before|at least|from)\b)", relatives=_relatives,
    former=_FORMER, was=_WAS, shows=r"^\W*(?:an? )?(?:examples?|samples?|for example|for instance)(?: \d{1,2})?\s?(?:[:\u2013\u2014]| - )", plans=r"^(?:(?:at the moment|currently|now|still),? )?(?:we|the (?:\w+ )?[a-z]+) (?:(?:is|are) (?:(?:currently|also|now|still) )?(?:considering|planning|thinking (?:about|of)|discussing)|(?:is|are)? ?plann?(?:s|ing)? to)\b|^it is (?:currently |still )?(?:planned|being (?:discussed|considered)) (?:to|that|whether)\b",
    repeats=r"\b(?:old|older|earlier|former|outdated|previous) (?:\w+ ){0,2}?(?:leaflets?|pages?|versions?|brochures?|posters?|signs?|editions?|flyers?|documents?|guides?|notices?|copies|copy|lists?)\b[^.]{0,40}? (?:say|says|said|state|states|stated|show|shows|read|reads|claim|claims|promise|promises)\s?:?\s*$",
    ending_soon=rf"(?:^|(?<=[ (]))(?:until|till|through) (?:(?:the )?(?:end|middle|beginning|last day) of |\d{{1,2}} |mid-)?{_MONTH}\b(?!\.?,? \d)",
    neutral=_COSTLESS + r"|\bno-(?!smok|park|entr|go\b|access)\w+|\bnot (?:only|just|merely|simply)\b|\bbut also\b|\bno matter\b|\bwhether or not\b|\bno later than\b|\bno more than\b|\bnot more than\b|\bno less than\b|\bnot less than\b|\bno fewer than\b|\bno limits?\b|^\s*no(?=,)|\bnot (?:prohibited|forbidden|banned|disallowed)\b|\bno\.(?=\s*(?:\d|[a-z]{1,5}-?\d))|\b[a-z]{3,} (?<!\bare )(?<!\bwas )(?<!\bhas )(?<!\bwith )(?<!\bwere )(?<!\bhave )(?<!there )no(?= (?:\d{3,}|0\d*)\b(?!-?[a-z]))",
    quantifiers=((r"(?<!-)\bonly\b|\bexclusively\b|\bsolely\b", "only"), (r"\b(?:all|every|each|any|always|everyone|anyone|everybody)\b", "all"),
                 (r"\b(?:some|several|certain|sometimes|many|most|multiple|various|occasionally)\b", "some"), (r"\b(?:none|nobody|no one)\b", "none")),
    conditions=rf"\b(?:(?<!check )(?<!checks )(?<!see )(?<!know )(?<!ask )(?<!asks )(?<!sure )(?<!decide )(?<!determine )(?<!verify )(?<!verifies )(?<!wonder )(?<!as )(?<!even )if|when|whenever|while|provided(?: that)?(?! (?:by|in|for|with|to)\b)|as long as(?! (?:\d+|an?|one|two|three|several) (?:\w+ )?(?:second|minute|hour|day|week|month|year)s?\b)|{_ONCE}|after|before|until|(?<!\bgo )(?<!\bgoes )(?<!\bgoing )(?<!\bdo )(?<!\bstay )(?<!\bstays )(?<!\bremain )(?<!\bremains )without|in case|where)\b",
    resumes=_resumes, exceptions=r"\b(?:except(?: for| when| if| that| on| in)?|unless|excluding|other than|apart from|but not|with the exception of)\b",
    subjects=frozenset("it you we they he she i there somebody someone nobody everybody everyone".split()), names_thing=r"except(?: for)?|excluding|other than|apart from|with the exception of|without",
    separator=r"\s*;\s*|,?\s+(?:and|but|while|whereas)\s+|,\s+",
    sequence=r"^(?:first|second|third|next|then|finally|lastly|after that|afterwards)\b,?\s*",
    offers=r"\b(?P<name>[^\W\d_][\w'-]*(?:(?:, (?:and |or )?| and | or )[^\W\d_][\w'-]*)*)[ -](?:plans?|tiers?|editions?|subscriptions?)\b",
    fronted=r"^(?:\w+ed|built|made|written|given|seen|taken|sold|sent) (?:on|in|with|by|for|from|at|using|over|across|as)\b",
    since=r"(?:(?:effective|starting|beginning|applicable|valid)(?: from| on| as of)?|as of|from|since)$",
    until=r"(?:until|till|through|ending on|ends on|up to)$", before=r"(?:before|prior to)$",
    declared=((r"(?:effective(?: date| from| as of| on)?|valid from|applies from|in force (?:from|since)|start date)", "since"),
              (r"(?:valid (?:until|through)|effective until|expires(?: on)?|expiry(?: date)?|expiration date|end date)", "until")),
    status=_STATUS, standing=r"^(?:document |page )?(?:status|state)\s*[:\u2013-]\s*(?P<value>.+)$", speaks=_SPEAKS, entitled=rf"^(?P<value>draft|withdrawn|archived?|{_OVER})\s*[:\u2013\u2014-] (?!(?:what|how|why|when|who|where|which)\b)(?!.*\?)|(?:\((?P<other>draft|withdrawn|{_OVER})\)|\w\s*[\u2013\u2014-] (?P<last>draft|withdrawn|{_OVER}))\W*$",
    document=r"^(?:(?:this|the) (?:policy|document|agreement|page|version|edition|notice|price list|schedule|terms)|these (?:rules|regulations|prices|fees|terms|conditions|guidelines|instructions|opening hours))\b.*\b(?:effective|takes? effect|appl(?:y|ies)|valid|in force|into force)\b",
    prohibition=r"^(?:please\s+)?(?:do not|don't|never)\s",
    narrative=r"^(?:welcome\b|hello\b|thank you\b|thanks\b|happy\b|enjoy\b|congratulations\b|(?:for|to) (?:more|further|details|learn)\b|for (?:help|questions)\b|see\b|learn (?:more|how)\b"
              r"|read (?:more|on)\b|more (?:details|information)\b|(?:this|the following) (?:guide|page|article|section|chapter|document|tutorial|topic|table|list|manual)s?\s+(?:\w+ly\s+)?"
              r"(?:explain|describe|show|cover|help|list|introduce|walk|contain|give|outline|summarize|teache?)s?\b|in this (?:guide|page|article|section|chapter|tutorial|topic)\b|we hope\b|let's\b)",
    notices=r"(?:notes?|warnings?|tips?|hints?|info(?:rmation)?|important|cautions?|danger|attention|see also|example)",
    errors=r"^(?:error )?(?:40[0-9]|41[0-9]|42[0-9]|50[0-9])(?!\w)(?: ?[-:|] ?| |$)(?:.{0,40}$)?|\bpage (?:was )?not found\b|\binternal server error\b|\bapplication error\b|\bservice unavailable\b|\bbad gateway\b|\baccess denied\b",
    limits=r"^(?:after|before|until|once)\b",
    attached=r"(?<!\bis )(?<!\bare )(?<!\bbe )(?<!\bwas )(?<!\bwere )(?<!\bbeen )(?<!\bnot )(?<!\bonly )(?<!\balso )(?<!\bstill )(?<!\bhave )(?<!\bhas )"
             r"\b(?:created|opened|signed|registered|purchased|made|issued|placed|dated|released|published|received|submitted|bought|sent|paid|joined|uploaded|installed)$",
    measures=Measures(
        share=rf"{_RATIO} of|\b(?:{_SMALL}|\d+) (?:out of|in) (?:every )?(?:{_SMALL}|\d+)|\b(?:half|(?:one|a|two) thirds?|(?:one|a|three) quarters?)(?: of)?",
        skipped=r"all|our|the|its|their|these|those|any|active|new|your|every|[\d,.]+", group=r"(?!\w*(?:ss|us|is)$)[a-z-]{3,}s",
        things=r"(?:price|fee|cost|limit|amount|resource|saving|credit|earning|tax|tax)(?:e?s)?|sales|revenues|proceeds|contents|minutes|hours|days|weeks|months|years",
        change=rf"{_RATIO} (?:{_MORE})\b|\b(?:{_MOVED})\b[^.;]{{0,60}}?\bby (?:(?:about|over|up to|nearly|almost|more than|around) )?{_RATIO}"
               rf"|\b(?:\d+(?:[.,]\d+)?(?:x| times)|(?:two|three|four|five|ten) times|twice|double|triple) (?:{_MORE}|as \w+)\b|\bhalf as (?:much|many|\w+)\b",
        score=r"\b(?:accuracy|precision|recall|f1|success rate|error rate|failure rate|conversion rate|hit rate|satisfaction|false positives?)\b",
        performance=r"\b(?:averages?|averaged|mean|median|typical|typically|p(?:50|90|95|99)|percentile|throughput|latency|benchmark(?:s|ed)?)\b",
        promised=rf"{_MAY}|\b(?:must|shall|should|might|required|ha(?:ve|s) to|guarantee[sd]?|targets?|goals?|aims?|sla|threshold|limits?|limited|quota|prices?|pricing|discounts?|vat|tax(?:es)?|fees?|billing|billed|refunds?|commission|"
                 r"interest|deposit|averages? (?:of|over) the (?:last|past|previous)|calculat(?:e|es|ed)|is shown|shows)\b",
        reference=rf"\bthan (?!{_VAGUE})|\bcompared (?:to|with) (?!{_VAGUE})|\bversus\b|\bvs\b|\brelative to\b|\bas (?:\w+ ){{1,3}}as (?!{_VAGUE})"
                  r"|\bfrom \S*\d\S* .{0,20}?\bto \S*\d|\b(?:after|since) (?:moving|upgrading|switching|updating)\b",
        basis=r"\b(?:asked|surveyed|interviewed|polled|sampled|tested|measured|benchmarked|analy[sz]ed|based on|sample of|survey of|data from)\b|\bn ?= ?\d",
        environment=r"\b(?:v?cpus?|cores?|ram|gpus?|laptop|instance|machine|hardware|workstation)\b",
        asof=r"\b(?:as of|as at|last (?:checked|updated|reviewed|measured|verified)(?: in| on)?)$",
        ends=r"\b(?:closes?|expires?|ends?|due)(?: on| by| in)?$|\bby$|\bno later than$|\bdeadline(?: is)?$",
        past=r"\b(?:was|were|had|did|ended|expired|used to|took|fell|rose|grew)\b|(?<!\bis )(?<!\bare )(?<!\bstays )(?<!\bstay )(?<!\bremains )(?<!\bremain )(?<!\bbe )\b(?:closed|stopped)\b"),  # `The bridge is closed until 9 June` holds now.
    usage=Usage(
        default=r"\bdefaults?\b|\bby default\b|\bpreset\b",
        omitted=r"\bif (?:you |it |this (?:option )?|\0\s*)?(?:(?:is|are) )?(?:omit(?:ted)?|missing|skip(?:ped)?|not (?:given|set|specified|provided|passed)|left out|leave (?:it )?out|do(?:es)? ?n[o']t (?:give|set|specify|pass|provide|use))\b"
                r"|\bwhen (?:it is |\0\s*is )?(?:omitted|missing|left out|not (?:given|set|specified|provided))\b|\bwithout (?:it|this option|the option|a value|\0)|\bunless (?:you (?:give|set|specify|pass|change|use) |otherwise specified|\0)",
        required=r"\b(?:is|are) (?:always )?(?:required|mandatory|obligatory|needed)\b|\b(?:must|ha(?:s|ve) to|needs? to) (?:always )?be (?:given|set|specified|provided|passed|present|included)\b|^[^\0]*\b(?:needs?|requires?) \0|\brequired (?:option|argument|parameter)\b|\byou (?:must|have to|need to) (?:give|set|specify|provide|pass)\b|\bcannot be omitted\b",
        earlier=r"\bthen\b|\bin (?:this|that|such an?|these|those) cases?\b|\bfor (?:this|that)\b|\botherwise\b|\bhere\b",
        optional=r"\boptional\b|\b(?:can|may|could) be (?:omitted|left out|skipped)\b|\b(?:is|are)(?: not|n't) (?:required|mandatory|obligatory|needed)\b|\bneed not be\b|\byou can (?:omit|leave out)\b",
        accepts=r"\b(?:accepts?|supports?|takes?|allows?|understands?|knows?|recogni[sz]es?|(?:possible|valid|allowed|permitted|accepted|supported) (?:values?|formats?|choices|options)(?: (?:is|are|include))?|one of|either|choose (?:between|from)|(?:must|can) be|values?(?: are)?|formats?(?: are)?)(?: only)?:?",
        closed=r"\bonly\b|\beither\b|\bone of\b|\bexclusively\b|\bpossible (?:values?|formats?)\b|\bmust be\b|\ball (?:values|formats)\b",
        over=r"\b(?:overrides?|overrul(?:es?|ing)|(?:takes?|has|have) (?:precedence|priority) over|wins? (?:over|against)|beats?|replaces?|is (?:used|read|applied) (?:before|instead of)|supersedes?)\b",
        under=r"\b(?:is (?:overridden|overruled|replaced|superseded) by|falls? back to|gives way to|is ignored (?:if|when)|(?:yields|loses) to)\b",
        repeats=r"\b(?:can|may) be (?:repeated|given (?:several|multiple|many) times|used (?:several times|multiple times|more than once)|specified (?:multiple|several) times)\b|\brepeatable\b|\bmore than once\b|\brepeat (?:it|this option|the option|\0)",
        apart=r"\b(?:cannot|can't|can not|must not|may not) be (?:used |combined |given |passed )?(?:together |combined )?(?:with|alongside)\b|\bmutually exclusive\b|\bexcludes?(?: each other)?\b|\b(?:cannot|can't|must not|may not) be (?:combined|used (?:together|at the same time))\b",
        joint=r"\b(?:together|along|combined?|in combination) with\b|\bat the same time as\b",
        once=r"\b(?:only|just|at most|no more than) (?:be (?:used|given|set|specified|passed) )?once\b|\bnot be repeated\b|\b(?:cannot|can't) be (?:used|given|specified) (?:twice|more than once|again)\b",
        alias=r"\b(?:is |are )?(?:short|shorthand|an? (?:short(?:er)? (?:form|name)|alias|abbreviation|synonym)|the (?:short|long) (?:form|name)|another name|the same) (?:for|of|as)\b",
        kind=r"\b(?:takes?|needs?|expects?|requires?|wants?|accepts?|is|as) an? (?P<kind>[a-z]+)\b", kinds={k: v for v, words in {"path": "file folder directory path", "date": "date day",
            "text": "name word text string", "number": "number integer count"}.items() for k in words.split()},
        most=r"\b(?:maximum|max|largest|highest|longest|upper limit|limit (?:is|of))\b", least=r"\b(?:minimum|min|smallest|lowest|shortest|lower limit)\b",
        counted=r"\b(?:number of|how many|amount of|count of|counts|(?:measured|given|specified|expressed|entered|is|value) in|in|per) (?P<unit>[a-z]+)\b",
        other=r"\b(?:otherwise|others?|elsewhere|in all other cases|every other|all other)\b",
        joins=("and", "or"),
        column={w: v for v, words in {"takes": "value|type|argument|takes|accepts", "allowed": "allowed|allowed values|possible values|valid values|choices|range"}.items() for w in words.split("|")},
        entry={w: v for v, words in {"required": "required|mandatory|yes, required", "none": "none|no default|nothing|n/a", "unset": "not set|unset", "any": "any|any value|anything", "int": "whole number|integer|int", "number": "number|float|decimal",
                                     "text": "text|string|str", "path": "path|file|folder|directory", "flag": "flag|switch|no value"}.items() for w in words.split("|")},
        generic=frozenset("""option setting example more detail note argument parameter flag value default use set give specify define control choose select name pass provide command determine number amount count how many max
            maximum min minimum limit large small least mandatory optional require variable environment line omit leave unless otherwise mean stand give several exceed reach accept support allow take possible valid
            one either between together cover each every time change adjust configure configuration valid override precedence priority repeat several multiple once more input enter tell say switch description meaning purpose explanation function type""".split()),
        contrary={a: b for pair in ("older newer", "before after", "first last", "oldest newest", "early late", "ascending descending", "up down", "increase decrease", "hide show", "largest smallest",
                                    "maximum minimum", "max min", "longest shortest", "input output", "read write", "import export", "encrypt decrypt", "compress decompress", "begin end", "local remote",
                                    "include exclude", "keep delete", "skip process", "enable disable", "allow deny", "public private", "always never", "more less", "above below", "upload download",
                                    "open close", "lock unlock", "add delete", "append overwrite", "future past", "source target") for a, b in (pair.split(), pair.split()[::-1])}),
    verbs=frozenset("logs logged clicks clicked pastes pasted types typed is are was were be been being am has have had do does did can could will would may might shall should must cannot can't won't isn't aren't doesn't don't didn't".split())
    | {f for v in _VERBS for f in _forms(v)} | set(_PAST),
    noun=rf"^(?:an?|the|its|your|our|their|my) |^\S+ (?!{_AUXILIARY} )\S*[^s\s]s $|^(?!\S*(?:s|ly) |(?:also|then|still|never|always|you|we|they|i|who|which|that|people|everyone|data) )\S+ (?!{_AUXILIARY} |\S*(?:[^s\s]s|ed) )",
    apart=rf"^\S*(?:[^s\s]|ss) (?!{_AUXILIARY}$)\S*[^s\s]s$|^\S*[^s\s]s (?!{_AUXILIARY}$|(?:{'|'.join(_PAST)})$)(?!\S*(?:[^s\s]s|ed)$)",
    auxiliaries=frozenset("is are was were has have had does do did can could will would may might shall should must cannot can't".split()),
    imperatives=frozenset("""add allow answer apply ask assign cancel change check choose clear click close compare configure confirm connect contact copy create delete disable
        download drag edit enable enter export find follow go import install invite keep leave let log make mark move note open paste pause pay press print read remove rename
        repeat replace restart restore return review rotate run save scan scroll search select send set share sign skip start stop store submit switch tap test try turn type
        unlock update upgrade upload use verify view visit wait write""".split()),
    stop=frozenset("a an the of to in on at by for with from as is are was were be been it its this that these those and or you your we our they their "
                   "he she his her which who whom do does did has have had will would can could may might must shall should not no if when "
                   "than then once so such into over under per each there here also only all any every within up most least more less just simply really very".split()),
    counted=frozenset("no nos fig figs p pp vol".split()),
    title=r"\b(?:Ms|Prof|Fig)\. [^\W\d_a-z].?$",  # `5 ms.` and `She has MS.` end a sentence
    abbreviations=frozenset("e.g i.e etc vs mr mrs dr approx inc ltd st sec min max dept est jan feb mar apr jun jul aug sep sept oct nov dec".split()),
    booleans={"true": True, "yes": True, "on": True, "enabled": True, "enable": True, "false": False, "no": False, "off": False,
              "disabled": False, "disable": False},
    endings=((r"(?<=\w{2})ie[sd]$", "y"), (r"^(\w*[aeiouy]\w*[^aeiou\W])(?:ed|ings?|es|e)$", r"\1"), (r"(?<=\w[^suai])s$", "")),
    opposites={"exclude": "include", "omit": "include", "disable": "enable", "reject": "allow", "deny": "allow", "block": "allow", "prohibit": "allow", "forbid": "allow",
               "refuse": "allow", "ban": "allow", "disallow": "allow", "decrease": "increase", "unavailable": "available", "unsupported": "support", "unencrypted": "encrypt", "invalid": "valid", "impossible": "possible", "inaccessible": "accessible"},
    synonyms=_stems({
        "include": "includes included including contain contains contained", "exclude": "excludes excluded excluding exclusion", "omit": "omits omitted", "available": "availability",
        "reject": "rejects rejected", "deny": "denies denied", "block": "blocks blocked", "prohibit": "prohibits prohibited", "forbid": "forbids forbidden", "refuse": "refuses refused", "ban": "bans banned", "disallow": "disallows disallowed", "increase": "increases increased increasing rise rises rising rose risen grow grows growing grew grown",
        "decrease": "decreases decreased decreasing fall falls falling fell fallen decline declines declined shrink shrinks shrank",
        "buy": "buys bought purchase purchases purchased", "begin": "begins began start starts started", "end": "ends ended ending finish finishes finished", "send": "sends sent sending",
        "open": "opens opened opening", "close": "closes closed closing", "setting": "settings option options preference preferences", "account": "accounts", "report": "reports reported",
        "update": "updates updated updating upgrade upgrades upgraded", "approve": "approves approved approval approvals", "employee": "employees staff", "manager": "managers", "team": "teams",
        "version": "versions release releases released", "device": "devices", "guest": "guests visitor visitors", "session": "sessions", "password": "passwords", "email": "emails mail", "message": "messages", "fee": "fees charge charges charged", "discount": "discounts discounted",
        "restore": "restores restored recover recovers recovered recovery", "log": "logs logged", "access": "accesses accessed accessible", "error": "errors", "attempt": "attempts try tries tried",
        "warranty": "warranties guarantee guarantees guaranteed", "phone": "telephone telephones phones",
        "administrator": "admin admins administrators", "delete": "deleted deletes deleting remove removes removed removing erase erased erases deletion removal",
        "keep": "keeps kept retain retains retained retention stored store stores preserve preserved", "export": "exports exported exporting",
        "download": "downloads downloaded", "user": "users", "record": "records", "file": "files", "customer": "customers client clients",
        "refund": "refunds refunded", "cancel": "cancels cancelled canceled cancellation", "price": "prices pricing cost costs costing",
        "day": "days", "month": "months monthly", "year": "years yearly annual annually", "hour": "hours", "minute": "minutes", "week": "weeks weekly",
        "plan": "plans", "project": "projects", "support": "supports supported supporting", "respond": "answer answers answered reply replies responds response responses",
        "backup": "backups", "invite": "invites invited invitation", "member": "members", "require": "requires required requirement needs need",
        "allow": "allows allowed permit permits permitted", "change": "changes changed changing", "create": "creates created creating",
        "contact": "contacts contacted", "request": "requests requested", "row": "rows", "page": "pages", "invoice": "invoices invoiced bill bills billed",
        "encrypt": "encrypted encrypts encryption", "expire": "expires expired expiry expiration", "receive": "receives received get gets", "return": "returns returned",
        "enable": "enables enabled activate activated turn", "disable": "disables disabled deactivate deactivated", "share": "shares shared sharing", "link": "links",
        "workspace": "workspaces", "limit": "limits limited", "upload": "uploads uploaded", "issue": "issues issued", "run": "runs ran running", "owner": "owners",
        "check": "checks checked checking inspect inspects inspected inspecting inspection inspections", "repair": "repairs repaired repairing fix fixes fixing", "child": "children childs", "person": "persons people", "man": "men", "woman": "women", "photo": "photos photograph photographs photography",
        "harbour": "harbor harbors harbours", "elevator": "elevators lift lifts",
        "ship": "ships shipped shipping shipment deliver delivers delivered delivery", "order": "orders ordered", "pay": "pays paid payment payments", "key": "keys",
    }),
    idioms=((r"(?:turn|switch)(?:s|es|ed|ing)? (?:(?!on\b|off\b)[\w']+ ){0,3}(?:on (?:and|or) off|off (?:and|or) on)", "enable/run disable/stop"), (r"(?:turn|switch)(?:s|es|ed|ing)? (?:(?!on\b)[\w']+ ){0,3}off", "disable/stop"),
            (r"(?:turn|switch)(?:s|es|ed|ing)? (?:(?!off\b)[\w']+ ){0,3}on", "enable/run/start"), (r"(?:log|sign)(?:s|ged|ed|ging|ing)?[ -]?in", "login"), (r"(?:log|sign)(?:s|ged|ed|ging|ing)?[ -]?(?:out|off)", "logout"),
            (r"sign(?:s|ed|ing)?[ -]?up", "register"), (r"sets? up|setting up|set-up", "setup"), (r"shuts? down|shutting down", "stop"), (r"back(?:s|ed|ing)? up", "backup"), (r"carr(?:y|ies|ied) out", "run"), (r"look(?:s|ed)? up", "search"),
            (r"fill(?:s|ed)? (?:in|out)", "fill"), (r"roll(?:s|ed|ing)? back", "undo"), (r"e-mails?", "email"), (r"at (?:least|most|any time|once)|no (?:later|more|less|fewer) than|up to|as soon as|as well as|in order to|for example", ""),
            (r"right away", ""), (r"find out", "find"), (r"pass(?:word|code)s?", "password"), (r"home ?pages?", "homepage"), (r"user ?names?", "username"), (r"(?:when(?:ever)?|if|where) possible", "")),
    denials=((r"without|free of", "without"), (r"fail\w*|unable|trouble|problem", "fail"), (r"nowhere|nobody|zero|0|lack\w*|missing|lost|los(?:e|es|ing)|empty|absen\w*|nothing|out of", "lack"), (r"unless|except\w*|exclud\w*", "except"), (r"only|just", "only"),
             (r"restrict\w*|refus\w*|prevent\w*|stop\w*|reject\w*|den(?:y|ies|ied)|forbid\w*|block\w*|cancel\w*|prohibit\w*", "refuse"), (r"before|until", "before"), (r"avoid\w*|ignor\w*|skip\w*|omit\w*|abstain\w*|refrain\w*", "avoid"),
             (r"offline|disabl\w*|disconnect\w*|off|down|inactiv\w*|read-only", "off"), (r"end(?:s|ed)?|expir\w*", "end"), (r"hardly|rarely|seldom|less|fewer|little|few", "rarely"), (r"instead|rather than|other than|otherwise|else", "other"), (r"impossible|too", "impossible"),
             (r"un[a-z]{4,}|in(?:valid|complete|correct|accurate|accessible|secure|compatible|consistent|sufficient|dependent|direct|eligible|appropriate|definite|visible|frequent|sensitive)\w*|dis[a-z]{4,}|non-?[a-z]{3,}"
              r"|im(?:proper|mutable|perfect)\w*|ir(?:regular|relevant|reversible)\w*|il(?:legal|legible)\w*|mal\w+|mis\w{4,}|intrusive", "un")),
    inflections=((r"ically$", "ic"), (r"ily$", "y"), (r"(?<=\w{3})ly$", ""), (r"(?<=\w{3})(?:s|es|ed|ing|er|ers|ion|ions|ment)$", ""), (r"(?<=\w{3})(?:ed|ing|er|ion|ation|able|age)$", "e"), (r"ies$|ied$", "y"), (r"(?<=\w\w)eed$", "ee"), (r"(\w)\1(?:ed|ing|er)$", r"\1")),
    filler=frozenset("""about others again like because out off across one but what how some while too where still same another already way now then there here it's that's you're you've you'll we've we're they've they're can't won't isn't aren't don't
        doesn't didn't couldn't haven't hasn't wasn't weren't let lets let's also just please sure able yet even ever ago instead own both between through due per via such thus etc whether although though however therefore else away around whose which who
        make made does doing being been get got go goes went come coming takes based able upon within under over against along among toward towards much more most less least few several very quite rather really actually usually currently""".split()),
    bounding=r"(?:\b(?:not|cannot|never|no)|n't)(?: \w+){0,4} (?:exceed\w*|(?:more|less|fewer|longer|larger|later|earlier|bigger|smaller|higher|lower|older) than|over|under|above|below)\b"
             rf"|{_NOR} (?:{_LESSER}|{_GREATER}) than\b",
    continued=r"\bnor\b",
    exclusive=r"(?:\b(?:not|cannot|never|no|nobody|none|nothing)\b|n't\b).*\b(?:except|but|unless|other than|until)\b",
    ordinals=_ORDINALS,
    undoes=r"\bun(?P<word>available|supported)\b",
    strict=r"\b(?:if(?! (?:possible|necessary|needed|required|desired|applicable|any|you (?:want|wish|like|prefer))\b)|unless|except\w*|provided(?: that)?|as long as|excluding|with the exception of|in case)\b",
    obliges=r"\b(?:must|shall|ha(?:ve|s) to|mandatory|obligatory|compulsory|(?:is|are|be|was|were)(?: \w+ly)? required(?! by)|needs? to|obliged)\b(?! not)",
    whose=r"who|whose|whom|that|which", overall=r"\b(?:every|any)where\b",
    needs=r"\bneeds? (?!to\b)|\brequires?\b|\bmust (?:have|be accompanied)\b", scant=r"\bonly (?:an? (?:few|little|small|part|bit|short|single)|as|slightly|recently|now|then)\b|\bat most\b|\bas many\b|\b(?:the )?most (?=\w+ (?:of|in)\b)",
    spared=r"\bwithout (?:(?:the |any |a )?need(?:ing)? (?:for |of |to )?|having to )?(?:an? |any |the |your |our )?(?P<word>\w+)|\bno need (?:for|of) (?:an? |the )?(?P<other>\w+)",
    supposes=r"^\s*should (?!not\b)\w+|\b(?:whoever|whatever|whichever|wherever|(?:any|every)(?:one|body) who|those who|without(?! (?:the )?need| having to)|in the event)\b", restricts=r"\b(?:just|merely|limited|restricted to|reserved for|nothing but|alone|sole|solely|exclusive(?:ly)?|\w+-only)\b",
    plurals=("one", "other"), counts={"one": 1, "other": 2}, grammar=check,
    relations=(("except", r"except(?: for| when| if| that| on| in)?|excluding|other than|apart from|but not|with the exception of"), ("before", r"before|prior to|ahead of|earlier than"), ("after", rf"after|following|{_ONCE}"), ("until", r"until|till"),
               ("from", r"from|since|as of|starting(?: with| on| from)?"), ("during", r"during|while|throughout"), ("unless", r"unless"), ("if", r"if|provided(?: that)?|as long as|in case"), ("without", r"without"), ("with", r"with|using"), ("including", r"including"),
               ("into", r"into"), ("out", r"out of"), ("to", r"to"), ("above", r"above"), ("below", r"below|beneath"), ("inside", r"inside"), ("outside", r"outside(?: of)?"), ("at", r"when|whenever|on|at|upon")),
    states=rf"(?<![\w-]){_BEING} (?P<state>open|closed|shut|locked|unlocked|visible|hidden|public|private|automatic|manual|temporary|permanent|empty|full|internal|external)(?![\w-])|(?<![\w-])(?P<way>automatically|manually|by hand|temporarily|permanently|publicly|privately)(?![\w-])",
    state={"shut": "closed", "automatically": "automatic", "manually": "manual", "by hand": "manual", "temporarily": "temporary", "permanently": "permanent", "publicly": "public", "privately": "private"},
    switched=((rf"(?<![\w-])(?:{_BEING}|(?:set|defaults?|{_BEING} set) to|(?:turn|switch)(?:s|es|ed|ing)?(?: (?!on\b|off\b)[\w']+){{0,3}}) on(?= (?:by default|during|when|while|if|until|unless|after|before|again|and|or|in|from|for|between|at|all|every|only|automatically)\b|\s*(?:[.,;:!?)]|$))", True),
              (rf"(?<![\w-])(?:{_BEING}|(?:set|defaults?|{_BEING} set) to|(?:turn|switch)(?:s|es|ed|ing)?(?: (?!on\b|off\b)[\w']+){{0,3}}) off(?! (?:the|an?|your|our|their|its) )(?![\w-])", False)),
    regions={name: "|".join(filter(None, (rf"\b{name}\b", {"European Union": r"\bEU\b", "European Economic Area": r"\bEEA\b", "United States": r"\bUSA?\b(?! ?\$)|\bU\.S\.", "United Kingdom": r"\bUK\b|\bGreat Britain", "United Arab Emirates": r"\bUAE\b", "Turkey": r"\bTürkiye\b", "Netherlands": r"\bHolland\b"}.get(name)))) for name in """European Union; European Economic Area; United Nations; United States; United Kingdom; United Arab Emirates; Saudi Arabia; Kuwait; Qatar; Bahrain; Oman; Yemen; Iraq; Iran; Syria; Lebanon; Jordan; Palestine; Egypt; Sudan; Libya; Tunisia; Algeria; Morocco; Mauritania; Somalia; Turkey; Germany; France; Spain; Italy; Netherlands; Belgium; Switzerland; Austria; Ireland; Sweden; Norway; Denmark; Finland; Poland; Greece; Portugal; Russia; Ukraine; China; Japan; India; Pakistan; Indonesia; Malaysia; Singapore; South Korea; Canada; Mexico; Brazil; South Africa; Nigeria; Kenya; Australia; New Zealand""".split("; ")},
    roles=frozenset("administrator owner member guest user customer employee manager editor viewer agent partner supplier student teacher parent child leader developer reviewer".split()),
    contraries={a: b for pair in ("before after", "enable disable", "public private", "minimum maximum", "first last", "include exclude", "allow deny", "increase decrease", "start stop", "begin end", "open close", "import export",
                                  "upload download", "internal external", "local remote", "automatic manual", "temporary permanent", "optional require", "encrypt decrypt", "show hide", "visible hidden", "old new", "lock unlock", "read write",
                                  "input output", "accept reject", "full empty", "small large", "succeed fail", "add delete") for a, b in (pair.split(), pair.split()[::-1])},
))
