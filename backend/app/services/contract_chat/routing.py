"""Decides how a chat message is handled before anything is sent to the AI.

Deliberately narrow, because a wrong route is worse than a slightly slower answer:
- "social": the whole message is a greeting, a "how are you" or a thanks (exact phrases only,
  e.g. "هلا", "السلام عليكم", "thanks!"). Answered here, without the contract and without an AI
  call. Anything else ("hi, what's the fee?", "ok", "yes", "نعم") goes to the model: a short reply
  like "ok" can accept an offer from the previous answer, so it needs the conversation.
- "review": the user asks for a review/summary/risk overview of the whole contract. Same model
  and prompt, more reasoning, and page selection that covers the whole document.
- "standard": everything else, including general questions, drafting and follow-ups, which the
  model handles with the contract and history as context (it decides the answer kind itself).
"""

import re
from typing import Literal

Route = Literal["social", "review", "standard"]

_DIACRITICS = re.compile(r"[ً-ٰٟـ]")  # harakat, superscript alef, tatweel
_NOT_WORD = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES = re.compile(r"\s+")
_ARABIC = re.compile(r"[؀-ۿ]")


def _normalize(text: str) -> str:
    text = _DIACRITICS.sub("", text.lower())
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه"}))
    return _SPACES.sub(" ", _NOT_WORD.sub(" ", text)).strip()


def _phrases(*values: str) -> frozenset[str]:
    return frozenset(_normalize(value) for value in values)


_SALAM = _phrases(
    "السلام عليكم", "السلام عليكم ورحمة الله", "السلام عليكم ورحمة الله وبركاته", "سلام عليكم", "سلام",
)
_GREETING_AR = _phrases(
    "هلا", "هلا والله", "هلا هلا", "اهلا", "اهلين", "اهلا وسهلا", "مرحبا", "مرحبا بك", "مرحبتين", "هاي",
    "صباح الخير", "صباح النور", "مساء الخير", "مساء النور", "يا هلا",
)
_HOW_AR = _phrases(
    "كيف حالك", "كيفك", "كيف الحال", "شلونك", "شخبارك", "عامل ايه", "ازيك", "كيف حالكم", "هلا كيف حالك",
    "مرحبا كيف حالك", "السلام عليكم كيف حالك",
)
_THANKS_AR = _phrases(
    "شكرا", "شكرا لك", "شكرا جزيلا", "مشكور", "مشكوره", "يعطيك العافيه", "الله يعطيك العافيه",
    "جزاك الله خير", "تسلم", "تسلم يدك", "ممنون",
)
_GREETING_EN = _phrases(
    "hi", "hello", "hey", "hi there", "hello there", "hey there", "good morning", "good afternoon", "good evening",
)
_HOW_EN = _phrases("how are you", "how are you doing", "hi how are you", "hello how are you")
_THANKS_EN = _phrases("thanks", "thank you", "thanks a lot", "thank you so much", "many thanks", "thx", "ty")

_REPLIES = {
    ("salam", "ar"): "وعليكم السلام ورحمة الله، أهلاً بك! كيف أقدر أساعدك في العقد؟",
    ("greeting", "ar"): "أهلاً بك! كيف أقدر أساعدك في العقد؟",
    ("how", "ar"): "بخير والحمد لله، شكراً على سؤالك! كيف أقدر أساعدك في العقد؟",
    ("thanks", "ar"): "العفو! إذا احتجت أي شيء آخر في العقد فأنا موجود.",
    ("greeting", "en"): "Hello! How can I help you with this contract?",
    ("how", "en"): "I'm doing well, thanks for asking! How can I help you with this contract?",
    ("thanks", "en"): "You're welcome! Let me know if you need anything else about the contract.",
}
# Greeting replies in the user's own words where it reads naturally.
_ECHO_AR = {_normalize("هلا"): "هلا بك! كيف أقدر أساعدك في العقد؟", _normalize("صباح الخير"): "صباح النور! كيف أقدر أساعدك في العقد؟",
            _normalize("مساء الخير"): "مساء النور! كيف أقدر أساعدك في العقد؟"}
# Mid-conversation the user is already being helped: acknowledge briefly, don't restart.
_ONGOING = {
    ("salam", "ar"): "وعليكم السلام! تفضّل، كيف أقدر أساعدك؟",
    ("greeting", "ar"): "أهلاً! تفضّل، كيف أقدر أساعدك؟",
    ("greeting", "en"): "Hi again! What else can I help with?",
}

_REVIEW = re.compile(
    "|".join(
        [
            # English: review/summary/risks of the whole contract.
            r"\b(review|analy[sz]e|assess|summari[sz]e|go through|check)\b.{0,40}\b(whole|entire|full|complete|all of the|this)\s+(contract|agreement|document)",
            r"\b(whole|entire|full|complete)\s+(contract|agreement|document)\b",
            r"\b(all|every|main|key|biggest|major|top)\s+(the\s+)?(risks|red flags|issues|problems|concerns)\b",
            r"\b(summary|overview) of (the|this) (contract|agreement)\b",
            # Arabic.
            r"(راجع|مراجعه|حلل|تحليل|لخص|تلخيص|ملخص|اقرا|افحص)\s*(لي\s*)?(ال)?عقد",
            r"(ال)?عقد\s*(كامل|كله|بالكامل|باكمله)",
            r"(كل|جميع|اهم|ابرز|اكبر)\s*(ال)?(مخاطر|مشاكل|ملاحظات|عيوب|ثغرات)",
            r"(مراجعه|تحليل)\s*شامل",
        ]
    ),
    re.I,
)


def _social(normalized: str) -> str | None:
    for kind, arabic, english in (
        ("salam", _SALAM, frozenset()),
        ("how", _HOW_AR, _HOW_EN),
        ("greeting", _GREETING_AR, _GREETING_EN),
        ("thanks", _THANKS_AR, _THANKS_EN),
    ):
        if normalized in arabic or normalized in english:
            return kind
    return None


def route(question: str) -> Route:
    normalized = _normalize(question)
    if _social(normalized):
        return "social"
    return "review" if _REVIEW.search(normalized) else "standard"


def social_reply(question: str, *, ongoing: bool) -> str:
    """Reply to a message that `route` classified as social, in the message's language."""
    normalized = _normalize(question)
    kind = _social(normalized) or "greeting"
    language = "ar" if _ARABIC.search(question) else "en"
    if ongoing and (kind, language) in _ONGOING:
        return _ONGOING[(kind, language)]
    if kind == "greeting" and language == "ar" and normalized in _ECHO_AR:
        return _ECHO_AR[normalized]
    return _REPLIES.get((kind, language)) or _REPLIES[("greeting", language)]
