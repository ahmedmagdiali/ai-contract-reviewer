import uuid
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.contract import Contract, ContractPage, ExtractionStatus


class ContractRepository:
    """Every read is scoped to an owner, so one user can never load another user's contract."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, contract: Contract) -> Contract:
        self.db.add(contract)
        self.db.flush()
        return contract

    def get_for_owner(self, contract_id: uuid.UUID, owner_id: uuid.UUID) -> Contract | None:
        return self.db.scalar(select(Contract).where(Contract.id == contract_id, Contract.owner_id == owner_id))

    def list_for_owner(self, owner_id: uuid.UUID, *, limit: int, offset: int) -> tuple[list[Contract], int]:
        total = self.db.scalar(select(func.count()).select_from(Contract).where(Contract.owner_id == owner_id)) or 0
        items = self.db.scalars(
            select(Contract)
            .where(Contract.owner_id == owner_id)
            .order_by(Contract.created_at.desc(), Contract.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total

    def usage_for_owner(self, owner_id: uuid.UUID, since: datetime) -> tuple[int, int]:
        """(total stored bytes, uploads created after `since`)."""
        total = self.db.scalar(
            select(func.coalesce(func.sum(Contract.file_size_bytes), 0)).where(Contract.owner_id == owner_id)
        )
        recent = self.db.scalar(
            select(func.count()).select_from(Contract).where(Contract.owner_id == owner_id, Contract.created_at > since)
        )
        return int(total or 0), int(recent or 0)

    def count_by_status(self, owner_id: uuid.UUID) -> dict[ExtractionStatus, int]:
        rows = self.db.execute(
            select(Contract.extraction_status, func.count())
            .where(Contract.owner_id == owner_id)
            .group_by(Contract.extraction_status)
        ).all()
        return {status: count for status, count in rows}

    def delete(self, contract: Contract) -> None:
        self.db.delete(contract)
        self.db.flush()

    def replace_pages(self, contract: Contract, pages: list[ContractPage]) -> None:
        self.db.execute(delete(ContractPage).where(ContractPage.contract_id == contract.id))
        self.db.add_all(pages)
        self.db.flush()

    def get_pages(self, contract_id: uuid.UUID) -> list[ContractPage]:
        return list(
            self.db.scalars(
                select(ContractPage).where(ContractPage.contract_id == contract_id).order_by(ContractPage.page_number)
            ).all()
        )

    def pages_without_text(self, contract_id: uuid.UUID, min_characters: int) -> list[int]:
        """Pages with fewer than `min_characters` non-whitespace characters (scanned or image-only)."""
        visible = func.length(func.regexp_replace(ContractPage.text, r"\s", "", "g"))
        return list(
            self.db.scalars(
                select(ContractPage.page_number)
                .where(ContractPage.contract_id == contract_id, visible < min_characters)
                .order_by(ContractPage.page_number)
            ).all()
        )

    def get_page(self, contract_id: uuid.UUID, page_number: int) -> ContractPage | None:
        return self.db.scalar(
            select(ContractPage).where(ContractPage.contract_id == contract_id, ContractPage.page_number == page_number)
        )
