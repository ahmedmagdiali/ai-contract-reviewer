import json
import logging

import httpx2 as httpx
import openai
from openai import OpenAI
from pydantic import ValidationError

from app.services.ai.endpoint_safety import UnsafeEndpointError, public_only_http_client
from app.services.ai.provider import AIProviderError, Generation, ProviderConfig, T

logger = logging.getLogger(__name__)


class OpenAICompatibleProvider:
    """OpenAI, or any server implementing the OpenAI Chat Completions API (Ollama, LM Studio, vLLM…).

    Uses strict JSON-schema output when the server supports it, and falls back to JSON mode with
    the schema in the prompt for servers that don't. Output is always validated with Pydantic.
    """

    def __init__(self, config: ProviderConfig, timeout_seconds: float) -> None:
        self.config = config
        http_client: httpx.Client | None = None
        if config.base_url:
            # User-defined endpoint: never follow redirects; optionally only public IPs.
            http_client = (
                public_only_http_client(timeout_seconds)
                if config.public_only
                else httpx.Client(follow_redirects=False, trust_env=False, timeout=timeout_seconds)
            )
        self.client = OpenAI(
            # Local servers often need no key, but the SDK requires a value.
            api_key=config.api_key or "not-needed",
            base_url=config.base_url or None,
            timeout=timeout_seconds,
            max_retries=2,
            http_client=http_client,
        )

    def generate(self, *, system: str, user: str, schema: type[T]) -> Generation[T]:
        # Transport errors are retried by the SDK (max_retries); an answer that doesn't match the
        # schema is retried once here, since a second sample usually conforms.
        for attempt in (1, 2):
            try:
                return self._generate(system, user, schema)
            except UnsafeEndpointError:
                raise AIProviderError(
                    "The endpoint resolves to a private or internal address, which is not allowed."
                ) from None
            except _InvalidOutputError:
                logger.warning("ai_output_invalid", extra={"attempt": attempt, "schema": schema.__name__})
        raise AIProviderError("The AI model's response did not match the expected format.")

    def _generate(self, system: str, user: str, schema: type[T]) -> Generation[T]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            try:
                completion = self.client.chat.completions.parse(
                    model=self.config.model, messages=messages, response_format=schema
                )
            except openai.BadRequestError:
                if self.config.base_url is None:
                    raise
                # Many OpenAI-compatible servers reject json_schema; retry with plain JSON mode.
                return self._generate_json_mode(system, user, schema)
        except openai.LengthFinishReasonError:
            raise AIProviderError("The AI model's answer was cut off (output limit reached).") from None
        except openai.ContentFilterFinishReasonError:
            raise AIProviderError("The AI provider's content filter stopped the response.") from None
        except openai.APIError as exc:
            raise _safe_error(exc) from exc
        except (ValidationError, ValueError):
            # Output that claims to follow the schema but doesn't (seen with some compatible servers).
            # The exception text can contain model output, so it is not propagated or logged.
            raise _InvalidOutputError() from None

        message = completion.choices[0].message
        if message.refusal:
            raise AIProviderError("The AI model declined to analyse this document.")
        if message.parsed is None:
            raise AIProviderError("The AI model returned an empty response.")
        usage = completion.usage
        return Generation(
            output=message.parsed,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
        )

    def _generate_json_mode(self, system: str, user: str, schema: type[T]) -> Generation[T]:
        instructions = (
            f"{system}\n\nRespond with a single JSON object that conforms to this JSON schema. "
            f"Output JSON only.\n{json.dumps(schema.model_json_schema())}"
        )
        try:
            completion = self.client.chat.completions.create(
                model=self.config.model,
                messages=[{"role": "system", "content": instructions}, {"role": "user", "content": user}],
                response_format={"type": "json_object"},
            )
        except openai.APIError as exc:
            raise _safe_error(exc) from exc
        content = completion.choices[0].message.content or ""
        try:
            output = schema.model_validate_json(_strip_code_fence(content))
        except (ValidationError, ValueError):
            raise _InvalidOutputError() from None
        usage = completion.usage
        return Generation(
            output=output,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
        )


class _InvalidOutputError(Exception):
    """The model answered, but not in the required structure."""


def _strip_code_fence(content: str) -> str:
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[-1].rsplit("```", 1)[0]
    return content


def _caused_by(exc: BaseException, kind: type[BaseException]) -> bool:
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, kind):
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


def _safe_error(exc: openai.APIError) -> AIProviderError:
    logger.warning("ai_provider_error", extra={"error_type": type(exc).__name__})
    if _caused_by(exc, UnsafeEndpointError):
        return AIProviderError("The endpoint resolves to a private or internal address, which is not allowed.")
    if isinstance(exc, openai.AuthenticationError):
        return AIProviderError("The AI provider rejected the API key.")
    if isinstance(exc, openai.PermissionDeniedError):
        return AIProviderError("The API key is not allowed to use this model.")
    if isinstance(exc, openai.NotFoundError):
        return AIProviderError("The AI model or endpoint was not found. Check the model name and URL.")
    if isinstance(exc, openai.RateLimitError):
        return AIProviderError("The AI provider's rate limit or quota was exceeded. Try again later.")
    if isinstance(exc, openai.APITimeoutError):
        return AIProviderError("The AI provider did not respond in time.")
    if isinstance(exc, openai.APIConnectionError):
        return AIProviderError("Could not connect to the AI provider.")
    if isinstance(exc, openai.BadRequestError):
        return AIProviderError("The AI provider rejected the request (the contract may be too long for this model).")
    return AIProviderError("The AI provider returned an error.")
