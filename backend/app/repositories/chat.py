"""Chat queries. Every lookup requires the owner AND the contract, and checks the contract's owner.

A conversation id alone is never enough: a request for user B's conversation, or for the same
user's conversation under a different contract, matches nothing and becomes a 404.
"""

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.chat import ChatConversation, ChatMessage, ChatMessageStatus, ChatRole
from app.models.contract import Contract


class ChatRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def _owned_conversations(self, contract_id: uuid.UUID, owner_id: uuid.UUID):
        return (
            select(ChatConversation)
            .join(Contract, Contract.id == ChatConversation.contract_id)
            .where(
                ChatConversation.contract_id == contract_id,
                ChatConversation.owner_id == owner_id,
                Contract.owner_id == owner_id,
            )
        )

    def get_conversation(
        self, conversation_id: uuid.UUID, contract_id: uuid.UUID, owner_id: uuid.UUID, *, for_update: bool = False
    ) -> ChatConversation | None:
        query = self._owned_conversations(contract_id, owner_id).where(ChatConversation.id == conversation_id)
        if for_update:
            # Serialises sends within one conversation (one answer at a time).
            query = query.with_for_update(of=ChatConversation)
        return self.db.scalar(query)

    def list_conversations(self, contract_id: uuid.UUID, owner_id: uuid.UUID) -> list[ChatConversation]:
        return list(self.db.scalars(self._owned_conversations(contract_id, owner_id).order_by(ChatConversation.updated_at.desc())))

    def count_conversations(self, contract_id: uuid.UUID, owner_id: uuid.UUID) -> int:
        return len(self.list_conversations(contract_id, owner_id))

    def messages(self, conversation: ChatConversation) -> list[ChatMessage]:
        return list(
            self.db.scalars(
                select(ChatMessage)
                .where(
                    ChatMessage.conversation_id == conversation.id,
                    ChatMessage.owner_id == conversation.owner_id,
                    ChatMessage.contract_id == conversation.contract_id,
                )
                .order_by(ChatMessage.created_at, ChatMessage.role)  # enum order: user before assistant
            )
        )

    def by_client_id(self, conversation: ChatConversation, client_message_id: str) -> ChatMessage | None:
        return self.db.scalar(
            select(ChatMessage).where(
                ChatMessage.conversation_id == conversation.id,
                ChatMessage.owner_id == conversation.owner_id,
                ChatMessage.client_message_id == client_message_id,
            )
        )

    def get_message(self, message_id: uuid.UUID, conversation: ChatConversation) -> ChatMessage | None:
        return self.db.scalar(
            select(ChatMessage).where(
                ChatMessage.id == message_id,
                ChatMessage.conversation_id == conversation.id,
                ChatMessage.owner_id == conversation.owner_id,
            )
        )

    def add(self, *items) -> None:
        self.db.add_all(items)
        self.db.flush()

    def delete_conversation(self, conversation: ChatConversation) -> None:
        self.db.delete(conversation)
        self.db.flush()

    def count_user_messages(
        self, *, since: datetime, owner_id: uuid.UUID | None = None, contract_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None, provider_mode: str | None = None,
    ) -> int:
        query = select(func.count()).select_from(ChatMessage).where(
            ChatMessage.role == ChatRole.USER, ChatMessage.created_at > since
        )
        if owner_id is not None:
            query = query.where(ChatMessage.owner_id == owner_id)
        if contract_id is not None:
            query = query.where(ChatMessage.contract_id == contract_id)
        if conversation_id is not None:
            query = query.where(ChatMessage.conversation_id == conversation_id)
        if provider_mode is not None:
            query = query.where(ChatMessage.provider_mode == provider_mode)
        return self.db.scalar(query) or 0

    def pending_reply(self, conversation: ChatConversation) -> ChatMessage | None:
        return self.db.scalar(
            select(ChatMessage).where(
                ChatMessage.conversation_id == conversation.id,
                ChatMessage.role == ChatRole.ASSISTANT,
                ChatMessage.status == ChatMessageStatus.PENDING,
            )
        )
