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


def test_render_zoom_caps_pixels_for_huge_pages():
    from app.services.document_processing.rendering import MAX_PIXELS, MAX_SIDE_PX, render_zoom

    assert render_zoom(595, 842) == 1.5  # A4 keeps the normal zoom
    for width, height in [(9000, 9000), (14400, 14400), (200, 14400), (14400, 200)]:
        zoom = render_zoom(width, height)
        assert max(width, height) * zoom <= MAX_SIDE_PX + 1
        assert width * height * zoom * zoom <= MAX_PIXELS + 1


def test_huge_page_renders_within_memory_budget(tmp_path):
    """Regression: an 805-byte PDF with a 9000pt page used ~900 MB of RAM to render."""
    import pymupdf

    from app.services.document_processing.rendering import render_pdf_page_png

    document = pymupdf.open()
    document.new_page(width=14400, height=14400).insert_text((72, 72), "Huge page")
    path = tmp_path / "huge.pdf"
    path.write_bytes(document.tobytes())
    png = render_pdf_page_png(path, 1)
    with pymupdf.open(stream=png, filetype="png") as image:
        assert max(image[0].rect.width, image[0].rect.height) <= 2001


def test_isolated_extraction_returns_pages(tmp_path):
    from app.services.document_processing.isolation import extract_isolated

    path = _write(tmp_path, "a.pdf", documents.make_pdf(["alpha clause text", "beta clause text"]))
    result = extract_isolated(DocumentFormat.PDF, path, max_pdf_pages=10, timeout_seconds=30, memory_mb=1536)
    assert [page.text for page in result.pages] == ["alpha clause text", "beta clause text"]


def test_isolated_extraction_times_out(tmp_path, monkeypatch):
    from app.services.document_processing import isolation

    path = _write(tmp_path, "a.pdf", documents.make_pdf(["x"]))
    with pytest.raises(ExtractionError, match="too long"):
        # A zero timeout cannot be met by a freshly spawned interpreter.
        isolation.extract_isolated(DocumentFormat.PDF, path, max_pdf_pages=10, timeout_seconds=0, memory_mb=1536)


FIXTURES = Path(__file__).parent / "fixtures"


def test_two_column_pdf_keeps_column_order(tmp_path):
    import pymupdf

    document = pymupdf.open()
    page = document.new_page()
    page.insert_textbox(pymupdf.Rect(50, 50, 290, 400), "LEFT one.\nLEFT two.\nLEFT three.", fontsize=11)
    page.insert_textbox(pymupdf.Rect(310, 50, 550, 400), "RIGHT one.\nRIGHT two.\nRIGHT three.", fontsize=11)
    path = _write(tmp_path, "cols.pdf", document.tobytes())
    text = PdfTextExtractor(max_pages=5).extract(path).pages[0].text
    # Regression: coordinate sorting interleaved the columns line by line.
    assert text.index("LEFT three") < text.index("RIGHT one")


def test_arabic_pdf_keeps_logical_word_order():
    text = PdfTextExtractor(max_pages=5).extract(FIXTURES / "arabic_contract_chrome.pdf").pages[0].text
    # Regression: coordinate sorting reversed the words of every RTL line.
    assert "يلتزم المورد بتسليم البضائع" in text
    assert "القانون الحاكم هو نظام المملكة" in text


def test_arabic_presentation_forms_are_normalized():
    assert normalize_text("\ufef3\ufee0\ufe98\ufeb0\u0645") == "يلتزم"
    assert normalize_text("10 m² ½") == "10 m² ½"


def test_docx_extracts_content_python_docx_api_misses(tmp_path):
    path = _write(tmp_path, "tricky.docx", documents.make_tricky_docx())
    text = DocxTextExtractor().extract(path).pages[0].text
    for expected in (
        "HEADER Contract No. 2027-114",
        "The fee is USD 9,000 per month",  # tracked insertion
        "Governing law: laws of the Kingdom",  # content control
        "Penalty | SAR 500 per day",  # nested table
        "FOOTER Confidential",
    ):
        assert expected in text
    assert "DELETED-TEXT" not in text  # tracked deletions are not part of the contract
    assert text.index("The fee") < text.index("Governing law") < text.index("Penalty")
