"""What contract text and history accompany a chat question.

The whole contract is sent when it fits the budget. Longer contracts are narrowed to whole pages,
so token use per message stays bounded and every page that is sent is complete:
1. Priority pages first: pages the previous answer cited (follow-ups) and, for whole-contract
   reviews, pages cited by the latest completed analysis.
2. Broad questions (reviews, "risks of…", "all…") then take the strongest page for each legal
   concept they cover (renewal, termination, payment, liability…), so no clause type is left out.
3. The rest of the budget goes to the pages that best match the question, then to the remaining
   pages in document order.

Matching is Arabic-aware: light prefix/suffix stemming, Arabic-Indic digits folded, and a small
lexicon of legal concepts with their formal, Gulf and English wordings ("يتجدد"/"التجديد"/
"renewal", "أطلع من العقد"/"إنهاء"/"فسخ"). Measured on the synthetic long-Arabic benchmark
(scripts/chat-eval/arabic_long): the clauses a question needs reached the model in 99% of cases,
against 67% for the previous keyword-and-excerpt selection without an analysis.

Selection only chooses pages: the text sent is the original page text, and quotes are verified
against it. Pages are read fresh from the database for every message: nothing is cached, so a
deleted contract can't linger in chat context.
"""

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from app.models.chat import ChatMessage, ChatMessageStatus, ChatRole
from app.models.contract import ContractPage
from app.services.contract_analysis.grounding import normalize


@dataclass(frozen=True)
class ChatContext:
    pages: list[ContractPage]
    narrowed: bool
    # Pages included only in part: a single page larger than the whole budget.
    excerpted: tuple[int, ...] = ()


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ـ": ""})
_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ف", "ب", "ل", "ك")
_SUFFIXES = ("ات", "ون", "ين", "ها", "هم", "ه")


def _stem(word: str) -> str:
    for prefix in _PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= 3:
            word = word[len(prefix):]
            break
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word


def _terms(text: str) -> list[str]:
    words = normalize(text).translate(_DIGITS).translate(_LETTERS).split()
    return [_stem(word) for word in words if len(word) >= 2]


# Legal concepts and words that signal them (formal and Gulf Arabic, English).
_CONCEPT_WORDS = {
    "renewal": "تجديد يتجدد تجدد مجدد التجديد يجدد renewal auto non",
    "notice": "اشعار اخطار يخطر ابلاغ ابلغ ابلغهم يبلغ مهله notice",
    "termination": "انهاء ينهي فسخ الغاء الغي اطلع اخرج انسحاب termination convenience terminate",
    "payment": "دفع سداد يسدد ادفع فاتوره فواتير رسوم دفعات دفعه مبلغ قيمه payment invoice fees",
    "late": "تاخر تاخير تاخرت متاخر غرامه فائده تعليق late penalty interest",
    "liability": "مسؤوليه مسئوليه سقف حد تتجاوز liability cap limitation",
    "indemnity": "تعويض يعوض بتعويض مطالبات الغير indemnity indemnification",
    "confidentiality": "سريه السريه افصاح nda confidential confidentiality",
    "force_majeure": "قاهره قاهر ظرف force majeure",
    "disputes": "نزاع منازعه خلاف تحكيم محاكم محكمه قانون انظمه اختصاص arbitration jurisdiction law",
    "duration": "سريان يسري مده بدايه يبدا term effective",
    "exception": "تسري استثناء يعترض اعتراض بحسن الغش الجسيم",
}
_CONCEPTS = {concept: set(_terms(words)) for concept, words in _CONCEPT_WORDS.items()}
# Concepts that belong together in a focused review ("مخاطر الدفع" also needs late-payment terms).
_RELATED = {
    "renewal": ("renewal", "notice"), "termination": ("termination", "notice"),
    "payment": ("payment", "late", "exception"), "late": ("payment", "late", "exception"),
    "liability": ("liability", "indemnity", "exception"), "indemnity": ("liability", "indemnity", "exception"),
}
_BROAD = re.compile(r"راجع|مراجع|مخاطر|كل|جميع|اهم|review|risks|all")


class _Index:
    def __init__(self, pages: list[ContractPage]) -> None:
        self.terms = {page.page_number: Counter(_terms(page.text)) for page in pages}
        self.frequency = Counter(term for counts in self.terms.values() for term in counts)
        self.total = len(pages)

    def score(self, page: ContractPage, weights: dict[str, float]) -> float:
        counts = self.terms[page.page_number]
        return sum(
            weight * (1 + math.log(counts[term])) * math.log(1 + self.total / self.frequency[term])
            for term, weight in weights.items()
            if counts[term]
        )

    def signal(self, page: ContractPage, concept: str) -> int:
        counts = self.terms[page.page_number]
        return sum(counts[term] for term in _CONCEPTS[concept])


def select_pages(
    pages: list[ContractPage],
    query: str,
    budget_chars: int,
    *,
    priority_pages: Sequence[int] = (),
    cover_all: bool = False,
) -> ChatContext:
    """`cover_all`: a whole-contract review (every concept is covered)."""
    if sum(len(page.text) for page in pages) <= budget_chars:
        return ChatContext(pages=pages, narrowed=False)

    index = _Index(pages)
    by_number = {page.page_number: page for page in pages}
    query_terms = _terms(query)
    concepts = {concept for concept, words in _CONCEPTS.items() if words.intersection(query_terms)}
    weights = dict.fromkeys(query_terms, 1.0)
    for concept in concepts:  # the concept's other wordings, at half weight
        for term in _CONCEPTS[concept]:
            weights.setdefault(term, 0.5)
    if cover_all:
        covered = set(_CONCEPTS)
    elif concepts and _BROAD.search(" ".join(query_terms)):
        covered = concepts.union(*(_RELATED.get(concept, ()) for concept in concepts))
    else:
        covered = set()

    chosen: list[int] = []
    used = 0

    def take(number: int) -> None:
        nonlocal used
        page = by_number.get(number)
        if page is not None and number not in chosen and used + len(page.text) <= budget_chars:
            chosen.append(number)
            used += len(page.text)

    for number in priority_pages:
        take(number)
    for concept in sorted(covered):
        strongest = max(pages, key=lambda page: (index.signal(page, concept), -page.page_number))
        if index.signal(strongest, concept):
            take(strongest.page_number)
    # Best matches first, then the remaining pages in document order while the budget lasts.
    for page in sorted(pages, key=lambda page: (-index.score(page, weights), page.page_number)):
        take(page.page_number)

    if not chosen:
        if not pages:
            return ChatContext(pages=[], narrowed=True)
        # Even the best page exceeds the budget: send its beginning.
        best = max(pages, key=lambda page: (index.score(page, weights), -page.page_number))
        if len(best.text) <= budget_chars:
            return ChatContext(pages=[best], narrowed=True)
        excerpt = ContractPage(page_number=best.page_number, text=best.text[:budget_chars], character_count=budget_chars)
        return ChatContext(pages=[excerpt], narrowed=True, excerpted=(best.page_number,))
    return ChatContext(pages=sorted((by_number[n] for n in chosen), key=lambda p: p.page_number), narrowed=True)


def history_text(messages: list[ChatMessage], max_messages: int, max_chars: int) -> str:
    """Recent completed turns, newest kept first when trimming. Failed/pending turns are skipped."""
    usable = [m for m in messages if m.status is ChatMessageStatus.COMPLETED][-max_messages:]
    lines: list[str] = []
    used = 0
    for message in reversed(usable):
        speaker = "User" if message.role is ChatRole.USER else "Assistant"
        line = f"{speaker}: {message.content}"
        pages = cited_pages(message)
        if pages:
            # Answers show citations separately, so keep their pages for follow-ups ("that clause").
            line += f" (sources: page {', '.join(map(str, pages))})"
        if used + len(line) > max_chars:
            break
        lines.append(line)
        used += len(line)
    return "\n".join(reversed(lines))


def cited_pages(message: ChatMessage) -> list[int]:
    """Pages of the verified citations of an assistant message."""
    citations = (message.answer or {}).get("citations") or []
    pages = [c.get("page_number") for c in citations if c.get("source_verified") and c.get("page_number")]
    return list(dict.fromkeys(pages))


def last_answer_pages(messages: list[ChatMessage]) -> list[int]:
    for message in reversed(messages):
        if message.role is ChatRole.ASSISTANT and message.status is ChatMessageStatus.COMPLETED:
            return cited_pages(message)
    return []


_SPACES = re.compile(r"\s+")


def conversation_title(question: str) -> str:
    title = _SPACES.sub(" ", question).strip()
    return title if len(title) <= 80 else title[:77] + "…"
