import json
import logging

import openai
from openai import OpenAI
from pydantic import ValidationError

from app.services.ai.provider import AIProviderError, Generation, ProviderConfig, T

logger = logging.getLogger(__name__)


class OpenAICompatibleProvider:
    """OpenAI, or any server implementing the OpenAI Chat Completions API (Ollama, LM Studio, vLLM…).

    Uses strict JSON-schema output when the server supports it, and falls back to JSON mode with
    the schema in the prompt for servers that don't. Output is always validated with Pydantic.
    """

    def __init__(self, config: ProviderConfig, timeout_seconds: float) -> None:
        self.config = config
        self.client = OpenAI(
            # Local servers often need no key, but the SDK requires a value.
            api_key=config.api_key or "not-needed",
            base_url=config.base_url or None,
            timeout=timeout_seconds,
            max_retries=2,
        )

    def generate(self, *, system: str, user: str, schema: type[T]) -> Generation[T]:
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
        except openai.APIError as exc:
            raise _safe_error(exc) from exc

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
        except ValidationError:
            raise AIProviderError("The AI model's response did not match the expected format.") from None
        usage = completion.usage
        return Generation(
            output=output,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
        )


def _strip_code_fence(content: str) -> str:
    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[-1].rsplit("```", 1)[0]
    return content


def _safe_error(exc: openai.APIError) -> AIProviderError:
    logger.warning("ai_provider_error", extra={"error_type": type(exc).__name__})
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
