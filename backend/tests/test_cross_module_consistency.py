"""Cross-module check: a clause reported missing that the clauses module found (P5-13, AR-08)."""

from app.schemas import analysis_outputs as out
from app.services.ai.fake_provider import FakeProvider
from app.services.ai.provider import Generation
from app.services.contract_analysis.consistency import missing_clause_flags
from app.worker import process_next
from tests.test_analysis import start, uploaded


def clause(category, page=4, verified=True):
    return {"category": category, "title": "t", "summary": "s", "source_text": "q", "page_number": page,
            "source_verified": verified}


def missing(name):
    return {"clause": name, "why_it_matters": "w", "risk_level": "medium", "suggested_action": "a"}


def check(names, clauses):
    outputs = {"clauses": {"clauses": clauses}, "missing_clauses": {"missing": [missing(name) for name in names]}}
    missing_clause_flags(outputs)
    return outputs["missing_clauses"]["missing"]


def test_missing_clause_found_by_the_clauses_module_is_flagged_in_arabic_and_english():
    items = check(
        ["القوة القاهرة (Force majeure)", "القانون الواجب التطبيق", "Confidentiality", "حماية البيانات الشخصية",
         "Dispute resolution and arbitration", "حقوق الملكية الفكرية"],
        [clause("force_majeure", 7), clause("governing_law", 9), clause("confidentiality", 3), clause("confidentiality", 5),
         clause("data_protection", 6), clause("dispute_resolution", 9), clause("intellectual_property", 2)],
    )
    assert [item["review_flags"] for item in items] == [["missing_clause_found"]] * 6
    assert [item["found_pages"] for item in items] == [[7], [9], [3, 5], [6], [9], [2]]


def test_clauses_found_without_a_verified_quote_do_not_count():
    items = check(["Force majeure"], [clause("force_majeure", verified=False)])
    assert "review_flags" not in items[0] and "found_pages" not in items[0]


def test_absent_categories_are_not_flagged():
    items = check(["القوة القاهرة", "Insurance", "اتفاقية مستوى الخدمة (SLA)"], [clause("governing_law"), clause("payment")])
    assert all("review_flags" not in item for item in items)


def test_a_missing_part_of_an_existing_clause_is_a_correct_finding_and_not_flagged():
    items = check(
        [
            "تحديد حد المسؤولية (Limitation of Liability)",  # liability clause exists, the cap doesn't
            "التعويض المتبادل (Mutual indemnities)",
            "Termination for convenience",
            "IP infringement indemnity",  # names IP, asks for an indemnity
            "Subcontracting & Assignment",
            "الضمانات الصريحة (Warranties / disclaimers)",  # warranties not matched (representations)
            "ضمانات الأداء أو ضمانات مالية (Performance guarantees / bonds)",
        ],
        [clause(category) for category in
         ("liability", "indemnity", "term_and_termination", "intellectual_property", "assignment", "warranties")],
    )
    assert all("review_flags" not in item for item in items)


def test_missing_or_failed_modules_are_ignored():
    missing_clause_flags({})
    missing_clause_flags({"missing_clauses": {"missing": [missing("Force majeure")]}})
    missing_clause_flags({"clauses": {"clauses": [clause("force_majeure")]}})
    missing_clause_flags({"clauses": None, "missing_clauses": None})


class MissingWhatItFound(FakeProvider):
    """The fake provider, whose missing-clauses module reports a clause type its clauses module found."""

    def generate(self, *, schema, **kwargs) -> Generation:
        generation = super().generate(schema=schema, **kwargs)
        if schema is out.ClausesOutput:
            first = generation.output.clauses[0]
            output = out.ClausesOutput(clauses=[first.model_copy(update={"category": "force_majeure"})])
            return Generation(output=output, input_tokens=1, output_tokens=1)
        if schema is out.MissingClausesOutput:
            output = out.MissingClausesOutput(missing=[
                out.MissingClause(clause="Force majeure", why_it_matters="w", risk_level="medium", suggested_action="a"),
                out.MissingClause(clause="Insurance", why_it_matters="w", risk_level="low", suggested_action="a"),
            ])
            return Generation(output=output, input_tokens=1, output_tokens=1)
        return generation


def test_the_engine_flags_across_modules_after_grounding(authed_client):
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=MissingWhatItFound())
    results = {r["module"]: r["output"] for r in authed_client.get(f"/api/analyses/{run_id}").json()["results"]}

    found = results["clauses"]["clauses"][0]
    assert found["source_verified"]  # the fake provider quotes real sentences
    force_majeure, insurance = results["missing_clauses"]["missing"]
    assert force_majeure["review_flags"] == ["missing_clause_found"]
    assert force_majeure["found_pages"] == [found["page_number"]]
    assert "review_flags" not in insurance
