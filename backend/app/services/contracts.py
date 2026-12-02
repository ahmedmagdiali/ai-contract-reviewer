import hashlib
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, FileTooLargeError, NotFoundError, PermissionDeniedError, TooManyRequestsError
from app.models.contract import Contract, ContractPage, ExtractionStatus
from app.models.user import User
from app.repositories.contracts import ContractRepository
from app.schemas.contract import ContractStats
from app.services.document_processing.extraction import MIN_MEANINGFUL_CHARACTERS, ExtractionError
from app.services.document_processing.isolation import extract_isolated
from app.services.document_processing.rendering import PageNotFoundError, render_pdf_page_png
from app.services.document_processing.validation import CONTENT_TYPES, sanitize_filename, validate_document
from app.services.rate_limiter import ConcurrencyLimit, DocumentLimits, RateLimiter
from app.services.storage.local import LocalDocumentStorage

logger = logging.getLogger(__name__)

_CHUNK_SIZE = 1024 * 1024


class ContractService:
    def __init__(self, db: Session, settings: Settings, storage: LocalDocumentStorage, limits: DocumentLimits | None = None) -> None:
        self.db = db
        self.settings = settings
        self.storage = storage
        self.contracts = ContractRepository(db)
        # None in direct service use (scripts, tests of other features): no limits applied.
        self.limits = limits

    # Queries -------------------------------------------------------------------------------

    def get(self, owner: User, contract_id: uuid.UUID) -> Contract:
        contract = self.contracts.get_for_owner(contract_id, owner.id)
        if contract is None:
            # Same response whether the contract does not exist or belongs to someone else.
            raise NotFoundError("Contract not found.")
        return contract

    def detail(self, owner: User, contract_id: uuid.UUID) -> Contract:
        """`get` plus the pages without readable text (for single-contract responses)."""
        contract = self.get(owner, contract_id)
        return self._with_coverage(contract)

    def _with_coverage(self, contract: Contract) -> Contract:
        # Response-only attribute, never stored.
        contract.pages_without_text = self.contracts.pages_without_text(contract.id, MIN_MEANINGFUL_CHARACTERS)
        return contract

    def list_for_owner(self, owner: User, *, limit: int, offset: int) -> tuple[list[Contract], int]:
        return self.contracts.list_for_owner(owner.id, limit=limit, offset=offset)

    def stats(self, owner: User) -> ContractStats:
        counts = self.contracts.count_by_status(owner.id)
        return ContractStats(
            total=sum(counts.values()),
            completed=counts.get(ExtractionStatus.COMPLETED, 0),
            pending=counts.get(ExtractionStatus.PENDING, 0),
            no_text=counts.get(ExtractionStatus.NO_TEXT, 0),
            failed=counts.get(ExtractionStatus.FAILED, 0),
        )

    def get_pages(self, owner: User, contract_id: uuid.UUID) -> list[ContractPage]:
        contract = self.get(owner, contract_id)
        return self.contracts.get_pages(contract.id)

    def file_path(self, owner: User, contract_id: uuid.UUID) -> tuple[Contract, Path]:
        contract = self.get(owner, contract_id)
        path = self.storage.path_for(contract.storage_key)
        if not path.is_file():
            logger.error("stored_file_missing", extra={"contract_id": str(contract.id)})
            raise NotFoundError("The original file is no longer available.", code="file_missing")
        return contract, path

    def render_page(self, owner: User, contract_id: uuid.UUID, page_number: int) -> bytes:
        contract, path = self.file_path(owner, contract_id)  # ownership first: others get 404, never 429
        if not contract.has_native_pages:
            raise AppError("Page previews are only available for PDF documents.", code="preview_unavailable")
        limits = self.limits
        with self._limited(owner, limits.page_images if limits else None, limits.render_slots if limits else None):
            try:
                return render_pdf_page_png(path, page_number)
            except PageNotFoundError as exc:
                raise NotFoundError(str(exc), code="page_not_found") from exc
            except ExtractionError as exc:
                raise AppError(str(exc), code="render_failed") from exc

    # Commands ------------------------------------------------------------------------------

    def upload(self, owner: User, *, stream: BinaryIO, filename: str | None, title: str | None) -> Contract:
        safe_name = sanitize_filename(filename)
        stored_bytes, uploads_today = self.contracts.usage_for_owner(owner.id, datetime.now(UTC) - timedelta(days=1))
        if uploads_today >= self.settings.max_uploads_per_user_per_day:
            raise TooManyRequestsError("Daily upload limit reached. Try again tomorrow.", code="upload_limit")
        temp_path = self.storage.new_temp_path()
        stored_key: str | None = None
        try:
            size, digest = self._write_limited(stream, temp_path)
            if size == 0:
                raise AppError("The uploaded file is empty.", code="empty_file")
            if stored_bytes + size > self.settings.max_storage_per_user_mb * 1024 * 1024:
                raise PermissionDeniedError(
                    f"Storage limit of {self.settings.max_storage_per_user_mb} MB reached. Delete contracts to free space.",
                    code="storage_quota_exceeded",
                )
            document_format = validate_document(
                temp_path, safe_name, self.settings.max_docx_uncompressed_mb * 1024 * 1024
            )

            stored_key = self.storage.new_key(document_format.value)
            self.storage.save_from_path(stored_key, temp_path)

            contract = Contract(
                owner_id=owner.id,
                title=_clean_title(title) or Path(safe_name).stem[:300] or "Untitled contract",
                original_filename=safe_name,
                storage_key=stored_key,
                document_format=document_format,
                content_type=CONTENT_TYPES[document_format],
                file_size_bytes=size,
                sha256=digest,
                has_native_pages=True,
            )
            self.contracts.add(contract)
            self._extract(contract)
            self.db.commit()
        except Exception:
            self.db.rollback()
            if stored_key:
                self._delete_file_quietly(stored_key)
            raise
        finally:
            temp_path.unlink(missing_ok=True)

        logger.info(
            "contract_uploaded",
            extra={
                "user_id": str(owner.id),
                "contract_id": str(contract.id),
                "format": contract.document_format.value,
                "size_bytes": size,
                "extraction_status": contract.extraction_status.value,
            },
        )
        return contract

    def reextract(self, owner: User, contract_id: uuid.UUID) -> Contract:
        contract = self.get(owner, contract_id)  # ownership first: others get 404, never 429
        limits = self.limits
        with self._limited(owner, limits.reextract if limits else None, limits.reextract_slots if limits else None):
            self._extract(contract)
            self.db.commit()
        return self._with_coverage(contract)

    def delete(self, owner: User, contract_id: uuid.UUID) -> None:
        contract = self.get(owner, contract_id)
        storage_key = contract.storage_key
        self.contracts.delete(contract)
        self.db.commit()
        # The database row is the source of truth; an orphaned file is harmless and logged.
        self._delete_file_quietly(storage_key)
        logger.info("contract_deleted", extra={"user_id": str(owner.id), "contract_id": str(contract_id)})

    # Internals -----------------------------------------------------------------------------

    @contextmanager
    def _limited(self, owner: User, rate: RateLimiter | None, slots: ConcurrencyLimit | None) -> Iterator[None]:
        """Per-user rate limit, then a process-wide concurrency slot; refusals are 429s."""
        key = str(owner.id)
        if rate is not None:
            retry_after = rate.retry_after(key)
            if retry_after is not None:
                raise TooManyRequestsError(
                    "Too many requests for this action. Try again shortly.", details={"retry_after_seconds": retry_after}
                )
        if slots is None:
            if rate is not None:
                rate.record(key)
            yield
            return
        with slots.slot() as acquired:
            if not acquired:
                raise TooManyRequestsError("The server is busy with other documents. Try again in a moment.", code="server_busy")
            if rate is not None:
                rate.record(key)
            yield

    def _write_limited(self, stream: BinaryIO, destination: Path) -> tuple[int, str]:
        """Copy the upload to disk, hashing it and aborting as soon as it exceeds the limit."""
        limit = self.settings.max_upload_size_bytes
        digest = hashlib.sha256()
        size = 0
        with destination.open("wb") as out:
            while chunk := stream.read(_CHUNK_SIZE):
                size += len(chunk)
                if size > limit:
                    raise FileTooLargeError(
                        f"The file exceeds the {self.settings.max_upload_size_mb} MB limit.",
                        details={"max_size_mb": self.settings.max_upload_size_mb},
                    )
                digest.update(chunk)
                out.write(chunk)
        return size, digest.hexdigest()

    def _extract(self, contract: Contract) -> None:
        """Extract text and store it per page. Failures are recorded on the contract, not raised."""
        path = self.storage.path_for(contract.storage_key)
        try:
            result = extract_isolated(
                contract.document_format,
                path,
                max_pdf_pages=self.settings.max_pdf_pages,
                timeout_seconds=self.settings.extraction_timeout_seconds,
                memory_mb=self.settings.extraction_memory_limit_mb,
            )
        except ExtractionError as exc:
            contract.extraction_status = ExtractionStatus.FAILED
            contract.extraction_error = str(exc)
            contract.page_count = None
            contract.character_count = None
            self.contracts.replace_pages(contract, [])
            logger.warning(
                "extraction_failed", extra={"contract_id": str(contract.id), "error_type": type(exc.__cause__ or exc).__name__}
            )
            return

        self.contracts.replace_pages(
            contract,
            [
                ContractPage(
                    contract_id=contract.id,
                    page_number=page.page_number,
                    text=page.text,
                    character_count=len(page.text),
                )
                for page in result.pages
            ],
        )
        contract.has_native_pages = result.has_native_pages
        contract.page_count = len(result.pages)
        contract.character_count = result.character_count
        contract.extracted_at = datetime.now(UTC)
        if result.has_meaningful_text:
            contract.extraction_status = ExtractionStatus.COMPLETED
            contract.extraction_error = None
        else:
            contract.extraction_status = ExtractionStatus.NO_TEXT
            contract.extraction_error = (
                "No selectable text was found. The document may be scanned; OCR is not supported yet."
            )

    def _delete_file_quietly(self, key: str) -> None:
        try:
            self.storage.delete(key)
        except Exception:
            logger.exception("stored_file_delete_failed", extra={"storage_key": key})


def _clean_title(title: str | None) -> str | None:
    if title is None:
        return None
    cleaned = " ".join(title.split())[:300]
    return cleaned or None
