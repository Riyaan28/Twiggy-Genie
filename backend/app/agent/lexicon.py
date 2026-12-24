"""Small deterministic Hinglish and Hindi lexicon used before the LLM."""

import re
import unicodedata
from typing import Literal

Language = Literal["en", "hi", "hinglish"]
ReplyStyle = Literal["en", "hi_latn", "hi_deva"]

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_HINGLISH_MARKERS = re.compile(
    r"\b(?:haan|h[aā]n|nahi|nahin|chahiye|bhej|mangwa|karna|karo|"
    r"mirchi|teekha|kam|zyada|bhai|ek|do|andar|se kam|tak)\b",
    re.IGNORECASE,
)
YES_WORDS = frozenset(("haan", "han", "ha", "theek hai", "ठीक है", "हाँ", "हां", "कर दो"))
NO_WORDS = frozenset(("nahi", "nahin", "नहीं", "नही", "mat karo", "रुकें"))
ORDER_PHRASES = ("mangwa do", "bhej do", "order karo", "chahiye", "lao", "dena", "मंगवा दो")
QUANTITIES = {
    "ek": 1,
    "एक": 1,
    "do": 2,
    "दो": 2,
    "teen": 3,
    "तीन": 3,
    "char": 4,
    "चार": 4,
    "paanch": 5,
    "पांच": 5,
    "पाँच": 5,
    "aadha": 1,
}


def normalize(text: str) -> str:
    """Normalize Unicode and Hindi digits without translating user content."""
    return unicodedata.normalize("NFKC", text).translate(_DEVANAGARI_DIGITS).strip()


def detect_language(text: str, hint: Language | None = None) -> Language:
    if hint and hint != "en":
        return hint
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    return "hinglish" if _HINGLISH_MARKERS.search(text) else "en"


def reply_style(text: str, hint: Language | None = None) -> ReplyStyle:
    language = detect_language(text, hint)
    if language == "hi":
        return "hi_deva"
    if language == "hinglish":
        return "hi_latn"
    return "en"


def quantity_word(text: str) -> int | None:
    normalized = normalize(text).casefold()
    match = re.search(
        r"\b(?:for|make it|quantity|qty)\s+(one|two|three|four|five|[0-9]{1,2})\b", normalized
    )
    if match:
        value = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}.get(match[1])
        return value if value is not None else int(match[1])
    for word, value in QUANTITIES.items():
        if word in normalized.split() or word in normalized:
            return value
    return None


def has_order_verb(text: str) -> bool:
    lower = normalize(text).casefold()
    return bool(
        re.search(r"\b(?:order|get me|i want|give me|bhej do|mangwa do|kar do)\b", lower)
    ) or any(phrase in lower for phrase in ORDER_PHRASES)
