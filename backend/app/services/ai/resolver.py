"""Decides which provider, model and key a given account uses."""

from urllib.parse import urlsplit

from app.core.config import Settings
from app.core.crypto import SecretDecryptionError, decrypt_secret
from app.core.errors import AppError
from app.models.ai_settings import AiProviderMode, UserAiSettings
from app.services.ai.endpoint_safety import validate_endpoint
from app.services.ai.fake_provider import FakeProvider
from app.services.ai.openai_provider import OpenAICompatibleProvider
from app.services.ai.provider import AIProvider, ProviderConfig


class AiNotConfiguredError(AppError):
    code = "ai_not_configured"


def resolve_provider_config(settings: Settings, user_settings: UserAiSettings | None) -> ProviderConfig:
    mode = user_settings.mode if user_settings else AiProviderMode.SYSTEM

    if mode is AiProviderMode.SYSTEM:
        if not settings.system_ai_available:
            raise AiNotConfiguredError(
                "No default AI provider is configured on this server. Add your own provider in Settings."
            )
        fake = settings.ai_system_provider == "fake"
        base_url = settings.openai_base_url or None
        return ProviderConfig(
            mode=mode.value,
            label="Development provider (no data leaves the server)" if fake else _label("OpenAI", base_url),
            model="fake" if fake else settings.ai_model,
            api_key=None if fake else settings.openai_api_key.get_secret_value(),
            base_url=base_url,
            fake=fake,
        )

    assert user_settings is not None
    api_key = None
    if user_settings.api_key_encrypted:
        try:
            api_key = decrypt_secret(user_settings.api_key_encrypted)
        except SecretDecryptionError:
            raise AiNotConfiguredError("Your saved API key can no longer be read. Enter it again in Settings.") from None

    if mode is AiProviderMode.OPENAI:
        if not api_key:
            raise AiNotConfiguredError("Add your OpenAI API key in Settings.")
        return ProviderConfig(
            mode=mode.value,
            label="OpenAI (your API key)",
            model=user_settings.model or settings.ai_model,
            api_key=api_key,
            base_url=None,
        )

    if not user_settings.base_url or not user_settings.model:
        raise AiNotConfiguredError("Set the endpoint URL and model for your custom provider in Settings.")
    # Re-validated at use time: DNS may have changed since the settings were saved.
    base_url = validate_endpoint(user_settings.base_url, allow_private=settings.private_ai_endpoints_allowed)
    return ProviderConfig(
        mode=mode.value,
        label=_label("Custom endpoint", base_url),
        model=user_settings.model,
        api_key=api_key,
        base_url=base_url,
        public_only=not settings.private_ai_endpoints_allowed,
    )


def matches_consent(config: ProviderConfig, *, mode: str, label: str, model: str) -> bool:
    """Whether `config` is the destination the user consented to, as recorded with a run or chat.

    The record holds the mode, the label shown in the consent dialog and the model. The label names
    the endpoint's host and port (`_label`), so a change of host, port, mode or model is detected;
    a change of URL path on the same host is not, because no column stores the full endpoint
    (see docs/PHASE_5A_IMPLEMENTATION_REPORT.md). A rotated API key for the same destination matches.
    """
    return (config.mode, config.label, config.model) == (mode, label, model)


def build_provider(
    config: ProviderConfig,
    settings: Settings,
    *,
    timeout_seconds: float | None = None,
    max_retries: int = 2,
    output_attempts: int = 2,
) -> AIProvider:
    if config.fake:
        return FakeProvider()
    return OpenAICompatibleProvider(
        config,
        timeout_seconds=timeout_seconds or settings.ai_request_timeout_seconds,
        max_retries=max_retries,
        output_attempts=output_attempts,
    )


def _label(name: str, base_url: str | None) -> str:
    return f"{name} ({urlsplit(base_url).netloc})" if base_url else name
