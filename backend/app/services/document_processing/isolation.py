"""Runs text extraction for untrusted documents in a separate, short-lived process.

PDF and DOCX parsing happens in C libraries (MuPDF, libxml2) on attacker-supplied input. A
pathological file could hang or exhaust memory; isolating it means the worst case is a killed
child process and a failed extraction, not a stuck or crashed API. The child gets a wall-clock
timeout and, on Linux, an address-space limit.
"""

import logging
import multiprocessing
from multiprocessing.connection import Connection
from pathlib import Path

from app.models.contract import DocumentFormat
from app.services.document_processing.extraction import ExtractedPage, ExtractionError, ExtractionResult, get_extractor

logger = logging.getLogger(__name__)

# "spawn" starts a clean interpreter: no inherited threads, DB connections or locks.
_CONTEXT = multiprocessing.get_context("spawn")


def _limit_memory(memory_mb: int) -> None:
    try:
        import resource

        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except (ImportError, ValueError, OSError):
        # Not enforceable on this platform (e.g. macOS); the timeout still applies.
        pass


def _child(conn: Connection, document_format: str, path: str, max_pdf_pages: int, memory_mb: int) -> None:
    _limit_memory(memory_mb)
    try:
        result = get_extractor(DocumentFormat(document_format), max_pdf_pages=max_pdf_pages).extract(Path(path))
        conn.send(("ok", [(page.page_number, page.text) for page in result.pages], result.has_native_pages))
    except ExtractionError as exc:
        conn.send(("error", str(exc), None))
    except MemoryError:
        conn.send(("error", "The document is too complex to process.", None))
    except Exception:
        conn.send(("error", "Text could not be read from the document.", None))
    finally:
        conn.close()


def extract_isolated(
    document_format: DocumentFormat, path: Path, *, max_pdf_pages: int, timeout_seconds: float, memory_mb: int
) -> ExtractionResult:
    receiver, sender = _CONTEXT.Pipe(duplex=False)
    process = _CONTEXT.Process(
        target=_child, args=(sender, document_format.value, str(path), max_pdf_pages, memory_mb), daemon=True
    )
    process.start()
    sender.close()
    try:
        if not receiver.poll(timeout_seconds):
            logger.warning("extraction_timeout", extra={"timeout_seconds": timeout_seconds})
            raise ExtractionError("Processing the document took too long.")
        try:
            status, payload, has_native_pages = receiver.recv()
        except EOFError:
            # The child died without answering (e.g. killed by the memory limit).
            raise ExtractionError("The document is too complex to process.") from None
    finally:
        receiver.close()
        if process.is_alive():
            process.kill()
        process.join(timeout=5)

    if status == "error":
        raise ExtractionError(payload)
    return ExtractionResult(
        pages=[ExtractedPage(page_number=number, text=text) for number, text in payload],
        has_native_pages=has_native_pages,
    )
