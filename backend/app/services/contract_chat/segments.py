"""Splits stored contract pages into legal units (articles, numbered clauses, notes).

Experimental: used by the retrieval evaluation (scripts/chat-eval/arabic_long/rag_eval.py), not by
production page selection. A segment is always an exact slice of the stored page text, so a quote
taken from it verifies against that page, and it keeps its page number and character offsets.

A page is split only where a new unit starts: a heading line ("المادة (12): …", "البند ٣:", "Article 4:",
"ملاحظة: …") or a numbered clause line ("12.", "(٣)") that follows the end of a sentence. Line wraps
and sentence ends never split a segment, so a clause stays with its conditions and exceptions; a
wrapped line that happens to start with "(24) شهراً" or "المادة (83)." (a cross-reference) is not a
new unit. A page with no recognisable unit starts stays one segment. Text before the first heading
of a page continues the previous page's last unit and is marked `continues`, so a clause that
crosses a page boundary can be sent whole.
"""

import re
from dataclasses import dataclass

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MARKS = re.compile(r"[ً-ٰٟـ]")
_LEAD = r"^\W{0,2}\w?\W?"  # extraction sometimes puts a stray mark or letter first ("اًلمادة")
# A heading: unit word, number, then a colon or dash (a cross-reference is followed by "." or "،").
_HEADING = re.compile(
    _LEAD + r"(?:(?:ال)?(?:مادة|ماده|بند|فقرة|فقره)\s*(?:رقم\s*)?\(?\s*([0-9]+)\s*\)?\s*[:\-–]"
    r"|(?:article|clause|section)\s+([0-9]+)\s*[:.\-–]"
    r"|(?:ملاحظة|ملاحظه|تنبيه|note)\s*[\w\s]{0,20}:)",
    re.IGNORECASE,
)
# A heading with Latin words, reordered by the PDF's text layer: ")Limitation of Liability( ): … 92( المادة".
_REVERSED_HEADING = re.compile(r"\):\s.*[0-9]+\s*\(\s*(?:ال)?(?:مادة|ماده|بند)\s*$")
# A numbered clause: "12. …", "(3) …", "4- …"; only after a line that ends a sentence.
_NUMBERED = re.compile(_LEAD + r"\(?([0-9]{1,3})\s*[).\-]\s")
_SENTENCE_END = re.compile(r"[.:؛;!؟?]\s*$")
_REFERENCE = re.compile(r"(?:ال)?(?:مادة|ماده|بند)\s*(?:رقم\s*)?\(?\s*([0-9]+)\s*\)?|(?:article|clause|section)\s+([0-9]+)", re.IGNORECASE)


@dataclass(frozen=True)
class Segment:
    page_number: int
    index: int  # position on its page; (page_number, index) is a stable identifier
    start: int  # character offsets in the stored page text
    end: int
    text: str  # exactly page.text[start:end]
    number: int | None  # article or clause number when the unit has one
    continues: bool  # text at the top of a page that continues the previous page's unit

    @property
    def key(self) -> str:
        return f"p{self.page_number}-s{self.index}"


def _plain(text: str) -> str:
    return _MARKS.sub("", text).translate(_DIGITS)


def unit_start(line: str, previous: str | None = None) -> tuple[bool, int | None]:
    """Whether `line` starts a new unit, and its number. `previous`: the line before it on the page
    (None at the top of a page)."""
    plain = _plain(line).strip()
    match = _HEADING.match(plain)
    if match:
        number = next((group for group in match.groups() if group), None)
        return True, int(number) if number else None
    if _REVERSED_HEADING.search(plain):
        return True, None  # its digits are reordered too, so the number is unknown
    match = _NUMBERED.match(plain)
    if match and (previous is None or not previous.strip() or _SENTENCE_END.search(_plain(previous))):
        return True, int(match.group(1))
    return False, None


def references(text: str) -> set[int]:
    """Article or clause numbers a text refers to ("…المحددة في المادة (83)")."""
    return {int(a or b) for a, b in _REFERENCE.findall(_plain(text))}


def segment_page(page_number: int, text: str, previous_line: str | None = None) -> list[Segment]:
    """`previous_line`: the last line of the previous page, so "(60) يوماً…" continuing a sentence cut
    by the page break isn't taken for a numbered clause."""
    starts: list[tuple[int, int | None]] = []
    offset = 0
    previous = previous_line
    for line in text.splitlines(keepends=True):
        if line.strip():
            is_start, number = unit_start(line, previous)
            if is_start:
                starts.append((offset, number))
            previous = line
        offset += len(line)
    # Text before the first unit start continues the previous page's last unit.
    continues = not starts or bool(text[: starts[0][0]].strip())
    if not starts or starts[0][0] > 0:
        starts.insert(0, (0, None))
    segments = []
    for index, (start, number) in enumerate(starts):
        end = starts[index + 1][0] if index + 1 < len(starts) else len(text)
        if not text[start:end].strip():
            continue
        segments.append(Segment(page_number, len(segments), start, end, text[start:end], number,
                                index == 0 and continues and page_number > 1))
    return segments


def segment_pages(pages) -> list[Segment]:
    """All segments of a contract in document order (pages: objects with page_number and text)."""
    segments: list[Segment] = []
    previous_line = None
    for page in sorted(pages, key=lambda p: p.page_number):
        segments.extend(segment_page(page.page_number, page.text, previous_line))
        lines = [line for line in page.text.splitlines() if line.strip()]
        previous_line = lines[-1] if lines else previous_line
    return segments
