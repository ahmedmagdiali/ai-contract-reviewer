from pathlib import Path

import pymupdf

from app.services.document_processing.extraction import ExtractionError

# 1.5x of 72 DPI gives a readable page (~918px wide for A4) at a modest file size.
DEFAULT_ZOOM = 1.5


def render_pdf_page_png(path: Path, page_number: int, zoom: float = DEFAULT_ZOOM) -> bytes:
    """Render one 1-based page of a PDF to PNG bytes."""
    with pymupdf.open(path, filetype="pdf") as document:
        if not 1 <= page_number <= document.page_count:
            raise ExtractionError("Page does not exist.")
        pixmap = document[page_number - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return pixmap.tobytes("png")
