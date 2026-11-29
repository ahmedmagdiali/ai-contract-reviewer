from app.services.contract_analysis.grounding import ground_output, normalize

PAGES = {
    1: "1. SCOPE\nThe Supplier shall deliver the goods\nwithin thirty (30) days of the order.",
    2: "2. PAYMENT\nThe Customer shall pay all invoices within 45 days.\nيلتزم الطرفُ الثاني بسداد المستحقات.",
}


def item(quote, page):
    return {"title": "x", "source_text": quote, "page_number": page}


def test_normalize_ignores_case_punctuation_linebreaks_and_arabic_marks():
    assert normalize("The  Supplier,\nshall “deliver”") == "the supplier shall deliver"
    assert normalize("الطرفُ الثاني") == normalize("الطرف الثاني")


def test_verified_quote_keeps_page():
    out = ground_output({"findings": [item("the supplier shall deliver the goods within thirty", 1)]}, PAGES, has_native_pages=True)
    assert out["findings"][0] == {**item("the supplier shall deliver the goods within thirty", 1), "source_verified": True}


def test_wrong_page_is_corrected():
    out = ground_output({"a": item("pay all invoices within 45 days", 1)}, PAGES, has_native_pages=True)
    assert out["a"]["source_verified"] is True and out["a"]["page_number"] == 2


def test_quote_with_ellipsis_matches_fragments_in_order():
    out = ground_output({"a": item("The Supplier shall deliver … within thirty (30) days", 1)}, PAGES, has_native_pages=True)
    assert out["a"]["source_verified"] is True


def test_arabic_quote_without_diacritics_matches():
    out = ground_output({"a": item("يلتزم الطرف الثاني بسداد المستحقات", 2)}, PAGES, has_native_pages=True)
    assert out["a"]["source_verified"] is True


def test_invented_quote_is_flagged_and_keeps_no_false_page():
    out = ground_output({"a": item("The Customer may terminate at any time", 7)}, PAGES, has_native_pages=True)
    assert out["a"]["source_verified"] is False and out["a"]["page_number"] is None


def test_too_short_quote_is_not_verified():
    out = ground_output({"a": item("the", 1)}, PAGES, has_native_pages=True)
    assert out["a"]["source_verified"] is False


def test_docx_never_reports_page_numbers():
    out = ground_output({"a": item("pay all invoices within 45 days", 1)}, {1: PAGES[2]}, has_native_pages=False)
    assert out["a"]["source_verified"] is True and out["a"]["page_number"] is None


def test_nested_items_and_null_quotes():
    out = ground_output({"parties": [{"name": "A", "source_text": None, "page_number": 3}]}, PAGES, has_native_pages=True)
    assert out["parties"][0]["source_verified"] is False and out["parties"][0]["page_number"] is None
