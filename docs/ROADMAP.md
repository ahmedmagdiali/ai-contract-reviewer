# Roadmap

Each phase ends with working, tested features. Nothing is shown in the UI before it works.

## Phase 1 — Foundation ✅

- FastAPI backend (settings, JSON logging, error handling, middleware), Alembic migrations
- PostgreSQL models: users, sessions, contracts, contract pages
- Passwordless authentication with emailed one-time codes (SMTP), registration as email
  verification, server-side sessions, CSRF, per-address and per-IP limits
- Contract upload with content-based validation, size/page/zip-bomb limits, secure storage
- PDF and DOCX text extraction per page; scanned-PDF detection; retry extraction
- Contracts list, stats, details, original file download, PDF page rendering, deletion
- Next.js frontend: landing, login, register, dashboard, contracts list, upload (with
  progress), contract details with document viewer; Arabic/English with RTL
- Docker images, Compose stack with Caddy, backup/restore scripts, documentation

## Phase 2 — AI engine and analyses ✅

Delivered together with the Phase 3 modules:


- `services/ai`: `AIProvider` protocol, OpenAI implementation, fake provider for tests,
  provider settings (`AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY`, `AI_BASE_URL`)
- `analysis_runs` + `analysis_findings` tables (versioned by module and prompt version)
- Background worker container that claims jobs from PostgreSQL (`FOR UPDATE SKIP LOCKED`)
- Explicit consent dialog naming the provider before any contract is sent
- Modules: **Contract Summary**, **Risk Detection**, with grounding verification
- Analysis results page: findings grouped by risk level, each linking to `?page=N`

## Phase 3 — Analysis modules ✅ (highlighting still open)

- Clause Extraction, Obligations, Payment Terms & Penalties, Important Dates & Renewal,
  Missing Clauses (with contract-type checklists)
- Dedicated sections in the results view for obligations, dates and financial commitments
- Highlighting cited text on the rendered page (PyMuPDF `search_for` → bounding boxes)
- History of analyses per contract

## Phase 4 — Ask Your Contract ✅

- Chat per contract with explicit consent, pinned to the consented provider/model
- Answers with verbatim citations verified against the extracted pages; "not stated" and
  "uncertain" statuses; unsupported answers labelled
- Relevant-page selection for long contracts, bounded history, idempotent sends, rate limits
- Security requirements and their tests: see SECURITY.md ("Contract chat")
- Optimisation (Nov 2026): streamed answers with Stop, greetings without an AI call, configurable
  chat model and reasoning effort, usage and cost per message, analysis-guided coverage for long
  contracts. See [CHAT_MODEL_EVALUATION.md](CHAT_MODEL_EVALUATION.md)

**Chat follow-ups** (measured need, not yet built):
- Long-contract reviews read page openings where no analysis exists. Retrieve whole clauses
  instead (paragraph-level selection), or offer to run an analysis first
- gpt-6-luna misses the auto-renewal notice in Arabic long-contract reviews. Track it with the
  evaluation set and re-check when models change
- Optional `prompt_cache_key` per contract (OpenAI) to cache the first message of a chat
- A usage view for operators (the data is in `chat_messages`; see DEPLOYMENT.md)

## Phase 5 — Hardening and growth

- OCR for scanned PDFs (Tesseract, Arabic + English), optional
- Durable email delivery (retry through the job table) and delivery monitoring
- Optional passkeys (WebAuthn) as a second sign-in method
- Account deletion and data export
- Audit log of AI submissions; per-user rate limits for analysis
- Optional S3-compatible storage backend (the `DocumentStorage` protocol already exists)
- E2E tests (Playwright) in CI
