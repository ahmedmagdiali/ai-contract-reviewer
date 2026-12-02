"""Provider-agnostic interface for structured AI generation.

Analysis modules depend only on `AIProvider`; concrete providers live next to this file.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class AIProviderError(Exception):
    """Raised with a message that is safe to show to the user (no keys, no contract content)."""


@dataclass(frozen=True)
class ProviderConfig:
    mode: str  # AiProviderMode value
    # Human-readable destination shown in the consent dialog and stored with each run.
    label: str
    model: str
    api_key: str | None
    base_url: str | None
    # Use the deterministic fake provider (development/tests only).
    fake: bool = False
    # User-supplied endpoint: connect only to public IPs (checked per connection), no redirects.
    public_only: bool = False


@dataclass(frozen=True)
class GenerationOptions:
    """Optional model settings. Providers apply what the model supports and ignore the rest.

    `reasoning_effort`: e.g. "minimal", "low", "medium" (OpenAI reasoning models).
    `max_output_tokens`: ceiling on output tokens, reasoning included (a runaway-cost guard).
    """

    reasoning_effort: str | None = None
    max_output_tokens: int | None = None


@dataclass(frozen=True)
class Generation(Generic[T]):
    output: T
    input_tokens: int | None
    output_tokens: int | None
    # Reported by some providers only; None means unknown, never zero.
    cached_input_tokens: int | None = None
    reasoning_tokens: int | None = None


@dataclass(frozen=True)
class AnswerDelta:
    """Next piece of the answer text while a structured response is being generated."""

    text: str


class AIProvider(Protocol):
    def generate(
        self, *, system: str, user: str, schema: type[T], options: GenerationOptions | None = None
    ) -> Generation[T]: ...


class StreamingAIProvider(AIProvider, Protocol):
    def stream(
        self, *, system: str, user: str, schema: type[T], text_field: str, options: GenerationOptions | None = None
    ) -> Iterator[AnswerDelta | Generation[T]]:
        """Yields `AnswerDelta`s of `schema.text_field` as they arrive, then the final `Generation`.

        Closing the iterator early stops the request. Raises AIProviderError like `generate`.
        """
        ...
