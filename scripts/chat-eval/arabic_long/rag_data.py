"""Shared loading for the retrieval-only evaluation (no model calls, no writes).

Reads the extracted pages and the restored analyses of the synthetic benchmark contracts from the
separate `contracts_bench` database (`bench.py setup`), and locates every ground-truth clause in the
stored page text so coverage can be checked character by character.
"""

import json
import os
import re
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH_DB = os.environ.get("BENCH_DATABASE_URL", "postgresql+psycopg://contracts:contracts@localhost:5432/contracts_bench")
os.environ.setdefault("DATABASE_URL", BENCH_DB)
os.environ.setdefault("ENVIRONMENT", "development")

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models.contract import Contract, ContractPage  # noqa: E402
from app.repositories.analysis import AnalysisRepository  # noqa: E402
from app.services.contract_analysis.grounding import normalize  # noqa: E402
from app.services.contract_chat.analysis_map import analysis_pages  # noqa: E402

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_WORD = re.compile(r"\w+")


@dataclass
class Page:
    """A detached copy of a stored page (the database session is closed after loading)."""

    page_number: int
    text: str


def _words(text: str) -> list[tuple[str, int, int]]:
    """Normalised words with their character span in `text`."""
    out = []
    for match in _WORD.finditer(text):
        word = normalize(match.group(0)).translate(_DIGITS).replace(" ", "")
        if word:
            out.append((word, match.start(), match.end()))
    return out


def locate(clause: str, page_text: str) -> tuple[int, int, float] | None:
    """Best character span of `clause` in `page_text` (word-sequence alignment, tolerant of the
    extraction's spacing and alef differences). Returns (start, end, share of clause words found)."""
    target = [w for w, _, _ in _words(clause)]
    words = _words(page_text)
    if not target or not words:
        return None
    best = (0.0, 0, 0)
    n = len(target)
    need = Counter(target)
    for i in range(len(words)):
        if words[i][0] not in target[:2]:
            continue
        # Slack for words the extraction broke in two ("ح لات" for حالات).
        window = words[i : i + n + 4]
        # Word overlap, not order: the text layer can reorder digits and dates ("2027-01-01").
        share = sum((Counter(w for w, _, _ in window) & need).values()) / n
        if share < best[0]:
            continue
        # Trim to the clause's own first and last words (the window may reach a heading word).
        first = next((k for k, (w, _, _) in enumerate(window) if w in target[:2]), 0)
        last = max((k for k, (w, _, _) in enumerate(window) if w == target[-1]),
                   default=max((k for k, (w, _, _) in enumerate(window) if w in need), default=len(window) - 1))
        span = (share, window[first][1], window[max(first, last)][2])
        # Equal overlap: the tighter span is the clause itself, not an earlier repeat of its first word.
        if share > best[0] or span[2] - span[1] < best[2] - best[1]:
            best = span
    return (best[1], best[2], best[0]) if best[0] >= 0.8 else None


def load(holdout: bool | None = None) -> dict:
    """{contract_id: {"spec", "facts", "cases", "pages", "spans", "analysis_pages"}} for the benchmark."""
    state = json.loads((HERE / ".bench-state.json").read_text())
    engine = create_engine(BENCH_DB)
    data = {}
    with Session(engine) as db:
        for path in sorted((HERE / "fixtures" / "contracts").glob("*.json")):
            contract = json.loads(path.read_text())
            if holdout is not None and bool(contract.get("holdout")) != holdout:
                continue
            cid = uuid.UUID(state["contracts"][contract["id"]])
            row = db.get(Contract, cid)
            pages = [Page(p.page_number, p.text) for p in db.scalars(
                select(ContractPage).where(ContractPage.contract_id == cid).order_by(ContractPage.page_number))]
            run = AnalysisRepository(db).latest_finished_for_contract(cid, row.owner_id)
            by_number = {p.page_number: p.text for p in pages}
            spans = {}
            for fact in contract["facts"]:
                found = locate(fact["clause"], by_number.get(fact["page"], ""))
                spans[fact["id"]] = found
            data[contract["id"]] = {
                "spec": contract["spec"], "holdout": bool(contract.get("holdout")), "facts": {f["id"]: f for f in contract["facts"]},
                "cases": contract["cases"], "absent": contract.get("absent", []), "pages": pages, "spans": spans,
                "analysis_pages": analysis_pages(row, run),
            }
    return data
