import json
import logging
import threading
from collections.abc import Iterator

import httpx2 as httpx
import jiter
import openai
from openai import OpenAI
from pydantic import ValidationError

from app.services.ai.endpoint_safety import UnsafeEndpointError, public_only_http_client
from app.services.ai.provider import AIProviderError, AnswerDelta, Generation, GenerationOptions, ProviderConfig, T

logger = logging.getLogger(__name__)

# Optional request settings, and the value to try when a model refuses one: models differ
# (gpt-5-mini accepts "minimal" but not "none"; gpt-5.4 and later the reverse), so capabilities
# are learned from the API's answer instead of hardcoded per model name.
_EFFORT_EQUIVALENT = {"minimal": "none", "none": "minimal"}
_unsupported: set[tuple[str | None, str, str, str | None]] = set()  # (base_url, model, param, value)
_unsupported_lock = threading.Lock()


class OpenAICompatibleProvider:
    """OpenAI, or any server implementing the OpenAI Chat Completions API (Ollama, LM Studio, vLLM…).

    Uses strict JSON-schema output when the server supports it, and falls back to JSON mode with
    the schema in the prompt for servers that don't. Output is always validated with Pydantic.

    Generation options (reasoning effort, output ceiling) are sent to the OpenAI API only:
    compatible servers vary too much, so they get exactly the request they got before.
    """

    def __init__(
        self, config: ProviderConfig, timeout_seconds: float, *, max_retries: int = 2, output_attempts: int = 2
    ) -> None:
        """`max_retries`: SDK retries on transport errors/429/5xx. `output_attempts`: calls allowed when
        the answer doesn't match the schema. Chat uses 0 and 1: a retried request after a timeout may
        already have been processed and billed, so the user decides whether to send again."""
        self.config = config
        self.output_attempts = max(1, output_attempts)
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
            max_retries=max_retries,
            http_client=http_client,
        )

    def generate(
        self, *, system: str, user: str, schema: type[T], options: GenerationOptions | None = None
    ) -> Generation[T]:
        # Transport errors are retried by the SDK (max_retries); an answer that doesn't match the
        # schema is retried once here, since a second sample usually conforms.
        for attempt in range(1, self.output_attempts + 1):
            try:
                return self._generate(system, user, schema, options)
            except UnsafeEndpointError:
                raise AIProviderError(
                    "The endpoint resolves to a private or internal address, which is not allowed."
                ) from None
            except _InvalidOutputError:
                logger.warning("ai_output_invalid", extra={"attempt": attempt, "schema": schema.__name__})
        raise AIProviderError("The AI model's response did not match the expected format.")

    def stream(
        self, *, system: str, user: str, schema: type[T], text_field: str, options: GenerationOptions | None = None
    ) -> Iterator[AnswerDelta | Generation[T]]:
        """Streams `text_field` of the structured answer, then yields the validated Generation.

        Strict-schema output is generated in schema order, so the text field arrives as a growing
        string inside partial JSON. A server that rejects streamed json_schema gets one ordinary
        (non-streamed) request instead. Single attempt: invalid output is an error, not a retry.
        """
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        extra = {"stream_options": {"include_usage": True}} if self.config.base_url is None else {}
        emitted = ""

        def open_stream(kwargs):
            # The request is sent when the manager is entered, so refusals surface here.
            manager = self.client.chat.completions.stream(
                model=self.config.model, messages=messages, response_format=schema, **extra, **kwargs
            )
            return manager, manager.__enter__()

        try:
            try:
                manager, events = self._with_options(options, open_stream)
                try:
                    for event in events:
                        if event.type != "content.delta":
                            continue
                        text = _partial_field(event.snapshot, text_field)
                        if text is not None and len(text) > len(emitted) and text.startswith(emitted):
                            yield AnswerDelta(text[len(emitted):])
                            emitted = text
                    completion = events.get_final_completion()
                finally:
                    # Also runs when the consumer stops early: closes the connection, ending generation.
                    manager.__exit__(None, None, None)
            except openai.BadRequestError:
                if self.config.base_url is None or emitted:
                    raise
                generation = self.generate(system=system, user=user, schema=schema, options=options)
                yield AnswerDelta(str(getattr(generation.output, text_field, "")))
                yield generation
                return
        except UnsafeEndpointError:
            raise AIProviderError("The endpoint resolves to a private or internal address, which is not allowed.") from None
        except openai.LengthFinishReasonError:
            raise AIProviderError("The AI model's answer was cut off (output limit reached).") from None
        except openai.ContentFilterFinishReasonError:
            raise AIProviderError("The AI provider's content filter stopped the response.") from None
        except openai.APIError as exc:
            raise _safe_error(exc) from exc
        except (ValidationError, ValueError):
            raise AIProviderError("The AI model's response did not match the expected format.") from None
        yield self._to_generation(completion)

    def _generate(self, system: str, user: str, schema: type[T], options: GenerationOptions | None) -> Generation[T]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            try:
                completion = self._with_options(
                    options,
                    lambda kwargs: self.client.chat.completions.parse(
                        model=self.config.model, messages=messages, response_format=schema, **kwargs
                    ),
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
        return self._to_generation(completion)

    def _to_generation(self, completion) -> Generation:
        message = completion.choices[0].message
        if message.refusal:
            raise AIProviderError("The AI model declined to analyse this document.")
        if message.parsed is None:
            raise AIProviderError("The AI model returned an empty response.")
        return Generation(output=message.parsed, **_usage(completion.usage))

    def _request_options(self, options: GenerationOptions | None) -> dict:
        if options is None or self.config.base_url is not None:
            return {}
        kwargs: dict = {}
        if options.reasoning_effort:
            effort = options.reasoning_effort
            if self._refused("reasoning_effort", effort):
                effort = _EFFORT_EQUIVALENT.get(effort)
            if effort and not self._refused("reasoning_effort", effort):
                kwargs["reasoning_effort"] = effort
        if options.max_output_tokens and not self._refused("max_completion_tokens", None):
            kwargs["max_completion_tokens"] = options.max_output_tokens
        return kwargs

    def _with_options(self, options: GenerationOptions | None, call):
        """Calls `call(kwargs)`; if the API refuses an optional setting, remembers that and retries
        without it. A refused request (400) is not processed or billed, so this can't double-charge."""
        for _ in range(4):
            kwargs = self._request_options(options)
            try:
                return call(kwargs)
            except openai.BadRequestError as exc:
                param = _rejected_param(exc, kwargs)
                if param is None:
                    raise
                value = kwargs[param] if param == "reasoning_effort" else None
                with _unsupported_lock:
                    _unsupported.add((self.config.base_url, self.config.model, param, value))
                logger.warning("ai_option_unsupported", extra={"param": param, "value": value, "model": self.config.model})
        return call({})

    def _refused(self, param: str, value: str | None) -> bool:
        return (self.config.base_url, self.config.model, param, value) in _unsupported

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
        return Generation(output=output, **_usage(completion.usage))


class _InvalidOutputError(Exception):
    """The model answered, but not in the required structure."""


def _usage(usage) -> dict:
    if usage is None:
        return {"input_tokens": None, "output_tokens": None}
    prompt_details = getattr(usage, "prompt_tokens_details", None)
    completion_details = getattr(usage, "completion_tokens_details", None)
    return {
        "input_tokens": usage.prompt_tokens,
        "output_tokens": usage.completion_tokens,
        "cached_input_tokens": getattr(prompt_details, "cached_tokens", None),
        "reasoning_tokens": getattr(completion_details, "reasoning_tokens", None),
    }


def _rejected_param(exc: openai.BadRequestError, sent: dict) -> str | None:
    """The optional setting the API refused, if the error names one we sent."""
    param = getattr(exc, "param", None)
    if param in sent:
        return param
    return None


def _partial_field(snapshot: str, field: str) -> str | None:
    try:
        value = jiter.from_json(snapshot.encode(), partial_mode="trailing-strings")
    except ValueError:
        return None
    text = value.get(field) if isinstance(value, dict) else None
    return text if isinstance(text, str) else None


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
