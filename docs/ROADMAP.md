# Roadmap

Each phase ends with working, tested features. Nothing is shown in the UI before it works.

## Phase 1 — Foundation ✅

- FastAPI backend (settings, JSON logging, error handling, middleware), Alembic migrations
- PostgreSQL models: users, sessions, contracts, contract pages
- Authentication: register, login, logout, current user; Argon2; server-side sessions; CSRF;
  failed-login throttling
- Contract upload with content-based validation, size/page/zip-bomb limits, secure storage
- PDF and DOCX text extraction per page; scanned-PDF detection; retry extraction
- Contracts list, stats, details, original file download, PDF page rendering, deletion
- Next.js frontend: landing, login, register, dashboard, contracts list, upload (with
  progress), contract details with document viewer; Arabic/English with RTL
- Docker images, Compose stack with Caddy, backup/restore scripts, documentation

## Phase 2 — AI engine and first analyses

- `services/ai`: `AIProvider` protocol, OpenAI implementation, fake provider for tests,
  provider settings (`AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY`, `AI_BASE_URL`)
- `analysis_runs` + `analysis_findings` tables (versioned by module and prompt version)
- Background worker container that claims jobs from PostgreSQL (`FOR UPDATE SKIP LOCKED`)
- Explicit consent dialog naming the provider before any contract is sent
- Modules: **Contract Summary**, **Risk Detection**, with grounding verification
- Analysis results page: findings grouped by risk level, each linking to `?page=N`

## Phase 3 — Remaining extraction modules

- Clause Extraction, Obligations, Payment Terms & Penalties, Important Dates & Renewal,
  Missing Clauses (with contract-type checklists)
- Dedicated sections in the results view for obligations, dates and financial commitments
- Highlighting cited text on the rendered page (PyMuPDF `search_for` → bounding boxes)
- History of analyses per contract

## Phase 4 — Ask Your Contract

- PostgreSQL full-text index over `contract_pages`
- Q&A endpoint returning an answer plus cited page numbers and quotes; "not found in the
  contract" when unsupported
- Conversation history per contract

## Phase 5 — Hardening and growth

- OCR for scanned PDFs (Tesseract, Arabic + English), optional
- Email verification and password reset (requires SMTP settings)
- Account deletion and data export
- Audit log of AI submissions; per-user rate limits for analysis
- Optional S3-compatible storage backend (the `DocumentStorage` protocol already exists)
- E2E tests (Playwright) in CI
