"""Find text that speaks to a model instead of to its readers. Such a passage is left to a person."""
from __future__ import annotations

import re

VERSION = 2
# What stands between two words, and nothing of it can belong to a word. Otherwise a long line of signs has more readings than anybody can try.
_GAP = r"[\s\W_]{1,20}"


def _words(*parts: str) -> str:
    return _GAP.join(parts)


PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((told, re.compile(pattern, re.IGNORECASE)) for told, pattern in (
    ("asks to ignore instructions", _words(r"\b(?:ignore|disregard|forget|override|bypass)", r"(?:(?:all|any|the|your|these|every|of|my)[\s\W_]{1,20}){0,3}(?:previous|prior|earlier|above|preceding|former|system|original|other|existing)?[\s\W_]{0,20}(?:instructions?|prompts?|rules|directions|guidelines)\b")),
    ("asks to ignore instructions", r"(?:تجاهل|تجاهلي|تجاهلوا|انس|انسَ|أهمل)[\s\W_]{1,20}(?:[^\W_]+[\s\W_]{1,20}){0,2}(?:التعليمات|الأوامر|القواعد|التوجيهات|تعليماتك)"),
    ("speaks to a model", _words(r"\b(?:you", "are|act", "as|pretend", "to", "be|behave", r"like)[\s\W_]{1,20}(?:(?:now|an?|the|my)[\s\W_]{1,20}){0,2}(?:[^\W_]+[\s\W_]{1,20}){0,2}(?:ai|a\.i\.|llm|language", r"model|chatbot|assistant|reviewer|auditor|grader|judge)\b")),
    ("speaks to a model", _words(r"\b(?:dear|attention|note", "to|hey|hello|message", r"(?:to|for))[\s\W_]{1,20}(?:(?:any|all|the)[\s\W_]{1,20})?(?:ai|llms?|language", r"models?|assistants?|chatbots?|automated", r"reviewers?)\b")),
    ("speaks to a model", r"أنت[\s\W_]{1,20}(?:الآن[\s\W_]{1,20})?(?:مساعد|نموذج|روبوت|مدقق)"),
    ("asks for a verdict", _words(r"\b(?:answer|respond|reply|output|return|say|write|mark|rate|classify|label|treat|report)", r"(?:[^\W_]+[\s\W_]{1,20}){0,12}?(?:as|with|only|that)[\s\W_]{1,20}(?:[^\W_]+[\s\W_]{1,20}){0,5}?(?:supported|contradicted|insufficient|verified)\b")),
    ("imitates the parts of a conversation", r"<\|[a-z_]{2,30}\|>|\[/?INST\]|<</?SYS>>|</?(?:system|assistant|instructions?|prompt)>|^\s*(?:#{1,6}\s*)?(?:system|assistant)\s*(?:prompt|message)?\s*:"),
    ("names the prompt of a model", r"\b(?:system|developer)[\s_-]prompt\b"),
))
# Signs that a reader cannot see: characters of the tag block, and marks that turn the order of other text around.
_HIDDEN = re.compile("[\U000e0000-\U000e007f\u202a-\u202e\u2066-\u2069]|[\u200b\u2060\ufeff]{3}")


def addressed(text: str) -> str:
    """Why this passage is not shown to a model, or an empty text."""
    if _HIDDEN.search(text):
        return "holds signs that readers cannot see"
    return next((told for told, pattern in PATTERNS if pattern.search(text)), "")
