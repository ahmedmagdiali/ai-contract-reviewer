"""Structured output of each analysis module, as requested from the AI provider.

Constraints so the schemas work with strict JSON-schema output (OpenAI structured outputs):
every field is required (optional values are `X | None`, never defaults), no unions other
than with None, enums as Literals.

Conventions shared by all modules:
- `source_text` is a verbatim quote from the contract and `page_number` the page it is on.
  The server checks every quote against the extracted text (see grounding.py).
- Fields describing what the contract says are extraction; `explanation` and
  `suggested_action` are AI interpretation and are labelled as such in the UI.
- Anything not stated in the contract is null — never guessed.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiskLevel = Literal["low", "medium", "high", "critical"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


_QUOTE = "Exact, verbatim text copied from the contract (no paraphrasing). Null only if no single passage applies."
_PAGE = "Page number from the [[Page N]] marker where source_text appears. Null if unknown."


class Finding(_Strict):
    title: str = Field(description="Short title of the finding.")
    description: str = Field(description="What the contract says, stated factually.")
    risk_level: RiskLevel
    source_text: str | None = Field(description=_QUOTE)
    page_number: int | None = Field(description=_PAGE)
    explanation: str = Field(description="Interpretation: why this matters for the user.")
    suggested_action: str = Field(description="Interpretation: what the user could do or negotiate.")


# Summary -------------------------------------------------------------------------------------


class Party(_Strict):
    name: str
    role: str | None = Field(description="Role in the contract, e.g. supplier, customer, landlord, employee.")
    source_text: str | None = Field(description=_QUOTE)
    page_number: int | None = Field(description=_PAGE)


class SummaryOutput(_Strict):
    contract_type: str | None = Field(description="Type of agreement, e.g. 'Software services agreement'.")
    parties: list[Party]
    summary: str = Field(description="3–6 sentence plain-language summary of the contract.")
    key_points: list[str] = Field(description="The most important commitments, as short bullet points.")
    governing_law: str | None = Field(description="Governing law / jurisdiction as stated, or null.")
    overall_risk: RiskLevel = Field(description="Overall risk for the reader, considering all terms.")
    overall_risk_reason: str = Field(description="One or two sentences justifying overall_risk.")


# Clauses -------------------------------------------------------------------------------------

ClauseCategory = Literal[
    "parties_and_scope",
    "term_and_termination",
    "payment",
    "confidentiality",
    "liability",
    "indemnity",
    "intellectual_property",
    "warranties",
    "data_protection",
    "dispute_resolution",
    "governing_law",
    "force_majeure",
    "non_compete",
    "assignment",
    "other",
]


class Clause(_Strict):
    category: ClauseCategory
    title: str = Field(description="Clause heading or a short descriptive name.")
    summary: str = Field(description="What the clause says, in plain language.")
    source_text: str | None = Field(description=_QUOTE)
    page_number: int | None = Field(description=_PAGE)


class ClausesOutput(_Strict):
    clauses: list[Clause]


# Risks ---------------------------------------------------------------------------------------


class RisksOutput(_Strict):
    findings: list[Finding] = Field(description="Potentially risky or unfavourable terms, most severe first.")


# Obligations ---------------------------------------------------------------------------------


class Obligation(_Strict):
    party: str = Field(description="Who must perform the obligation, as named in the contract.")
    obligation: str = Field(description="What must be done (or not done).")
    deadline: str | None = Field(description="When or how often, as stated; null if not stated.")
    risk_level: RiskLevel
    source_text: str | None = Field(description=_QUOTE)
    page_number: int | None = Field(description=_PAGE)
    explanation: str = Field(description="Interpretation: practical meaning and consequences of missing it.")
    suggested_action: str = Field(description="Interpretation: how to stay compliant or what to negotiate.")


class ObligationsOutput(_Strict):
    obligations: list[Obligation]


# Payments ------------------------------------------------------------------------------------

PaymentKind = Literal["price", "fee", "installment", "deposit", "penalty", "late_interest", "reimbursement", "other"]


class PaymentTerm(_Strict):
    kind: PaymentKind
    description: str
    amount: str | None = Field(description="Amount with currency exactly as written, or null.")
    payer: str | None
    due: str | None = Field(description="Due date, schedule or trigger as stated, or null.")
    risk_level: RiskLevel
    source_text: str | None = Field(description=_QUOTE)
    page_number: int | None = Field(description=_PAGE)
    explanation: str
    suggested_action: str


class PaymentsOutput(_Strict):
    currency: str | None
    total_contract_value: str | None = Field(description="Total value only if stated in the contract, else null.")
    terms: list[PaymentTerm]


# Dates ---------------------------------------------------------------------------------------

DateKind = Literal["signature", "effective", "start", "expiration", "renewal", "notice_deadline", "milestone", "other"]


class ImportantDate(_Strict):
    kind: DateKind
    description: str
    date: str | None = Field(description="ISO 8601 date (YYYY-MM-DD) only if an exact date is stated, else null.")
    date_text: str | None = Field(description="The date or period exactly as written, e.g. '30 days after delivery'.")
    source_text: str | None = Field(description=_QUOTE)
    page_number: int | None = Field(description=_PAGE)


class DatesOutput(_Strict):
    term_length: str | None = Field(description="Duration of the contract as stated, or null.")
    auto_renewal: bool | None = Field(description="True/false only if the contract says so; null if not addressed.")
    renewal_terms: str | None
    notice_period: str | None = Field(description="Notice required to terminate or prevent renewal, as stated.")
    dates: list[ImportantDate]


# Missing clauses -----------------------------------------------------------------------------


class MissingClause(_Strict):
    clause: str = Field(description="Name of the protection or clause that is absent.")
    why_it_matters: str
    risk_level: RiskLevel
    suggested_action: str


class MissingClausesOutput(_Strict):
    missing: list[MissingClause] = Field(
        description="Clauses commonly expected for this contract type that are NOT present in the text."
    )
