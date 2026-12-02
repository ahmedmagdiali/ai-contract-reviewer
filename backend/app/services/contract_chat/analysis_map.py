"""Pages worth reading first in a long contract, taken from its latest completed analysis.

The analysis is a navigation map, never evidence: only page numbers are used, and only those of
quotes the server verified against the extracted text. The chat then sends those pages' original
text, and its own citations are verified again. Nothing new is generated or paid for here.

The map is ignored when the contract was extracted again after the analysis read it (its pages may
have changed; staleness.py), and is read fresh for every message, so a deleted or re-run analysis
applies at once.
"""

from app.models.analysis import AnalysisRun, ModuleStatus
from app.models.contract import Contract
from app.services.contract_analysis.staleness import analysis_is_stale

# Most decision-relevant findings first, so they survive when the page budget runs out.
_MODULE_ORDER = ("risks", "payments", "obligations", "dates", "clauses", "summary")
_RISK_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def _verified_items(node) -> list[dict]:
    found: list[dict] = []
    if isinstance(node, dict):
        if node.get("source_verified") and isinstance(node.get("page_number"), int):
            found.append(node)
        for value in node.values():
            found.extend(_verified_items(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_verified_items(value))
    return found


def analysis_pages(contract: Contract, run: AnalysisRun | None) -> list[int]:
    if run is None or run.contract_id != contract.id:
        return []
    if analysis_is_stale(run, contract):
        return []
    results = {r.module: r.output for r in run.results if r.status is ModuleStatus.COMPLETED and r.output}
    pages: list[int] = []
    for module in _MODULE_ORDER:
        items = _verified_items(results.get(module))
        items.sort(key=lambda item: _RISK_ORDER.get(str(item.get("risk_level")), 4))
        pages.extend(item["page_number"] for item in items)
    return list(dict.fromkeys(pages))
