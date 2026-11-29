# Architecture

AI Contract Reviewer is a **modular monolith**: one FastAPI application, one Next.js
application, one PostgreSQL database and one directory of uploaded files, behind a reverse
proxy. There are no queues, caches or vector stores. Each of those is added only when a
measured requirement calls for it (see [Decisions](#key-technical-decisions)).

```
                    ┌──────────────────────── Linux VPS (docker compose) ───────────────────────┐
 Browser ── HTTPS ──▶ Caddy ── /api/* ──▶ backend (FastAPI, uvicorn) ──▶ PostgreSQL             │
                    │   │                      │                                                │
                    │   └──── /*  ──────▶ frontend (Next.js standalone)                          │
                    │                          └──▶ /data/storage (uploaded files, volume)       │
                    │                          └──▶ AI provider (Phase 2, only on user request)  │
                    └───────────────────────────────────────────────────────────────────────────┘
```

The browser sees **one origin**. `/api/*` goes to FastAPI and everything else to Next.js. That
lets the session live in an `HttpOnly`, `SameSite=Lax` cookie, with no CORS and no tokens in
JavaScript. In development, `next dev` proxies `/api` to the API through a rewrite, so the setup
behaves the same way.

## Backend

```
backend/app/
  main.py                 App factory: middleware, routers, exception handlers
  core/                   Cross-cutting concerns
    config.py             Pydantic settings from environment variables
    database.py           Engine, session factory, declarative Base (naming conventions)
    errors.py             Domain errors -> uniform JSON error responses
    logging.py            JSON logs with request id (never document content)
    middleware.py         Request id + access log, security headers, CSRF, body-size guard
    security.py           Argon2 password hashing, session token generation/hashing
  api/
    router.py             Mounts every route module under /api
    routes/               Thin HTTP handlers: parse input, call a service, return a schema
  dependencies/           FastAPI dependency wiring (services, current user)
  models/                 SQLAlchemy 2.0 ORM models
  schemas/                Pydantic v2 request/response models
  repositories/           Database queries; every contract query is scoped by owner
  services/
    auth.py               Registration, login (throttled), sessions
    contracts.py          Upload pipeline, extraction orchestration, deletion
    login_throttle.py     In-process failed-login limiter
    storage/              DocumentStorage protocol + local filesystem implementation
    document_processing/  Validation (magic bytes, zip-bomb guard), text extraction, page rendering
    ai/                   (Phase 2) provider abstraction
    contract_analysis/    (Phase 2+) one module per analysis type
migrations/               Alembic migrations
tests/                    Pytest suite against a real PostgreSQL database
```

**Layering rule.** Routes → services → repositories → models. Routes contain no business
logic. Services own transactions: they call `commit()` explicitly, so a response is never sent
before its data is durable. Repositories never commit.

### Data model (Phase 1)

| Table | Purpose |
| --- | --- |
| `users` | Account, Argon2 password hash, preferred locale (`en`/`ar`) |
| `user_sessions` | Server-side sessions. Only a SHA-256 **hash** of the token is stored. Revocable. |
| `contracts` | Metadata for one uploaded document: owner, title, sanitised filename, opaque storage key, format, size, SHA-256, extraction status |
| `contract_pages` | Extracted text, one row per page (1-based), unique on `(contract_id, page_number)` |

Text is stored **per page** from the start. Every later AI finding has to cite where it came
from, and the page is the unit a person can check in the viewer.

### Upload and extraction pipeline

1. Stream the upload to a temporary file inside the storage root, computing SHA-256 and
   aborting as soon as it exceeds `MAX_UPLOAD_SIZE_MB`.
2. Detect the format from **content**: `%PDF-` magic bytes, or a ZIP containing
   `word/document.xml`. The extension must agree with the content. DOCX archives whose total
   uncompressed size exceeds the limit are rejected (zip-bomb guard).
3. Move the file atomically to `storage/<2 hex>/<32 hex>.<ext>`. The user's filename is never
   used as a path.
4. Extract text:
   - **PDF** (PyMuPDF): one entry per page in reading order. Encrypted PDFs and PDFs over
     `MAX_PDF_PAGES` fail with a clear reason. PDFs with no text layer are marked `no_text`.
     OCR is not supported yet.
   - **DOCX** (python-docx): paragraphs and tables in document order. Word files have no fixed
     pagination, so the text is stored as a single page with `has_native_pages = false`. We
     don't invent page numbers.
5. Save the contract and its pages in one transaction. If anything fails, the stored file is
   deleted.

If extraction fails, the upload still succeeds: the contract is kept with
`extraction_status = failed` and a safe, content-free reason, and the user can retry it.
Extraction runs synchronously in the request (inside FastAPI's thread pool). At a 20 MB /
500 page limit that takes seconds, and it avoids a job system in Phase 1. AI analysis will not
run inside requests; see Phase 2.

### Document viewer

`GET /api/contracts/{id}/pages/{n}/image` renders a PDF page to PNG with PyMuPDF on demand, so
the viewer needs no PDF.js bundle. The current page is kept in the URL (`?page=N`), so a finding
can deep-link to the page it cites.

## Frontend

```
frontend/src/
  app/                     App Router pages
    page.tsx               Landing (server component)
    (auth)/login|register  Public auth pages
    (app)/…                Authenticated pages wrapped in AppShell
      dashboard, contracts, contracts/upload, contracts/[id]
  proxy.ts                 Optimistic redirects based on session-cookie presence (UX only)
  components/ui            shadcn/ui primitives (RTL-aware)
  components/layout        App shell, logo, language switcher, page header
  components/contracts     Table, status badge, upload form, document viewer, delete dialog
  features/authentication  API calls, TanStack Query hooks, Zod schemas, forms
  features/contracts       API calls (incl. XHR upload with progress), hooks
  lib/api-client.ts        fetch wrapper: same-origin cookies, CSRF header, typed ApiError
  lib/i18n                 Dictionaries (en, ar), provider, server locale detection, formatting
  types/api.ts             TypeScript mirror of backend schemas
```

- **Data fetching:** TanStack Query on the client. A `401` from any query or mutation sends the
  user to `/login?expired=1`.
- **Authorization:** `proxy.ts` only redirects based on whether a session cookie exists. The
  backend checks the session on every request. The frontend is never trusted for access
  control.
- **i18n / RTL:** The locale comes from the `acr_locale` cookie (falling back to
  `Accept-Language`). The root layout sets `<html lang dir>` on the server, so there is no
  layout flash. Layout uses logical CSS properties (`ms-*`, `pe-*`, `text-end`). Directional
  icons are swapped in RTL. Contract text is rendered with `dir="auto"` and
  `unicode-bidi: plaintext`, so mixed Arabic/English paragraphs display correctly. Dates use
  the Gregorian calendar with Latin digits in both languages, so contract dates read
  unambiguously.

## AI integration design (Phase 2)

```
services/ai/
  provider.py        AIProvider protocol: generate_structured(messages, schema) -> validated model
  openai_provider.py OpenAI SDK implementation (structured outputs / JSON schema)
  registry.py        Chooses a provider from settings (AI_PROVIDER, AI_MODEL, AI_API_KEY)
  fake_provider.py   Deterministic provider for tests
services/contract_analysis/
  base.py            AnalysisModule protocol: name, version, prompt builder, output schema
  summary.py, clauses.py, risks.py, obligations.py, payments.py, dates.py, missing_clauses.py
  qa.py              Ask Your Contract (retrieval over contract_pages + cited answer)
  grounding.py       Verifies that every quoted clause actually appears in the cited page
```

Rules the engine enforces:

- **Provider-agnostic.** Modules depend on the `AIProvider` protocol, never on an SDK.
- **Validated output.** Each module declares a Pydantic schema. Provider output that fails
  validation is retried once, then marked failed. Raw output is never shown.
- **Grounding.** Every finding has `source_text` and `page_number`. `grounding.py`
  normalises the text and checks that the quote occurs on that page; findings that cannot be
  grounded are flagged `unverified` and never presented as extracted fact.
  - `Finding` fields: `title`, `description`, `risk_level` (low/medium/high/critical),
    `source_text`, `page_number | null`, `explanation`, `suggested_action`,
    `kind` = `extracted` | `interpretation`.
- **Not found means null.** Prompts and schemas require `null` / `"not_found"`, never a guess.
- **Consent.** Nothing is sent to a provider until the user clicks *Analyze* on a specific
  contract, in a dialog that names the provider. Every send is recorded in `analysis_runs`.
- **Background execution without new infrastructure.** `analysis_runs` doubles as a job table.
  A separate `worker` container (same image, `python -m app.worker`) claims rows with
  `SELECT … FOR UPDATE SKIP LOCKED`, so jobs survive restarts without Redis or Celery.
- **Context size.** Contracts that fit the model's context are sent whole, with page markers.
  Q&A over larger contracts uses PostgreSQL full-text search (`tsvector` on `contract_pages`)
  to pick relevant pages. pgvector is considered only if full-text retrieval proves
  insufficient.

## Key technical decisions

| Decision | Why | Revisit when |
| --- | --- | --- |
| Modular monolith | One deployable, simple ops on a single VPS; module boundaries are enforced by package layout | A module needs independent scaling |
| Server-side sessions in an HttpOnly cookie (not JWT in localStorage) | Revocable (logout really logs out), immune to token theft via XSS, no refresh-token complexity | Native mobile clients need bearer tokens |
| Double-submit CSRF token + `SameSite=Lax` | Cookie auth needs CSRF protection; double-submit is stateless | — |
| Sync SQLAlchemy + sync route handlers | Simpler code and tests; FastAPI runs them in a thread pool; the workload is I/O + CPU-bound parsing, not high-concurrency streaming | Profiling shows thread-pool saturation |
| Real PostgreSQL in tests, migrated by Alembic | Tests the actual migrations and SQL; avoids SQLite dialect gaps | — |
| Content-based file detection + opaque storage keys | Extensions and MIME types are attacker-controlled; filenames must never become paths | — |
| Text stored per page; DOCX as one unpaginated page | Citations need pages; inventing DOCX page numbers would be false precision | DOCX→PDF conversion (LibreOffice) is added for page fidelity |
| Synchronous extraction, background AI analysis | Extraction takes seconds and is deterministic; AI calls are slow and rate-limited | — |
| DB-backed job table instead of Celery/Redis | One less service to run and back up | Throughput needs multiple workers on several hosts |
| In-process login throttle | No Redis; adequate for the default single API process | Running more than one API process |
| Custom i18n (two typed dictionaries) instead of an i18n library | Two locales, no ICU needs yet, zero dependency; types guarantee key parity | Pluralisation/ICU messages or more locales |
| Caddy | Automatic HTTPS certificates with a 30-line config | — |
| PNG page rendering on the server instead of PDF.js | No large client bundle; same code path will draw highlight boxes later | Text selection inside the page image is needed |
