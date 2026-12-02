import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.contract import DocumentFormat, ExtractionStatus


class ContractRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    original_filename: str
    document_format: DocumentFormat
    file_size_bytes: int
    extraction_status: ExtractionStatus
    extraction_error: str | None
    page_count: int | None
    has_native_pages: bool
    character_count: int | None
    extracted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # Pages with no readable text (scanned or image-only), so their content was not extracted and is
    # never sent to the AI. Set on single-contract responses; null in lists.
    pages_without_text: list[int] | None = None


class ContractList(BaseModel):
    items: list[ContractRead]
    total: int
    limit: int
    offset: int


class ContractPageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    page_number: int
    text: str
    character_count: int


class ContractStats(BaseModel):
    total: int
    completed: int
    pending: int
    no_text: int
    failed: int
