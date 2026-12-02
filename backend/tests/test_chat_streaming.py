"""Streaming chat answers (SSE), routing, usage metrics and long-contract page selection."""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.database import get_session_factory
from app.models.analysis import AnalysisResult, AnalysisRun, AnalysisStatus, ModuleStatus
from app.models.chat import ChatMessage
from app.models.contract import Contract, ContractPage
from app.schemas.chat import ChatAnswer, Citation
from app.services.ai.provider import AIProviderError, AnswerDelta, Generation
from app.services.chat import ChatService
from app.services.contract_chat.analysis_map import analysis_pages
from app.services.contract_chat.context import history_text, select_pages
from app.services.contract_chat.routing import route, social_reply
from tests import documents
from tests.conftest import csrf_headers, register, upload
from tests.test_chat import PAGES, Recorder, new_chat, new_contract, override, send

ANSWER = ChatAnswer(
    kind="contract",
    answer="The fee is USD 4,000 per month.",
    contract_status="answered",
    citations=[Citation(source_text="The Client shall pay USD 4,000 per month", page_number=2)],
)


class StreamRecorder(Recorder):
    """A provider that streams: yields the answer in pieces, then the final generation."""

    def __init__(self, answer=ANSWER, fail_after: int | None = None):
        super().__init__(answer)
        self.fail_after = fail_after
        self.closed = False

    def stream(self, *, system, user, schema, text_field, options=None):
        self.calls.append({"system": system, "user": user, "schema": schema, "options": options, "stream": True})
        text = self.answer.answer
        try:
            for index in range(0, len(text), 5):
                if self.fail_after is not None and index >= self.fail_after:
                    raise AIProviderError("The AI provider did not respond in time.")
                yield AnswerDelta(text[index : index + 5])
            yield Generation(output=self.answer, input_tokens=5000, output_tokens=300, cached_input_tokens=4800, reasoning_tokens=120)
        finally:
            self.closed = True


@pytest.fixture
def streaming(monkeypatch):
    recorder = StreamRecorder()
    monkeypatch.setattr("app.services.chat.build_provider", lambda config, settings, **kwargs: recorder)
    return recorder


@pytest.fixture
def plain(monkeypatch):
    recorder = Recorder(ANSWER)
    monkeypatch.setattr("app.services.chat.build_provider", lambda config, settings, **kwargs: recorder)
    return recorder


def stream(client, contract_id, conversation_id, content="What is the monthly fee?", client_id=None, headers=None):
    response = client.post(
        f"/api/contracts/{contract_id}/conversations/{conversation_id}/messages/stream",
        json={"content": content, "client_message_id": client_id or uuid.uuid4().hex},
        headers=csrf_headers(client) if headers is None else headers,
    )
    return response


def events(response) -> list[tuple[str, dict]]:
    parsed = []
    for block in response.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        parsed.append((lines["event"], json.loads(lines["data"])))
    return parsed


def setup(client):
    contract_id = new_contract(client)
    return contract_id, new_chat(client, contract_id).json()["id"]


def stored_reply(message_id: str) -> ChatMessage:
    with get_session_factory()() as db:
        return db.get(ChatMessage, uuid.UUID(message_id))


# Streaming -----------------------------------------------------------------------------------------


def test_answer_is_streamed_incrementally_and_citations_arrive_verified_at_the_end(authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    response = stream(authed_client, contract_id, conversation_id)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "no-transform" in response.headers["cache-control"]

    received = events(response)
    names = [name for name, _ in received]
    assert names[0] == "message" and names[-1] == "done" and names.count("delta") > 3
    assert received[0][1]["assistant_message"]["status"] == "pending"
    # Deltas carry text only; nothing in them can be shown as a verified citation.
    assert all(set(data) == {"text"} for name, data in received if name == "delta")
    assert "".join(data["text"] for name, data in received if name == "delta") == ANSWER.answer

    done = received[-1][1]["assistant_message"]
    assert done["status"] == "completed" and done["content"] == ANSWER.answer
    assert done["answer"]["citations"][0]["source_verified"] is True
    assert done["answer"]["evidence"] == "supported"
    # The stored message is exactly what the conversation endpoint returns.
    detail = authed_client.get(f"/api/contracts/{contract_id}/conversations/{conversation_id}").json()
    assert detail["messages"][-1] == done


def test_unverified_quotes_are_never_verified_in_a_streamed_answer(authed_client, streaming):
    streaming.answer = ChatAnswer(
        kind="contract", answer="The fee is zero.", contract_status="answered",
        citations=[Citation(source_text="The Client pays nothing at all", page_number=2)],
    )
    contract_id, conversation_id = setup(authed_client)
    done = events(stream(authed_client, contract_id, conversation_id))[-1][1]["assistant_message"]
    citation = done["answer"]["citations"][0]
    assert citation["source_verified"] is False and citation["page_number"] is None
    assert done["answer"]["evidence"] == "unsupported"


def test_streamed_reply_records_usage_and_timing(authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    done = events(stream(authed_client, contract_id, conversation_id))[-1][1]["assistant_message"]
    reply = stored_reply(done["id"])
    assert reply.streamed is True and reply.route == "standard" and reply.model == "fake"
    assert (reply.input_tokens, reply.cached_input_tokens, reply.output_tokens, reply.reasoning_tokens) == (5000, 4800, 300, 120)
    assert reply.ttft_ms is not None and reply.duration_ms is not None and reply.ttft_ms <= reply.duration_ms
    assert reply.reasoning_effort == "low"
    assert reply.cost_usd is None  # the development provider has no price: never a guessed cost


def test_provider_without_streaming_falls_back_to_one_piece(authed_client, plain):
    contract_id, conversation_id = setup(authed_client)
    received = events(stream(authed_client, contract_id, conversation_id))
    assert [name for name, _ in received] == ["message", "delta", "done"]
    assert received[-1][1]["assistant_message"]["status"] == "completed"
    assert stored_reply(received[-1][1]["assistant_message"]["id"]).streamed is False


def test_streaming_can_be_disabled_by_configuration(app, authed_client, streaming):
    override(app, ai_chat_streaming=False)
    contract_id, conversation_id = setup(authed_client)
    received = events(stream(authed_client, contract_id, conversation_id))
    assert [name for name, _ in received] == ["message", "delta", "done"]
    assert "stream" not in streaming.calls[0]


def test_provider_failure_mid_stream_stores_a_failed_reply_without_partial_text(authed_client, streaming):
    streaming.fail_after = 10
    contract_id, conversation_id = setup(authed_client)
    received = events(stream(authed_client, contract_id, conversation_id))
    done = received[-1][1]["assistant_message"]
    assert done["status"] == "failed" and done["content"] == "" and done["answer"] is None
    assert done["error"] == "The AI provider did not respond in time."  # safe message, no internals


def test_cancelling_stops_the_provider_and_marks_the_reply_stopped(authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    with get_session_factory()() as db:
        service = ChatService(db, get_settings())
        from app.models.user import User

        owner = db.scalars(select(User)).one()
        prepared = service.prepare_message(
            owner, uuid.UUID(contract_id), uuid.UUID(conversation_id), content="What is the fee?", client_message_id=uuid.uuid4().hex
        )
        texts = service.generate_reply(prepared, stream=True)
        assert next(texts)  # first piece arrived
        texts.close()  # what the endpoint does when the client disconnects
        reply_id = prepared.reply.id
    assert streaming.closed is True
    reply = stored_reply(str(reply_id))
    assert reply.status.value == "failed" and reply.content == ""
    assert reply.error == "The answer was stopped before it finished."
    # The chat is usable again straight away.
    assert send(authed_client, contract_id, conversation_id).json()["assistant_message"]["status"] == "completed"


def test_retried_stream_returns_the_stored_answer_without_a_second_ai_call(authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    client_id = uuid.uuid4().hex
    first = events(stream(authed_client, contract_id, conversation_id, client_id=client_id))
    again = events(stream(authed_client, contract_id, conversation_id, client_id=client_id))
    assert [name for name, _ in again] == ["message", "done"]
    assert again[-1][1]["assistant_message"] == first[-1][1]["assistant_message"]
    assert len(streaming.calls) == 1
    detail = authed_client.get(f"/api/contracts/{contract_id}/conversations/{conversation_id}").json()
    assert len(detail["messages"]) == 2


def test_stream_and_json_endpoints_share_idempotency(authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    client_id = uuid.uuid4().hex
    streamed = events(stream(authed_client, contract_id, conversation_id, client_id=client_id))[-1][1]["assistant_message"]
    replay = send(authed_client, contract_id, conversation_id, client_id=client_id).json()["assistant_message"]
    assert replay["id"] == streamed["id"] and len(streaming.calls) == 1


def test_streaming_requires_authentication_and_csrf(client, authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    no_csrf = stream(authed_client, contract_id, conversation_id, headers={})
    assert no_csrf.status_code == 403
    authed_client.cookies.clear()
    assert stream(authed_client, contract_id, conversation_id).status_code == 401
    assert streaming.calls == []


def test_streaming_to_another_users_conversation_is_not_found(app, client, authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    other_contract = new_contract(authed_client, name="other.pdf")
    # Same user, wrong contract in the URL.
    assert stream(authed_client, other_contract, conversation_id).status_code == 404
    authed_client.cookies.clear()
    register(authed_client, "mallory@example.com")
    assert stream(authed_client, contract_id, conversation_id).status_code == 404
    assert streaming.calls == []


def test_refusals_happen_before_the_stream_opens(app, authed_client, streaming):
    override(app, chat_max_user_messages_per_hour=1)
    contract_id, conversation_id = setup(authed_client)
    assert stream(authed_client, contract_id, conversation_id).status_code == 200
    limited = stream(authed_client, contract_id, conversation_id)
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "chat_limit"
    assert len(streaming.calls) == 1


def test_streamed_content_never_appears_in_logs(authed_client, streaming, caplog):
    secret = "Zebra-Quartz clause 77"
    streaming.answer = ChatAnswer(kind="general", answer=f"About {secret}: nothing.", contract_status=None, citations=[])
    contract_id, conversation_id = setup(authed_client)
    with caplog.at_level(logging.DEBUG):
        events(stream(authed_client, contract_id, conversation_id, content=f"Explain {secret}"))
    assert secret not in caplog.text and "Zebra" not in caplog.text
    assert "chat_answer_finished" in caplog.text


# Routing ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("السلام عليكم", "social"), ("هلا", "social"), ("Hello!", "social"), ("شكراً", "social"), ("thanks!!", "social"),
        ("كيف حالك؟", "social"),
        # Not deterministic: they need the conversation or the contract.
        ("ok", "standard"), ("نعم", "standard"), ("hi, what is the fee?", "standard"), ("what about that?", "standard"),
        ("What is an NDA?", "standard"), ("اكتب لي ايميل لطلب تعديل العقد", "standard"), ("مخاطر الدفع؟", "standard"),
        # Whole-contract reviews.
        ("راجع العقد كامل", "review"), ("وش أهم المخاطر في العقد؟", "review"), ("Review the whole contract", "review"),
        ("What are the main risks?", "review"), ("لخص العقد", "review"),
    ],
)
def test_routes(question, expected):
    assert route(question) == expected


def test_social_replies_follow_the_users_language_and_dont_restart_an_ongoing_chat():
    assert social_reply("السلام عليكم", ongoing=False).startswith("وعليكم السلام")
    assert social_reply("هلا", ongoing=False).startswith("هلا بك")
    assert social_reply("hello", ongoing=False).startswith("Hello!")
    assert "Hi again" in social_reply("hi", ongoing=True)
    assert social_reply("thanks", ongoing=True).startswith("You're welcome")


def test_greetings_are_answered_without_the_contract_or_the_ai(authed_client, streaming):
    contract_id, conversation_id = setup(authed_client)
    received = events(stream(authed_client, contract_id, conversation_id, content="السلام عليكم"))
    assert [name for name, _ in received] == ["message", "done"]
    done = received[-1][1]["assistant_message"]
    assert done["status"] == "completed" and done["content"].startswith("وعليكم السلام")
    assert done["answer"]["evidence"] == "conversational"
    assert streaming.calls == []
    reply = stored_reply(done["id"])
    assert reply.route == "social" and reply.model is None and reply.input_tokens is None


def test_whole_contract_reviews_use_the_complex_reasoning_setting(app, authed_client, streaming):
    # Default is "low" for both (measured: more reasoning didn't improve reviews); configurable.
    override(app, ai_chat_reasoning_effort_complex="medium")
    contract_id, conversation_id = setup(authed_client)
    events(stream(authed_client, contract_id, conversation_id, content="What is the fee?"))
    events(stream(authed_client, contract_id, conversation_id, content="Review the whole contract"))
    efforts = [call["options"].reasoning_effort for call in streaming.calls]
    assert efforts == ["low", "medium"]
    assert all(call["options"].max_output_tokens == 8000 for call in streaming.calls)


def test_general_and_drafting_questions_still_reach_the_model_with_the_contract(authed_client, streaming):
    # The model decides the answer kind; general questions may concern this contract ("does it have one?").
    contract_id, conversation_id = setup(authed_client)
    for question in ("What is a force majeure clause?", "Write an email asking to extend the payment term"):
        events(stream(authed_client, contract_id, conversation_id, content=question))
    assert len(streaming.calls) == 2 and all("FEES" in call["user"] for call in streaming.calls)


# Model configuration ------------------------------------------------------------------------------------


def test_chat_model_setting_applies_to_new_chats_only(app, authed_client, streaming):
    contract_id, old_conversation = setup(authed_client)
    override(app, ai_chat_model="gpt-6-luna")
    info = authed_client.get("/api/ai/provider").json()
    assert info["chat_model"] == "fake"  # the development provider ignores AI_CHAT_MODEL
    assert events(stream(authed_client, contract_id, old_conversation))[-1][1]["assistant_message"]["status"] == "completed"


def test_existing_chat_keeps_its_consented_model_when_the_server_model_changes(app, authed_client, monkeypatch):
    seen = []
    recorder = StreamRecorder()

    def build(config, settings, **kwargs):
        seen.append(config.model)
        return recorder

    monkeypatch.setattr("app.services.chat.build_provider", build)
    monkeypatch.setattr("app.services.chat.resolve_provider_config", _real_looking_config)
    override(app, ai_chat_model="model-a")
    contract_id = new_contract(authed_client)
    first = new_chat(authed_client, contract_id).json()
    assert first["model"] == "model-a"
    override(app, ai_chat_model="model-b")
    second = new_chat(authed_client, contract_id).json()
    assert second["model"] == "model-b"
    events(stream(authed_client, contract_id, first["id"]))
    events(stream(authed_client, contract_id, second["id"]))
    assert seen == ["model-a", "model-b"]


def _real_looking_config(settings, user_settings):
    from app.services.ai.provider import ProviderConfig

    return ProviderConfig(mode="system", label="OpenAI", model=settings.ai_model, api_key="sk", base_url=None)


def test_cost_is_estimated_from_configured_prices(app, authed_client, monkeypatch):
    recorder = StreamRecorder()
    monkeypatch.setattr("app.services.chat.build_provider", lambda config, settings, **kwargs: recorder)
    monkeypatch.setattr("app.services.chat.resolve_provider_config", _real_looking_config)
    override(app, ai_chat_model="priced-model", ai_model_prices={"priced-model": {"input": 1.0, "cached_input": 0.1, "output": 10.0}})
    contract_id = new_contract(authed_client)
    conversation_id = new_chat(authed_client, contract_id).json()["id"]
    done = events(stream(authed_client, contract_id, conversation_id))[-1][1]["assistant_message"]
    # (5000 - 4800) * 1.0 + 4800 * 0.1 + 300 * 10.0 = 3680 per 1M tokens
    assert stored_reply(done["id"]).cost_usd == pytest.approx(0.00368)


# Long contracts and follow-ups ----------------------------------------------------------------------------


def _pages(count: int, size: int) -> list[ContractPage]:
    return [ContractPage(page_number=n, text=f"CLAUSE {n}. " + "x" * (size - 12), character_count=size) for n in range(1, count + 1)]


def _contract(clauses: dict[int, str], count: int = 48, size: int = 3000) -> list[ContractPage]:
    """Long contract of neutral pages; `clauses` puts a sentence at the END of the given pages."""
    filler = "يلتزم كل طرف بتعيين ممثل مفوض يتولى التنسيق اليومي مع الطرف الآخر ومتابعة سير الأعمال. "
    pages = []
    for n in range(1, count + 1):
        clause = clauses.get(n, "")
        text = (filler * (size // len(filler)))[: size - len(clause)] + clause
        pages.append(ContractPage(page_number=n, text=text, character_count=len(text)))
    return pages


def test_reviews_of_long_contracts_cover_every_legal_concept_with_whole_pages():
    clauses = {
        7: "يتجدد هذا العقد تلقائياً ما لم يخطر أحد الطرفين الآخر قبل (90) يوماً.",
        19: "يجوز لأي من الطرفين إنهاء هذا العقد بإشعار كتابي.",
        31: "تستحق غرامة تأخير بنسبة 2% عن كل شهر تأخير.",
        44: "لا تتجاوز المسؤولية الإجمالية للمزوّد الرسوم المدفوعة.",
    }
    pages = _contract(clauses)
    context = select_pages(pages, "راجع العقد كامل", 60_000, cover_all=True)
    sent = {p.page_number: p for p in context.pages}
    assert {7, 19, 31, 44} <= set(sent)  # clauses at the very end of their pages
    assert all(sent[n].text == pages[n - 1].text for n in sent)  # whole pages, never excerpts
    assert context.excerpted == () and sum(len(p.text) for p in context.pages) <= 60_000


def test_arabic_questions_find_differently_worded_clauses():
    # Gulf phrasing, Arabic-Indic digits in the contract, prefixes on every word.
    pages = _contract({33: "ولأغراض هذا العقد تكون مهلة الإشعار بعدم التجديد (٩٠) يوماً سابقة لتاريخ الانتهاء."})
    context = select_pages(pages, "كم يوم لازم أبلغهم قبل عشان ما يتجدد العقد؟", 9_000)
    assert 33 in [p.page_number for p in context.pages]


def test_focused_reviews_cover_related_concepts():
    pages = _contract({5: "يلتزم العميل بسداد كل فاتورة خلال (30) يوماً.", 26: "تستحق غرامة تأخير بنسبة 2% شهرياً.",
                       41: "ولا تسري الغرامة على المبالغ التي يعترض عليها العميل بحسن نية."})
    context = select_pages(pages, "راجع لي كل مخاطر الدفع والسداد في العقد", 9_000)
    assert {5, 26, 41} <= {p.page_number for p in context.pages}


def test_pages_without_matching_words_still_fill_the_budget():
    context = select_pages(_contract({}), "review the whole contract", 60_000, cover_all=True)
    assert len(context.pages) == 20 and context.excerpted == ()


def test_priority_pages_are_sent_in_full_first():
    pages = _pages(48, 3000)
    context = select_pages(pages, "review", 6_000, priority_pages=[30, 7], cover_all=True)
    assert [p.page_number for p in context.pages] == [7, 30]
    assert all(p.text == pages[p.page_number - 1].text for p in context.pages)


def test_follow_ups_on_long_contracts_keep_the_previous_answers_pages():
    pages = _pages(48, 3000)
    context = select_pages(pages, "and what about that?", 9_000, priority_pages=[41])
    assert 41 in [p.page_number for p in context.pages]


def test_history_keeps_the_pages_previous_answers_cited():
    messages = [
        ChatMessage(role="user", status="completed", content="What is the fee?"),
        ChatMessage(role="assistant", status="completed", content="USD 4,000.", answer={"citations": [
            {"source_text": "x", "page_number": 2, "source_verified": True},
            {"source_text": "y", "page_number": None, "source_verified": False},
        ]}),
    ]
    from app.models.chat import ChatMessageStatus, ChatRole

    for message in messages:
        message.role = ChatRole(message.role)
        message.status = ChatMessageStatus(message.status)
    assert history_text(messages, 12, 12_000).endswith("Assistant: USD 4,000. (sources: page 2)")


def _run(contract_id, owner_id, created_at, outputs, status=AnalysisStatus.COMPLETED) -> AnalysisRun:
    run = AnalysisRun(
        contract_id=contract_id, owner_id=owner_id, status=status, provider_mode="system", provider_label="x",
        model="m", output_language="en", modules=list(outputs), consented_at=created_at, created_at=created_at,
    )
    run.results = [AnalysisResult(module=m, module_version=1, status=ModuleStatus.COMPLETED, output=o) for m, o in outputs.items()]
    return run


def test_analysis_map_uses_only_verified_pages_most_important_first():
    contract = Contract(id=uuid.uuid4(), extracted_at=datetime(2026, 1, 1, tzinfo=UTC))
    outputs = {
        "clauses": {"clauses": [{"page_number": 3, "source_verified": True}]},
        "risks": {"findings": [
            {"page_number": 9, "source_verified": True, "risk_level": "low"},
            {"page_number": 5, "source_verified": True, "risk_level": "critical"},
            {"page_number": 7, "source_verified": False, "risk_level": "high"},  # unverified: ignored
        ]},
    }
    run = _run(contract.id, uuid.uuid4(), datetime(2026, 1, 2, tzinfo=UTC), outputs)
    assert analysis_pages(contract, run) == [5, 9, 3]


def test_analysis_map_is_ignored_after_the_contract_is_extracted_again():
    contract = Contract(id=uuid.uuid4(), extracted_at=datetime(2026, 1, 5, tzinfo=UTC))
    run = _run(contract.id, uuid.uuid4(), datetime(2026, 1, 2, tzinfo=UTC), {"risks": {"findings": [{"page_number": 5, "source_verified": True}]}})
    assert analysis_pages(contract, run) == []
    assert analysis_pages(contract, None) == []


def test_review_of_a_long_contract_reads_the_owners_latest_analysis(app, authed_client, streaming):
    # Test PDFs hold one short line per page, so the budget is scaled down to match.
    override(app, chat_context_max_chars=300)
    pages = [f"{n}. SECTION {n}. General provisions apply to this section of the agreement in full." for n in range(1, 13)]
    # Nothing in page 9's wording matches the question: only the analysis points at it.
    pages[8] = "9. SECTION 9. General provisions. Client indemnifies Provider without limit."
    contract_id = upload(authed_client, "long.pdf", documents.make_pdf(pages)).json()["id"]
    conversation_id = new_chat(authed_client, contract_id).json()["id"]
    with get_session_factory()() as db:
        contract = db.get(Contract, uuid.UUID(contract_id))
        run = _run(contract.id, contract.owner_id, datetime.now(UTC) + timedelta(seconds=1),
                   {"risks": {"findings": [{"page_number": 9, "source_verified": True, "risk_level": "critical"}]}})
        db.add(run)
        db.commit()
    events(stream(authed_client, contract_id, conversation_id, content="Review the whole contract"))
    prompt = streaming.calls[0]["user"]
    assert "indemnifies Provider without limit" in prompt  # the analysis pointed at page 9: sent in full


def test_reply_language_follows_the_latest_question_not_the_history(authed_client, streaming):
    # Measured live: after Arabic turns, an English question was answered in Arabic without this.
    contract_id, conversation_id = setup(authed_client)
    events(stream(authed_client, contract_id, conversation_id, content="كم الرسوم الشهرية؟"))
    events(stream(authed_client, contract_id, conversation_id, content="What happens if I pay 15 days late?"))
    assert streaming.calls[0]["user"].endswith("Reply language: Arabic, in the user's dialect.")
    assert streaming.calls[1]["user"].rstrip(".").endswith("English unless it is clearly another language)")


def test_system_prompt_asks_for_concise_answers_without_repeated_greetings():
    from app.services.contract_chat.prompting import CHAT_SYSTEM

    assert "Answer the question directly" in CHAT_SYSTEM and "don't greet unless" in CHAT_SYSTEM
    assert "Never drop an important condition" in CHAT_SYSTEM  # brevity never at the cost of qualifications
    assert "doesn't address" in CHAT_SYSTEM  # states / inferred / hypothetical / not addressed


def test_review_prompt_covers_each_area_and_keeps_exit_mechanisms_apart():
    # Measured on the long-Arabic benchmark: broad reviews dropped payment terms and folded the
    # non-renewal notice into termination (scripts/chat-eval/FINAL_ARABIC_MODEL_EVALUATION.md).
    from app.services.contract_chat.prompting import CHAT_SYSTEM

    assert "check each area the contract covers" in CHAT_SYSTEM
    assert "payment (amounts, due dates, instalments)" in CHAT_SYSTEM and "term and renewal" in CHAT_SYSTEM
    assert "instead of inventing findings" in CHAT_SYSTEM  # no findings for areas the contract doesn't cover
    assert "non-renewal notice before an automatic renewal" in CHAT_SYSTEM and "termination for convenience" in CHAT_SYSTEM
    assert "group findings" not in CHAT_SYSTEM


# Some models write their own citation syntax into the answer text.
MARKUP = "citeturn0file0"


def test_model_citation_markup_is_removed_from_streamed_and_stored_answers(authed_client, streaming):
    answer = f"The fee is USD 4,000 per month. {MARKUP}\n- Late payment costs 2% a month.{MARKUP}"
    streaming.answer = ANSWER.model_copy(update={"answer": answer})  # streamed in 5-character pieces: markup is split
    contract_id, conversation_id = setup(authed_client)

    received = events(stream(authed_client, contract_id, conversation_id))
    streamed = "".join(data["text"] for name, data in received if name == "delta")
    expected = "The fee is USD 4,000 per month. \n- Late payment costs 2% a month."
    assert streamed == expected
    assert received[-1][1]["assistant_message"]["content"] == expected


def test_markup_filter_keeps_ordinary_text_and_handles_any_split():
    from app.services.chat import _MarkupFilter

    text = f"العقد يتجدد تلقائياً {MARKUP}لمدة 12 شهراً.{MARKUP}"
    for size in range(1, len(text) + 1):
        markup = _MarkupFilter()
        out = "".join(markup.feed(text[i : i + size]) for i in range(0, len(text), size))
        assert out == "العقد يتجدد تلقائياً لمدة 12 شهراً."
    assert _MarkupFilter().feed("No markup [[Page 2]] here.") == "No markup [[Page 2]] here."
