"""Text extraction from PDF and DOCX documents.

Extractors return text per page so later analysis can cite page numbers. DOCX files have no
fixed pagination (it depends on the renderer), so a DOCX is returned as a single page and
flagged with `has_native_pages=False` rather than inventing page numbers.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import docx
import pymupdf
from docx.document import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.models.contract import DocumentFormat

# Below this many non-whitespace characters a document is treated as having no text layer.
MIN_MEANINGFUL_CHARACTERS = 20

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TRAILING_SPACES = re.compile(r"[ \t]+\n")
_EXCESS_BLANK_LINES = re.compile(r"\n{3,}")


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
                    # sort=True orders text blocks top-to-bottom, left-to-right.
                    ExtractedPage(page_number=index + 1, text=normalize_text(page.get_text("text", sort=True)))
                    for index, page in enumerate(document)
                ]
            except Exception as exc:
                raise ExtractionError("Text could not be read from the PDF.") from exc
        return ExtractionResult(pages=pages, has_native_pages=True)


class DocxTextExtractor:
    def extract(self, path: Path) -> ExtractionResult:
        try:
            document = docx.Document(str(path))
        except Exception as exc:
            raise ExtractionError("The DOCX file could not be opened. It may be corrupted.") from exc

        try:
            text = normalize_text("\n\n".join(block for block in _iter_docx_blocks(document) if block))
        except Exception as exc:
            raise ExtractionError("Text could not be read from the DOCX file.") from exc
        return ExtractionResult(pages=[ExtractedPage(page_number=1, text=text)], has_native_pages=False)


def _iter_docx_blocks(document: DocxDocument):
    """Yield paragraphs and tables in document order."""
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            yield item.text.strip()
        elif isinstance(item, Table):
            yield _table_to_text(item)


def _table_to_text(table: Table) -> str:
    rows: list[str] = []
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            value = " ".join(cell.text.split())
            # Merged cells are repeated by python-docx; keep one copy.
            if not cells or cells[-1] != value:
                cells.append(value)
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def get_extractor(document_format: DocumentFormat, *, max_pdf_pages: int) -> TextExtractor:
    if document_format is DocumentFormat.PDF:
        return PdfTextExtractor(max_pages=max_pdf_pages)
    if document_format is DocumentFormat.DOCX:
        return DocxTextExtractor()
    raise ValueError(f"No extractor for {document_format}")
