from pathlib import Path

import pytest

from app.core.errors import UnsupportedFileError
from app.models.contract import DocumentFormat
from app.services.document_processing.extraction import (
    DocxTextExtractor,
    ExtractionError,
    PdfTextExtractor,
    normalize_text,
)
from app.services.document_processing.validation import sanitize_filename, validate_document
from app.services.storage.local import LocalDocumentStorage, StorageError
from tests import documents


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("contract.pdf", "contract.pdf"),
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\me\\deal.docx", "deal.docx"),
        ("عقد إيجار.pdf", "عقد إيجار.pdf"),
        ("bad<>:\"|?*name.pdf", "bad_______name.pdf"),
        ("\x00\x1f.pdf", "__.pdf"),
        ("", "document"),
        (None, "document"),
        ("...", "document"),
    ],
)
def test_sanitize_filename(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_truncates_but_keeps_extension():
    result = sanitize_filename("a" * 400 + ".pdf")
    assert len(result) == 255
    assert result.endswith(".pdf")


def test_normalize_text_strips_nul_and_collapses_blank_lines():
    assert normalize_text("a\x00b  \r\n\n\n\nc\x07") == "ab\n\nc"


def _write(tmp_path: Path, name: str, content: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(content)
    return path


def test_validate_document_detects_formats(tmp_path):
    limit = 50 * 1024 * 1024
    pdf = _write(tmp_path, "a.pdf", documents.make_pdf(["x"]))
    docx_file = _write(tmp_path, "a.docx", documents.make_docx())
    assert validate_document(pdf, "a.PDF", limit) is DocumentFormat.PDF
    assert validate_document(docx_file, "a.docx", limit) is DocumentFormat.DOCX


def test_validate_document_rejects_corrupt_zip(tmp_path):
    path = _write(tmp_path, "a.docx", b"PK\x03\x04garbage")
    with pytest.raises(UnsupportedFileError):
        validate_document(path, "a.docx", 1024)


def test_pdf_extractor_returns_one_entry_per_page(tmp_path):
    path = _write(tmp_path, "a.pdf", documents.make_pdf(["alpha", "", "gamma"]))
    result = PdfTextExtractor(max_pages=10).extract(path)
    assert [page.page_number for page in result.pages] == [1, 2, 3]
    assert result.pages[1].text == ""
    assert result.has_native_pages


def test_pdf_extractor_rejects_corrupt_pdf(tmp_path):
    path = _write(tmp_path, "a.pdf", b"%PDF-1.7 this is not really a pdf")
    with pytest.raises(ExtractionError):
        PdfTextExtractor(max_pages=10).extract(path)


def test_docx_extractor_is_single_unpaginated_page(tmp_path):
    path = _write(tmp_path, "a.docx", documents.make_docx())
    result = DocxTextExtractor().extract(path)
    assert len(result.pages) == 1
    assert not result.has_native_pages
    assert result.has_meaningful_text


def test_storage_rejects_keys_outside_root(tmp_path):
    storage = LocalDocumentStorage(tmp_path)
    for key in ("../escape.pdf", "/etc/passwd", "ab/../../x.pdf", "ab/notahexname.pdf"):
        with pytest.raises(StorageError):
            storage.path_for(key)
    assert storage.path_for(storage.new_key("pdf")).is_relative_to(tmp_path.resolve())
