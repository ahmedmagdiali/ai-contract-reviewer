# Technical Report — AI Contract Reviewer

*Status as of 29 November 2026, commit `fa1e9dd`. This report covers the whole project to date.
Detailed evidence for every security and reliability finding is in [AUDIT.md](AUDIT.md).*

> **Status note (2 December 2026).** This report is kept as written on 29 November. Since then:
> - **Tests and migrations:** the backend suite has 345 passing tests (+9 live-AI tests skipped,
>   1 expected failure documenting a known limit), and there are 5 migrations.
> - **Chat:** chat, its Arabic long-contract evaluation (FINAL_ARABIC_MODEL_EVALUATION.md) and the
>   Phase 5A reliability changes (PHASE_5A_IMPLEMENTATION_REPORT.md) were added.
> - **Analysis cost:** the section 6 prompt-caching suggestion is still not implemented (P5-10).
> - **"Verified":** where this report says a quote was "verified", read "found in the document".
>   It never meant the finding was correct.

## 1. Summary

AI Contract Reviewer is a self-hostable, open-source web application. A user uploads a PDF or
Word contract and gets an AI review: a summary, risky terms rated by severity, obligations,
payments and penalties, important dates, key clauses, and missing clauses. Every finding is
linked to the page it came from, and every quote is checked against the document. The
interface is in Arabic and English, with full right-to-left support.

| Stage | Commit | Delivered |
| --- | --- | --- |
| 1. Foundation | `abc1662` | FastAPI backend + Next.js frontend, PostgreSQL schema and migrations, accounts, secure upload, per-page PDF/DOCX text extraction, dashboard, document viewer, Docker/Caddy deployment, backup/restore, CI, documentation |
| 2. Sign-in and AI | `cdedf21` | Passwordless sign-in with emailed codes; 7 AI analysis modules; background worker; quote verification; results page; per-account AI provider choice |
| 3. Audit | `80e7ae7` | Production-readiness audit: 1 Critical and 12 High issues fixed, plus Medium/Low hardening |
| 4. Arabic PDFs | `fa1e9dd` | Arabic PDF lines rebuilt from glyph positions; the last open High finding closed |
| 5. Contract chat | (this change) | Ask questions about a contract; answers with verified, page-linked quotes; built to the section 10 security requirements |

| Measure | Value |
| --- | --- |
| Backend code | about 4,400 lines of Python in 64 files |
| Backend tests | **196 tests (all passing)** |
| Frontend code | about 4,400 lines of TypeScript in 55 files (excluding generated UI primitives) |
| Database migrations | 4 |

## 2. Architecture

```
Browser ──HTTPS──▶ Caddy ──/api/*──▶ FastAPI (API) ──▶ PostgreSQL
                     │                  │   └──▶ child process: PDF/DOCX parsing (time/memory limits)
                     └──/*──▶ Next.js   └──▶ /data/storage (uploaded files)

                 Worker (python -m app.worker) ──▶ PostgreSQL (job queue)
                                              └──▶ AI provider (OpenAI / user's own key / user's own model)
```

- **Modular monolith:** one API, one worker (same codebase), one frontend, one database. No
  Redis, Celery or vector database.
- **One origin:** Caddy sends `/api` to FastAPI and everything else to Next.js. The session lives
  in an `HttpOnly` cookie, so there are no tokens in JavaScript and no CORS.
- **Job queue in PostgreSQL:** analysis jobs are rows claimed with `FOR UPDATE SKIP LOCKED`, so
  they survive restarts.
- **Isolated document parsing:** untrusted files are parsed in a short-lived child process, so a
  malicious file can't hang or crash the API.

**Stack:**
- **Backend:** Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.1, Alembic, psycopg 3, PyMuPDF,
  python-docx, OpenAI SDK, cryptography.
- **Frontend:** Next.js 16, React 19, TypeScript, Tailwind 4, shadcn/ui, TanStack Query,
  React Hook Form, Zod.
- **Infrastructure:** Docker Compose, Caddy (automatic HTTPS), PostgreSQL 17.

**Database:**

| Table | Purpose |
| --- | --- |
| `users` | Email, name, language, verified-at (no passwords) |
| `user_sessions` | Server-side sessions; only the token's hash is stored |
| `login_codes` | One-time email codes (keyed hash), attempts, expiry |
| `contracts` / `contract_pages` | File metadata; extracted text per page |
| `user_ai_settings` | Each account's AI provider; API keys encrypted |
| `analysis_runs` / `analysis_results` | One analysis per row (also the job queue); results per module, token usage |

## 3. Features

**Accounts:**
- Sign-in is passwordless: email → 6-digit code → session. Registration creates the account
  only after the code is verified.
- Codes expire after 10 minutes and work once. A new code replaces the old one.
- Guessing is capped at 5 per code and 15 per address per day.
- Responses never reveal whether an email has an account.
- Sign-up can be closed with `ALLOW_REGISTRATION=false`.

**Contracts:**
- **Upload:** PDF or DOCX up to 20 MB, with a progress bar. The type is detected from the file
  content, not the extension.
- **Quotas:** 500 MB storage and 50 uploads per day per account.
- **Text extraction, per page:**
  - **PDF:** reading order follows the file, so multi-column layouts stay correct. Arabic
    right-to-left lines are rebuilt from glyph positions.
  - **Word:** includes tracked insertions, content controls, nested tables, text boxes,
    headers/footers and footnotes.
  - Scanned and password-protected PDFs are detected and explained.
- **Viewer:** extracted text or a rendered image of each page, with page navigation.

**AI analysis:**
- **7 modules:** Summary, Risks, Obligations, Payments, Important dates, Key clauses, Missing clauses.
- **Checking the AI's work:**
  - every quote must exist in the document, or it's flagged and gets no page number;
  - every number in amounts, dates and deadlines must appear in the cited text;
  - findings with no quote are labelled as AI interpretation.
- **Display:** facts ("What the contract says") are shown separately from interpretation and
  suggested actions. Risks are grouped as Critical, High, Medium and Low, with filters. Each
  quote links to its page. Previous analyses are kept as history.
- **Consent:** nothing is sent to an AI provider until the user confirms a dialog naming the
  provider and model.
- **Language:** output follows the user's language. Quotes stay in the contract's language.

**Contract chat:**
- Ask questions about one contract and get answers with verbatim quotes, each verified against
  the document and linked to its page.
- Answers are labelled: supported by the contract, not stated, uncertain, or no verified support.
- Consent names the provider; messages are refused if the provider changes afterwards.
- Answers come in the language of the question.

**AI provider per account:**
- the server's OpenAI key (default, `gpt-5-mini`);
- the user's own OpenAI key, stored encrypted;
- the user's own OpenAI-compatible model (Ollama, LM Studio, vLLM, OpenRouter…), with
  protection against requests to internal network addresses.

## 4. Security

All of these controls are implemented and tested (details in [SECURITY.md](SECURITY.md)):

- **Accounts and access:** server-side sessions in `HttpOnly`/`Secure`/`SameSite` cookies, CSRF
  tokens, and ownership checks on every query (other users' data returns 404).
- **Uploads and parsing:** content-based file validation, a zip-bomb guard, isolated parsing, and
  a memory-safe page renderer.
- **AI and cost:**
  - protection against server-side request forgery, including DNS rebinding and redirects;
  - encrypted user API keys;
  - a server-wide daily cap on AI spend.
- **Transport, logs and config:**
  - HTTPS with HSTS and a Content Security Policy;
  - logs contain no contract text, codes or keys (verified on a full production run);
  - production refuses unsafe configuration (weak secret, insecure cookies, console email, fake AI).

**Audit results** ([AUDIT.md](AUDIT.md)): 29 findings.

| Severity | Found | Fixed | Mitigated | Open |
| --- | --- | --- | --- | --- |
| Critical | 1 | 1 | – | – |
| High | 13 | **13** | – | – |
| Medium | 10 | 4 | 1 | 5 |
| Low | 5 | 1 | – | 4 |

The open Medium items:
- per-IP limits are per process;
- sign-in emails aren't retried;
- scanned pages inside text PDFs are skipped silently;
- page rendering isn't process-isolated;
- someone who knows an address can trigger the sign-in lockout for it.

## 5. Testing and verification

| Check | Result |
| --- | --- |
| Backend tests (pytest, real PostgreSQL) | **196 passed** (including 27 chat security and reliability tests) |
| Migrations (upgrade, downgrade, upgrade, `alembic check`) | Passed |
| Frontend lint, type-check, production build | Passed |
| Production Docker stack over HTTPS | Ran end to end: headers, CSP, secure cookies, IP-spoofing check, backup/restore, worker restart, log leak scan (0 matches in 1,272 lines) |
| SMTP (Hostinger) | Login accepted; real inbox delivery not yet confirmed |

**Real AI analyses (gpt-5-mini) on the production stack:**

| Contract | Parts completed | Time | Quotes verified | Notes |
| --- | --- | --- | --- | --- |
| English agreement | 7/7 | 79 s | 23/23 | Unlimited indemnity correctly flagged critical |
| 30-page contract | 7/7 | 188 s | 162/162 | 0 page-number errors; all 30 penalties found |
| Word file with tracked changes | 7/7 | 63 s | 17/17 | Hidden content recovered |
| Arabic PDF (after the fix) | 7/7 | – | 29/29 | Payments read correctly; earlier false finding gone |

**Arabic PDF extraction**, measured on 9 PDFs from 3 producers (Chrome in 7 fonts, MuPDF,
ReportLab):

| | Before | After |
| --- | --- | --- |
| Lines exactly matching the source | 7/63 | **52/63** |
| Average similarity | 0.67 | **0.998** |
| Lines with all numbers correct | 33/63 | **63/63** |

**Real bugs found by testing and fixed:**
1. The documented production config crashed the API at startup.
2. An 805-byte PDF used about 944 MB of memory to render one page.
3. A NUL character from the AI failed the save, and the crash handler left the job stuck.
4. The production image was missing the HTTP library the SSRF fix depended on.
5. Arabic PDFs produced a false critical finding.
6. Plus earlier issues: a sign-out showed "session expired", the language choice was lost at
   sign-in, and a logging-field crash in the worker.

## 6. Cost per analysis

Each analysis makes **7 model calls**, one per module. gpt-5-mini list prices: $0.25 per 1M
input tokens and $2.00 per 1M output tokens. Output, including the model's hidden reasoning, is
about 95% of the cost.

| Contract | Cost per analysis |
| --- | --- |
| Measured: 3-page contract (26,424 tokens) | **$0.043** |
| Short (2–3 pages) | ≈ $0.05 |
| Medium (10 pages) | ≈ $0.07 |
| Long (40 pages) | ≈ $0.12 |
| Largest allowed (300,000 characters) | ≈ $0.23 |

Arabic contracts use about 30–50% more input tokens.

| Usage | Estimate |
| --- | --- |
| 100 medium analyses per month | ≈ $7 |
| 1,000 medium analyses per month | ≈ $70 |
| **Daily ceiling on your key** (`AI_SYSTEM_MAX_RUNS_PER_DAY=200`) | ≈ $10–25 per day at most |
| **Chat message** (short contract, measured: ~600–700 tokens in, 400–1,300 out) | ≈ $0.001–0.003 |
| Chat message on a long contract (up to 60,000 characters of context) | ≈ $0.005–0.01 |
| Daily ceiling for chat on your key (`CHAT_SYSTEM_MAX_MESSAGES_PER_DAY=1000`) | ≈ $1–10 per day at most |
| Accounts using their own OpenAI key or own model | $0 for you |

**Other running costs:** VPS $6–20/month; HTTPS certificates are free; email is included in
the Hostinger mailbox; off-site backups are usually under $5/month.

**Ways to cut AI cost (not yet implemented):**
1. **Prompt caching:** put the contract before the instructions so the 7 calls share it. This
   could cut input cost by up to 75%.
2. **Lower reasoning effort** for simple modules: 30–50% fewer output tokens, quality to be checked.
3. Merge modules, or let users pick which modules to run.
4. The Batch API (50% cheaper) for non-urgent bulk work.

## 7. Running and deploying

**Local development:**
```bash
docker compose -f docker-compose.dev.yml up -d
cd backend && .venv/bin/uvicorn app.main:app --port 8001 --reload
cd backend && .venv/bin/python -m app.worker
cd frontend && BACKEND_INTERNAL_URL=http://localhost:8001 npm run dev    # http://localhost:3000
```

**Production (VPS):**
```bash
cp .env.example .env   # SITE_ADDRESS, POSTGRES_PASSWORD, SECRET_KEY, SMTP_*, OPENAI_API_KEY,
                       # COOKIE_SECURE=true, ALLOW_REGISTRATION, AI_SYSTEM_MAX_RUNS_PER_DAY
docker compose up -d --build
./scripts/backup.sh
```

Monitor `https://your-domain/api/health` and `https://your-domain/api/health/queue`. Details
are in [DEPLOYMENT.md](DEPLOYMENT.md).

## 8. Readiness and next steps

**Verdict: ready for a closed private beta with invited users. Not yet ready for open public
sign-up.**

Before opening to the public:
1. **Email delivery:** confirm sign-in codes from `dockbox.cloud` reach the inbox (set up
   SPF/DKIM/DMARC). Sign-in depends entirely on email, and failed sends aren't retried.
2. **Arabic PDFs from Word:** test PDFs exported from Microsoft Word, the most common source,
   which wasn't available for testing. Scanned contracts need OCR.
3. **Not yet verified:** a real domain with HTTPS, the GitHub CI run, load testing, a
   dependency vulnerability scan, and an outside penetration test.
4. **Legal and operations:** a privacy policy and terms (contracts are sent to the chosen AI
   provider), a license, a security contact, and automated encrypted off-site backups.

**For the beta:**
- set `ALLOW_REGISTRATION=false`;
- set a spending limit in your OpenAI account;
- rotate the OpenAI key if this session's transcript is shared (a 20-character fragment was
  shown during the audit).

**Next features:**
- Highlighting quotes on the page image, OCR for scanned PDFs, and the cost optimisations in section 6.

## 9. Documentation

| File | Contents |
| --- | --- |
| `README.md` | Overview, quick start |
| `docs/ARCHITECTURE.md` | Design, data flow, technical decisions |
| `docs/AUDIT.md` | Every finding with evidence, fix and test |
| `docs/SECURITY.md` | Security controls and open risks |
| `docs/DEPLOYMENT.md` | VPS setup, configuration, monitoring, backups |
| `docs/API.md` | Endpoints and error codes (live docs at `/api/docs`) |
| `docs/ROADMAP.md` | Phases |
| `CONTRIBUTING.md` | Development guidelines |
