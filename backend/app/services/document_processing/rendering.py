from pathlib import Path

import pymupdf

from app.services.document_processing.extraction import ExtractionError

# 1.5x of 72 DPI gives a readable page (~918px wide for A4) at a modest file size.
DEFAULT_ZOOM = 1.5
# Hard caps on the rendered bitmap. A PDF page can declare any size (a few hundred bytes can
# describe a 9000x9000pt page, ~900 MB of RGB at 1.5x), so the zoom is reduced to fit.
MAX_SIDE_PX = 2000
MAX_PIXELS = 4_000_000


class PageNotFoundError(ExtractionError):
    pass


def render_zoom(width_pt: float, height_pt: float, zoom: float = DEFAULT_ZOOM) -> float:
    longest = max(width_pt, height_pt, 1.0)
    zoom = min(zoom, MAX_SIDE_PX / longest)
    area = max(width_pt * height_pt, 1.0)
    return min(zoom, (MAX_PIXELS / area) ** 0.5)


def render_pdf_page_png(path: Path, page_number: int, zoom: float = DEFAULT_ZOOM) -> bytes:
    """Render one 1-based page of a PDF to PNG bytes, within the pixel budget."""
    try:
        with pymupdf.open(path, filetype="pdf") as document:
            if not 1 <= page_number <= document.page_count:
                raise PageNotFoundError("Page does not exist.")
            page = document[page_number - 1]
            scale = render_zoom(page.rect.width, page.rect.height, zoom)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            return pixmap.tobytes("png")
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("This page could not be rendered.") from exc
