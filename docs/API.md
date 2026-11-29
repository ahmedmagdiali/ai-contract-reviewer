# API

Interactive OpenAPI documentation is served by the backend at **`/api/docs`**, and the
schema is at `/api/openapi.json`.

## Conventions

- Base path `/api`, JSON bodies, UTF-8.
- **Authentication:** the session cookie (`acr_session`) set by `register`/`login`.
- **CSRF:** `POST`/`PATCH`/`DELETE` requests that carry a session cookie must send the header
  `X-CSRF-Token` with the value of the `acr_csrf` cookie.
- **Errors** always have this shape:

  ```json
  { "error": { "code": "file_too_large", "message": "Human-readable (English)", "details": null } }
  ```

  Clients should branch on `code`, not on `message`.

| Status | Codes |
| --- | --- |
| 400 | `empty_file`, `preview_unavailable`, `bad_request` |
| 401 | `not_authenticated`, `session_expired`, `invalid_credentials` |
| 403 | `csrf_failed` |
| 404 | `not_found`, `page_not_found`, `file_missing` (another user's resources also return 404) |
| 409 | `email_taken` |
| 413 | `file_too_large` |
| 415 | `unsupported_file` |
| 422 | `validation_error` (`details` lists field errors without echoing input) |
| 429 | `too_many_requests` (`details.retry_after_seconds`) |

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | Liveness + database check (`503` if the DB is down) |
| GET | `/api/config` | Public limits: `max_upload_size_mb`, `supported_formats` |
| POST | `/api/auth/register` | `{email, password, full_name, preferred_locale}` → user, sets cookies |
| POST | `/api/auth/login` | `{email, password}` → user, sets cookies |
| POST | `/api/auth/logout` | Revokes the session, clears cookies |
| GET | `/api/auth/me` | Current user |
| PATCH | `/api/auth/me` | `{preferred_locale: "en" \| "ar"}` |
| GET | `/api/contracts?limit=20&offset=0` | Newest first: `{items, total, limit, offset}` |
| GET | `/api/contracts/stats` | Counts by extraction status |
| POST | `/api/contracts` | `multipart/form-data`: `file` (PDF/DOCX), optional `title` |
| GET | `/api/contracts/{id}` | Contract metadata |
| DELETE | `/api/contracts/{id}` | Deletes the record, extracted text and file |
| POST | `/api/contracts/{id}/extract` | Re-runs text extraction |
| GET | `/api/contracts/{id}/pages` | `[{page_number, text, character_count}]` |
| GET | `/api/contracts/{id}/pages/{n}/image` | PNG render of a PDF page |
| GET | `/api/contracts/{id}/file` | Original file (attachment) |

### Contract object

```json
{
  "id": "2b5c876c-58fd-4fae-8752-2e62295a25e7",
  "title": "Supply Agreement",
  "original_filename": "supply.pdf",
  "document_format": "pdf",
  "file_size_bytes": 182344,
  "extraction_status": "completed",
  "extraction_error": null,
  "page_count": 12,
  "has_native_pages": true,
  "character_count": 41230,
  "extracted_at": "2026-11-29T15:42:13Z",
  "created_at": "2026-11-29T15:42:13Z",
  "updated_at": "2026-11-29T15:42:13Z"
}
```

`extraction_status` is one of: `pending`, `completed`, `no_text` (no text layer, probably a
scanned PDF), `failed` (see `extraction_error`). `has_native_pages` is `false` for DOCX, whose
text is returned as a single page.

### Example (curl)

```bash
curl -c jar -b jar -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","password":"a-long-password"}' http://localhost:3000/api/auth/login
CSRF=$(awk '/acr_csrf/ {print $7}' jar)
curl -b jar -H "X-CSRF-Token: $CSRF" -F file=@contract.pdf http://localhost:3000/api/contracts
```
