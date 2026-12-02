"""Retrieval strategies compared by the benchmark (only page *selection* differs; the text sent is
always the original page text, so quotes stay verifiable).

A0 production before the long-Arabic change (frozen copy below): priority pages (previous answer; for reviews, latest-analysis pages) in
   full, then opening excerpts of all other pages for reviews, keyword-ranked pages otherwise.
A  production as it is now (calls app code; after the change it is C with analysis for reviews).
B  analysis-guided: latest-analysis pages for every question, whole pages only, then keyword
   ranking.
C  Arabic-aware scoring: light Arabic normalisation and stemming, Arabic-Indic digits folded,
   legal-concept lexicon (incl. Gulf phrasing) for query expansion, category coverage for broad
   questions, and pages of articles referenced by selected pages ("المادة (N)"). Whole pages.
D  hybrid: C, plus latest-analysis pages as an extra signal.
P  paragraph-level candidate (app/services/contract_chat/paragraphs.py): legal units instead of
   whole pages, with page selection (A) for whole-document questions. See RAG_CONTEXT_OPTIMIZATION_AUDIT.md.
"""

import math
import os
import re
from collections import Counter

from collections.abc import Sequence

from app.models.contract import ContractPage
from app.services.contract_analysis.grounding import normalize
from app.services.contract_chat.context import ChatContext

# --- Frozen copy of production page selection before the change (strategy A0) ---------------------

_MIN_TERM_CHARS = 3
# Below this many characters per page, opening excerpts say too little; rank pages instead.
_MIN_EXCERPT_CHARS = 600

def _legacy_terms(text: str) -> list[str]:
    return [word for word in normalize(text).split() if len(word) >= _MIN_TERM_CHARS]

def _legacy_excerpt(page: ContractPage, chars: int) -> ContractPage:
    # A transient copy: the stored page is never modified.
    return ContractPage(page_number=page.page_number, text=page.text[:chars], character_count=chars)

def legacy_select_pages(
    pages: list[ContractPage],
    query: str,
    budget_chars: int,
    *,
    priority_pages: Sequence[int] = (),
    cover_all: bool = False,
) -> ChatContext:
    if sum(len(page.text) for page in pages) <= budget_chars:
        return ChatContext(pages=pages, narrowed=False)

    by_number = {page.page_number: page for page in pages}
    chosen: list[ContractPage] = []
    used = 0
    for number in dict.fromkeys(priority_pages):
        page = by_number.get(number)
        if page is not None and used + len(page.text) <= budget_chars:
            chosen.append(page)
            used += len(page.text)
    rest = [page for page in pages if page not in chosen]

    if cover_all and rest:
        share = (budget_chars - used) // len(rest)
        if share >= _MIN_EXCERPT_CHARS:
            excerpted = []
            for page in rest:
                if len(page.text) <= share:
                    chosen.append(page)
                else:
                    chosen.append(_legacy_excerpt(page, share))
                    excerpted.append(page.page_number)
            return ChatContext(
                pages=sorted(chosen, key=lambda p: p.page_number), narrowed=True, excerpted=tuple(excerpted)
            )
    return _legacy_ranked(rest, query, budget_chars - used, chosen)

def _legacy_ranked(pages: list[ContractPage], query: str, budget_chars: int, chosen: list[ContractPage]) -> ChatContext:
    """Adds the pages that best match the query to `chosen`, within the budget."""

    query_terms = Counter(_legacy_terms(query))
    page_terms = {page.page_number: Counter(_legacy_terms(page.text)) for page in pages}
    document_frequency = Counter(term for counts in page_terms.values() for term in counts)
    total = len(pages)

    def score(page: ContractPage) -> float:
        counts = page_terms[page.page_number]
        return sum(
            weight * (1 + math.log(counts[term])) * math.log(1 + total / document_frequency[term])
            for term, weight in query_terms.items()
            if counts[term]
        )

    ranked = sorted(pages, key=lambda p: (-score(p), p.page_number))
    used = 0
    for page in ranked:
        if used + len(page.text) > budget_chars:
            continue
        chosen.append(page)
        used += len(page.text)
    if not chosen and ranked:
        # Even the most relevant page exceeds the budget: send its beginning rather than nothing.
        chosen = [_legacy_excerpt(ranked[0], budget_chars)]
    return ChatContext(pages=sorted(chosen, key=lambda p: p.page_number), narrowed=True)


# --------------------------------------------------------------------------------------------------


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ـ": ""})
_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ف", "ب", "ل", "ك")
_SUFFIXES = ("ات", "ون", "ين", "ها", "هم", "ه")


def stem(word: str) -> str:
    for prefix in _PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= 3:
            word = word[len(prefix):]
            break
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word


def terms(text: str) -> list[str]:
    words = normalize(text).translate(_DIGITS).translate(_LETTERS).split()
    return [stem(w) for w in words if len(w) >= 2]


# Legal concepts and the words (formal, Gulf, English) that signal them, as stems.
_LEXICON_WORDS = {
    "renewal": "تجديد يتجدد تجدد مجدد التجديد يجدد renewal auto non",
    "notice": "اشعار اخطار يخطر ابلاغ ابلغ ابلغهم يبلغ مهله notice",
    "termination": "انهاء ينهي فسخ الغاء الغي اطلع اخرج انسحاب termination convenience terminate",
    "payment": "دفع سداد يسدد ادفع فاتوره فواتير رسوم دفعات دفعه مبلغ قيمه payment invoice fees",
    "late": "تاخر تاخير تاخرت متاخر غرامه فائده تعليق late penalty interest",
    "liability": "مسؤوليه مسئوليه سقف حد تتجاوز liability cap limitation",
    "indemnity": "تعويض يعوض يعوض بتعويض مطالبات الغير indemnity indemnification",
    "confidentiality": "سريه السريه افصاح nda confidential confidentiality",
    "force_majeure": "قاهره قاهر ظرف force majeure",
    "disputes": "نزاع منازعه خلاف تحكيم محاكم محكمه قانون انظمه اختصاص arbitration jurisdiction law",
    "duration": "سريان يسري مده بدايه يبدا term effective",
    "exception": "تسري استثناء يعترض اعتراض بحسن الغش الجسيم",
}
LEXICON = {category: {stem(w) for w in terms(words)} for category, words in _LEXICON_WORDS.items()}
REVIEW_CATEGORIES = {
    "renewal": ["renewal", "notice"], "termination": ["termination", "notice"], "payment": ["payment", "late", "exception"],
    "liability": ["liability", "indemnity", "exception"],
}
_BROAD = re.compile(r"راجع|مراجع|مخاطر|كل|جميع|اهم|review|risks|all")
_ARTICLE_REF = re.compile(r"الماد[ةه]\s*\(?\s*(\d+)\s*\)?")
_ARTICLE_HEADING = re.compile(r"^الماد[ةه]\s*\(\s*(\d+)\s*\)\s*:", re.M)


def _categories(query_terms: list[str]) -> set[str]:
    return {c for c, words in LEXICON.items() if any(t in words for t in query_terms)}


class _Index:
    def __init__(self, pages):
        self.pages = pages
        self.terms = {p.page_number: Counter(terms(p.text)) for p in pages}
        self.df = Counter(t for counts in self.terms.values() for t in counts)
        self.headings = {}
        for p in pages:
            for number in _ARTICLE_HEADING.findall(p.text.translate(_DIGITS)):
                self.headings.setdefault(int(number), p.page_number)

    def score(self, page, weights: dict[str, float]) -> float:
        counts, total = self.terms[page.page_number], len(self.pages)
        return sum(w * (1 + math.log(counts[t])) * math.log(1 + total / self.df[t]) for t, w in weights.items() if counts[t])

    def category_signal(self, page, category: str) -> int:
        counts = self.terms[page.page_number]
        return sum(counts[t] for t in LEXICON[category])

    def references(self, page) -> set[int]:
        found = set()
        for number in _ARTICLE_REF.findall(page.text.translate(_DIGITS)):
            target = self.headings.get(int(number))
            if target and target != page.page_number:
                found.add(target)
        return found


def _select(pages, query, budget, priority, *, cover_all: bool, analysis: list[int], use_analysis: bool) -> ChatContext:
    if sum(len(p.text) for p in pages) <= budget:
        return ChatContext(pages=pages, narrowed=False)
    index = _Index(pages)
    by_number = {p.page_number: p for p in pages}
    query_terms = terms(query)
    categories = _categories(query_terms)
    weights: dict[str, float] = {t: 1.0 for t in query_terms}
    ablate = set(os.environ.get("ABLATE", "").split(","))  # benchmark ablations: lexicon, coverage, refs
    if "lexicon" in ablate:
        categories = set()
    for category in categories:  # query expansion with the concept's other wordings
        for t in LEXICON[category]:
            weights.setdefault(t, 0.5)
    broad = cover_all or bool(_BROAD.search(" ".join(query_terms)))
    if cover_all:
        categories = set(LEXICON)
    elif broad:
        categories = {c for name, cats in REVIEW_CATEGORIES.items() if name in categories or set(cats) & categories for c in cats} | categories

    chosen: list[int] = []
    used = 0

    def take(number: int) -> None:
        nonlocal used
        page = by_number.get(number)
        if page is not None and number not in chosen and used + len(page.text) <= budget:
            chosen.append(number)
            used += len(page.text)

    for number in priority:
        take(number)
    analysis_set = set(analysis) if use_analysis else set()
    if broad and "coverage" not in ablate:
        # Coverage: the strongest page for every relevant concept first.
        for category in sorted(categories):
            ranked = sorted(pages, key=lambda p: (-(index.category_signal(p, category) + (2 if p.page_number in analysis_set else 0)), p.page_number))
            if ranked and index.category_signal(ranked[0], category) > 0:
                take(ranked[0].page_number)
    if use_analysis:
        for number in analysis:
            take(number)
    ranked = sorted(pages, key=lambda p: (-(index.score(p, weights) + (1.0 if p.page_number in analysis_set else 0)), p.page_number))
    for page in ranked:
        if index.score(page, weights) <= 0 and page.page_number not in analysis_set:
            break
        take(page.page_number)
        # Follow cross-references from what is already selected ("…المادة (37)").
        for number in list(chosen) if "refs" not in ablate else []:
            for target in index.references(by_number[number]):
                take(target)
    return ChatContext(pages=sorted((by_number[n] for n in chosen), key=lambda p: p.page_number), narrowed=True)


def before_change(original, pages, query, budget, *, priority_pages, cover_all, analysis_pages):
    return legacy_select_pages(pages, query, budget, priority_pages=priority_pages, cover_all=cover_all)


def current(original, pages, query, budget, *, priority_pages, cover_all, analysis_pages):
    return original(pages, query, budget, priority_pages=priority_pages, cover_all=cover_all)


def analysis_guided(original, pages, query, budget, *, priority_pages, cover_all, analysis_pages):
    return legacy_select_pages(pages, query, budget, priority_pages=list(priority_pages) + list(analysis_pages), cover_all=False)


def arabic_scoring(original, pages, query, budget, *, priority_pages, cover_all, analysis_pages):
    # Production passes the analysis pages as priorities for reviews; C must not use them.
    own = [p for p in priority_pages if p not in set(analysis_pages)]
    return _select(pages, query, budget, own, cover_all=cover_all, analysis=[], use_analysis=False)


def hybrid(original, pages, query, budget, *, priority_pages, cover_all, analysis_pages):
    return _select(pages, query, budget, list(priority_pages), cover_all=cover_all, analysis=list(analysis_pages), use_analysis=True)


def paragraphs(original, pages, query, budget, *, priority_pages, cover_all, analysis_pages):
    from app.services.contract_chat.paragraphs import select_units

    return select_units(pages, query, budget, priority_pages=priority_pages, cover_all=cover_all)


STRATEGIES = {"A0": before_change, "A": current, "B": analysis_guided, "C": arabic_scoring, "D": hybrid, "P": paragraphs}
