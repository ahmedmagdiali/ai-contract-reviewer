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


FEES = {1: "2. FEES. The Client shall pay a monthly fee of USD 4,000 within thirty (30) days.\nStart date: 1 January 2027."}


def test_amount_matching_the_page_is_accepted():
    item = {"source_text": "The Client shall pay a monthly fee of USD 4,000", "page_number": 1, "amount": "USD 4,000", "due": "within 30 days"}
    out = ground_output({"terms": [item]}, FEES, has_native_pages=True)
    assert out["terms"][0]["source_verified"] is True and out["terms"][0]["unverified_fields"] == []


def test_invented_amount_is_flagged_even_with_a_real_quote():
    item = {"source_text": "The Client shall pay a monthly fee of USD 4,000", "page_number": 1, "amount": "USD 9,000", "due": None}
    out = ground_output({"terms": [item]}, FEES, has_native_pages=True)
    assert out["terms"][0]["source_verified"] is True
    assert out["terms"][0]["unverified_fields"] == ["amount"]


def test_iso_date_matches_prose_date():
    item = {"source_text": "Start date: 1 January 2027", "page_number": 1, "date": "2027-01-01", "date_text": "1 January 2027"}
    assert ground_output({"dates": [item]}, FEES, has_native_pages=True)["dates"][0]["unverified_fields"] == []


def test_wrong_date_is_flagged():
    item = {"source_text": "Start date: 1 January 2027", "page_number": 1, "date": "2028-03-15", "date_text": None}
    assert ground_output({"dates": [item]}, FEES, has_native_pages=True)["dates"][0]["unverified_fields"] == ["date"]


def test_arabic_indic_digits_match_western_digits():
    pages = {1: "يدفع العميل مبلغ ٥٬٠٠٠ ريال شهرياً"}
    item = {"source_text": "يدفع العميل مبلغ ٥٬٠٠٠ ريال", "page_number": 1, "amount": "5,000 SAR"}
    assert ground_output({"t": [item]}, pages, has_native_pages=True)["t"][0]["unverified_fields"] == []


def test_top_level_total_value_is_checked_against_whole_contract():
    out = ground_output({"total_contract_value": "USD 48,000", "terms": []}, FEES, has_native_pages=True)
    assert out["unverified_fields"] == ["total_contract_value"]


def test_items_without_numeric_fields_get_no_flag():
    out = ground_output({"a": {"source_text": "monthly fee of USD 4,000", "page_number": 1, "title": "x"}}, FEES, has_native_pages=True)
    assert "unverified_fields" not in out["a"]
