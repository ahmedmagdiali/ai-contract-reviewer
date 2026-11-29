"""Verification that AI-cited quotes really appear in the contract.

Every item carrying `source_text` is checked against the extracted page text. Verified items get
`source_verified = true` (and a corrected page number if the quote is on another page);
unverifiable quotes are kept but flagged, and the UI marks them as not found in the document.
This is what keeps the "never invent clauses" rule enforceable rather than hoped for.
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


def ground_output(output: dict[str, Any], pages: dict[int, str], *, has_native_pages: bool) -> dict[str, Any]:
    """Annotate every item with `source_text` in place and return the output."""
    normalized_pages = {number: normalize(text) for number, text in pages.items()}

    def visit(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if "source_text" in node:
                _ground_item(node, normalized_pages, has_native_pages)
            for value in node.values():
                if isinstance(value, (list, dict)):
                    visit(value)

    visit(output)
    return output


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
