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
  provider settings (`AI_SYSTEM_PROVIDER`, `AI_MODEL`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`)
- `analysis_runs` + `analysis_results` tables (results versioned by module)
- Background worker container that claims jobs from PostgreSQL (`FOR UPDATE SKIP LOCKED`)
- Explicit consent dialog naming the provider before any contract is sent
- Modules: **Contract Summary**, **Risk Detection**, with grounding verification
- Analysis results page: findings grouped by risk level, each linking to `?page=N`

## Phase 3 — Analysis modules ✅ (highlighting still open)

- Clause Extraction, Obligations, Payment Terms & Penalties, Important Dates & Renewal,
  Missing Clauses (judged by the model for the contract type; no fixed checklists)
- Dedicated sections in the results view for obligations, dates and financial commitments
- Highlighting cited text on the rendered page (PyMuPDF `search_for` → bounding boxes): **not built**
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
- Long-contract reviews: paragraph-level selection is built and evaluated retrieval-only
  (`contract_chat/paragraphs.py`, not wired in); a model A/B is pending
  (scripts/chat-eval/RAG_CONTEXT_OPTIMIZATION_AUDIT.md)
- gpt-6-luna's 90-day non-renewal omission in broad reviews is mostly fixed by the prompt rule
  that keeps mechanisms apart: 31/31 broad reviews, 6/7 on the legacy contract
  (scripts/chat-eval/FINAL_ARABIC_MODEL_EVALUATION.md). Keep it as a regression gate
- Optional `prompt_cache_key` per contract (OpenAI) to cache the first message of a chat
- A usage view for operators (the data is in `chat_messages`; see DEPLOYMENT.md)

## Phase 5 — Reliability, hardening and growth

Phase 5 is now planned in [PHASE_5_IMPLEMENTATION_PLAN.md](PHASE_5_IMPLEMENTATION_PLAN.md) and
[PRODUCT_EXPANSION_ROADMAP.md](PRODUCT_EXPANSION_ROADMAP.md). Phase 5A (Dec 2026) is done; see
[PHASE_5A_IMPLEMENTATION_REPORT.md](PHASE_5A_IMPLEMENTATION_REPORT.md). It delivered:
- honest evidence labels;
- quote-scoped numeric checks;
- analysis consent pinning;
- stale-analysis and unreadable-page notices;
- limits on re-extraction and page rendering;
- a free analysis regression scorer.

Phase 5B (Dec 2026, free batch) is done; see
[PHASE_5B_IMPLEMENTATION_REPORT.md](PHASE_5B_IMPLEMENTATION_REPORT.md). It delivered:
- consent pinning by endpoint path (fingerprint column);
- analysis usage and cost recording;
- a cross-module check for "missing" clauses that were found;
- the zod update and dependency audits in CI.

The paid evaluations (prompt caching, analysis options, the chat context A/B) are planned but not
approved.

Earlier hardening items still open:

- OCR for scanned PDFs (Tesseract, Arabic + English), optional
- Durable email delivery (retry through the job table) and delivery monitoring
- Optional passkeys (WebAuthn) as a second sign-in method
- Account deletion and data export
- Audit log of AI submissions (per-user analysis limits already exist: `AI_MAX_RUNS_PER_USER_PER_DAY`)
- Optional S3-compatible storage backend (the `DocumentStorage` protocol already exists)
- E2E tests (Playwright) in CI
