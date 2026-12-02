"""Extraction fidelity of the benchmark PDFs, using the application's own PDF extraction.

For every page: the share of source words recovered in order (word-level sequence match), and
for every ground-truth quote whether it can be found on its page exactly or approximately.

    PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/check_extraction.py [--examples] [--prefix ar]
"""

import difflib
import json
import sys
from collections import Counter
from pathlib import Path

import pymupdf

from app.services.contract_analysis.grounding import normalize
from app.services.document_processing.extraction import _pdf_page_text, normalize_text

FIXTURES = Path(__file__).parent / "fixtures"


def extracted_pages(contract_id: str) -> list[str]:
    with pymupdf.open(FIXTURES / "pdf" / f"{contract_id}.pdf") as doc:
        return [normalize_text(_pdf_page_text(page)) for page in doc]


def fuzzy_in(quote: str, page: str) -> float:
    """Best word-level similarity of the quote to any window of the page (1.0 = exact)."""
    q, p = quote.split(), page.split()
    best = 0.0
    for start in range(0, max(1, len(p) - len(q) + 1)):
        ratio = difflib.SequenceMatcher(None, q, p[start : start + len(q) + 2]).ratio()
        best = max(best, ratio)
    return best


def main() -> None:
    examples = "--examples" in sys.argv
    prefix = sys.argv[sys.argv.index("--prefix") + 1] if "--prefix" in sys.argv else ""
    words_total = words_matched = 0
    exact = approx = missing = 0
    broken: Counter[str] = Counter()
    for path in sorted((FIXTURES / "contracts").glob(f"{prefix}*.json")):
        contract = json.loads(path.read_text())
        pages = extracted_pages(contract["id"])
        assert len(pages) == len(contract["pages"]), contract["id"]
        for source, text in zip(contract["pages"], pages):
            a, b = normalize(source).split(), normalize(text).split()
            matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
            words_total += len(a)
            words_matched += sum(block.size for block in matcher.get_matching_blocks())
            for tag, i1, i2, _, _ in matcher.get_opcodes():
                if tag != "equal":
                    broken.update(a[i1:i2])
        for fact in contract["facts"]:
            page = normalize(pages[fact["page"] - 1])
            quote = normalize(fact["quote"])
            if quote in page:
                exact += 1
            elif fuzzy_in(quote, page) >= 0.8:
                approx += 1
            else:
                missing += 1
    print(f"words recovered in order: {words_matched}/{words_total} ({100 * words_matched / words_total:.2f}%)")
    print(f"ground-truth quotes on their page: exact {exact}, approximate (>=80% words) {approx}, not found {missing}")
    if examples:
        print("most frequently damaged source words:", broken.most_common(25))


if __name__ == "__main__":
    main()
