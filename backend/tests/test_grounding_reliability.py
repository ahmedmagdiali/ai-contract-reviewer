"""Phase 5A grounding rules: quote-scoped numbers, ellipsis quotes, claim/quote contradictions.

R1–R5 are the reproductions in docs/AI_ANALYSIS_RELIABILITY_AUDIT.md section 8.
"""

from app.services.contract_analysis.consistency import review_flags
from app.services.contract_analysis.grounding import claimed_numbers, ground_output, source_numbers

PAGES = {
    1: "Article 9: The Supplier's total liability shall not exceed 50,000 SAR. Payment is due within 30 days.",
    2: "Article 12: Either party may terminate with 60 days notice. The renewal notice period is 90 days before expiry.",
}


def finding(quote, page=1, **fields):
    return {"title": "x", "description": "d", "risk_level": "high", "source_text": quote, "page_number": page,
            "explanation": "", "suggested_action": "", **fields}


def ground(item, pages=PAGES, key="findings"):
    return ground_output({key: [item]}, pages, has_native_pages=True)[key][0]


# Numbers ------------------------------------------------------------------------------------


def test_r2_root_notice_period_is_checked_against_the_contract():
    out = ground_output({"term_length": "12 months", "auto_renewal": True, "renewal_terms": None,
                         "notice_period": "45 days before expiry", "dates": []}, PAGES, has_native_pages=True)
    assert out["unverified_fields"] == ["notice_period"]


def test_root_date_facts_present_in_the_contract_pass():
    out = ground_output({"term_length": None, "auto_renewal": True, "renewal_terms": None,
                         "notice_period": "90 days before expiry", "dates": []}, PAGES, has_native_pages=True)
    assert out["unverified_fields"] == []


def test_r3_number_from_another_clause_is_not_in_the_quote():
    item = {"kind": "notice_deadline", "description": "non-renewal notice", "date": None,
            "date_text": "60 days before expiry", "source_text": "The renewal notice period is 90 days before expiry", "page_number": 2}
    out = ground(item, key="dates")
    assert out["source_verified"] is True
    assert out["unverified_fields"] == []  # 60 is in the contract…
    assert out["not_in_quote_fields"] == ["date_text"]  # …but not in the quoted renewal clause


def test_termination_period_does_not_support_a_renewal_claim():
    out = ground(finding("Either party may terminate with 60 days notice", 2, description="Renewal notice is 90 days"))
    assert out["not_in_quote_fields"] == ["description"]


def test_r5_number_in_description_not_in_the_contract():
    out = ground(finding("The Supplier's total liability shall not exceed 50,000 SAR", description="Liability capped at 5,000,000 SAR"))
    assert out["source_verified"] is True and out["unverified_fields"] == ["description"]


def test_description_matching_its_quote_has_no_warning():
    out = ground(finding("The Supplier's total liability shall not exceed 50,000 SAR", description="Liability capped at SAR 50000"))
    assert out["unverified_fields"] == [] and "not_in_quote_fields" not in out


def test_description_without_numbers_adds_no_annotation():
    out = ground(finding("The Supplier's total liability shall not exceed 50,000 SAR", description="Liability is capped"))
    assert "unverified_fields" not in out and "not_in_quote_fields" not in out


def test_unverified_quote_numbers_are_checked_against_the_whole_contract():
    out = ground(finding("A clause that does not exist anywhere", description="Notice of 90 days"))
    assert out["source_verified"] is False and out["unverified_fields"] == [] and "not_in_quote_fields" not in out


def test_arabic_indic_digits_thousands_and_percentages():
    pages = {1: "يدفع العميل مبلغ ٥٬٠٠٠ ريال شهرياً وغرامة تأخير ٢٫٥٪ عن كل شهر."}
    item = finding("يدفع العميل مبلغ ٥٬٠٠٠ ريال شهرياً وغرامة تأخير ٢٫٥٪", description="5,000 SAR monthly and 2.5% late fee")
    out = ground(item, pages)
    assert out["unverified_fields"] == [] and "not_in_quote_fields" not in out


def test_hijri_and_gregorian_date_forms():
    pages = {1: "يسري هذا العقد اعتباراً من تاريخ ١/٧/١٤٤٨هـ.\nويبدأ التشغيل في 1 يوليو 2027م."}
    hijri = ground({"kind": "start", "description": "start", "date": None, "date_text": "1448/07/01",
                    "source_text": "يسري هذا العقد اعتباراً من تاريخ ١/٧/١٤٤٨هـ", "page_number": 1}, pages, key="dates")
    gregorian = ground({"kind": "start", "description": "start", "date": "2027-07-01", "date_text": "1 July 2027",
                        "source_text": "ويبدأ التشغيل في 1 يوليو 2027م", "page_number": 1}, pages, key="dates")
    assert hijri["unverified_fields"] == [] and "not_in_quote_fields" not in hijri
    assert gregorian["unverified_fields"] == [] and "not_in_quote_fields" not in gregorian


def test_numbers_written_as_words_in_the_contract():
    pages = {1: "ويخطر بها المزود كتابياً خلال عشرة أيام من استلام الفاتورة.\nThe term is thirty days."}
    arabic = ground({"party": "client", "obligation": "notify", "deadline": "خلال 10 أيام", "risk_level": "low",
                     "source_text": "ويخطر بها المزود كتابياً خلال عشرة أيام", "page_number": 1}, pages, key="obligations")
    english = ground(finding("The term is thirty days", description="30-day term"), pages)
    assert arabic["unverified_fields"] == [] and "not_in_quote_fields" not in arabic
    assert english["unverified_fields"] == [] and "not_in_quote_fields" not in english


def test_article_clause_and_page_references_are_not_claims():
    assert claimed_numbers("وفق المادة (98) والبند 3.2 (صفحة 4) خلال 30 يوماً") == {"30"}
    assert claimed_numbers("Articles 4 and 9, see page 7: 60 days") == {"60"}
    assert claimed_numbers("تعليق الخدمات (بنود 120 و156)") == set()
    assert "3" in source_numbers("ثلاثة أشهر")


def test_existing_amount_fields_keep_their_public_shape():
    item = {"source_text": "The Supplier's total liability shall not exceed 50,000 SAR", "page_number": 1,
            "amount": "SAR 9,000", "due": None}
    out = ground(item, key="terms")
    assert out["unverified_fields"] == ["amount"] and out["source_verified"] is True


def test_chat_answers_are_not_changed_by_field_checks():
    output = {"kind": "mixed", "answer": "If you pay 15 days late, 2% applies.", "contract_status": "answered",
              "citations": [{"source_text": "Payment is due within 30 days", "page_number": 1}]}
    out = ground_output(output, PAGES, has_native_pages=True)
    assert "unverified_fields" not in out and out["citations"][0] == {
        "source_text": "Payment is due within 30 days", "page_number": 1, "source_verified": True}


# Ellipsis quotes ----------------------------------------------------------------------------

ARTICLES = {
    1: "المادة (5): الدفع\nيلتزم العميل بسداد كل فاتورة خلال (30) يوماً من تاريخ استلامها، وتستحق غرامة تأخير بنسبة (2%) عن كل شهر.\n"
       "المادة (6): الإنهاء\nيجوز لأي من الطرفين إنهاء العقد بإشعار كتابي قبل (60) يوماً.\n"
       "Article 7: Renewal\nThis agreement renews automatically for 12 months unless either party gives notice 90 days before expiry.\n"
       "Article 8: Termination\nEither party may terminate for convenience on 60 days written notice.",
    2: "The Customer shall pay all invoices within 45 days of receipt. " + "Operational wording without clause headings. " * 12
       + "The late fee is two percent per month on overdue amounts.",
}


def verified(quote, page=1):
    return ground({"source_text": quote, "page_number": page}, ARTICLES, key="q")["source_verified"]


def test_contiguous_quote_still_verifies():
    assert verified("يلتزم العميل بسداد كل فاتورة خلال (30) يوماً من تاريخ استلامها")


def test_ellipsis_within_one_clause_verifies_in_arabic_and_english():
    assert verified("يلتزم العميل بسداد كل فاتورة … وتستحق غرامة تأخير بنسبة (2%)")
    assert verified("This agreement renews automatically ... gives notice 90 days before expiry")


def test_r4_ellipsis_across_clauses_is_rejected():
    assert not verified("This agreement renews automatically for 12 months … terminate for convenience on 60 days")
    assert not verified("يلتزم العميل بسداد كل فاتورة … إنهاء العقد بإشعار كتابي قبل (60) يوماً")


def test_short_ellipsis_fragments_are_rejected():
    assert not verified("This agreement renews automatically … 90 days")


def test_ellipsis_on_a_page_without_headings_needs_nearby_parts():
    assert not verified("The Customer shall pay all invoices … The late fee is two percent per month", 2)
    assert verified("Operational wording without clause headings … Operational wording without clause", 2)


def test_repeated_fragment_uses_the_occurrence_in_the_right_clause():
    pages = {1: "المادة (1): أحكام\nيلتزم الطرفان بالتعاون.\nالمادة (2): الإشعار\nيلتزم الطرفان بالتعاون وإرسال الإشعارات كتابياً خلال (7) أيام."}
    assert ground({"source_text": "يلتزم الطرفان بالتعاون … الإشعارات كتابياً خلال (7) أيام", "page_number": 1}, pages, key="q")["source_verified"]


def test_ellipsis_quote_page_is_attributed_to_the_page_it_is_on():
    out = ground({"source_text": "This agreement renews automatically ... gives notice 90 days before expiry", "page_number": 2}, ARTICLES, key="q")
    assert out["source_verified"] is True and out["page_number"] == 1


# Claim/quote contradictions ------------------------------------------------------------------

CAP_EN = "The Supplier's total liability under this Agreement shall not exceed the fees paid in the 12 months before the claim."
CAP_AR = "لا تتجاوز المسؤولية الإجمالية للمزود عن أي مطالبة ناشئة عن هذا العقد مجموع الرسوم المدفوعة خلال (12) شهراً."


def flags(title, description, quote):
    return review_flags({"title": title, "description": description, "source_text": quote})


def test_r1_unlimited_claim_with_a_capped_quote_is_flagged():
    out = ground(finding("The Supplier's total liability shall not exceed 50,000 SAR", title="Unlimited liability",
                         description="The Supplier has unlimited liability."))
    assert out["source_verified"] is True and out["review_flags"] == ["unlimited_claim_capped_quote"]
    assert out["title"] == "Unlimited liability" and out["risk_level"] == "high"  # flagged, never rewritten


def test_arabic_unlimited_claim_with_a_capped_quote_is_flagged():
    assert flags("مسؤولية غير محدودة", "مسؤولية المزود غير محدودة بموجب العقد.", CAP_AR) == ["unlimited_claim_capped_quote"]
    assert flags("Unlimited liability", "There is no cap on liability.", CAP_EN) == ["unlimited_claim_capped_quote"]


def test_cap_with_an_exception_is_not_flagged():
    quote = CAP_AR.rstrip(".") + "، ولا يسري هذا الحد على حالات الغش أو الإهمال الجسيم."
    assert flags("مسؤولية غير محدودة", "المسؤولية غير محدودة في حالات الغش", quote) == []
    assert flags("Unlimited liability", "Liability is unlimited", CAP_EN + " This cap does not apply to fraud.") == []


def test_indemnity_carve_out_claims_are_not_flagged():
    assert flags("Unlimited indemnity", "The Client's indemnity liability is unlimited.", CAP_EN) == []
    assert flags("تعويض غير محدود", "التزام العميل بالتعويض غير محدود المسؤولية", CAP_AR) == []


def test_other_liability_categories_are_not_flagged():
    assert flags("Unlimited liability for data breaches", "Liability for data protection breaches is unlimited.", CAP_EN) == []


def test_conditional_limits_are_not_flagged():
    quote = "The Supplier's liability shall not exceed USD 100,000 unless the loss results from gross negligence."
    assert flags("Unlimited liability", "Liability is unlimited", quote) == []


def test_a_cap_on_the_other_party_is_not_flagged():
    assert flags("Unlimited client liability", "The Client's liability is unlimited.", CAP_EN) == []
    assert flags("مسؤولية العميل غير محدودة", "مسؤولية العميل غير محدودة", CAP_AR) == []


def test_unverified_quotes_get_no_contradiction_flag():
    out = ground(finding("A liability clause that isn't in the contract shall not exceed 5 SAR", title="Unlimited liability",
                         description="The Supplier has unlimited liability."))
    assert out["source_verified"] is False and "review_flags" not in out
