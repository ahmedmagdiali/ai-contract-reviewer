"""Whether an analysis was made from the contract's current text.

The worker reads the pages right after marking a run as started, so a run is stale when the contract
was extracted again after `started_at`: its quotes, page numbers and verification flags belong to
the earlier text. A run queued before a re-extraction but started after it read the new text and is
current. A run that never started has no results to be stale; a finished run without `started_at`
(not produced by the worker) falls back to `created_at`. If a re-extraction commits in the instant
between `started_at` and the page read, the run is reported stale although it read the new text: the
safe direction.
"""

from app.models.analysis import AnalysisRun, AnalysisStatus
from app.models.contract import Contract


def analysis_is_stale(run: AnalysisRun, contract: Contract) -> bool:
    read_at = run.started_at
    if read_at is None and run.status in (AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL):
        read_at = run.created_at
    if read_at is None or contract.extracted_at is None:
        return False
    return read_at < contract.extracted_at
