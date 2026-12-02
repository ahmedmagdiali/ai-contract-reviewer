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
| 400 | `empty_file`, `preview_unavailable`, `render_failed`, `bad_request` |
| 400 | `consent_required`, `no_text_to_analyze`, `contract_too_long`, `ai_not_configured`, `unsafe_endpoint`, `invalid_ai_settings` |
| 409 | `analysis_in_progress`, `chat_in_progress`, `provider_changed`, `conversation_full`, `conversation_limit` |
| 400 | `invalid_code` (wrong, expired, used, locked or never requested; deliberately not distinguished) |
| 401 | `not_authenticated`, `session_expired` |
| 403 | `csrf_failed`, `registration_closed`, `storage_quota_exceeded` |
| 404 | `not_found`, `page_not_found`, `file_missing` (another user's resources also return 404) |
| 413 | `file_too_large` |
| 415 | `unsupported_file` |
| 422 | `validation_error` (`details` lists field errors without echoing input) |
| 429 | `too_many_requests` (`details.retry_after_seconds`), `analysis_limit`, `ai_daily_budget`, `upload_limit`, `chat_limit`, `server_busy` (re-extraction or page render capacity in use; retry shortly) |

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | Liveness + database check (`503` if the DB is down) |
| GET | `/api/health/queue` | `{status, queued}`; `503` when analyses wait more than 10 min (worker down) |
| GET | `/api/config` | Public limits: `max_upload_size_mb`, `supported_formats` |
| POST | `/api/auth/login/code` | `{email}` → `202`. Emails a 6-digit sign-in code if an account exists (same response either way) |
| POST | `/api/auth/register/code` | `{email, full_name, preferred_locale}` → `202`. Emails a code that creates the account when verified; an existing address gets a sign-in code instead |
| POST | `/api/auth/verify` | `{email, code}` → user, sets session cookies |
| POST | `/api/auth/logout` | Revokes the session, clears cookies |
| GET | `/api/auth/me` | Current user |
| PATCH | `/api/auth/me` | `{preferred_locale: "en" \| "ar"}` |
| GET | `/api/contracts?limit=20&offset=0` | Newest first: `{items, total, limit, offset}` |
| GET | `/api/contracts/stats` | Counts by extraction status |
| POST | `/api/contracts` | `multipart/form-data`: `file` (PDF/DOCX), optional `title` |
| GET | `/api/contracts/{id}` | Contract metadata, plus `pages_without_text` (pages with no readable text, never analysed; `null` in list responses) |
| DELETE | `/api/contracts/{id}` | Deletes the record, extracted text and file |
| POST | `/api/contracts/{id}/extract` | Re-runs text extraction (rate-limited per user; earlier analyses become `stale`) |
| GET | `/api/contracts/{id}/pages` | `[{page_number, text, character_count}]` |
| GET | `/api/contracts/{id}/pages/{n}/image` | PNG render of a PDF page (rate-limited per user) |
| GET | `/api/contracts/{id}/file` | Original file (attachment) |
| GET | `/api/ai/provider` | Where this account's contracts would be sent: `{available, mode, label, model, chat_model, reason}` (`chat_model`: the model a new chat would use) |
| GET | `/api/ai/settings` | Account AI settings (never includes the key; `has_api_key`, `api_key_hint`) |
| PUT | `/api/ai/settings` | `{mode: "system"\|"openai"\|"custom", api_key?, base_url?, model?}`. Omit `api_key` to keep it, `""` to remove it |
| POST | `/api/ai/settings/test` | Sends a tiny prompt (no contract data) to the configured provider |
| POST | `/api/contracts/{id}/analyses` | `{consent: true}` → `202` queued run |
| GET | `/api/contracts/{id}/analyses` | Runs for a contract, newest first, each with `stale` (the text was extracted again after the run read it) |
| GET | `/api/contracts/{id}/conversations` | Chats for a contract |
| POST | `/api/contracts/{id}/conversations` | `{consent: true}` → new chat bound to the current provider/model |
| GET | `/api/contracts/{id}/conversations/{cid}` | Chat with its messages |
| DELETE | `/api/contracts/{id}/conversations/{cid}` | Deletes the chat and its messages |
| POST | `/api/contracts/{id}/conversations/{cid}/messages/stream` | Same body and checks as below, answered as Server-Sent Events: `message` (`{user_message, assistant_message}` with the reply pending), `delta` (`{text}`: unverified answer text as it is generated), `done` (`{assistant_message}`: the stored, verified reply). Refusals (401/403/404/409/429) are ordinary HTTP errors sent before the stream opens. Closing the connection stops generation and stores the reply as failed with `"The answer was stopped before it finished."` |
| POST | `/api/contracts/{id}/conversations/{cid}/messages` | `{content (≤ 2,000 chars), client_message_id}` → `{user_message, assistant_message}`. Assistant `answer`: `{kind, answer_status, evidence, citations[{source_text, page_number, source_verified}], unverified_numbers}`. `source_verified` means the quote was found in the document, not that the answer is correct. Re-sending the same `client_message_id` returns the stored result |
| GET | `/api/analyses/{run_id}` | Run with per-module results (`output` follows `app/schemas/analysis_outputs.py`), `stale`, and `pages_without_text` (`null` when stale or not started). Quoted items carry `source_verified` (quote found; existence only, not correctness), `unverified_fields` (numbers not in the contract), and when present `not_in_quote_fields` (numbers in the contract but not in the item's quote) and `review_flags` (e.g. `unlimited_claim_capped_quote`). A run refused because the provider changed after consent is `failed` with a fixed message |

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
curl -H 'Content-Type: application/json' -d '{"email":"me@example.com"}' http://localhost:3000/api/auth/login/code
# read the 6-digit code from the email (or the API log with EMAIL_BACKEND=console), then:
curl -c jar -b jar -H 'Content-Type: application/json' \
  -d '{"email":"me@example.com","code":"123456"}' http://localhost:3000/api/auth/verify
CSRF=$(awk '/acr_csrf/ {print $7}' jar)
curl -b jar -H "X-CSRF-Token: $CSRF" -F file=@contract.pdf http://localhost:3000/api/contracts
```
