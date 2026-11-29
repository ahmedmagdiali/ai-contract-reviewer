from fastapi import APIRouter
from pydantic import BaseModel

from app.dependencies.services import AppSettings

router = APIRouter(tags=["config"])


class PublicConfig(BaseModel):
    max_upload_size_mb: int
    supported_formats: list[str]


@router.get("/config", response_model=PublicConfig)
def public_config(settings: AppSettings) -> PublicConfig:
    """Non-secret settings the frontend needs (limits shown to users before they upload)."""
    return PublicConfig(max_upload_size_mb=settings.max_upload_size_mb, supported_formats=["pdf", "docx"])
