"""Contract chat: questions answered from one contract, with verified citations.

Security properties (see docs/SECURITY.md):
- Ownership is enforced in ChatRepository on every operation (owner + contract + conversation).
- A conversation records the provider the user consented to; messages are refused if the
  account's provider has changed since, so text only ever goes to the consented destination.
- The AI call runs outside any database transaction, with SDK retries off and a client-supplied
  idempotency key, so a retried request returns the stored result instead of paying twice.
- Answers pass through the same quote/page/number verification as analyses. When streamed, only
  the answer text is shown while it is generated; citations appear after verification.
- Greetings and thanks are answered without an AI call (routing.py), so nothing is sent.
- Only ids, counts, timings and statuses are logged.
"""

import logging
import re
import time
import uuid
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, ConflictError, NotFoundError, TooManyRequestsError
from app.models.chat import ChatConversation, ChatMessage, ChatMessageStatus, ChatRole
from app.models.contract import ExtractionStatus
from app.models.user import User
from app.repositories.analysis import AiSettingsRepository, AnalysisRepository
from app.repositories.chat import ChatRepository
from app.repositories.contracts import ContractRepository
from app.schemas.chat import ChatAnswer
from app.services.ai.pricing import estimate_cost_usd
from app.services.ai.provider import AIProviderError, AnswerDelta, Generation, GenerationOptions, ProviderConfig
from app.services.ai.resolver import build_provider, endpoint_fingerprint, matches_consent, resolve_provider_config
from app.services.contract_analysis.engine import sanitize_output
from app.services.contract_analysis.grounding import ground_output, numbers_in
from app.services.contract_chat.analysis_map import analysis_pages
from app.services.contract_chat.context import (
    conversation_title,
    history_text,
    last_answer_pages,
    select_pages,
)
from app.services.contract_chat.prompting import chat_system_prompt, chat_user_prompt
from app.services.contract_chat.routing import Route, route, social_reply

logger = logging.getLogger(__name__)


# Stored as the error of a reply the user stopped (the client shows it as a stop, not a failure).
STOPPED_ERROR = "The answer was stopped before it finished."

_PAGE_MARKER = re.compile(r"\[\[\s*Page\s+(\d+)\s*\]\]", re.I)
_FIRST_LETTER = re.compile(r"[A-Za-z\u0600-\u06ff]")


# Some models write their own citation syntax into the answer ("citeturn0file0",
# private-use characters around it). It means nothing to the user, so it is removed.
_CITATION_MARKUP = re.compile("[^]*|[-]")


def _strip_citation_markup(text: str) -> str:
    return _CITATION_MARKUP.sub("", text)


class _MarkupFilter:
    """Removes citation markup from streamed text, including markup split across chunks."""

    def __init__(self) -> None:
        self._held = ""

    def feed(self, text: str) -> str:
        text = self._held + text
        start = text.rfind("")
        if start != -1 and "" not in text[start:]:
            text, self._held = text[:start], text[start:]  # wait for the closing character
        else:
            self._held = ""
        return _strip_citation_markup(text)


def _readable_page_markers(answer: str) -> str:
    """Turn internal [[Page N]] markers the model echoes into readable page references.

    The answer's first letter decides the label: an Arabic answer quoting English text is still Arabic.
    """
    first = _FIRST_LETTER.search(answer)
    label = "صفحة" if first and "\u0600" <= first.group(0) <= "\u06ff" else "p."
    return _PAGE_MARKER.sub(lambda match: f"({label} {match.group(1)})", _strip_citation_markup(answer))


def _unverified_numbers(kind: str, answer: str, known: set[str]) -> list[str]:
    """Numbers in the answer that appear neither in the contract nor in the user's messages.

    Mixed answers reason about scenarios, so they may contain calculations (2% of 4,000 = 80); the
    UI labels those as "not stated in the contract (may be calculations)". Single digits are skipped
    there, being mostly list numbering or "1 month". Contract-only answers are checked strictly.
    """
    unknown = numbers_in(answer) - known
    if kind == "mixed":
        unknown = {number for number in unknown if len(number) > 1}
    return sorted(unknown)


def _evidence(kind: str, contract_status: str | None, citations: list[dict]) -> str:
    """How much the contract backs this reply.

    Greetings, general knowledge and drafting make no claim about the contract, so they need no
    citation. Contract and mixed replies keep the strict rule: without a verified quote they are
    labelled unsupported, never presented as established contract fact.
    """
    if kind in ("conversational", "general"):
        return kind
    if contract_status in ("not_stated", "uncertain"):
        return contract_status
    return "supported" if any(c.get("source_verified") for c in citations) else "unsupported"


@dataclass
class PreparedReply:
    """A recorded question and its reply. `done` when nothing is left to generate (a retried
    request returning the stored result, or a greeting answered without the AI)."""

    asked: ChatMessage
    reply: ChatMessage
    done: bool
    route: Route = "standard"
    config: ProviderConfig | None = None
    options: GenerationOptions = field(default_factory=GenerationOptions)
    system: str = ""
    user_prompt: str = ""
    page_texts: dict[int, str] = field(default_factory=dict)
    has_native_pages: bool = True
    known_numbers: set[str] = field(default_factory=set)


@dataclass
class _Usage:
    generation: Generation | None = None
    streamed: bool = False
    ttft_ms: int | None = None
    duration_ms: int | None = None


class ChatService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.chats = ChatRepository(db)
        self.contracts = ContractRepository(db)
        self.ai_settings = AiSettingsRepository(db)
        self.analyses = AnalysisRepository(db)

    def chat_provider_config(self, owner: User) -> ProviderConfig:
        """The account's provider, with the chat model for the default provider (AI_CHAT_MODEL)."""
        config = resolve_provider_config(self.settings, self.ai_settings.get(owner.id))
        if config.mode == "system" and not config.fake and self.settings.ai_chat_model:
            config = replace(config, model=self.settings.ai_chat_model)
        return config

    # Conversations ---------------------------------------------------------------------------

    def _owned_contract(self, owner: User, contract_id: uuid.UUID):
        contract = self.contracts.get_for_owner(contract_id, owner.id)
        if contract is None:
            raise NotFoundError("Contract not found.")
        return contract

    def _conversation(self, owner: User, contract_id: uuid.UUID, conversation_id: uuid.UUID, *, for_update=False):
        conversation = self.chats.get_conversation(conversation_id, contract_id, owner.id, for_update=for_update)
        if conversation is None:
            raise NotFoundError("Conversation not found.")
        return conversation

    def list_conversations(self, owner: User, contract_id: uuid.UUID) -> list[ChatConversation]:
        self._owned_contract(owner, contract_id)
        return self.chats.list_conversations(contract_id, owner.id)

    def create_conversation(self, owner: User, contract_id: uuid.UUID, *, consent: bool) -> ChatConversation:
        contract = self._owned_contract(owner, contract_id)
        if not consent:
            raise AppError("Confirm that contract excerpts and your messages may be sent to the AI provider.", code="consent_required")
        if contract.extraction_status is not ExtractionStatus.COMPLETED:
            raise AppError("This contract has no extracted text to chat about.", code="no_text_to_analyze")
        if self.chats.count_conversations(contract.id, owner.id) >= self.settings.chat_max_conversations_per_contract:
            raise ConflictError("This contract has too many chats. Delete one to start another.", code="conversation_limit")
        config = self.chat_provider_config(owner)
        conversation = ChatConversation(
            contract_id=contract.id,
            owner_id=owner.id,
            title="",
            provider_mode=config.mode,
            provider_label=config.label,
            model=config.model,
            provider_endpoint_hash=endpoint_fingerprint(config),
            consented_at=datetime.now(UTC),
        )
        self.chats.add(conversation)
        self.db.commit()
        logger.info("chat_conversation_created", extra={"conversation_id": str(conversation.id), "provider_mode": config.mode})
        return conversation

    def get_conversation(self, owner: User, contract_id: uuid.UUID, conversation_id: uuid.UUID):
        conversation = self._conversation(owner, contract_id, conversation_id)
        messages = self.chats.messages(conversation)
        if self._expire_stale(messages):
            self.db.commit()
        return conversation, messages

    def delete_conversation(self, owner: User, contract_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        conversation = self._conversation(owner, contract_id, conversation_id)
        self.chats.delete_conversation(conversation)  # messages cascade in the database
        self.db.commit()
        logger.info("chat_conversation_deleted", extra={"conversation_id": str(conversation_id)})

    # Messages --------------------------------------------------------------------------------

    def send_message(
        self, owner: User, contract_id: uuid.UUID, conversation_id: uuid.UUID, *, content: str, client_message_id: str
    ) -> tuple[ChatMessage, ChatMessage]:
        """Answers in one request (no streaming to the client); used by the JSON endpoint."""
        prepared = self.prepare_message(
            owner, contract_id, conversation_id, content=content, client_message_id=client_message_id
        )
        if not prepared.done:
            for _ in self.generate_reply(prepared, stream=False):
                pass
        return prepared.asked, prepared.reply

    def prepare_message(
        self, owner: User, contract_id: uuid.UUID, conversation_id: uuid.UUID, *, content: str, client_message_id: str
    ) -> PreparedReply:
        """Checks and records the question (one transaction, conversation row locked).

        Raises the usual HTTP errors (404, 409, 429…) before anything is generated or streamed.
        """
        question = content.strip()
        if not question:
            raise AppError("The message is empty.", code="empty_message")
        if len(question) > self.settings.chat_max_message_chars:
            raise AppError(f"Messages are limited to {self.settings.chat_max_message_chars} characters.", code="message_too_long")

        conversation = self._conversation(owner, contract_id, conversation_id, for_update=True)
        existing = self.chats.by_client_id(conversation, client_message_id)
        if existing is not None:
            # Retried request: return what happened the first time, never call the AI again.
            reply = self.chats.get_message(existing.reply_to_id, conversation) if existing.reply_to_id else None
            self.db.rollback()
            if reply is None or reply.status is ChatMessageStatus.PENDING:
                raise ConflictError("This message is still being answered.", code="chat_in_progress")
            return PreparedReply(asked=existing, reply=reply, done=True)

        messages = self.chats.messages(conversation)
        self._expire_stale(messages)
        if any(m.role is ChatRole.ASSISTANT and m.status is ChatMessageStatus.PENDING for m in messages):
            raise ConflictError("Wait for the current answer before sending another message.", code="chat_in_progress")
        self._check_limits(owner, conversation, messages)

        config = self.chat_provider_config(owner)
        if (config.mode, config.label) == (conversation.provider_mode, conversation.provider_label) and config.mode == "system":
            # Same destination: a chat keeps the model named when it was started, even if the
            # server's chat model has changed since.
            config = replace(config, model=conversation.model)
        if not matches_consent(
            config, mode=conversation.provider_mode, label=conversation.provider_label, model=conversation.model,
            endpoint_hash=conversation.provider_endpoint_hash,
        ):
            raise ConflictError(
                "Your AI provider changed since this chat started. Start a new chat to send messages to the new provider.",
                code="provider_changed",
            )

        message_route = route(question)
        reply = ChatMessage(
            conversation_id=conversation.id, contract_id=conversation.contract_id, owner_id=owner.id,
            role=ChatRole.ASSISTANT, status=ChatMessageStatus.PENDING, content="",
            provider_mode=conversation.provider_mode, route=message_route,
        )
        asked = ChatMessage(
            conversation_id=conversation.id, contract_id=conversation.contract_id, owner_id=owner.id, role=ChatRole.USER,
            status=ChatMessageStatus.COMPLETED, content=question, client_message_id=client_message_id,
            provider_mode=conversation.provider_mode,
        )
        prepared = PreparedReply(asked=asked, reply=reply, done=False, route=message_route, config=config)

        if message_route == "social":
            # A greeting or thanks: answered here, so neither the contract nor the message leaves the server.
            ongoing = any(m.role is ChatRole.ASSISTANT and m.status is ChatMessageStatus.COMPLETED for m in messages)
            reply.status = ChatMessageStatus.COMPLETED
            reply.content = social_reply(question, ongoing=ongoing)
            reply.answer = {"kind": "conversational", "answer_status": None, "evidence": "conversational",
                            "citations": [], "unverified_numbers": []}
            reply.completed_at = datetime.now(UTC)
            prepared.done = True
        else:
            contract = self._owned_contract(owner, contract_id)
            all_pages = self.contracts.get_pages(contract.id)
            history = history_text(messages, self.settings.chat_history_max_messages, self.settings.chat_history_max_chars)
            priority = list(last_answer_pages(messages))
            if message_route == "review":
                priority = analysis_pages(contract, self.analyses.latest_finished_for_contract(contract.id, owner.id)) + priority
            context = select_pages(
                all_pages, f"{question}\n{history[-1000:]}", self.settings.chat_context_max_chars,
                priority_pages=priority, cover_all=message_route == "review",
            )
            prepared.system = chat_system_prompt(owner.preferred_locale)
            prepared.user_prompt = chat_user_prompt(
                title=contract.title, pages=context.pages, has_native_pages=contract.has_native_pages,
                narrowed=context.narrowed, history=history, question=question, excerpted=context.excerpted,
                total_pages=len(all_pages),
            )
            prepared.page_texts = {page.page_number: page.text for page in all_pages}
            prepared.has_native_pages = contract.has_native_pages
            # Numbers the answer may legitimately use: the contract's, plus the user's own (a "what if
            # they're 15 days late?" answer mentions 15 although the contract doesn't).
            user_text = "\n".join([question, *(m.content for m in messages if m.role is ChatRole.USER)])
            prepared.known_numbers = set().union(numbers_in(user_text), *map(numbers_in, prepared.page_texts.values()))
            effort = (
                self.settings.ai_chat_reasoning_effort_complex if message_route == "review"
                else self.settings.ai_chat_reasoning_effort
            )
            prepared.options = GenerationOptions(
                reasoning_effort=effort or None, max_output_tokens=self.settings.ai_chat_max_output_tokens or None
            )
            reply.model = config.model
            reply.reasoning_effort = effort or None

        if not conversation.title:
            conversation.title = conversation_title(question)
        conversation.updated_at = datetime.now(UTC)
        try:
            self.chats.add(reply)
            asked.reply_to_id = reply.id
            self.chats.add(asked)
            self.db.commit()
        except IntegrityError:
            # The same client id raced in on another request.
            self.db.rollback()
            raise ConflictError("This message is still being answered.", code="chat_in_progress") from None
        if prepared.done:
            self._log(reply)
        return prepared

    def generate_reply(self, prepared: PreparedReply, *, stream: bool) -> Iterator[str]:
        """Calls the AI once (no transaction held), yielding answer text as it arrives when `stream`,
        then verifies and stores the reply. Closing the iterator early stops generation and marks
        the reply as stopped; a partial answer is never stored, as its citations were not verified."""
        reply = prepared.reply
        assert prepared.config is not None and not prepared.done
        provider = build_provider(
            prepared.config, self.settings, timeout_seconds=self.settings.chat_request_timeout_seconds,
            max_retries=0, output_attempts=1,
        )
        usage = _Usage(streamed=stream and self.settings.ai_chat_streaming and hasattr(provider, "stream"))
        markup = _MarkupFilter()
        started = time.monotonic()
        try:
            if usage.streamed:
                with closing(provider.stream(
                    system=prepared.system, user=prepared.user_prompt, schema=ChatAnswer, text_field="answer",
                    options=prepared.options,
                )) as events:
                    for event in events:
                        if isinstance(event, AnswerDelta):
                            if usage.ttft_ms is None:
                                usage.ttft_ms = _ms_since(started)
                            if time.monotonic() - started > self.settings.chat_request_timeout_seconds:
                                raise AIProviderError("The AI provider did not finish the answer in time.")
                            if text := markup.feed(event.text):
                                yield text
                        else:
                            usage.generation = event
            else:
                usage.generation = provider.generate(
                    system=prepared.system, user=prepared.user_prompt, schema=ChatAnswer, options=prepared.options
                )
                usage.ttft_ms = _ms_since(started)  # the whole answer becomes visible at once
                if stream:
                    yield _strip_citation_markup(usage.generation.output.answer)
        except GeneratorExit:
            usage.duration_ms = _ms_since(started)
            self._finish(reply, error=STOPPED_ERROR, usage=usage)
            raise
        except AIProviderError as exc:
            usage.duration_ms = _ms_since(started)
            self._finish(reply, error=str(exc), usage=usage)
            return
        except Exception as exc:
            logger.error("chat_answer_crashed", extra={"message_id": str(reply.id), "error_type": type(exc).__name__})
            usage.duration_ms = _ms_since(started)
            self._finish(reply, error="The answer failed unexpectedly. Please try again.", usage=usage)
            return
        usage.duration_ms = _ms_since(started)
        if usage.generation is None:
            self._finish(reply, error="The AI model returned an empty response.", usage=usage)
            return

        # Verify and store.
        output = ground_output(
            sanitize_output(usage.generation.output.model_dump(mode="json")), prepared.page_texts,
            has_native_pages=prepared.has_native_pages,
        )
        self._finish(reply, output=output, available_numbers=prepared.known_numbers, usage=usage)

    # Internals -------------------------------------------------------------------------------

    def _check_limits(self, owner: User, conversation: ChatConversation, messages: list[ChatMessage]) -> None:
        now = datetime.now(UTC)
        asked = sum(1 for m in messages if m.role is ChatRole.USER)
        if asked >= self.settings.chat_max_user_messages_per_conversation:
            raise ConflictError("This chat has reached its message limit. Start a new chat.", code="conversation_full")
        if self.chats.count_user_messages(since=now - timedelta(hours=1), owner_id=owner.id) >= self.settings.chat_max_user_messages_per_hour:
            raise TooManyRequestsError("You're sending messages too quickly. Try again later.", code="chat_limit")
        if (
            self.chats.count_user_messages(since=now - timedelta(days=1), contract_id=conversation.contract_id)
            >= self.settings.chat_max_messages_per_contract_per_day
        ):
            raise TooManyRequestsError("Daily message limit for this contract reached. Try again tomorrow.", code="chat_limit")
        if conversation.provider_mode == "system" and (
            self.chats.count_user_messages(since=now - timedelta(days=1), provider_mode="system")
            >= self.settings.chat_system_max_messages_per_day
        ):
            logger.warning("chat_system_daily_budget_reached")
            raise TooManyRequestsError(
                "The server's daily AI chat limit has been reached. Try again tomorrow, or use your own AI provider in Settings.",
                code="ai_daily_budget",
            )

    def _expire_stale(self, messages: list[ChatMessage]) -> bool:
        """A reply left pending by a crashed process is marked failed, so the chat isn't stuck."""
        cutoff = datetime.now(UTC) - timedelta(seconds=self.settings.chat_request_timeout_seconds * 2)
        changed = False
        for message in messages:
            if message.status is ChatMessageStatus.PENDING and message.created_at < cutoff:
                message.status = ChatMessageStatus.FAILED
                message.error = "The answer was interrupted. Please send your message again."
                changed = True
        return changed

    def _finish(self, reply: ChatMessage, *, output: dict | None = None, error: str | None = None,
                available_numbers: set[str] | None = None, usage: _Usage | None = None) -> None:
        if usage is not None:
            self._record_usage(reply, usage)
        if error is not None:
            reply.status, reply.error, reply.content = ChatMessageStatus.FAILED, error, ""
        else:
            assert output is not None
            kind = output.get("kind", "contract")
            status = output.get("contract_status")
            citations = output.get("citations", [])
            makes_contract_claims = kind in ("contract", "mixed")
            reply.status = ChatMessageStatus.COMPLETED
            reply.content = _readable_page_markers(output.get("answer", ""))
            reply.answer = {
                "kind": kind,
                "answer_status": status,
                "evidence": _evidence(kind, status, citations),
                # Every citation is verified whatever the kind; numbers are only checked when the
                # answer states contract facts (general answers may legitimately use other numbers).
                "citations": citations,
                "unverified_numbers": _unverified_numbers(kind, reply.content, available_numbers or set())
                if makes_contract_claims
                else [],
            }
        reply.completed_at = datetime.now(UTC)
        self.db.commit()
        self._log(reply)

    def _record_usage(self, reply: ChatMessage, usage: _Usage) -> None:
        generation = usage.generation
        reply.streamed = usage.streamed
        reply.ttft_ms, reply.duration_ms = usage.ttft_ms, usage.duration_ms
        if generation is None:
            return  # failed or stopped: the provider reported no usage (it may still bill)
        reply.input_tokens, reply.output_tokens = generation.input_tokens, generation.output_tokens
        reply.cached_input_tokens, reply.reasoning_tokens = generation.cached_input_tokens, generation.reasoning_tokens
        # Prices are list prices of the OpenAI API; other endpoints have no estimate.
        if reply.model and reply.provider_mode in ("system", "openai") and self._official_api(reply):
            reply.cost_usd = estimate_cost_usd(
                reply.model, input_tokens=generation.input_tokens, cached_input_tokens=generation.cached_input_tokens,
                output_tokens=generation.output_tokens, overrides=self.settings.ai_model_prices,
            )

    def _official_api(self, reply: ChatMessage) -> bool:
        return reply.provider_mode == "openai" or not self.settings.openai_base_url

    def _log(self, reply: ChatMessage) -> None:
        # Ids, counts and timings only: never the question, the answer or contract text.
        logger.info(
            "chat_answer_finished",
            extra={
                "message_id": str(reply.id),
                "status": reply.status.value,
                "route": reply.route,
                "model": reply.model,
                "reasoning_effort": reply.reasoning_effort,
                "streamed": reply.streamed,
                "input_tokens": reply.input_tokens,
                "cached_input_tokens": reply.cached_input_tokens,
                "output_tokens": reply.output_tokens,
                "reasoning_tokens": reply.reasoning_tokens,
                "ttft_ms": reply.ttft_ms,
                "duration_ms": reply.duration_ms,
                "cost_usd": reply.cost_usd,
            },
        )


def _ms_since(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
