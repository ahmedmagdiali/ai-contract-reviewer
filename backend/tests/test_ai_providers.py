import json

import httpx2 as httpx
import pytest

from app.core.crypto import decrypt_secret, encrypt_secret
from app.schemas.analysis_outputs import RisksOutput
from app.services.ai.endpoint_safety import UnsafeEndpointError, validate_endpoint
from app.services.ai.openai_provider import OpenAICompatibleProvider
from app.services.ai.provider import AIProviderError, ProviderConfig

RISKS = {
    "findings": [
        {
            "title": "Unlimited liability",
            "description": "The supplier's liability is not capped.",
            "risk_level": "high",
            "source_text": "liability shall be unlimited",
            "page_number": 3,
            "explanation": "Exposure is unbounded.",
            "suggested_action": "Negotiate a cap.",
        }
    ]
}


def completion(content: str) -> dict:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content, "refusal": None}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }


def provider(handler, base_url=None) -> OpenAICompatibleProvider:
    instance = OpenAICompatibleProvider(
        ProviderConfig(mode="openai", label="t", model="gpt-test", api_key="sk-test", base_url=base_url), timeout_seconds=5
    )
    instance.client = instance.client.with_options(http_client=httpx.Client(transport=httpx.MockTransport(handler)), max_retries=0)
    return instance


def test_openai_structured_output_is_parsed_and_uses_strict_schema():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json=completion(json.dumps(RISKS)))

    generation = provider(handler).generate(system="s", user="u", schema=RisksOutput)
    assert generation.output.findings[0].risk_level == "high"
    assert generation.input_tokens == 100
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert seen["body"]["response_format"]["json_schema"]["strict"] is True
    assert seen["auth"] == "Bearer sk-test"


def test_custom_endpoint_falls_back_to_json_mode():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body["response_format"]["type"])
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": {"message": "response_format json_schema not supported"}})
        return httpx.Response(200, json=completion("```json\n" + json.dumps(RISKS) + "\n```"))

    generation = provider(handler, base_url="http://llm.local/v1").generate(system="s", user="u", schema=RisksOutput)
    assert calls == ["json_schema", "json_object"]
    assert generation.output.findings[0].title == "Unlimited liability"


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "rejected the API key"), (404, "not found"), (429, "rate limit"), (500, "returned an error")],
)
def test_provider_errors_are_mapped_to_safe_messages(status, message):
    def handler(request):
        return httpx.Response(status, json={"error": {"message": "secret detail sk-test"}})

    with pytest.raises(AIProviderError) as raised:
        provider(handler).generate(system="s", user="u", schema=RisksOutput)
    assert message in str(raised.value)
    assert "sk-test" not in str(raised.value)


def test_invalid_json_mode_output_is_rejected():
    def handler(request):
        body = json.loads(request.content)
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": {"message": "unsupported"}})
        return httpx.Response(200, json=completion('{"findings": [{"title": 1}]}'))

    with pytest.raises(AIProviderError, match="expected format"):
        provider(handler, base_url="http://llm.local/v1").generate(system="s", user="u", schema=RisksOutput)


def test_secret_encryption_round_trip():
    token = encrypt_secret("sk-live-123456")
    assert "sk-live" not in token
    assert decrypt_secret(token) == "sk-live-123456"


@pytest.mark.parametrize(
    "url",
    ["ftp://example.com", "http://user:pw@example.com/v1", "https://example.com/v1?x=1", "not a url"],
)
def test_endpoint_validation_rejects_malformed_urls(url):
    with pytest.raises(UnsafeEndpointError):
        validate_endpoint(url, allow_private=True)


@pytest.mark.parametrize("url", ["http://localhost:11434/v1", "http://127.0.0.1:1234/v1", "http://169.254.169.254/latest", "http://10.0.0.5/v1"])
def test_private_endpoints_blocked_unless_allowed(url):
    with pytest.raises(UnsafeEndpointError):
        validate_endpoint(url, allow_private=False)
    assert validate_endpoint(url, allow_private=True) == url.rstrip("/")


def test_invalid_strict_output_is_retried_once_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        content = '{"findings": [{"title": 1}]}' if len(calls) == 1 else json.dumps(RISKS)
        return httpx.Response(200, json=completion(content))

    generation = provider(handler).generate(system="s", user="u", schema=RisksOutput)
    assert len(calls) == 2 and generation.output.findings[0].risk_level == "high"


def test_persistently_invalid_output_fails_safely_without_leaking_content(caplog):
    secret_quote = "CONFIDENTIAL-CLAUSE-TEXT"

    def handler(request):
        return httpx.Response(200, json=completion('{"findings": [{"title": "%s"}]}' % secret_quote))

    with pytest.raises(AIProviderError, match="expected format") as raised:
        provider(handler).generate(system="s", user="u", schema=RisksOutput)
    assert secret_quote not in str(raised.value) and secret_quote not in caplog.text


def test_non_json_output_fails_safely():
    def handler(request):
        return httpx.Response(200, json=completion("Sorry, I can't produce JSON."))

    with pytest.raises(AIProviderError, match="expected format"):
        provider(handler).generate(system="s", user="u", schema=RisksOutput)


def test_truncated_output_is_reported():
    def handler(request):
        body = completion('{"findings": [')
        body["choices"][0]["finish_reason"] = "length"
        return httpx.Response(200, json=body)

    with pytest.raises(AIProviderError, match="cut off"):
        provider(handler).generate(system="s", user="u", schema=RisksOutput)


def test_refusal_is_reported():
    def handler(request):
        body = completion("")
        body["choices"][0]["message"]["content"] = None
        body["choices"][0]["message"]["refusal"] = "I can't help with that."
        return httpx.Response(200, json=body)

    with pytest.raises(AIProviderError, match="declined"):
        provider(handler).generate(system="s", user="u", schema=RisksOutput)
