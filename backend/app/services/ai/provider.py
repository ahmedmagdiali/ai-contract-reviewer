"""Provider-agnostic interface for structured AI generation.

Analysis modules depend only on `AIProvider`; concrete providers live next to this file.
"""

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
class Generation(Generic[T]):
    output: T
    input_tokens: int | None
    output_tokens: int | None


class AIProvider(Protocol):
    def generate(self, *, system: str, user: str, schema: type[T]) -> Generation[T]: ...
