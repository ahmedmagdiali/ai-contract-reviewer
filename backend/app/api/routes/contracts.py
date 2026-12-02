import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Path, Query, Response, UploadFile, status
from fastapi.responses import FileResponse

from app.dependencies.services import ContractServiceDep, CurrentUser
from app.schemas.contract import ContractList, ContractPageRead, ContractRead, ContractStats

router = APIRouter(prefix="/contracts", tags=["contracts"])

# Documents are private: browsers and proxies must not keep shared copies.
_PRIVATE_CACHE = {"Cache-Control": "private, no-store"}


@router.get("", response_model=ContractList)
def list_contracts(
    user: CurrentUser,
    contracts: ContractServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = contracts.list_for_owner(user, limit=limit, offset=offset)
    return ContractList(items=items, total=total, limit=limit, offset=offset)


@router.get("/stats", response_model=ContractStats)
def contract_stats(user: CurrentUser, contracts: ContractServiceDep):
    return contracts.stats(user)


@router.post("", response_model=ContractRead, status_code=status.HTTP_201_CREATED)
def upload_contract(
    user: CurrentUser,
    contracts: ContractServiceDep,
    file: Annotated[UploadFile, File(description="PDF or DOCX contract")],
    title: Annotated[str | None, Form(max_length=300)] = None,
):
    return contracts.upload(user, stream=file.file, filename=file.filename, title=title)


@router.get("/{contract_id}", response_model=ContractRead)
def get_contract(contract_id: uuid.UUID, user: CurrentUser, contracts: ContractServiceDep):
    return contracts.detail(user, contract_id)


@router.delete("/{contract_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contract(contract_id: uuid.UUID, user: CurrentUser, contracts: ContractServiceDep) -> None:
    contracts.delete(user, contract_id)


@router.post("/{contract_id}/extract", response_model=ContractRead)
def reextract_contract(contract_id: uuid.UUID, user: CurrentUser, contracts: ContractServiceDep):
    return contracts.reextract(user, contract_id)


@router.get("/{contract_id}/pages", response_model=list[ContractPageRead])
def list_pages(contract_id: uuid.UUID, user: CurrentUser, contracts: ContractServiceDep):
    return contracts.get_pages(user, contract_id)


@router.get(
    "/{contract_id}/pages/{page_number}/image",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
def page_image(
    contract_id: uuid.UUID,
    page_number: Annotated[int, Path(ge=1, le=10_000)],
    user: CurrentUser,
    contracts: ContractServiceDep,
) -> Response:
    png = contracts.render_page(user, contract_id, page_number)
    return Response(content=png, media_type="image/png", headers=_PRIVATE_CACHE)


@router.get("/{contract_id}/file", response_class=FileResponse)
def download_file(contract_id: uuid.UUID, user: CurrentUser, contracts: ContractServiceDep) -> FileResponse:
    contract, path = contracts.file_path(user, contract_id)
    # RFC 5987 encoding keeps non-ASCII (e.g. Arabic) filenames intact.
    disposition = f"attachment; filename*=UTF-8''{quote(contract.original_filename)}"
    return FileResponse(
        path,
        media_type=contract.content_type,
        headers={"Content-Disposition": disposition, **_PRIVATE_CACHE},
    )
