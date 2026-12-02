"""Provider options (reasoning effort, output ceiling), usage details and streaming.

The OpenAI API is mocked at the HTTP layer, so the real SDK request/response handling is used.
"""

import json

import httpx2 as httpx
import pytest

from app.schemas.chat import ChatAnswer
from app.services.ai import openai_provider
from app.services.ai.openai_provider import OpenAICompatibleProvider
from app.services.ai.provider import AIProviderError, AnswerDelta, Generation, GenerationOptions, ProviderConfig

ANSWER = {
    "kind": "contract",
    "answer": "The fee is USD 4,000 per month, payable within 30 days.",
    "contract_status": "answered",
    "citations": [{"source_text": "The Client shall pay USD 4,000 per month", "page_number": 2}],
}
USAGE = {
    "prompt_tokens": 5000,
    "completion_tokens": 300,
    "total_tokens": 5300,
    "prompt_tokens_details": {"cached_tokens": 4864},
    "completion_tokens_details": {"reasoning_tokens": 128},
}
OPTIONS = GenerationOptions(reasoning_effort="minimal", max_output_tokens=4000)


@pytest.fixture(autouse=True)
def forget_learned_capabilities():
    openai_provider._unsupported.clear()
    yield
    openai_provider._unsupported.clear()


def completion(content: str, finish_reason: str = "stop") -> dict:
    return {
        "id": "c1", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": {"role": "assistant", "content": content, "refusal": None}}],
        "usage": USAGE,
    }


def sse(content: str, pieces: int = 6, finish_reason: str = "stop") -> bytes:
    """A streamed chat completion of `content`, split into chunks, ending with usage."""
    size = max(1, len(content) // pieces)
    parts = [content[i : i + size] for i in range(0, len(content), size)]
    chunks = [{"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "m",
               "choices": [{"index": 0, "delta": {"role": "assistant", "content": part}, "finish_reason": None}]} for part in parts]
    chunks.append({"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "m",
                   "choices": [{"index": 0, "delta": {}, "finish_reason": finish_reason}]})
    chunks.append({"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "m", "choices": [], "usage": USAGE})
    return b"".join(f"data: {json.dumps(chunk)}\n\n".encode() for chunk in chunks) + b"data: [DONE]\n\n"


def provider(handler, base_url=None) -> OpenAICompatibleProvider:
    instance = OpenAICompatibleProvider(
        ProviderConfig(mode="openai", label="t", model="gpt-test", api_key="sk-test", base_url=base_url), timeout_seconds=5,
        max_retries=0,
    )
    instance.client = instance.client.with_options(http_client=httpx.Client(transport=httpx.MockTransport(handler)), max_retries=0)
    return instance


def refuse(param: str) -> httpx.Response:
    return httpx.Response(400, json={"error": {"message": f"Unsupported value for '{param}'.", "type": "invalid_request_error", "param": param}})


# Options -----------------------------------------------------------------------------------------


def test_options_are_sent_to_the_openai_api_and_usage_details_are_read():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=completion(json.dumps(ANSWER)))

    generation = provider(handler).generate(system="s", user="u", schema=ChatAnswer, options=OPTIONS)
    assert bodies[0]["reasoning_effort"] == "minimal" and bodies[0]["max_completion_tokens"] == 4000
    assert (generation.input_tokens, generation.cached_input_tokens) == (5000, 4864)
    assert (generation.output_tokens, generation.reasoning_tokens) == (300, 128)


def test_compatible_endpoints_get_no_optional_parameters():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=completion(json.dumps(ANSWER)))

    provider(handler, base_url="https://llm.example.com/v1").generate(system="s", user="u", schema=ChatAnswer, options=OPTIONS)
    assert "reasoning_effort" not in bodies[0] and "max_completion_tokens" not in bodies[0]


def test_refused_reasoning_value_is_replaced_by_its_equivalent_and_remembered():
    # gpt-5.4 and later accept "none" but not "minimal" (verified against the API, see docs).
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if body.get("reasoning_effort") == "minimal":
            return refuse("reasoning_effort")
        return httpx.Response(200, json=completion(json.dumps(ANSWER)))

    instance = provider(handler)
    instance.generate(system="s", user="u", schema=ChatAnswer, options=OPTIONS)
    assert [b.get("reasoning_effort") for b in bodies] == ["minimal", "none"]
    instance.generate(system="s", user="u", schema=ChatAnswer, options=OPTIONS)
    assert bodies[-1]["reasoning_effort"] == "none"  # learned: no second refusal
    assert len(bodies) == 3


def test_reasoning_setting_is_dropped_when_no_value_is_accepted():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        return refuse("reasoning_effort") if "reasoning_effort" in body else httpx.Response(200, json=completion(json.dumps(ANSWER)))

    provider(handler).generate(system="s", user="u", schema=ChatAnswer, options=OPTIONS)
    assert [b.get("reasoning_effort") for b in bodies] == ["minimal", "none", None]
    assert bodies[-1]["max_completion_tokens"] == 4000  # the other option is kept


def test_refused_output_ceiling_is_dropped():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "max_completion_tokens" in body:
            return refuse("max_completion_tokens")
        return httpx.Response(200, json=completion(json.dumps(ANSWER)))

    provider(handler).generate(system="s", user="u", schema=ChatAnswer, options=GenerationOptions(max_output_tokens=10))
    assert len(bodies) == 2 and "max_completion_tokens" not in bodies[1]


def test_other_bad_requests_are_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, json={"error": {"message": "context too long", "param": "messages"}})

    with pytest.raises(AIProviderError, match="rejected the request"):
        provider(handler).generate(system="s", user="u", schema=ChatAnswer, options=OPTIONS)
    assert len(calls) == 1


# Streaming ---------------------------------------------------------------------------------------


def stream_all(instance, options=OPTIONS):
    return list(instance.stream(system="s", user="u", schema=ChatAnswer, text_field="answer", options=options))


def test_stream_yields_the_answer_text_incrementally_then_the_validated_generation():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, content=sse(json.dumps(ANSWER), pieces=12), headers={"content-type": "text/event-stream"})

    events = stream_all(provider(handler))
    deltas = [e.text for e in events if isinstance(e, AnswerDelta)]
    final = events[-1]
    assert len(deltas) > 3  # arrived in pieces, not at the end
    assert "".join(deltas) == ANSWER["answer"]
    assert isinstance(final, Generation) and final.output.citations[0].page_number == 2
    assert (final.cached_input_tokens, final.reasoning_tokens) == (4864, 128)
    assert bodies[0]["stream"] is True and bodies[0]["stream_options"] == {"include_usage": True}
    assert bodies[0]["response_format"]["json_schema"]["strict"] is True  # same structured output
    assert bodies[0]["reasoning_effort"] == "minimal"


def test_stream_never_yields_text_from_other_fields():
    answer = {**ANSWER, "answer": "Short."}

    def handler(request):
        return httpx.Response(200, content=sse(json.dumps(answer), pieces=30), headers={"content-type": "text/event-stream"})

    deltas = "".join(e.text for e in stream_all(provider(handler)) if isinstance(e, AnswerDelta))
    assert deltas == "Short."  # citations (quotes) are never streamed as answer text


def test_stream_cut_off_by_the_output_limit_is_an_error():
    def handler(request):
        return httpx.Response(200, content=sse(json.dumps(ANSWER)[:40], finish_reason="length"), headers={"content-type": "text/event-stream"})

    with pytest.raises(AIProviderError, match="cut off"):
        stream_all(provider(handler))


def test_compatible_server_without_streamed_json_schema_gets_one_normal_request():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if body.get("stream"):
            return httpx.Response(400, json={"error": {"message": "streaming json_schema not supported"}})
        return httpx.Response(200, json=completion(json.dumps(ANSWER)))

    events = stream_all(provider(handler, base_url="https://llm.example.com/v1"))
    assert [type(e) for e in events] == [AnswerDelta, Generation]
    assert events[0].text == ANSWER["answer"]
    assert len(calls) == 2 and "stream_options" not in calls[0]


def test_stream_refusing_an_option_retries_without_it():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if body.get("reasoning_effort"):
            return refuse("reasoning_effort")
        return httpx.Response(200, content=sse(json.dumps(ANSWER)), headers={"content-type": "text/event-stream"})

    events = stream_all(provider(handler))
    assert isinstance(events[-1], Generation) and len(bodies) == 3


def test_closing_a_stream_early_closes_the_connection():
    closed = []

    class Body(httpx.SyncByteStream):
        def __iter__(self):
            for line in sse(json.dumps(ANSWER), pieces=20).split(b"\n\n"):
                yield line + b"\n\n"

        def close(self):
            closed.append(True)

    def handler(request):
        return httpx.Response(200, stream=Body(), headers={"content-type": "text/event-stream"})

    events = provider(handler).stream(system="s", user="u", schema=ChatAnswer, text_field="answer")
    assert isinstance(next(events), AnswerDelta)
    events.close()
    assert closed == [True]
