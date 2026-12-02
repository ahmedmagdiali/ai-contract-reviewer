import json
import uuid
from collections.abc import AsyncIterator

import anyio
from fastapi import APIRouter, Request, status
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.dependencies.services import ChatServiceDep, CurrentUser
from app.services.chat import ChatService, PreparedReply
from app.schemas.chat import (
    ChatConversationDetail,
    ChatConversationRead,
    ChatMessageRead,
    CreateConversationRequest,
    SendMessageRequest,
    SendMessageResponse,
)

# Nested under the contract: every operation is checked against owner + contract + conversation.
router = APIRouter(prefix="/contracts/{contract_id}/conversations", tags=["chat"])


@router.get("", response_model=list[ChatConversationRead])
def list_conversations(contract_id: uuid.UUID, user: CurrentUser, chat: ChatServiceDep):
    return chat.list_conversations(user, contract_id)


@router.post("", response_model=ChatConversationRead, status_code=status.HTTP_201_CREATED)
def create_conversation(contract_id: uuid.UUID, data: CreateConversationRequest, user: CurrentUser, chat: ChatServiceDep):
    return chat.create_conversation(user, contract_id, consent=data.consent)


@router.get("/{conversation_id}", response_model=ChatConversationDetail)
def get_conversation(contract_id: uuid.UUID, conversation_id: uuid.UUID, user: CurrentUser, chat: ChatServiceDep):
    conversation, messages = chat.get_conversation(user, contract_id, conversation_id)
    return ChatConversationDetail(
        **ChatConversationRead.model_validate(conversation).model_dump(),
        messages=[ChatMessageRead.model_validate(message) for message in messages],
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(contract_id: uuid.UUID, conversation_id: uuid.UUID, user: CurrentUser, chat: ChatServiceDep) -> None:
    chat.delete_conversation(user, contract_id, conversation_id)


@router.post("/{conversation_id}/messages", response_model=SendMessageResponse)
def send_message(
    contract_id: uuid.UUID, conversation_id: uuid.UUID, data: SendMessageRequest, user: CurrentUser, chat: ChatServiceDep
):
    asked, reply = chat.send_message(
        user, contract_id, conversation_id, content=data.content, client_message_id=data.client_message_id
    )
    return SendMessageResponse(
        user_message=ChatMessageRead.model_validate(asked), assistant_message=ChatMessageRead.model_validate(reply)
    )


@router.post("/{conversation_id}/messages/stream")
async def stream_message(
    contract_id: uuid.UUID,
    conversation_id: uuid.UUID,
    data: SendMessageRequest,
    user: CurrentUser,
    chat: ChatServiceDep,
    request: Request,
) -> StreamingResponse:
    """Same as `send_message`, answered as Server-Sent Events:

    - `message`: the recorded question and the pending reply (ids for the client);
    - `delta`: the next piece of answer text (unverified: rendered as "generating", no citations);
    - `done`: the stored reply, verified, exactly as GET /conversations/{id} returns it.

    Authentication, CSRF, ownership, consent, limits and idempotency are checked before the stream
    opens, so refusals are ordinary HTTP errors. Disconnecting stops generation.
    """
    prepared = await run_in_threadpool(
        chat.prepare_message, user, contract_id, conversation_id,
        content=data.content, client_message_id=data.client_message_id,
    )
    return StreamingResponse(
        _events(chat, prepared, request),
        media_type="text/event-stream",
        # Proxies must pass events through as they come (no buffering, no compression).
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def _event(name: str, data: object) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n".encode()


def _message(message) -> dict:
    return ChatMessageRead.model_validate(message).model_dump(mode="json")


async def _events(chat: ChatService, prepared: PreparedReply, request: Request) -> AsyncIterator[bytes]:
    yield _event("message", {"user_message": _message(prepared.asked), "assistant_message": _message(prepared.reply)})
    if not prepared.done:
        texts = chat.generate_reply(prepared, stream=True)
        try:
            while (text := await run_in_threadpool(next, texts, None)) is not None:
                yield _event("delta", {"text": text})
                if await request.is_disconnected():
                    break
        finally:
            # On disconnect or cancellation: stop the provider request and record the reply as stopped.
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(texts.close)
    yield _event("done", {"assistant_message": _message(prepared.reply)})
