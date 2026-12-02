"""Paragraph-level context (candidate, not used by the chat service): segmentation and selection.

Synthetic Arabic contracts only. The benchmark results are in scripts/chat-eval/RAG_CONTEXT_OPTIMIZATION_AUDIT.md.
"""

from app.models.contract import ContractPage
from app.services.contract_analysis.grounding import ground_output
from app.services.contract_chat import context as page_context
from app.services.contract_chat.paragraphs import EXCERPT_SEPARATOR, select_units
from app.services.contract_chat.prompting import chat_user_prompt
from app.services.contract_chat.segments import references, segment_page, segment_pages

# Operational boilerplate with no legal-concept words, like the bulk of a long services contract.
FILLER = (
    "يحرص الطرفان على توثيق القرارات الصادرة عن اجتماعات المتابعة في محاضر مكتوبة يعتمدها ممثلا الطرفين. "
    "تُعقد ورش عمل عند الحاجة لمراجعة متطلبات الأعمال الجديدة، ويُحدد المشاركون فيها بالتنسيق بين ممثلي الطرفين. "
    "يقدّم المزوّد في نهاية كل مرحلة ملخصاً بالأعمال المنجزة والمخرجات المسلّمة والملاحظات المفتوحة إن وجدت."
)
INDEMNITY = "يلتزم العميل بتعويض المزوّد وحمايته من جميع المطالبات المقدمة من الغير، وذلك دون حد أقصى لمبلغ التعويض."
TERMINATION = "لا يجوز لأي من الطرفين إنهاء هذا العقد بإرادته المنفردة قبل انتهاء المدة الأولية إلا في حالات الإخلال الجوهري."
PAYMENT = "يلتزم العميل بسداد رسوم شهرية قدرها (٤٢,٠٠٠) ريال سعودي، ويُسدد كل فاتورة خلال (٣٠) يوماً من تاريخ استلامها."
LATE = "تستحق على كل مبلغ لم يُسدد في موعده غرامة تأخير بنسبة (1%) عن كل شهر تأخير وبحد أقصى (10%) من قيمة الفاتورة."
LATE_EXCEPTION = "ولا تسري غرامة التأخير المشار إليها على المبالغ المعترض عليها بحسن نية."
RENEWAL = "يتجدد هذا العقد تلقائياً لمدد مماثلة مدة كل منها (12) شهراً، ما لم يُخطر أحد الطرفين الطرف الآخر برغبته في عدم التجديد خلال مهلة الإشعار المحددة في المادة (9)."
NOTICE = "لأغراض هذا العقد، تكون مهلة الإشعار بعدم التجديد (90) يوماً سابقة لتاريخ انتهاء المدة السارية."


def article(number: int, title: str, body: str) -> str:
    return f"المادة ({number}): {title}\n{body}\n"


def long_contract(pages: int = 48) -> list[ContractPage]:
    """A contract over the 60,000-character budget with critical clauses at known places."""
    special = {
        3: [(17, "الرسوم والدفع", PAYMENT), (18, "غرامة التأخير", LATE)],
        4: [(25, "الاعتراض", LATE_EXCEPTION)],
        2: [(9, "مهلة الإشعار", NOTICE)],
        11: [(88, "التجديد", RENEWAL)],
        13: [(102, "التعويض", INDEMNITY)],
        pages: [(400, "إنهاء العقد", TERMINATION)],
    }
    out = []
    for number in range(1, pages + 1):
        units = [article(1000 + number * 10 + k, "التنسيق", FILLER) for k in range(5)]
        for position, (n, title, body) in enumerate(special.get(number, [])):
            units.insert(2 + position, article(n, title, body))
        out.append(ContractPage(page_number=number, text="".join(units)))
    return out


def sent_text(context) -> str:
    return "\n".join(page.text for page in context.pages)


# Segmentation ------------------------------------------------------------------------------------


def test_units_are_exact_slices_with_their_page_number_and_offsets():
    text = article(12, "الرسوم", PAYMENT) + article(13, "التأخير", LATE)
    segments = segment_page(7, text)
    assert [s.number for s in segments] == [12, 13]
    for segment in segments:
        assert segment.page_number == 7 and text[segment.start : segment.end] == segment.text
    assert "".join(s.text for s in segments) == text  # nothing is lost between units


def test_headings_with_arabic_indic_digits_english_and_extraction_noise():
    text = "اًلمادة (١٢): الرسوم\n" + PAYMENT + "\nArticle 4: Payment terms\nThe Client shall pay within 30 days.\n"
    segments = segment_page(1, text)
    assert [s.number for s in segments] == [12, 4]
    assert segments[0].text.startswith("اًلمادة (١٢)") and segments[1].text.startswith("Article 4")


def test_reversed_mixed_language_heading_starts_a_unit_without_a_wrong_number():
    # How a PDF text layer can store "المادة (29): حدود المسؤولية (Limitation of Liability)".
    text = article(28, "السرية", FILLER) + ")Limitation of Liability( ): حدود المسؤولية92( المادة\nلا تتجاوز المسؤولية الإجمالية للمزوّد رسوم 12 شهراً.\n"
    segments = segment_page(1, text)
    assert len(segments) == 2 and segments[1].number is None and "لا تتجاوز" in segments[1].text


def test_wrapped_lines_never_split_a_clause():
    # A line wrap can put "(24) شهراً" or a cross-reference "المادة (83)." at the start of a line.
    text = (
        "المادة (5): التجديد\nيتجدد العقد تلقائياً لمدد مماثلة قدر كل منها\n(24) شهراً ما لم يُخطر أحد الطرفين الآخر خلال المهلة المحددة في\n"
        "المادة (83).\nالمادة (6): السرية\n" + FILLER + "\n"
    )
    segments = segment_page(1, text)
    assert [s.number for s in segments] == [5, 6]
    assert "(24) شهراً" in segments[0].text and "المادة (83)." in segments[0].text


def test_numbered_clauses_after_a_sentence_end_are_units():
    text = "يلتزم المزوّد بما يلي:\n1. تقديم الخدمات.\n2. تقديم التقارير.\n"
    assert [s.number for s in segment_page(1, text)] == [None, 1, 2]


def test_text_at_the_top_of_a_page_continues_the_previous_unit():
    pages = [
        ContractPage(page_number=1, text=article(1, "الإنهاء", "يجوز لأي من الطرفين إنهاء هذا العقد بموجب إشعار كتابي يوجّه إلى الطرف الآخر قبل")),
        ContractPage(page_number=2, text="(60) يوماً من التاريخ المحدد للإنهاء.\n" + article(2, "السرية", FILLER)),
    ]
    first, top, _ = segment_pages(pages)
    assert top.page_number == 2 and top.continues and top.number is None
    assert not first.continues  # page 1 has nothing before it


def test_cross_references_are_read_in_both_digit_systems():
    assert references("خلال مهلة الإشعار المحددة في المادة (٨٣).") == {83}
    assert references("as set out in Article 12 and البند 4") == {12, 4}


# Selection --------------------------------------------------------------------------------------


def test_contract_within_the_budget_is_still_sent_whole():
    pages = long_contract(6)
    assert sum(len(p.text) for p in pages) < 60_000
    context = select_units(pages, "وش مخاطر الدفع؟", 60_000)
    assert context.pages == pages and not context.narrowed


def test_broad_review_of_48_pages_keeps_every_critical_clause_in_less_context():
    pages = long_contract(48)
    question = "راجع العقد كامل وقل لي أهم المخاطر علي كعميل\n"
    units = select_units(pages, question, 60_000, cover_all=True)
    whole_pages = page_context.select_pages(pages, question, 60_000, cover_all=True)
    text = sent_text(units)
    # Unlimited indemnity, the last-page termination clause, payment terms and the late fee.
    for clause in (INDEMNITY, TERMINATION, PAYMENT, LATE):
        assert clause in text
    assert 48 in [p.page_number for p in units.pages]
    assert len(text) < 0.75 * len(sent_text(whole_pages))


def test_a_clause_travels_with_its_exception_and_the_article_it_cites():
    pages = long_contract(48)
    late = sent_text(select_units(pages, "كم غرامة التأخير في السداد؟\n", 60_000))
    assert LATE in late and LATE_EXCEPTION in late  # "المشار إليها": the exception on the next page
    renewal = sent_text(select_units(pages, "كم يوم لازم أبلغهم قبل عشان ما يتجدد العقد؟\n", 60_000))
    assert RENEWAL in renewal and NOTICE in renewal  # the notice period defined in article (9)


def test_clause_continued_on_the_next_page_is_sent_whole():
    pages = long_contract(48)
    split = "يجوز لأي من الطرفين إنهاء هذا العقد دون إبداء أسباب بموجب إشعار كتابي يوجّه إلى الطرف الآخر قبل"
    pages[19] = ContractPage(page_number=20, text=pages[19].text + article(150, "إنهاء العقد", split))
    pages[20] = ContractPage(page_number=21, text="(60) يوماً من التاريخ المحدد للإنهاء.\n" + pages[20].text)
    context = select_units(pages, "هل أقدر أنهي العقد بدون سبب؟ وكم مدة الإشعار؟\n", 60_000)
    by_page = {p.page_number: p.text for p in context.pages}
    assert split in by_page[20] and by_page[21].startswith("(60) يوماً من التاريخ المحدد للإنهاء.")


def test_excerpts_are_exact_page_text_without_duplicates_and_quotes_still_verify():
    pages = long_contract(48)
    stored = {p.page_number: p.text for p in pages}
    context = select_units(pages, "راجع العقد كامل وقل لي أهم المخاطر\n", 60_000, priority_pages=[13, 3, 13], cover_all=True)
    numbers = [p.page_number for p in context.pages]
    assert numbers == sorted(set(numbers))  # each page once, in document order
    for page in context.pages:
        pieces = page.text.split(EXCERPT_SEPARATOR)
        assert all(piece in stored[page.page_number] for piece in pieces)
        assert len(pieces) == len(set(pieces))  # a unit reached by two paths is sent once
        assert (page.page_number in context.excerpted) == (page.text != stored[page.page_number])
    # A quote copied from an excerpt verifies against the stored page, with its page number.
    output = ground_output({"citations": [{"source_text": INDEMNITY, "page_number": 13}]}, stored, has_native_pages=True)
    assert output["citations"][0]["source_verified"] is True and output["citations"][0]["page_number"] == 13


def test_whole_document_and_unrecognised_questions_use_page_selection_unchanged():
    pages = long_contract(48)
    for question in (
        "هل يوجد تعارض في مدة سداد الفواتير بين بنود العقد؟\n",  # conflict: the whole document matters
        "هل يتضمن العقد بند قوة قاهرة؟ وما شروطه؟\n",  # existence: must not be judged from a few units
        "ما التزامات العميل المالية في هذا العقد؟\n",  # no legal concept recognised: nothing safe to filter on
    ):
        units, whole = select_units(pages, question, 60_000), page_context.select_pages(pages, question, 60_000)
        assert [p.page_number for p in units.pages] == [p.page_number for p in whole.pages]
        assert all(a.text == b.text for a, b in zip(units.pages, whole.pages, strict=True)) and not units.excerpted


def test_partial_pages_are_announced_to_the_model():
    pages = long_contract(48)
    context = select_units(pages, "وش مخاطر الدفع والسداد؟\n", 60_000)
    prompt = chat_user_prompt(title="عقد", pages=context.pages, has_native_pages=True, narrowed=context.narrowed,
                              history="", question="وش مخاطر الدفع والسداد؟", excerpted=context.excerpted, total_pages=48)
    assert "only in part" in prompt and "never that the contract doesn't contain it" in prompt
    assert f"[[Page {context.pages[0].page_number}]]" in prompt


def test_selection_only_uses_the_pages_it_is_given():
    # No cache or shared state: another contract's text can't appear, and results don't depend on order of calls.
    mine, other = long_contract(48), long_contract(48)
    other = [ContractPage(page_number=p.page_number, text=p.text.replace("المزوّد", "مزوّد آخر سري")) for p in other]
    question = "مين يعوّض لو أحد رفع مطالبة علينا؟ وفيه حد؟\n"
    def view(context):
        return [(p.page_number, p.text) for p in context.pages], context.excerpted

    first = select_units(mine, question, 60_000)
    select_units(other, question, 60_000)
    again = select_units(mine, question, 60_000)
    assert view(first) == view(again) and "مزوّد آخر سري" not in sent_text(again)


def test_chat_service_still_uses_page_selection():
    from app.services import chat

    assert chat.select_pages is page_context.select_pages
