"""The independent analysis modules. Each is one structured AI call with its own schema.

Bump `version` when a module's instructions or schema change, so stored results can be told apart.
"""

from dataclasses import dataclass

from pydantic import BaseModel

from app.schemas import analysis_outputs as out


@dataclass(frozen=True)
class AnalysisModule:
    name: str
    version: int
    schema: type[BaseModel]
    instructions: str


MODULES: tuple[AnalysisModule, ...] = (
    AnalysisModule(
        name="summary",
        version=1,
        schema=out.SummaryOutput,
        instructions=(
            "Summarise the contract: its type, the parties and their roles, what it is about, the key "
            "commitments, the governing law, and an overall risk level for the reader with a short reason."
        ),
    ),
    AnalysisModule(
        name="clauses",
        version=1,
        schema=out.ClausesOutput,
        instructions=(
            "List the contract's important clauses (scope, term and termination, payment, confidentiality, "
            "liability, indemnity, IP, warranties, data protection, disputes, governing law, force majeure, "
            "non-compete, assignment, and other significant clauses). One entry per clause actually present."
        ),
    ),
    AnalysisModule(
        name="risks",
        version=1,
        schema=out.RisksOutput,
        instructions=(
            "Identify terms that are potentially risky, one-sided, ambiguous or unusual for the reader: e.g. "
            "unlimited liability, broad indemnities, unilateral termination or amendment rights, automatic "
            "renewal, heavy penalties, exclusivity, IP assignment, weak remedies. Rate each risk_level "
            "(critical only for terms that could cause severe financial or legal harm). Most severe first."
        ),
    ),
    AnalysisModule(
        name="obligations",
        version=1,
        schema=out.ObligationsOutput,
        instructions=(
            "Extract the obligations and responsibilities of each party: what each party must do or must not "
            "do, with deadlines or frequencies where stated. Include reporting, delivery, confidentiality, "
            "insurance, compliance and notice obligations."
        ),
    ),
    AnalysisModule(
        name="payments",
        version=1,
        schema=out.PaymentsOutput,
        instructions=(
            "Extract all financial terms: prices, fees, installments, deposits, penalties, late-payment "
            "interest, reimbursements and other financial commitments, with amounts, payer and due dates "
            "exactly as written. Do not calculate totals that the contract does not state."
        ),
    ),
    AnalysisModule(
        name="dates",
        version=1,
        schema=out.DatesOutput,
        instructions=(
            "Extract the important dates and periods: signature, effective and start dates, expiration, "
            "contract term, renewal (and whether it is automatic), notice periods and deadlines, and other "
            "milestones. Give an ISO date only when the contract states an exact date."
        ),
    ),
    AnalysisModule(
        name="missing_clauses",
        version=1,
        schema=out.MissingClausesOutput,
        instructions=(
            "Considering the contract's type, list protections or clauses that are commonly expected but are "
            "absent from this text (e.g. limitation of liability, termination for convenience, dispute "
            "resolution, confidentiality, data protection, force majeure). Only list clauses you are confident "
            "are absent after reading the whole text. These are interpretations, so no quotes are needed."
        ),
    ),
)

MODULES_BY_NAME = {module.name: module for module in MODULES}
MODULE_NAMES = [module.name for module in MODULES]
