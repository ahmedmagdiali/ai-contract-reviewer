"""Upload validation: filename sanitising and content-based format detection.

The declared Content-Type and the extension are both attacker-controlled, so the format is
decided from the file's bytes and the extension must agree with it.
"""

import re
import unicodedata
import zipfile
from pathlib import Path

from app.core.errors import UnsupportedFileError
from app.models.contract import DocumentFormat

CONTENT_TYPES = {
    DocumentFormat.PDF: "application/pdf",
    DocumentFormat.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

_EXTENSIONS = {".pdf": DocumentFormat.PDF, ".docx": DocumentFormat.DOCX}
_UNSAFE_FILENAME_CHARS = re.compile(r"[\x00-\x1f\x7f/\\:*?\"<>|]")


def sanitize_filename(filename: str | None, max_length: int = 255) -> str:
    """Return a display-safe filename. Unicode letters (e.g. Arabic) are kept."""
    name = unicodedata.normalize("NFC", filename or "")
    # Browsers may send a full path; keep only the final component.
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_FILENAME_CHARS.sub("_", name).strip(" .")
    if not name:
        return "document"
    if len(name) > max_length:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: max_length - len(ext) - 1] + dot + ext) if dot and len(ext) <= 10 else name[:max_length]
    return name


def format_from_extension(filename: str) -> DocumentFormat:
    extension = Path(filename).suffix.lower()
    try:
        return _EXTENSIONS[extension]
    except KeyError:
        raise UnsupportedFileError("Only PDF and DOCX files are supported.") from None


def detect_format(path: Path, max_docx_uncompressed_bytes: int) -> DocumentFormat:
    with path.open("rb") as handle:
        header = handle.read(8)

    # PDF readers accept a header within the first 1 KB, but well-formed files start with it.
    if header.startswith(b"%PDF-"):
        return DocumentFormat.PDF

    if header.startswith(b"PK\x03\x04"):
        _validate_docx_archive(path, max_docx_uncompressed_bytes)
        return DocumentFormat.DOCX

    raise UnsupportedFileError("The file content is not a valid PDF or DOCX document.")


def _validate_docx_archive(path: Path, max_uncompressed_bytes: int) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                raise UnsupportedFileError("The file is not a Word (DOCX) document.")
            if sum(entry.file_size for entry in entries) > max_uncompressed_bytes:
                raise UnsupportedFileError("The DOCX file expands to an unsafe size.")
    except zipfile.BadZipFile:
        raise UnsupportedFileError("The DOCX file is corrupted.") from None


def validate_document(path: Path, filename: str, max_docx_uncompressed_bytes: int) -> DocumentFormat:
    expected = format_from_extension(filename)
    detected = detect_format(path, max_docx_uncompressed_bytes)
    if detected != expected:
        raise UnsupportedFileError("The file extension does not match the file content.")
    return detected
