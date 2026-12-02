"""Paragraph-level context for long contracts (candidate, NOT used by the chat service).

Evaluated on the synthetic long-Arabic benchmark (scripts/chat-eval/RAG_CONTEXT_OPTIMIZATION_AUDIT.md):
same or better clause recall than page selection with about half the context. It is not wired into
`ChatService` because its effect on answers hasn't been measured with a model yet.

How it differs from `context.select_pages`:
- Contracts within the budget are still sent whole (as before), so "the contract has no such
  clause" stays answerable for them.
- Whole-document questions (conflicts, "is there a clause…") and questions that match no legal
  concept use `select_pages` unchanged: without a concept there is nothing safe to filter on.
- Otherwise it sends legal units (`segments.py`), not pages: the relevant units of priority pages,
  the three strongest units of each covered concept, then every other relevant unit by match
  score, within `unit_budget` characters. Every unit travels with what its meaning depends on:
  the start of a clause continued from the previous page (and its continuation), the unit a
  back-reference points to ("المشار إليها"), and articles it cites ("المادة (83)").
- A unit is relevant when it carries a signal of the question's legal concepts or a word of the
  question that is distinctive in this contract (in at most 30% of its units).

Excerpts are exact slices of the stored page text under their own page numbers, so quotes still
verify against the stored pages, and pages sent in part are reported as `excerpted`.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence

from app.models.contract import ContractPage
from app.services.contract_chat import context as page_context
from app.services.contract_chat.context import ChatContext
from app.services.contract_chat.segments import Segment, references, segment_pages

UNIT_BUDGET = 30_000
EXCERPT_SEPARATOR = "\n…\n"
# The concept words' stems with and without the article: context._stem strips only one prefix, so
# "فواتير" stems to واتير but "الفواتير" to فواتير. Only adds terms to the page-level vocabulary.
_CONCEPTS = {
    concept: words | {term for word in page_context._CONCEPT_WORDS[concept].split() for term in page_context._terms("ال" + word)}
    for concept, words in page_context._CONCEPTS.items()
}
_GLOBAL = re.compile(r"تعارض|تناقض|اختلاف|متسق|يتعارض|هل (يوجد|يوجد في|في|فيه|يتضمن|ينص)|conflict|inconsisten|is there|does the contract", re.I)
_BACK_REFERENCE = re.compile(r"المشار إليه|المشار اليه|المذكور|المذكورة|أعلاه|اعلاه|السابقة|السابق ذكره")


class ContractUnits:
    """The units of one contract and their term counts (built per message; nothing is cached)."""

    def __init__(self, pages: list[ContractPage]) -> None:
        self.segments = segment_pages(pages)
        self.by_page: dict[int, list[Segment]] = defaultdict(list)
        self.by_number: dict[int, list[Segment]] = defaultdict(list)
        for segment in self.segments:
            self.by_page[segment.page_number].append(segment)
            if segment.number is not None and not segment.continues:
                self.by_number[segment.number].append(segment)
        self.terms = {s.key: Counter(page_context._terms(s.text)) for s in self.segments}
        self.frequency = Counter(term for counts in self.terms.values() for term in counts)

    def score(self, segment: Segment, weights: dict[str, float]) -> float:
        counts, total = self.terms[segment.key], len(self.segments)
        return sum(
            weight * (1 + math.log(counts[term])) * math.log(1 + total / self.frequency[term])
            for term, weight in weights.items()
            if counts[term]
        )

    def signal(self, segment: Segment, concept: str) -> int:
        counts = self.terms[segment.key]
        return sum(counts[term] for term in _CONCEPTS[concept])

    def companions(self, segment: Segment) -> list[Segment]:
        """Units that must be sent with `segment` for its meaning to be complete."""
        out = []
        page = self.by_page[segment.page_number]
        previous_page = self.by_page.get(segment.page_number - 1)
        next_page = self.by_page.get(segment.page_number + 1)
        if segment.continues and previous_page:
            out.append(previous_page[-1])
        if segment is page[-1] and next_page and next_page[0].continues:
            out.append(next_page[0])
        body = segment.text.split("\n", 1)[-1] if segment.number is not None else segment.text
        refers_back = _BACK_REFERENCE.search(body) or (segment.number is None and not segment.continues and body.lstrip().startswith("و"))
        if refers_back:
            before = page[segment.index - 1] if segment.index > 0 else (previous_page[-1] if previous_page else None)
            if before is not None:
                out.append(before)
        for number in references(body) - {segment.number}:
            out.extend(self.by_number.get(number, []))
        return out


def _plan(query: str, cover_all: bool, units: ContractUnits):
    """Production's query weights and covered concepts, with the completed vocabulary."""
    query_terms = page_context._terms(query)
    concepts = {c for c, words in _CONCEPTS.items() if words.intersection(query_terms)}
    weights = dict.fromkeys(query_terms, 1.0)
    for concept in concepts:
        for term in _CONCEPTS[concept]:
            weights.setdefault(term, 0.5)
    if cover_all:
        covered = set(_CONCEPTS)
    elif concepts and page_context._BROAD.search(" ".join(query_terms)):
        covered = concepts.union(*(page_context._RELATED.get(c, ()) for c in concepts))
    else:
        covered = set()
    distinctive = {t for t in query_terms if 0 < units.frequency[t] <= 0.3 * len(units.segments)}
    return weights, concepts | covered, covered, distinctive


def select_units(
    pages: list[ContractPage],
    query: str,
    budget_chars: int,
    *,
    priority_pages: Sequence[int] = (),
    cover_all: bool = False,
    unit_budget: int = UNIT_BUDGET,
) -> ChatContext:
    """Same signature and result type as `context.select_pages`."""
    if sum(len(page.text) for page in pages) <= budget_chars:
        return ChatContext(pages=pages, narrowed=False)
    chosen = choose_units(pages, query, priority_pages=priority_pages, cover_all=cover_all, unit_budget=unit_budget)
    if chosen is None:
        return page_context.select_pages(pages, query, budget_chars, priority_pages=priority_pages, cover_all=cover_all)
    return _excerpts(pages, chosen)


def choose_units(
    pages: list[ContractPage],
    query: str,
    *,
    priority_pages: Sequence[int] = (),
    cover_all: bool = False,
    unit_budget: int = UNIT_BUDGET,
) -> dict[str, Segment] | None:
    """The units to send, or None when page selection should be used instead."""
    units = ContractUnits(pages)
    weights, concepts, covered, distinctive = _plan(query, cover_all, units)
    if not cover_all and (_GLOBAL.search(query) or not concepts):
        return None

    def relevant(segment: Segment) -> bool:
        counts = units.terms[segment.key]
        return any(counts[t] for t in distinctive) or any(units.signal(segment, c) for c in concepts)

    chosen: dict[str, Segment] = {}
    used = 0

    def take(segment: Segment) -> None:
        nonlocal used
        # A unit and its companions go together or not at all; anything already chosen isn't counted twice.
        group = list({s.key: s for s in [segment, *units.companions(segment)] if s.key not in chosen}.values())
        size = sum(len(s.text) for s in group)
        if group and used + size <= unit_budget:
            chosen.update((s.key, s) for s in group)
            used += size

    for number in priority_pages:
        for segment in units.by_page.get(number, []):
            if relevant(segment):
                take(segment)
    for concept in sorted(covered):
        strongest = sorted((s for s in units.segments if units.signal(s, concept)),
                           key=lambda s: (-units.signal(s, concept), s.page_number, s.index))
        for segment in strongest[:3]:
            take(segment)
    for segment in sorted((s for s in units.segments if relevant(s)), key=lambda s: (-units.score(s, weights), s.page_number, s.index)):
        take(segment)
    return chosen or None


def excerpt_spans(chosen: dict[str, Segment]) -> dict[int, list[tuple[int, int]]]:
    """Character spans per page, adjacent units merged."""
    spans: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for segment in sorted(chosen.values(), key=lambda s: (s.page_number, s.start)):
        parts = spans[segment.page_number]
        if parts and parts[-1][1] == segment.start:
            parts[-1] = (parts[-1][0], segment.end)
        else:
            parts.append((segment.start, segment.end))
    return dict(spans)


def _excerpts(pages: list[ContractPage], chosen: dict[str, Segment]) -> ChatContext:
    by_number = {page.page_number: page for page in pages}
    sent, partial = [], []
    for number, parts in sorted(excerpt_spans(chosen).items()):
        page = by_number[number]
        text = EXCERPT_SEPARATOR.join(page.text[a:b].strip("\n") for a, b in parts)
        if parts != [(0, len(page.text))]:
            partial.append(number)
        # A transient copy: the stored page is never modified.
        sent.append(ContractPage(page_number=number, text=text, character_count=len(text)))
    return ChatContext(pages=sent, narrowed=True, excerpted=tuple(partial))
