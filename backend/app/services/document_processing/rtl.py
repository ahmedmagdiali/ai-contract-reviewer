"""Reconstruction of right-to-left (Arabic) lines from PDF glyph positions.

PDF stores where each glyph is drawn, not the order a reader reads it. Many producers (Chrome,
MuPDF, ReportLab) emit right-to-left text as left-to-right visual fragments, so plain extraction
puts numbers, percentages and Latin names in the wrong place within an Arabic line
("قدرها5,000 : يدفع العميل مبلغ2 المادة"), which once led to a false AI finding.

For lines that are mostly Arabic, this module rebuilds logical order from positions:
1. Merge line fragments that share a baseline (some producers emit one fragment per bidi run).
2. Group zero-width characters with the glyph they belong to: a ligature glyph ("لا", "ريال") is
   one wide character plus zero-width ones placed exactly on its edge, emitted in visual order,
   so the group is reversed.
3. Order glyphs right to left, which is logical order for Arabic.
4. Reverse runs of left-to-right text (digits, Latin words with their separators) back.
5. Repair brackets stored as their mirrored code points.
   (Step 2 also drops the placeholder space Chrome writes for a letter-plus-mark glyph.)
6. Repair two artefacts of how fonts map ligature glyphs: a final alef lost from "اً" (tanween fath
   is written on an alef except after ة/ى/ء/ا), and a space before Arabic punctuation.

Lines that are mostly Latin are returned unchanged, and pages without Arabic never come here.
Measured on 9 PDFs from 3 producers and 7 fonts: average line similarity to the source text rose
from 0.67 to 0.99, and all 63 lines carry their numbers correctly (33/63 before).
"""

import re

ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
_LATIN = re.compile(r"[A-Za-z]")
_ARABIC_LETTER = re.compile(r"[\u0621-\u064a\u0671-\u06d3]")
_DIGITS = re.compile(r"[0-9\u0660-\u0669\u06f0-\u06f9]+")
_LATIN_WORD = re.compile(r"[A-Za-z\u00c0-\u024f0-9]+")
# Separators kept inside a left-to-right run: between digits ("5,000", "2027/01/15") or between
# Latin words ("Acme Software LLC"). A space between a number and a Latin word is not joined: in a
# right-to-left line "5,000 USD" and "USD 5,000" are drawn identically, so the pair is read right to
# left, which keeps the number next to its word either way.
_DIGIT_JOINERS = set(",.:/-")
_LATIN_JOINERS = set(",.:/-\u2013 '\u2019_@&+")
_ZERO_WIDTH = 0.05
# Parts of one ligature glyph sit exactly on that glyph's edge; a mark on a neighbouring glyph is
# merely close (e.g. 0.18 pt away), so attachment needs a near-exact match.
_EDGE_TOLERANCE = 0.02
# A lam drawn inside a lam-alef ligature that is written as alef first (seen 0.11 pt off its edge).
_LAM_ALEF_TOLERANCE = 0.25
_ALEFS = set("اأإآ")
# Word-final tanween fath on a letter that takes the alef spelling ("يومً" -> "يوماً").
_LOST_TANWEEN_ALEF = re.compile(r"([\u0628-\u064a])(?<![\u0629\u0649])\u064b(?=$|[\s.,،؛:!?؟)\]»])")
_REPEATED_SPACES = re.compile(r" {2,}")
_SPACE_BEFORE_ARABIC_PUNCTUATION = re.compile(r"(?<=[\u0621-\u0652]) +(?=[،؛])")
_OPEN, _CLOSE = "([{", ")]}"
_SWAP_BRACKETS = str.maketrans("()[]{}", ")(][}{")

Char = tuple[str, float, float]  # (character, x0, x1)


def is_rtl_line(text: str) -> bool:
    return len(ARABIC.findall(text)) > len(_LATIN.findall(text))


def _clusters(chars: list[Char]) -> list[Char]:
    count = len(chars)
    owner = list(range(count))
    placeholders = _placeholder_spaces(chars)
    i = 0
    while i < count:
        if chars[i][2] - chars[i][1] > _ZERO_WIDTH:
            i += 1
            continue
        j = i
        while j < count and chars[j][2] - chars[j][1] <= _ZERO_WIDTH:
            j += 1
        position = chars[i][1]
        candidates = []
        if j < count and abs(chars[j][2] - position) < _EDGE_TOLERANCE:  # next glyph's right edge
            candidates.append((abs(chars[j][2] - position), 0, j))
        if i > 0 and abs(chars[i - 1][1] - position) < _EDGE_TOLERANCE:  # previous glyph's left edge
            candidates.append((abs(chars[i - 1][1] - position), 1, i - 1))
        elif i > 0 and chars[i][0] == "ل" and chars[i - 1][0] in _ALEFS and abs(chars[i - 1][1] - position) < _LAM_ALEF_TOLERANCE:
            # "لا" written as a wide alef followed by a zero-width lam just off its left edge.
            candidates.append((abs(chars[i - 1][1] - position), 1, i - 1))
        # A placeholder space stands for the glyph these parts belong to. Otherwise the closest edge
        # wins; on a tie the following glyph (ligature parts precede their glyph).
        candidates.sort(key=lambda c: (c[2] not in placeholders, c[0], c[1]))
        target = candidates[0][2] if candidates else i
        for k in range(i, j):
            owner[k] = target
        i = j

    groups: dict[int, list[int]] = {}
    for index in range(count):
        groups.setdefault(owner[index], []).append(index)
    clusters = []
    for members in groups.values():
        members.sort()
        wide = [m for m in members if chars[m][2] - chars[m][1] > _ZERO_WIDTH] or members
        text = "".join(chars[m][0] for m in members if m not in placeholders)
        if len(members) > 1 and ARABIC.search(text):
            text = text[::-1]  # multi-character glyphs in RTL text arrive in visual order
        clusters.append((text, min(chars[m][1] for m in wide), max(chars[m][2] for m in wide)))
    return clusters


def _placeholder_spaces(chars: list[Char]) -> set[int]:
    """Spaces that stand for a glyph, not a word break.

    Chrome writes a glyph combining a letter and its mark ("يُ", "دّ", "وّ") as a space carrying the
    glyph's width, followed by the letter and mark at zero width on the space's left edge
    ("يقدّ م" for "يقدّم"), sometimes with a second, narrow space after them ("المز وّد"). A real
    space can also be followed by zero-width letters (the alef of "لا" at the start of the next
    word), but those sit exactly on the next glyph's edge and belong to it, so the space is kept.
    A space *after* such letters is a placeholder only if it is clearly narrower than the line's
    ordinary spaces (a real space after a word-final "يُ" has the ordinary width).
    """
    def zero_width(n: int) -> bool:
        return 0 <= n < len(chars) and chars[n][2] - chars[n][1] <= _ZERO_WIDTH

    def run(start: int, step: int) -> list[int]:
        indices = []
        while zero_width(start):
            indices.append(start)
            start += step
        return indices

    spaces = [k for k, char in enumerate(chars) if char[0] == " "]
    before, after = set(), set()
    for k in spaces:
        following = run(k + 1, 1)
        if following and any(_ARABIC_LETTER.match(chars[n][0]) for n in following):
            position = chars[following[0]][1]
            nxt = following[-1] + 1
            owned_by_next = nxt < len(chars) and chars[nxt][0] != " " and abs(chars[nxt][2] - position) < _EDGE_TOLERANCE
            if abs(chars[k][1] - position) < _EDGE_TOLERANCE and not owned_by_next:
                before.add(k)
        preceding = run(k - 1, -1)
        if preceding and any(_ARABIC_LETTER.match(chars[n][0]) for n in preceding):
            if abs(chars[k][2] - chars[preceding[0]][1]) < _EDGE_TOLERANCE:
                after.add(k)
    ordinary = sorted(chars[k][2] - chars[k][1] for k in spaces if k not in before | after)
    narrow = {k for k in after if ordinary and chars[k][2] - chars[k][1] < 0.9 * ordinary[len(ordinary) // 2]}
    return before | narrow


def _kind(text: str) -> str | None:
    if _DIGITS.fullmatch(text):
        return "digit"
    if _LATIN_WORD.fullmatch(text):
        return "latin"
    return None


def _run_end(texts: list[str], kinds: list[str | None], start: int) -> int:
    """Last index of the left-to-right run that starts at `start` (in right-to-left order)."""
    kind = kinds[start]
    joiners = _DIGIT_JOINERS if kind == "digit" else _LATIN_JOINERS
    end = start
    k = start + 1
    while k < len(texts):
        # Directly adjacent digits and Latin letters ("ISO9001") form one run.
        if kinds[k] == kind or (kinds[k] is not None and k == end + 1):
            end = k
            k += 1
            continue
        # Separators join only when the same kind of text continues after them.
        m = k
        while m < len(texts) and texts[m] in joiners:
            m += 1
        if k < m < len(texts) and kinds[m] == kind:
            end = m
            k = m + 1
            continue
        break
    return end


def rtl_line_text(chars: list[Char]) -> str:
    clusters = sorted(_clusters(chars), key=lambda cluster: -(cluster[1] + cluster[2]) / 2)
    texts = [cluster[0] for cluster in clusters]
    kinds = [_kind(text) for text in texts]
    i = 0
    while i < len(texts):
        if kinds[i] is None:
            i += 1
            continue
        j = _run_end(texts, kinds, i)
        texts[i : j + 1] = texts[i : j + 1][::-1]
        kinds[i : j + 1] = kinds[i : j + 1][::-1]
        i = j + 1
    text = fix_mirrored_brackets("".join(texts))
    text = _LOST_TANWEEN_ALEF.sub("\\1\u0627\u064b", text)
    text = _SPACE_BEFORE_ARABIC_PUNCTUATION.sub("", text)
    return _REPEATED_SPACES.sub(" ", text)


def _balanced(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def fix_mirrored_brackets(text: str) -> str:
    """Some producers store the mirrored glyph's code point for brackets in RTL text."""
    if any(ch in _OPEN or ch in _CLOSE for ch in text) and not _balanced(text):
        swapped = text.translate(_SWAP_BRACKETS)
        if _balanced(swapped):
            return swapped
    return text


def _visual_lines(block: dict) -> list[list[Char]]:
    merged: list[tuple[float, list[Char]]] = []
    for line in block.get("lines", []):
        spans = [span for span in line["spans"] if span["chars"]]
        if not spans:
            continue
        baseline = spans[0]["origin"][1]
        chars = [(ch["c"], ch["bbox"][0], ch["bbox"][2]) for span in spans for ch in span["chars"]]
        if merged and abs(merged[-1][0] - baseline) < 1.0:
            merged[-1][1].extend(chars)
        else:
            merged.append((baseline, chars))
    return [chars for _, chars in merged]


def page_text(page) -> str:
    """Text of a PDF page with right-to-left lines in logical order. Blocks keep stream order."""
    raw = page.get_text("rawdict", sort=False)
    lines = []
    for block in raw["blocks"]:
        for chars in _visual_lines(block):
            text = "".join(ch[0] for ch in chars)
            lines.append(rtl_line_text(chars) if is_rtl_line(text) else text)
    return "\n".join(lines)
