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
                    │   worker ──────────────────▶ AI provider (only after the user confirms)    │
                    └───────────────────────────────────────────────────────────────────────────┘
```

Users sign in without a password: they enter their email, receive a 6-digit code and enter it
(see [Authentication](#authentication)). The browser sees **one origin**. `/api/*` goes to FastAPI and everything else to Next.js. That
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
    security.py           Session tokens, one-time code generation and keyed hashing
  api/
    router.py             Mounts every route module under /api
    routes/               Thin HTTP handlers: parse input, call a service, return a schema
  dependencies/           FastAPI dependency wiring (services, current user)
  models/                 SQLAlchemy 2.0 ORM models
  schemas/                Pydantic v2 request/response models
  repositories/           Database queries; every contract query is scoped by owner
  services/
    auth.py               Passwordless sign-in/registration with emailed codes, sessions
    contracts.py          Upload pipeline, extraction orchestration, deletion
    rate_limiter.py       In-process per-IP limiter for auth endpoints
    email/                EmailSender protocol, SMTP + console senders, bilingual templates
    storage/              DocumentStorage protocol + local filesystem implementation
    document_processing/  Validation (magic bytes, zip-bomb guard), text extraction, page rendering
    ai/                   Provider abstraction, OpenAI-compatible + fake providers, resolver
    contract_analysis/    Analysis modules, prompting, grounding (+ consistency flags), staleness, engine
    contract_chat/        Chat routing, page selection, analysis map, prompts; segments/paragraphs (candidate, not wired)
    chat.py               Contract chat service (consent pinning, idempotency, streaming, verification)
  worker.py               Background worker for AI analysis jobs
migrations/               Alembic migrations
tests/                    Pytest suite against a real PostgreSQL database
```

**Layering rule.** Routes → services → repositories → models. Routes contain no business
logic. Services own transactions: they call `commit()` explicitly, so a response is never sent
before its data is durable. Repositories never commit.

### Data model (Phase 1)

| Table | Purpose |
| --- | --- |
| `users` | Account: email, name, preferred locale (`en`/`ar`), `email_verified_at`. No passwords |
| `login_codes` | Emailed one-time codes: HMAC of the code (keyed with `SECRET_KEY`, bound to the email), purpose (`login`/`register`), pending registration details, attempts, expiry, consumption |
| `user_sessions` | Server-side sessions. Only a SHA-256 **hash** of the token is stored. Revocable. |
| `contracts` | Metadata for one uploaded document: owner, title, sanitised filename, opaque storage key, format, size, SHA-256, extraction status |
| `contract_pages` | Extracted text, one row per page (1-based), unique on `(contract_id, page_number)` |

Text is stored **per page** from the start. Every later AI finding has to cite where it came
from, and the page is the unit a person can check in the viewer.

### Authentication

1. `POST /api/auth/login/code` (or `/register/code` with a name) stores an HMAC of a fresh
   6-digit code, invalidates older codes for that address, and emails the code from a
   background task. The response is identical whether or not the account exists.
2. `POST /api/auth/verify` locks the newest active code (`SELECT … FOR UPDATE`), compares it in
   constant time and consumes it. A registration code creates the account at this point,
   so every account has a proven email address.
3. A server-side session is issued in an `HttpOnly` cookie, as before.

Limits: one code per address per 60 s, 5 per hour, 10-minute expiry, 5 wrong guesses per code,
plus per-IP request limits. All are configurable.

### Upload and extraction pipeline

1. Stream the upload to a temporary file inside the storage root, computing SHA-256 and
   aborting as soon as it exceeds `MAX_UPLOAD_SIZE_MB`.
2. Detect the format from **content**: `%PDF-` magic bytes, or a ZIP containing
   `word/document.xml`. The extension must agree with the content. DOCX archives whose total
   uncompressed size exceeds the limit are rejected (zip-bomb guard).
3. Move the file atomically to `storage/<2 hex>/<32 hex>.<ext>`. The user's filename is never
   used as a path.
4. Extract text:
   - **PDF** (PyMuPDF): one entry per page, in content-stream order (coordinate sorting was
     removed because it reversed Arabic lines and interleaved columns). Arabic presentation-form
     glyphs are mapped back to letters. On pages containing Arabic, right-to-left lines are
     rebuilt from glyph positions (`rtl.py`): producers store RTL text as visual fragments, which
     otherwise misplaces numbers and Latin names. Encrypted PDFs and PDFs over
     `MAX_PDF_PAGES` fail with a clear reason. PDFs with no text layer are marked `no_text`.
     OCR is not supported yet.
   - **DOCX** (python-docx's safe XML parser): a walk of the document XML in reading order,
     including content controls, tracked insertions (not deletions), nested tables, text boxes,
     headers/footers and footnotes. Word files have no fixed
     pagination, so the text is stored as a single page with `has_native_pages = false`. We
     don't invent page numbers.
5. Save the contract and its pages in one transaction. If anything fails, the stored file is
   deleted.

If extraction fails, the upload still succeeds: the contract is kept with
`extraction_status = failed` and a safe, content-free reason, and the user can retry it.
Extraction runs during the upload request, but in a separate short-lived process with a
timeout and memory limit (`services/document_processing/isolation.py`), so a malicious file
can't hang or crash the API. At the 20 MB / 500-page limits this takes seconds. AI analysis
never runs inside requests; see [AI analysis](#ai-analysis).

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

## AI analysis

```
services/ai/
  provider.py          AIProvider protocol, ProviderConfig, AIProviderError (user-safe messages)
  openai_provider.py   OpenAI + any OpenAI-compatible server (strict JSON schema, JSON-mode fallback)
  fake_provider.py     Deterministic output built from the contract text (dev/tests only)
  resolver.py          Picks provider/model/key per account (system, own OpenAI key, custom endpoint)
  endpoint_safety.py   SSRF guard for user-supplied endpoint URLs
services/contract_analysis/
  modules.py           The 7 modules: summary, clauses, risks, obligations, payments, dates, missing_clauses
  prompting.py         Shared rules + contract text with [[Page N]] markers
  grounding.py         Verifies every quote against the extracted pages
  engine.py            Runs the modules for a run (parallel provider calls, results stored per module)
schemas/analysis_outputs.py  Pydantic schema per module (strict-mode compatible)
worker.py              `python -m app.worker`: claims queued runs with FOR UPDATE SKIP LOCKED
```

Flow:
1. The contract page shows **Analyze with AI**. The dialog shows the exact provider and model
   (`GET /api/ai/provider`). Confirming sends `POST /api/contracts/{id}/analyses {consent: true}`.
2. The API checks ownership, extracted text, length, one active run per contract and the daily
   per-user limit, then stores a `queued` run with a snapshot of the destination (never the key).
3. The worker claims the run and resolves the owner's provider again, so custom URLs are
   re-checked against SSRF. If the destination no longer matches the consent snapshot (mode,
   label with host and port, model), the run fails before any AI call. It then calls the 7
   modules in parallel threads. Each output is validated by its Pydantic schema, then
   **grounded** (`grounding.py`): every `source_text` must occur (after normalising whitespace,
   punctuation and Arabic diacritics) on a page.
   - A found quote gets `source_verified: true` and a page number, corrected if the model cited
     the wrong page. This proves the quote exists, not that the finding is right.
   - A quote that isn't found is kept but flagged, and loses its page number.
   - Quotes joined with "…" must come from one clause.
   - Numbers in factual fields must be in the contract (`unverified_fields`) and in the item's own
     quote (`not_in_quote_fields`).
   - `consistency.py` adds `review_flags` for narrow claim/quote contradictions.
4. Results are stored per module (JSONB) with token counts and timings. A run is `completed`,
   `partial` (some modules failed) or `failed`. Runs stuck in `running` are failed after a
   timeout.
5. The results page polls until the run is done. It groups risks by level and shows extracted facts
   ("What the contract says") apart from interpretation ("AI interpretation",
   "Suggested action"). Each found quote shows "Quote found on page N", linking to
   `/contracts/{id}?page=N`. Items with any warning carry "Needs review". A run made from an
   earlier extraction of the text is marked stale (`staleness.py`), and pages without readable text
   are listed.

**Per-account providers.** `user_ai_settings` stores the mode (`system` | `openai` | `custom`),
model, base URL, and API key encrypted with Fernet (key derived from `SECRET_KEY` via HKDF).
The API never returns a key, only its last 4 characters. Custom endpoints must be public
addresses unless `AI_ALLOW_PRIVATE_ENDPOINTS=true`, which suits a trusted self-hosted install
that uses a local Ollama.

**Context size.** The whole contract is sent with page markers, up to `AI_MAX_INPUT_CHARS`.
Longer contracts are refused with a clear message. Analysis has no chunking or retrieval; only chat
narrows long contracts to relevant pages (see Contract chat).

## Contract chat

`POST /api/contracts/{id}/conversations` (with consent) creates a chat pinned to the account's
provider and the chat model (`AI_CHAT_MODEL`, default `AI_MODEL`). Each message
(`services/chat.py`) runs in three steps:

```
POST …/messages/stream (or …/messages for one JSON response)
 │ auth, CSRF (middleware)
 ▼
prepare_message: one transaction, conversation row locked
 │ ownership (owner + contract + conversation) · idempotency (client_message_id)
 │ limits · provider unchanged since consent
 │ route(question) ─ "social" ──► fixed reply stored, no AI call, nothing sent ──► done
 │                ─ "standard" / "review"
 │ context: pages (whole, or priority + coverage/ranking), last 12 turns, prompt
 │ store question + pending reply
 ▼
generate_reply: no transaction held, single attempt, SDK retries off
 │ provider.stream(...) ─ AnswerDelta ──► SSE "delta" (text only, unverified)
 │                      ─ Generation (tokens, cached, reasoning)
 │ disconnect / Stop ──► provider connection closed, reply stored as stopped
 ▼
verify and store: ground_output (quotes, pages, numbers) · evidence label · usage + cost
 ▼
SSE "done": the stored reply, exactly as GET /conversations/{id} returns it
```

**Routing** (`contract_chat/routing.py`) is deliberately narrow:
- *social*: the whole message is a greeting, "how are you" or thanks (exact phrases, Arabic and
  English). Answered from a fixed list in the message's language; "ok", "yes" and greetings with
  a question still go to the model.
- *review*: a whole-contract review, summary or risk overview. More reasoning
  (`AI_CHAT_REASONING_EFFORT_COMPLEX`) and page selection that covers the whole document.
- *standard*: everything else. General questions, drafting and follow-ups keep the contract and
  history, because they often relate to it ("is there one in my contract?"). With prompt caching,
  the contract costs about $0.0001 per message after the first (measured, see the evaluation).

The model declares each reply's kind (`conversational`, `general`, `contract`, `mixed`):
- Greetings, general knowledge and drafting need no citation; general replies are labelled.
- Contract and mixed replies are labelled supported, unsupported, not stated or uncertain.
- Their numbers are compared with the contract and the user's messages.

**Streaming.** The provider streams strict-schema JSON. The `answer` field comes first, so its
text is read from the partial JSON (`openai_provider.stream`) and forwarded as `delta` events.
Citations are never streamed: they are verified after generation and appear only in `done`. The UI
shows streamed text as "writing", with no evidence badge or sources. Providers without streaming
(or `AI_CHAT_STREAMING=false`) produce one `delta` with the whole answer.

**Provider options** (`GenerationOptions`): reasoning effort and an output ceiling, sent to the
OpenAI API only. A value a model refuses (400 naming the parameter, which is not billed) is
replaced by its equivalent (`minimal`↔`none`) or dropped, and remembered per model for the
process. Compatible endpoints get exactly the request they got before.

**Context:**
- **Contract text:** sent whole up to 60,000 characters. Over that:
  1. *Priority pages*, sent in full: the pages cited by the previous answer (follow-ups) and, for
     reviews, the pages cited by the latest completed analysis (`contract_chat/analysis_map.py`).
     These are verified citations only, ordered by severity; the analysis is ignored if the
     contract was re-extracted after it ran. The analysis only chooses pages: the text sent is
     the original page text, and the chat's own quotes are verified again.
  2. *Broad questions*: whole-contract reviews cover every legal concept, and focused reviews
     ("مخاطر الدفع") the concepts asked about. Each gets the strongest page for each concept
     (renewal, termination, payment, liability…).
  3. Then the pages that best match the question: Arabic-aware term matching (prefix stemming,
     Arabic-Indic digits) and concept wordings (formal, Gulf, English). Then the remaining pages in
     order.
  Whole pages only. No index or cache, nothing to purge. The note in the prompt lists the pages
  sent and forbids concluding that a clause is absent. Measured in
  `scripts/chat-eval/LONG_ARABIC_RELIABILITY_REPORT.md`: 99% of needed clauses in context without
  an analysis (previously 67%).
- **History:** the last 12 completed turns (≤ 12,000 characters), with the pages each answer
  cited, so follow-ups like "what if that happens after two months?" resolve.
- **Prompt:** the system message is constant (`contract_chat/prompting.py`); everything else is
  labelled data, followed by the reply language detected from the question's script.

Chat runs in the API (not the worker): it is interactive and single-call, and idempotency keys
make client retries safe. Usage per answer (route, model, effort, tokens, time to first text,
total time, estimated cost) is stored on the message, and prices come from
`services/ai/pricing.py` and `AI_MODEL_PRICES`.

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
| DB-backed job table instead of Celery/Redis | One less service to run and back up; SKIP LOCKED allows several workers | Very high job throughput |
| One structured call per module | Modules stay independent, testable and individually retryable; partial results survive one failure | Token cost matters more than isolation (merge modules) |
| Chat in the API with idempotency keys, streamed over SSE (not the job queue) | One call per message, interactive; first text in ~2–4 s; retries return the stored result, so no duplicate charges | Answers regularly exceed the request timeout |
| Deterministic replies only for exact greetings/thanks; no general-question classifier | A misrouted question loses the contract or the conversation; with prompt caching the contract costs ~$0.0001 per message | Measured misrouting is rare and context costs dominate |
| Server-side quote verification | "Never invent clauses" is enforced, not just prompted | — |
| OpenAI Chat Completions API for every provider | The widest compatibility (OpenAI, Ollama, LM Studio, vLLM, OpenRouter); strict schema with JSON-mode fallback | A provider needs features only its native API has |
| Passwordless sign-in with emailed 6-digit codes | No passwords to store, reuse or reset; registration doubles as email verification | Users need offline/2FA options (passkeys) |
| Email sent in a background task | Constant response time, so the endpoints don't reveal which addresses have accounts; slow SMTP never blocks a request | Delivery must be retried durably (move to the job table) |
| Per-address code limits in PostgreSQL, per-IP limits in process | Address limits must hold across restarts; IP limits are a cheap first line | Running more than one API process |
| Custom i18n (two typed dictionaries) instead of an i18n library | Two locales, no ICU needs yet, zero dependency; types guarantee key parity | Pluralisation/ICU messages or more locales |
| Caddy | Automatic HTTPS certificates with a 30-line config | — |
| PNG page rendering on the server instead of PDF.js | No large client bundle; same code path will draw highlight boxes later | Text selection inside the page image is needed |
