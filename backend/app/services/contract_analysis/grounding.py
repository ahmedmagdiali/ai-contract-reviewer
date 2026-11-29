"""Verification that AI-cited quotes really appear in the contract.

Every item carrying `source_text` is checked against the extracted page text. Verified items get
`source_verified = true` (and a corrected page number if the quote is on another page);
unverifiable quotes are kept but flagged, and the UI marks them as not found in the document.
This is what keeps the "never invent clauses" rule enforceable rather than hoped for.

Numbers in factual fields (amounts, dates, deadlines) are checked too: a model can quote a real
sentence yet report a different amount. Every number in those fields must appear in the cited
page (or anywhere in the contract when the quote is unverified); fields that fail are listed in
`unverified_fields` so the UI can tell the user to check them.
"""

import re
import unicodedata
from typing import Any

# Arabic diacritics (tashkeel) and tatweel vary between the PDF text layer and model output.
_ARABIC_MARKS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_PUNCTUATION_MAP = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "–": "-", "—": "-", " ": " "})
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)
_ELLIPSIS = re.compile(r"\.\.\.|…")
MIN_FRAGMENT_CHARS = 8
# Fields whose numbers are factual claims about the contract.
NUMERIC_FACT_FIELDS = ("amount", "due", "deadline", "date", "date_text", "total_contract_value")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# A number with optional thousands/decimal separators: "5,000", "4.000,50", "2027", "30".
_NUMBER = re.compile(r"\d+(?:[.,\u066b\u066c]\d+)*")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION_MAP).casefold()
    text = _ARABIC_MARKS.sub("", text)
    # Compare words only: line breaks, hyphenation spacing and punctuation differ between sources.
    return " ".join(_NON_WORD.sub(" ", text).split())


def _quote_on_page(quote: str, page_text: str) -> bool:
    fragments = [normalize(part) for part in _ELLIPSIS.split(quote)]
    fragments = [fragment for fragment in fragments if fragment]
    if not fragments or sum(len(fragment) for fragment in fragments) < MIN_FRAGMENT_CHARS:
        return False
    position = 0
    for fragment in fragments:
        found = page_text.find(fragment, position)
        if found < 0:
            return False
        position = found + len(fragment)
    return True


def numbers_in(text: str) -> set[str]:
    """Numbers as canonical digit strings: separators removed, leading zeros dropped."""
    found = set()
    for match in _NUMBER.findall(text.translate(_ARABIC_DIGITS)):
        digits = re.sub(r"\D", "", match).lstrip("0") or "0"
        found.add(digits)
        # "01" in an ISO date and "1" in prose are the same day; "5,000" and "5000" the same amount.
        for part in re.split(r"[.,\u066b\u066c]", match):
            found.add(part.lstrip("0") or "0")
    return found


def ground_output(output: dict[str, Any], pages: dict[int, str], *, has_native_pages: bool) -> dict[str, Any]:
    """Annotate every item with `source_text` in place and return the output."""
    normalized_pages = {number: normalize(text) for number, text in pages.items()}
    page_numbers = {number: numbers_in(text) for number, text in pages.items()}
    all_numbers = set().union(*page_numbers.values()) if page_numbers else set()

    def visit(node: Any, is_root: bool = False) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if "source_text" in node:
                _ground_item(node, normalized_pages, has_native_pages)
            if "source_text" in node or is_root:
                scope = page_numbers.get(node.get("page_number")) if node.get("source_verified") else None
                _check_numeric_facts(node, scope if scope is not None else all_numbers)
            for value in node.values():
                if isinstance(value, (list, dict)):
                    visit(value)

    visit(output, is_root=True)
    return output


def _check_numeric_facts(item: dict[str, Any], available: set[str]) -> None:
    unverified = [
        field
        for field in NUMERIC_FACT_FIELDS
        if isinstance(item.get(field), str) and not numbers_in(item[field]) <= available
    ]
    if unverified or any(field in item for field in NUMERIC_FACT_FIELDS):
        item["unverified_fields"] = unverified


def _ground_item(item: dict[str, Any], pages: dict[int, str], has_native_pages: bool) -> None:
    quote = item.get("source_text")
    cited = item.get("page_number")
    item["source_verified"] = False
    if not quote:
        item["page_number"] = None
        return

    candidates = ([cited] if cited in pages else []) + [number for number in pages if number != cited]
    for number in candidates:
        if _quote_on_page(quote, pages[number]):
            item["source_verified"] = True
            item["page_number"] = number if has_native_pages else None
            return
    # Not found anywhere: keep the model's text (flagged) but drop its page claim.
    item["page_number"] = None
