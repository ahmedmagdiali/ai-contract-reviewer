import io
import zipfile

import pymupdf

from app.core.config import Settings, get_settings
from tests import documents
from tests.conftest import csrf_headers, register, upload


def test_upload_pdf_extracts_text_per_page(authed_client, sample_pdf, storage_dir):
    response = upload(authed_client, "Supply Agreement.pdf", sample_pdf)
    assert response.status_code == 201, response.text
    contract = response.json()
    assert contract["title"] == "Supply Agreement"
    assert contract["document_format"] == "pdf"
    assert contract["extraction_status"] == "completed"
    assert contract["page_count"] == 2
    assert contract["has_native_pages"] is True
    assert "storage_key" not in contract

    pages = authed_client.get(f"/api/contracts/{contract['id']}/pages").json()
    assert [p["page_number"] for p in pages] == [1, 2]
    assert "Supplier shall deliver" in pages[0]["text"]
    assert "Payment within 30 days" in pages[1]["text"]

    # Stored under a generated key, not the user's filename.
    stored = [p for p in storage_dir.rglob("*") if p.is_file()]
    assert len(stored) == 1
    assert "Supply" not in stored[0].name


def test_upload_docx_preserves_order_tables_and_arabic(authed_client, sample_docx):
    response = upload(authed_client, "agreement.docx", sample_docx, title="  Services   Agreement ")
    assert response.status_code == 201, response.text
    contract = response.json()
    assert contract["title"] == "Services Agreement"
    assert contract["extraction_status"] == "completed"
    assert contract["has_native_pages"] is False
    assert contract["page_count"] == 1

    text = authed_client.get(f"/api/contracts/{contract['id']}/pages").json()[0]["text"]
    assert "يلتزم الطرف الثاني" in text
    assert "Fee | USD 5,000" in text
    assert text.index("Annex A") < text.index("Fee") < text.index("renews automatically")


def test_scanned_pdf_is_marked_no_text(authed_client):
    response = upload(authed_client, "scan.pdf", documents.make_image_only_pdf())
    assert response.status_code == 201
    assert response.json()["extraction_status"] == "no_text"
    assert "OCR" in response.json()["extraction_error"]


def test_encrypted_pdf_is_stored_with_failed_extraction(authed_client):
    response = upload(authed_client, "locked.pdf", documents.make_encrypted_pdf())
    assert response.status_code == 201
    body = response.json()
    assert body["extraction_status"] == "failed"
    assert "Password-protected" in body["extraction_error"]


def test_rejects_unsupported_extension(authed_client):
    response = upload(authed_client, "notes.txt", b"plain text")
    assert response.status_code == 415


def test_rejects_content_that_does_not_match_extension(authed_client, sample_docx):
    response = upload(authed_client, "fake.pdf", sample_docx)
    assert response.status_code == 415
    assert "does not match" in response.json()["error"]["message"]


def test_rejects_disguised_executable(authed_client):
    response = upload(authed_client, "invoice.pdf", b"MZ\x90\x00" + b"\x00" * 100)
    assert response.status_code == 415


def test_rejects_zip_that_is_not_a_word_document(authed_client):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("hello.txt", "hi")
    response = upload(authed_client, "contract.docx", buffer.getvalue())
    assert response.status_code == 415


def test_rejects_empty_file(authed_client):
    response = upload(authed_client, "empty.pdf", b"")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_file"


def test_rejects_file_over_size_limit(app, authed_client, storage_dir):
    app.dependency_overrides[get_settings] = lambda: Settings(max_upload_size_mb=1)
    oversized = b"%PDF-1.7\n" + b"0" * (1024 * 1024 + 1)
    response = upload(authed_client, "big.pdf", oversized)
    assert response.status_code == 413
    assert not [p for p in storage_dir.rglob("*") if p.is_file()]


def test_rejects_docx_that_expands_beyond_limit(app, authed_client, sample_docx):
    app.dependency_overrides[get_settings] = lambda: Settings(max_docx_uncompressed_mb=0)
    response = upload(authed_client, "bomb.docx", sample_docx)
    assert response.status_code == 415
    assert "unsafe size" in response.json()["error"]["message"]


def test_pdf_over_page_limit_fails_extraction(app, authed_client):
    app.dependency_overrides[get_settings] = lambda: Settings(max_pdf_pages=1)
    response = upload(authed_client, "long.pdf", documents.make_pdf(["one", "two"]))
    assert response.status_code == 201
    assert response.json()["extraction_status"] == "failed"


def test_path_traversal_filename_is_sanitised(authed_client, sample_pdf):
    response = upload(authed_client, "../../etc/passwd.pdf", sample_pdf)
    assert response.status_code == 201
    assert response.json()["original_filename"] == "passwd.pdf"


def test_upload_requires_authentication(client, sample_pdf):
    response = client.post("/api/contracts", files={"file": ("a.pdf", sample_pdf, "application/pdf")})
    assert response.status_code == 401


def test_list_and_stats_are_scoped_to_owner(client, sample_pdf):
    register(client, email="alice@example.com")
    upload(client, "a1.pdf", sample_pdf)
    upload(client, "a2.pdf", documents.make_image_only_pdf())

    client.cookies.clear()
    register(client, email="bob@example.com")
    upload(client, "b1.pdf", sample_pdf)

    listing = client.get("/api/contracts").json()
    assert listing["total"] == 1
    assert [c["original_filename"] for c in listing["items"]] == ["b1.pdf"]
    assert client.get("/api/contracts/stats").json() == {
        "total": 1, "completed": 1, "pending": 0, "no_text": 0, "failed": 0
    }


def test_list_pagination_newest_first(authed_client, sample_pdf):
    for name in ("first.pdf", "second.pdf", "third.pdf"):
        upload(authed_client, name, sample_pdf)
    page = authed_client.get("/api/contracts", params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 3
    assert [c["original_filename"] for c in page["items"]] == ["third.pdf", "second.pdf"]


def test_other_users_cannot_access_contract(client, sample_pdf):
    register(client, email="owner2@example.com")
    contract_id = upload(client, "secret.pdf", sample_pdf).json()["id"]

    client.cookies.clear()
    register(client, email="intruder@example.com")
    headers = csrf_headers(client)
    for method, path in [
        ("get", f"/api/contracts/{contract_id}"),
        ("get", f"/api/contracts/{contract_id}/pages"),
        ("get", f"/api/contracts/{contract_id}/file"),
        ("get", f"/api/contracts/{contract_id}/pages/1/image"),
        ("post", f"/api/contracts/{contract_id}/extract"),
        ("delete", f"/api/contracts/{contract_id}"),
    ]:
        response = getattr(client, method)(path, headers=headers)
        # 404 rather than 403, so contract ids cannot be probed.
        assert response.status_code == 404, (method, path, response.status_code)


def test_download_original_file(authed_client, sample_pdf):
    contract_id = upload(authed_client, "عقد توريد.pdf", sample_pdf).json()["id"]
    response = authed_client.get(f"/api/contracts/{contract_id}/file")
    assert response.status_code == 200
    assert response.content == sample_pdf
    assert response.headers["content-type"] == "application/pdf"
    assert "filename*=UTF-8''" in response.headers["content-disposition"]
    assert "no-store" in response.headers["cache-control"]


def test_page_image_renders_png_for_pdf(authed_client, sample_pdf):
    contract_id = upload(authed_client, "a.pdf", sample_pdf).json()["id"]
    response = authed_client.get(f"/api/contracts/{contract_id}/pages/2/image")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")

    missing = authed_client.get(f"/api/contracts/{contract_id}/pages/3/image")
    assert missing.status_code == 404


def test_page_image_unavailable_for_docx(authed_client, sample_docx):
    contract_id = upload(authed_client, "a.docx", sample_docx).json()["id"]
    response = authed_client.get(f"/api/contracts/{contract_id}/pages/1/image")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "preview_unavailable"


def test_reextract_recovers_after_limit_is_raised(app, authed_client):
    app.dependency_overrides[get_settings] = lambda: Settings(max_pdf_pages=1)
    contract_id = upload(authed_client, "long.pdf", documents.make_pdf(["Clause 1: Scope of the services.", "Clause 2: Fees and payment."])).json()["id"]
    app.dependency_overrides.clear()

    response = authed_client.post(f"/api/contracts/{contract_id}/extract", headers=csrf_headers(authed_client))
    assert response.status_code == 200
    assert response.json()["extraction_status"] == "completed"
    assert response.json()["extraction_error"] is None
    assert len(authed_client.get(f"/api/contracts/{contract_id}/pages").json()) == 2


def test_delete_removes_record_pages_and_file(authed_client, sample_pdf, storage_dir):
    contract_id = upload(authed_client, "a.pdf", sample_pdf).json()["id"]
    response = authed_client.delete(f"/api/contracts/{contract_id}", headers=csrf_headers(authed_client))
    assert response.status_code == 204
    assert authed_client.get(f"/api/contracts/{contract_id}").status_code == 404
    assert not [p for p in storage_dir.rglob("*") if p.is_file()]


def test_invalid_contract_id_is_validation_error(authed_client):
    assert authed_client.get("/api/contracts/not-a-uuid").status_code == 422


def test_pdf_fixture_is_valid():
    with pymupdf.open(stream=documents.make_pdf(["x"]), filetype="pdf") as document:
        assert document.page_count == 1
