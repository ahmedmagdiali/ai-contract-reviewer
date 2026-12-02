"""Verification that AI-cited quotes really appear in the contract.

Every item carrying `source_text` is checked against the extracted page text. Verified items get
`source_verified = true` (and a corrected page number if the quote is on another page);
unverifiable quotes are kept but flagged, and the UI marks them as not found in the document.
This is what keeps the "never invent clauses" rule enforceable rather than hoped for.

`source_verified` means the quoted passage exists, nothing more: it does not show that the item's
title, description or risk level follow from the quote. The checks below catch some, not all, of
the ways a real quote can carry a wrong claim:

- Numbers. Every number in a factual field (amounts, dates, deadlines, descriptions, obligations,
  clause summaries) must appear in the cited page (or anywhere in the contract when the quote is
  unverified); fields that fail are listed in `unverified_fields`. For a verified quote, a number
  that is on the page but not in the item's own quote is listed in `not_in_quote_fields`: it may
  come from another clause (a termination period reported as a renewal notice). Root-level date
  facts that carry no quote (`term_length`, `notice_period`, `renewal_terms`) are checked against
  the whole contract. Article, clause and page references are not treated as claims.
- Quotes joined with "…" must come from one clause (see `_quote_on_page`).
- `review_flags` lists deterministic contradictions between a claim and its quote (consistency.py).

All of these are warnings: nothing is removed from the output.
"""

import re
import unicodedata
from collections.abc import Callable
from typing import Any

from app.services.contract_analysis.consistency import review_flags
from app.services.contract_chat.segments import segment_page

# Arabic diacritics (tashkeel) and tatweel vary between the PDF text layer and model output.
_ARABIC_MARKS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_PUNCTUATION_MAP = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "–": "-", "—": "-", " ": " "})
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
_ELLIPSIS = re.compile(r"\.\.\.|…")
MIN_FRAGMENT_CHARS = 8
# A quote joined with "…": each part must be substantial (a 7-character "90 days" can be found next to
# almost anything), and when the page has no recognisable clause boundaries, parts may be at most this
# far apart in the normalised page text.
MIN_ELLIPSIS_FRAGMENT_CHARS = 12
MAX_ELLIPSIS_GAP_CHARS = 300
# Fields whose numbers are factual claims about the contract.
NUMERIC_FACT_FIELDS = ("amount", "due", "deadline", "date", "date_text", "total_contract_value")
# Free-text fields of quoted items whose numbers are also claims (article/page references excluded).
DESCRIPTIVE_FACT_FIELDS = ("title", "description", "obligation", "summary")
# Root-level facts without a quote of their own (dates module), checked against the whole contract.
ROOT_FACT_FIELDS = ("term_length", "notice_period", "renewal_terms")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# A number with optional thousands/decimal separators: "5,000", "4.000,50", "2027", "30".
_NUMBER = re.compile(r"\d+(?:[.,٫٬]\d+)*")
# "المادة (12)", "البند 3.2", "بنود 110، 165 و178", "Article 4", "pages 7 and 9": references, not values.
_NUM = r"\(?\s*[\d\u0660-\u0669]+(?:[.\-][\d\u0660-\u0669]+)*\s*\)?"
_REFERENCE = re.compile(
    r"(?:(?:ال)?(?:مادة|ماده|مواد|بند|بنود|فقرة|فقره|فقرات|صفحة|صفحه|صفحات)|\b(?:articles?|clauses?|sections?|pages?|pp?\.))"
    rf"\s*(?:رقم\s*)?{_NUM}(?:\s*(?:[،,]|و|and|&)\s*{_NUM})*",
    re.IGNORECASE,
)
# Cardinal numbers written as single words, in the contract text only (so "thirty days" in a quote
# supports "30 days" in a claim). Compound amounts in words ("خمسون ألف") are not parsed.
_NUMBER_WORDS = {
    **dict.fromkeys(("one", "واحد", "واحدة"), "1"), **dict.fromkeys(("two", "اثنان", "اثنين", "اثنتان", "اثنتين"), "2"),
    **dict.fromkeys(("three", "ثلاثة", "ثلاث"), "3"), **dict.fromkeys(("four", "أربعة", "أربع", "اربعة", "اربع"), "4"),
    **dict.fromkeys(("five", "خمسة", "خمس"), "5"), **dict.fromkeys(("six", "ستة", "ست"), "6"),
    **dict.fromkeys(("seven", "سبعة", "سبع"), "7"), **dict.fromkeys(("eight", "ثمانية", "ثماني", "ثمان"), "8"),
    **dict.fromkeys(("nine", "تسعة", "تسع"), "9"), **dict.fromkeys(("ten", "عشرة", "عشر"), "10"),
    "eleven": "11", "twelve": "12", "fifteen": "15",
    **dict.fromkeys(("twenty", "عشرون", "عشرين"), "20"), **dict.fromkeys(("thirty", "ثلاثون", "ثلاثين"), "30"),
    **dict.fromkeys(("forty", "أربعون", "أربعين", "اربعون", "اربعين"), "40"),
    **dict.fromkeys(("fifty", "خمسون", "خمسين"), "50"), **dict.fromkeys(("sixty", "ستون", "ستين"), "60"),
    **dict.fromkeys(("seventy", "سبعون", "سبعين"), "70"), **dict.fromkeys(("eighty", "ثمانون", "ثمانين"), "80"),
    **dict.fromkeys(("ninety", "تسعون", "تسعين"), "90"), **dict.fromkeys(("hundred", "مائة", "مئة"), "100"),
}
# Month names, so "1 يوليو 2027" supports "2027-07-01". Hijri months only where the name is one
# unambiguous word (not صفر, which also means zero, nor the two-word Rabi'/Jumada months).
_MONTHS = {
    **dict.fromkeys(("january", "jan", "يناير", "محرم"), "1"), **dict.fromkeys(("february", "feb", "فبراير"), "2"),
    **dict.fromkeys(("march", "mar", "مارس"), "3"), **dict.fromkeys(("april", "apr", "أبريل", "ابريل"), "4"),
    **dict.fromkeys(("may", "مايو"), "5"), **dict.fromkeys(("june", "jun", "يونيو"), "6"),
    **dict.fromkeys(("july", "jul", "يوليو", "رجب"), "7"), **dict.fromkeys(("august", "aug", "أغسطس", "اغسطس", "شعبان"), "8"),
    **dict.fromkeys(("september", "sep", "sept", "سبتمبر", "رمضان"), "9"),
    **dict.fromkeys(("october", "oct", "أكتوبر", "اكتوبر", "شوال"), "10"),
    **dict.fromkeys(("november", "nov", "نوفمبر"), "11"), **dict.fromkeys(("december", "dec", "ديسمبر"), "12"),
}
_WORD = re.compile(r"\w+")
_ARTICLE_PREFIX = ("وال", "بال", "لل", "ال", "و", "ب", "ل")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION_MAP).casefold()
    text = _ARABIC_MARKS.sub("", text)
    # Compare words only: line breaks, hyphenation spacing and punctuation differ between sources.
    return " ".join(_NON_WORD.sub(" ", text).split())


def _in_order(fragments: list[str], text: str, max_gap: int | None) -> bool:
    """Fragments occur in order in `text`, each within `max_gap` characters of the previous one."""
    first = text.find(fragments[0])
    while first >= 0:
        position, ok = first + len(fragments[0]), True
        for fragment in fragments[1:]:
            found = text.find(fragment, position)
            if found < 0 or (max_gap is not None and found - position > max_gap):
                ok = False
                break
            position = found + len(fragment)
        if ok:
            return True
        if max_gap is None:
            return False  # the earliest start leaves the most room; a later one can't do better
        first = text.find(fragments[0], first + 1)
    return False


def _quote_on_page(quote: str, page_text: str, clauses: Callable[[], list[str]] | None = None) -> bool:
    """`page_text` is normalised; `clauses` returns the page's normalised legal units (segments.py)."""
    fragments = [normalize(part) for part in _ELLIPSIS.split(quote)]
    fragments = [fragment for fragment in fragments if fragment]
    if not fragments or sum(len(fragment) for fragment in fragments) < MIN_FRAGMENT_CHARS:
        return False
    if len(fragments) == 1:
        return fragments[0] in page_text
    # Joined with "…": every part substantial, all from one clause.
    if any(len(fragment) < MIN_ELLIPSIS_FRAGMENT_CHARS for fragment in fragments):
        return False
    units = clauses() if clauses else []
    if len(units) > 1:
        # The page has recognisable clause boundaries: the parts must share one clause.
        return any(_in_order(fragments, unit, None) for unit in units)
    return _in_order(fragments, page_text, MAX_ELLIPSIS_GAP_CHARS)


def numbers_in(text: str) -> set[str]:
    """Numbers as canonical digit strings: separators removed, leading zeros dropped."""
    found = set()
    for match in _NUMBER.findall(text.translate(_ARABIC_DIGITS)):
        digits = re.sub(r"\D", "", match).lstrip("0") or "0"
        found.add(digits)
        # "01" in an ISO date and "1" in prose are the same day; "5,000" and "5000" the same amount.
        for part in re.split(r"[.,٫٬]", match):
            found.add(part.lstrip("0") or "0")
    return found


def _word_numbers(text: str) -> set[str]:
    found = set()
    for word in _WORD.findall(_ARABIC_MARKS.sub("", text.casefold())):
        if word in _NUMBER_WORDS or word in _MONTHS:
            found.add(_NUMBER_WORDS.get(word) or _MONTHS[word])
            continue
        for prefix in _ARTICLE_PREFIX:
            if word.startswith(prefix) and word[len(prefix):] in _NUMBER_WORDS:
                found.add(_NUMBER_WORDS[word[len(prefix):]])
                break
    return found


def source_numbers(text: str) -> set[str]:
    """Numbers a contract text supports: digits, single number words and month names."""
    return numbers_in(text) | _word_numbers(text)


def claimed_numbers(text: str) -> set[str]:
    """Numbers a claim states, leaving out article, clause and page references."""
    return numbers_in(_REFERENCE.sub(" ", text))


def ground_output(output: dict[str, Any], pages: dict[int, str], *, has_native_pages: bool) -> dict[str, Any]:
    """Annotate every item with `source_text` in place and return the output."""
    normalized_pages = {number: normalize(text) for number, text in pages.items()}
    all_numbers = set().union(*(source_numbers(text) for text in pages.values())) if pages else set()
    clause_cache: dict[int, list[str]] = {}

    def clauses(number: int) -> Callable[[], list[str]]:
        def load() -> list[str]:
            if number not in clause_cache:
                clause_cache[number] = [normalize(segment.text) for segment in segment_page(number, pages[number])]
            return clause_cache[number]

        return load

    def visit(node: Any, is_root: bool = False) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if "source_text" in node:
                _ground_item(node, normalized_pages, clauses, has_native_pages)
                verified = bool(node.get("source_verified"))
                quote = source_numbers(node["source_text"]) if verified else None
                _check_numeric_facts(node, all_numbers, quote, NUMERIC_FACT_FIELDS + DESCRIPTIVE_FACT_FIELDS)
                if verified:
                    flags = review_flags(node)
                    if flags:
                        node["review_flags"] = flags
            elif is_root:
                _check_numeric_facts(node, all_numbers, None, NUMERIC_FACT_FIELDS + ROOT_FACT_FIELDS)
            for value in node.values():
                if isinstance(value, (list, dict)):
                    visit(value)

    visit(output, is_root=True)
    return output


def _check_numeric_facts(item: dict[str, Any], available: set[str], quote: set[str] | None, fields: tuple[str, ...]) -> None:
    """`available`: numbers of the whole contract; `quote`: of the item's own verified quote, None
    when there is no verified quote."""
    unverified, not_in_quote, checked = [], [], False
    for field in fields:
        value = item.get(field)
        if not isinstance(value, str):
            continue
        claimed = claimed_numbers(value)
        if field in NUMERIC_FACT_FIELDS or field in ROOT_FACT_FIELDS:
            checked = True
        elif not claimed:
            continue  # a description without numbers makes no numeric claim
        checked = True
        if not claimed <= available:
            unverified.append(field)
        elif quote is not None and not claimed <= quote:
            not_in_quote.append(field)
    # Kept for compatibility: items with an amount/date field always carry the (possibly empty) list.
    if checked or any(field in item for field in NUMERIC_FACT_FIELDS):
        item["unverified_fields"] = unverified
    if not_in_quote:
        item["not_in_quote_fields"] = not_in_quote


def _ground_item(item: dict[str, Any], pages: dict[int, str], clauses, has_native_pages: bool) -> None:
    quote = item.get("source_text")
    cited = item.get("page_number")
    item["source_verified"] = False
    if not quote:
        item["page_number"] = None
        return

    candidates = ([cited] if cited in pages else []) + [number for number in pages if number != cited]
    for number in candidates:
        if _quote_on_page(quote, pages[number], clauses(number)):
            item["source_verified"] = True
            item["page_number"] = number if has_native_pages else None
            return
    # Not found anywhere: keep the model's text (flagged) but drop its page claim.
    item["page_number"] = None
