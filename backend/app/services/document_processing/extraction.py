"""Text extraction from PDF and DOCX documents.

Extractors return text per page so later analysis can cite page numbers. DOCX files have no
fixed pagination (it depends on the renderer), so a DOCX is returned as a single page and
flagged with `has_native_pages=False` rather than inventing page numbers.
"""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import docx
import pymupdf
from docx.document import Document as DocxDocument

from app.models.contract import DocumentFormat
from app.services.document_processing import rtl

# Below this many non-whitespace characters a document is treated as having no text layer.
MIN_MEANINGFUL_CHARACTERS = 20

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TRAILING_SPACES = re.compile(r"[ \t]+\n")
_EXCESS_BLANK_LINES = re.compile(r"\n{3,}")
# Arabic Presentation Forms-A/B: shaped glyph codepoints some PDFs emit instead of letters.
_ARABIC_PRESENTATION_FORMS = re.compile(r"[\ufb50-\ufdff\ufe70-\ufeff]+")
# A combining mark (harakat) can't start a word; if it does, it was ordered before its letter.
_MARK_BEFORE_LETTER = re.compile(r"(^|[\s(\[«\"'])([\u064b-\u065f\u0670]+)([\u0621-\u064a\u0671-\u06d3])", re.M)


class ExtractionError(Exception):
    """Raised with a message that is safe to show to the user (it contains no document content)."""


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    text: str


@dataclass(frozen=True)
class ExtractionResult:
    pages: list[ExtractedPage]
    has_native_pages: bool

    @property
    def character_count(self) -> int:
        return sum(len(page.text) for page in self.pages)

    @property
    def has_meaningful_text(self) -> bool:
        meaningful = sum(len("".join(page.text.split())) for page in self.pages)
        return meaningful >= MIN_MEANINGFUL_CHARACTERS


class TextExtractor(Protocol):
    def extract(self, path: Path) -> ExtractionResult: ...


def normalize_text(text: str) -> str:
    # PostgreSQL text columns cannot store NUL bytes; other control characters are noise.
    text = _CONTROL_CHARS.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    # Map shaped Arabic glyphs back to ordinary letters (only those ranges: NFKC on everything
    # would also rewrite e.g. "m²" or "½").
    text = _ARABIC_PRESENTATION_FORMS.sub(lambda match: unicodedata.normalize("NFKC", match.group(0)), text)
    text = _MARK_BEFORE_LETTER.sub(lambda match: match.group(1) + match.group(3) + match.group(2), text)
    text = _TRAILING_SPACES.sub("\n", text)
    return _EXCESS_BLANK_LINES.sub("\n\n", text).strip()


class PdfTextExtractor:
    def __init__(self, max_pages: int) -> None:
        self.max_pages = max_pages

    def extract(self, path: Path) -> ExtractionResult:
        try:
            document = pymupdf.open(path, filetype="pdf")
        except Exception as exc:
            raise ExtractionError("The PDF file could not be opened. It may be corrupted.") from exc

        with document:
            if document.needs_pass:
                raise ExtractionError("Password-protected PDFs are not supported.")
            if document.page_count == 0:
                raise ExtractionError("The PDF has no pages.")
            if document.page_count > self.max_pages:
                raise ExtractionError(f"The PDF has more than {self.max_pages} pages.")
            try:
                pages = [
                    ExtractedPage(page_number=index + 1, text=normalize_text(_pdf_page_text(page)))
                    for index, page in enumerate(document)
                ]
            except Exception as exc:
                raise ExtractionError("Text could not be read from the PDF.") from exc
        return ExtractionResult(pages=pages, has_native_pages=True)


def _pdf_page_text(page) -> str:
    # Content-stream order (sort=False): sorting by coordinates interleaves the lines of
    # multi-column layouts and reverses Arabic lines.
    text = page.get_text("text", sort=False)
    if rtl.ARABIC.search(text):
        # Right-to-left lines need rebuilding from glyph positions (see rtl.py).
        return rtl.page_text(page)
    return text


class DocxTextExtractor:
    """Walks the WordprocessingML directly, in reading order.

    python-docx's paragraph/table API skips content that is common in contracts: content controls
    (w:sdt), tracked insertions (w:ins), nested tables, text boxes, headers/footers and footnotes.
    Deleted tracked text (w:delText) and field codes (w:instrText) are intentionally excluded.
    """

    def extract(self, path: Path) -> ExtractionResult:
        try:
            document = docx.Document(str(path))
        except Exception as exc:
            raise ExtractionError("The DOCX file could not be opened. It may be corrupted.") from exc

        try:
            body = _blocks_text(document.element.body)
            headers, footers = _header_footer_text(document)
            notes = _notes_text(document)
            sections = [*headers, body, *footers, *notes]
            text = normalize_text("\n\n".join(section for section in sections if section.strip()))
        except Exception as exc:
            raise ExtractionError("Text could not be read from the DOCX file.") from exc
        return ExtractionResult(pages=[ExtractedPage(page_number=1, text=text)], has_native_pages=False)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _blocks_text(container) -> str:
    """Text of block-level content (paragraphs, tables, content controls) in document order."""
    blocks: list[str] = []
    for child in container.iterchildren():
        if child.tag == f"{_W}p":
            blocks.append(_paragraph_text(child))
        elif child.tag == f"{_W}tbl":
            blocks.append(_table_text(child))
        elif child.tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                blocks.append(_blocks_text(content))
        elif child.tag in (f"{_W}ins", f"{_W}customXml", f"{_W}smartTag"):
            blocks.append(_blocks_text(child))
    return "\n\n".join(block for block in (b.strip() for b in blocks) if block)


def _paragraph_text(paragraph) -> str:
    parts: list[str] = []
    for element in paragraph.iter():
        # mc:Fallback repeats text-box content already present in mc:Choice.
        if any(ancestor.tag == _MC_FALLBACK for ancestor in element.iterancestors()):
            continue
        if element.tag == f"{_W}t" and element.text:
            parts.append(element.text)
        elif element.tag == f"{_W}tab":
            parts.append("\t")
        elif element.tag in (f"{_W}br", f"{_W}cr"):
            parts.append("\n")
        elif element.tag == f"{_W}p" and element is not paragraph:
            parts.append("\n")  # paragraph inside a text box
    return "".join(parts)


def _table_text(table) -> str:
    rows: list[str] = []
    for row in _children(table, "tr"):
        cells = [" ".join(_blocks_text(cell).split()) for cell in _children(row, "tc")]
        cells = [cell for cell in cells if cell]
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _children(element, local_name: str):
    """Direct children with the given name, looking through content controls and insertions."""
    for child in element.iterchildren():
        if child.tag == f"{_W}{local_name}":
            yield child
        elif child.tag in (f"{_W}sdt", f"{_W}ins", f"{_W}customXml"):
            content = child.find(f"{_W}sdtContent") if child.tag == f"{_W}sdt" else child
            if content is not None:
                yield from _children(content, local_name)


def _header_footer_text(document: DocxDocument) -> tuple[list[str], list[str]]:
    headers: list[str] = []
    footers: list[str] = []
    for section in document.sections:
        for target, parts in (
            (headers, (section.header, section.first_page_header, section.even_page_header)),
            (footers, (section.footer, section.first_page_footer, section.even_page_footer)),
        ):
            for part in parts:
                if part.is_linked_to_previous:
                    continue
                text = _blocks_text(part._element).strip()
                if text and text not in target:
                    target.append(text)
    return headers, footers


def _notes_text(document: DocxDocument) -> list[str]:
    """Footnotes and endnotes (legal text often lives there)."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import parse_xml

    notes: list[str] = []
    for rel in document.part.rels.values():
        if rel.reltype not in (RT.FOOTNOTES, RT.ENDNOTES) or rel.is_external:
            continue
        root = parse_xml(rel.target_part.blob)
        for note in root.iterchildren():
            # Separator notes (w:type set) contain no text worth keeping.
            if note.get(f"{_W}type") is None:
                text = _blocks_text(note).strip()
                if text:
                    notes.append(text)
    return notes


def get_extractor(document_format: DocumentFormat, *, max_pdf_pages: int) -> TextExtractor:
    if document_format is DocumentFormat.PDF:
        return PdfTextExtractor(max_pages=max_pdf_pages)
    if document_format is DocumentFormat.DOCX:
        return DocxTextExtractor()
    raise ValueError(f"No extractor for {document_format}")
