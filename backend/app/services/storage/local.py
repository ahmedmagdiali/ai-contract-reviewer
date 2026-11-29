"""Local filesystem storage for uploaded documents.

Files are stored under server-generated keys, never under user-supplied names, so path
traversal through filenames is impossible by construction. The key is additionally validated
before it is resolved to a path.
"""

import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Protocol

_KEY_PATTERN = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{32}\.(pdf|docx)$")


class StorageError(Exception):
    pass


class DocumentStorage(Protocol):
    """Interface for document storage. Implement it to add S3-compatible storage later."""

    def new_key(self, extension: str) -> str: ...
    def save_from_path(self, key: str, source: Path) -> None: ...
    def path_for(self, key: str) -> Path: ...
    def delete(self, key: str) -> None: ...


class LocalDocumentStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.tmp_dir = self.root / "tmp"
        self.tmp_dir.mkdir(exist_ok=True, mode=0o700)

    def new_key(self, extension: str) -> str:
        name = uuid.uuid4().hex
        return f"{name[:2]}/{name}.{extension}"

    def path_for(self, key: str) -> Path:
        if not _KEY_PATTERN.match(key):
            raise StorageError("Invalid storage key.")
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise StorageError("Invalid storage key.")
        return path

    def save_from_path(self, key: str, source: Path) -> None:
        """Move a fully written temporary file into place. The rename is atomic on one filesystem."""
        destination = self.path_for(key)
        destination.parent.mkdir(exist_ok=True, mode=0o700)
        os.chmod(source, 0o600)
        shutil.move(source, destination)

    def delete(self, key: str) -> None:
        try:
            self.path_for(key).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError("Could not delete stored file.") from exc

    def new_temp_path(self) -> Path:
        """Temporary files live inside the storage root so the final move stays on one filesystem."""
        return self.tmp_dir / f"upload-{uuid.uuid4().hex}"
