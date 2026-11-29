# Technical Report — AI Contract Reviewer

*Status as of 29 November 2026. A later production-readiness audit fixed 18 issues, mitigated 2, and changed
some behaviour (limits, extraction, verification); see [AUDIT.md](AUDIT.md), which supersedes
the testing and security sections below where they differ.*

## 1. Summary

AI Contract Reviewer is a self-hostable, open-source web application. A user uploads a PDF or
Word contract and the AI analysis returns:

- a summary;
- risky terms, rated by severity;
- obligations;
- payments and penalties;
- key dates and renewal terms;
- the important clauses;
- clauses that are missing.

Every finding is linked to the page it came from. The interface is in Arabic and English, with
full right-to-left support.

Three stages were built in this session:

| Stage | Delivered |
| --- | --- |
| 1. Foundation | Backend + frontend scaffolding, PostgreSQL schema and migrations, accounts, secure upload, PDF/DOCX text extraction per page, dashboard, contract list, document viewer, Docker/Caddy deployment, backup/restore, CI, documentation |
| 2. Email sign-in | Passwords replaced by 6-digit one-time codes sent through your SMTP server (Hostinger). Registration doubles as email verification |
| 3. AI analysis | 7 analysis modules on OpenAI, a background worker, quote verification against the document, results page, explicit consent before sending, and per-account choice of AI provider (system key / own OpenAI key / own OpenAI-compatible model) |

Size: about 3,700 lines of backend Python (62 files), 1,300 lines of backend tests, and 4,300
lines of frontend TypeScript (55 files, excluding generated UI primitives). There are 3
database migrations.

## 2. Architecture

```
Browser ──HTTPS──▶ Caddy ──/api/*──▶ FastAPI (API) ──▶ PostgreSQL
                     │                  │
                     └──/*──▶ Next.js   └──▶ /data/storage (uploaded files)

                 Worker (python -m app.worker) ──▶ PostgreSQL (job queue)
                                              └──▶ AI provider (OpenAI / user's own / local)
```

- **Modular monolith.** One API, one worker process (same codebase), one frontend and one
  database. There is no Redis, Celery or vector database.
- **Single origin.** Caddy routes `/api` to FastAPI and everything else to Next.js. The session
  can therefore be an `HttpOnly` cookie, with no tokens in JavaScript and no CORS.
- **Job queue in PostgreSQL.** Analysis runs are rows that the worker claims with
  `SELECT … FOR UPDATE SKIP LOCKED`. Jobs survive restarts, and several workers can run in parallel.

### Technology

| Layer | Stack |
| --- | --- |
| Backend | Python 3.13, FastAPI 0.165, Pydantic 2.14, SQLAlchemy 2.1, Alembic 1.20, psycopg 3, PyMuPDF 2.2, python-docx 1.2, OpenAI SDK 3.60, cryptography 50 |
| Frontend | Next.js 16.4 (App Router), React 19, TypeScript, Tailwind CSS 4, shadcn/ui (Radix, RTL), TanStack Query 5, React Hook Form 7, Zod 4 |
| Infrastructure | Docker, Docker Compose, Caddy 2.10 (automatic HTTPS), PostgreSQL 17 |

### Backend layout

```
app/api/routes/          HTTP handlers only (auth, contracts, analysis, health, config)
app/services/            Business logic: auth, contracts, analysis, email, rate limiting
app/services/ai/         Provider interface, OpenAI-compatible provider, fake provider, resolver, URL guard
app/services/contract_analysis/  7 modules, prompts, quote verification (grounding), engine
app/services/document_processing/ Validation, text extraction, PDF page rendering
app/repositories/        Database queries (every contract query is filtered by owner)
app/models/ app/schemas/ SQLAlchemy models, Pydantic schemas
app/worker.py            Background analysis worker
```

### Database

| Table | Purpose |
| --- | --- |
| `users` | Email, name, language, `email_verified_at` (no passwords) |
| `user_sessions` | Server-side sessions; only a SHA-256 hash of the token is stored |
| `login_codes` | One-time email codes (HMAC hash), attempts, expiry, pending registration data |
| `contracts` | File metadata, storage key, SHA-256, extraction status |
| `contract_pages` | Extracted text, one row per page |
| `user_ai_settings` | Account's AI provider choice; API key encrypted |
| `analysis_runs` | One analysis = one job: status, provider/model snapshot, consent time |
| `analysis_results` | Output per module (JSONB), token usage, timings, errors |

## 3. Features

### Accounts and sign-in
- Passwordless: email → 6-digit code → session. Registration creates the account only after
  the code is verified.
- Codes expire after 10 minutes and work once. A new code replaces the previous one. One code per
  60 s and 5 per hour are allowed per address, 5 wrong guesses lock a code, and there are
  per-IP limits.
- The response is the same whether or not an account exists, and email is sent after the
  response, so attackers can't discover which emails are registered.
- Emails are bilingual (HTML + text) and sent through SMTP (implicit TLS on port 465 or STARTTLS).

### Contracts
- **Upload:** PDF or DOCX up to 20 MB, with a progress bar. The type is detected from the file
  content, not the extension. There are limits for page count and DOCX "zip bombs".
- **Text extraction:** per page. Scanned PDFs are detected and labelled, password-protected
  PDFs are refused with a clear reason, and extraction can be retried.
- **Viewer:** shows extracted text or a rendered image of the PDF page, with page navigation.
  The page number is part of the link (`?page=N`).
- **Other:** download the original, delete, and a dashboard with statistics.

### AI analysis
- 7 independent modules: **Summary, Risks, Obligations, Payments, Important dates, Key clauses,
  Missing clauses.**
- Structured output: each module has a strict JSON schema, validated with Pydantic.
- **Quote verification.** The server checks every quote the AI cites against the extracted
  text. Matching ignores spacing, punctuation and Arabic diacritics.
  - Verified quotes link to their page, corrected if the model named the wrong page.
  - Quotes that can't be found are shown with a warning and no page number.
- Facts ("What the contract says") are shown separately from interpretation ("AI
  interpretation", "Suggested action"). Anything not stated in the contract is shown as "Not stated".
- **Consent:** before anything is sent, a dialog names the exact provider and model. The
  backend requires `consent: true` and records the destination and time.
- **Results page:**
  - overall risk level, and risk counts by level (Critical / High / Medium / Low) with filters;
  - one section per module;
  - history of previous analyses;
  - the page updates by itself while an analysis is running.
- **Analysis language:** follows the user's language (Arabic or English). Quotes stay in the
  contract's original language.
- **Limits:** one running analysis per contract, 20 analyses per user per day, and contracts
  over 300,000 characters are refused.

### Per-account AI provider
| Mode | Behaviour |
| --- | --- |
| Default | Uses the server's `OPENAI_API_KEY` (your key), model `gpt-5-mini` |
| My OpenAI key | The user's key, encrypted at rest (Fernet), never shown again (only the last 4 characters) |
| My own model | Any OpenAI-compatible endpoint (Ollama, LM Studio, vLLM, OpenRouter, Azure…) with URL + model + optional key |

A **Test connection** button sends a tiny prompt with no contract data. For endpoints entered
by users, private and internal network addresses are blocked unless the operator enables them.
This stops users from making the server call internal services (SSRF).

## 4. Security and privacy

| Area | Control |
| --- | --- |
| Sessions | 256-bit token in an `HttpOnly` + `SameSite=Lax` + `Secure` cookie; only its hash is stored; revoked on logout |
| CSRF | Double-submit token on every state-changing request |
| Access control | All contract and analysis queries are filtered by owner. Other users get **404**, tested on every endpoint |
| Uploads | Content-based type detection, size limit checked while streaming and again at Caddy, zip-bomb guard, server-generated file names, files `0600` |
| Secrets | `.env` only (git-ignored); user API keys encrypted; SMTP and OpenAI keys are never in the repository |
| Logging | JSON logs with ids, status codes and timings only. No contract text, codes, keys or AI output |
| AI | Consent before sending, verification of every quote, contract text treated as data, safe error messages (keys never echoed) |
| Headers | HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` |

Known open items are listed in `docs/SECURITY.md`. They include:
- no Content Security Policy header yet;
- per-IP limits are counted separately in each process;
- DNS rebinding remains a residual risk for custom AI endpoints;
- email delivery is not retried if SMTP fails.

## 5. Testing

| Check | Result |
| --- | --- |
| Backend unit + API tests (pytest, real PostgreSQL) | **117 passed** |
| Migrations: upgrade → downgrade → upgrade, plus `alembic check` | Passed for all 3 revisions |
| Frontend: ESLint, TypeScript, production build | Passed |
| Browser end-to-end (Playwright + Chrome), dev and Docker stack | Passed: registration with code, upload, viewer, Arabic/RTL, delete, logout, analysis with consent, risk filter, page links, settings |
| Production Docker stack | Built and ran; 413 on oversized upload; no contract text in logs; backup + restore round trip verified |
| SMTP | Login to `smtp.hostinger.com:465` accepted (no email sent from these tests) |
| **Live OpenAI** (gpt-5-mini, synthetic 3-page contract) | Connection OK; **7/7 modules succeeded; 32/32 quotes verified**; correctly flagged unlimited indemnity (critical) and unilateral termination (high) |

The OpenAI integration is also tested with the real SDK against mocked HTTP responses. Those
tests cover:
- strict schema requests;
- the fallback to plain JSON mode for servers without schema support;
- turning provider errors (401, 404, 429, 500) into safe messages.

### Bugs found by testing and fixed
1. A deliberate sign-out showed "session expired". Clearing the cache made data refetch and get 401.
2. A language chosen on the sign-in page was overridden by the profile language after sign-in.
3. The worker crashed on a reserved logging field (`module`), leaving the job stuck as
   "running". Fixed, and the worker now marks a crashed job as failed.
4. An unverifiable AI quote kept the page number the model claimed. It now never shows a page.

### Not yet verified
- A full analysis through the website with real OpenAI (the live test called the engine directly).
- Delivery of a sign-in email to a real inbox from automated tests; spam placement depends on
  SPF/DKIM/DMARC for `dockbox.cloud`.
- The GitHub Actions workflow on GitHub, and automatic HTTPS with a real domain.

## 6. Cost per analysis

### How costs arise
Each analysis makes **7 calls** to the model, one per module. Each call sends the contract text
plus about 650 tokens of instructions, and receives a structured answer. gpt-5-mini is a
reasoning model, so its hidden reasoning tokens are billed as output. **Output is the largest
part of the cost.**

```
input tokens  ≈ 7 × (650 + contract tokens)
output tokens ≈ 20,000 – 50,000   (grows with the number of findings)
cost          = input × $0.25/1M + output × $2.00/1M        (gpt-5-mini list prices)
```

Rough contract sizes: 1 page ≈ 500–600 English words ≈ 700–800 tokens. Arabic uses more tokens
per word than English, so add about 30–50 % to the input for Arabic contracts.

### Measured run
| | Tokens | Cost |
| --- | --- | --- |
| Input | 5,707 | $0.0014 |
| Output | 20,717 | $0.0414 |
| **Total (3-page synthetic contract, ~40 s)** | 26,424 | **≈ $0.043** |

### Estimates by contract size (gpt-5-mini)
| Contract | Contract tokens | Input tokens | Output tokens (est.) | Cost per analysis |
| --- | --- | --- | --- | --- |
| Short (2–3 pages) | ~1,500 | ~15,000 | ~22,000 | **≈ $0.05** |
| Medium (10 pages) | ~6,000 | ~47,000 | ~30,000 | **≈ $0.07** |
| Long (40 pages) | ~24,000 | ~173,000 | ~40,000 | **≈ $0.12** |
| Maximum allowed (300k characters) | ~75,000 | ~530,000 | ~50,000 | **≈ $0.23** |

Typical analyses cost **5–12 US cents**. The maximum allowed contract costs under 25 cents.

### Monthly examples (default provider, your key)
| Usage | Estimate |
| --- | --- |
| 100 analyses/month, mostly medium | ≈ $7 |
| 1,000 analyses/month, mostly medium | ≈ $70 |
| Worst case per user per day (limit 20 × long contracts) | ≈ $2.40 |

Accounts using **their own OpenAI key** cost you nothing for AI. Accounts using **their own
local model** (e.g. Ollama) cost nothing in API fees. The trade-off is that analysis quality
depends on that model; small local models may fail the strict output format more often.

### Other running costs
| Item | Estimate |
| --- | --- |
| VPS (2 vCPU / 2–4 GB RAM) | $6–20 / month |
| Domain + HTTPS | Domain only; certificates are free (Caddy / Let's Encrypt) |
| Email | Included in the Hostinger mailbox; heavy volume may need a transactional email service |
| Backups (off-site storage) | Usually < $5 / month |

### Ways to lower AI cost further (not yet implemented)
1. **Prompt caching.** Put the contract text before the module instructions. All 7 calls then
   share the same prefix, and OpenAI bills cached input at $0.025/1M instead of $0.25/1M. That
   cuts input cost by up to ~75 % on long contracts.
2. **Lower reasoning effort** (`reasoning_effort: "low"`) for simpler modules (dates, clauses).
   This reduces output tokens, the largest cost, possibly by 30–50 %. Quality should be checked first.
3. **Fewer calls.** Merge summary + clauses, or run only the modules the user selects.
4. **Batch API** (50 % cheaper) for non-urgent bulk analysis. It is not suitable for
   interactive use because results can take hours.

> Prices are OpenAI list prices for gpt-5-mini at the time of writing ($0.25 input,
> $0.025 cached input, $2.00 output per 1M tokens). Check https://openai.com/api/pricing
> before budgeting. Changing `AI_MODEL` changes the cost proportionally to that model's rates.

## 7. Running and deploying

**Local development**
```bash
docker compose -f docker-compose.dev.yml up -d                 # PostgreSQL
cd backend && .venv/bin/uvicorn app.main:app --port 8001 --reload
cd backend && .venv/bin/python -m app.worker                   # AI worker
cd frontend && BACKEND_INTERNAL_URL=http://localhost:8001 npm run dev   # http://localhost:3000
```

**Production (VPS)**
```bash
cp .env.example .env   # SITE_ADDRESS, POSTGRES_PASSWORD, SECRET_KEY, SMTP_*, OPENAI_API_KEY, COOKIE_SECURE=true
docker compose up -d --build   # db → migrate → backend + worker → frontend → caddy (HTTPS)
./scripts/backup.sh            # database dump + uploaded files
```

Full details are in `docs/DEPLOYMENT.md`.

## 8. Recommended next steps

1. Run a real analysis through the website, then deploy to the VPS with a domain.
2. Set up SPF/DKIM/DMARC for the sender domain so codes don't land in spam.
3. Implement prompt caching and lower reasoning effort (section 6) to cut cost.
4. **Ask Your Contract:** questions answered with cited pages (Phase 4).
5. Highlight cited quotes on the rendered PDF page.
6. Optional OCR for scanned PDFs; Content Security Policy; durable email retries.
7. Choose a license (AGPL-3.0, Apache-2.0 or MIT) and publish a security contact.

## 9. Documentation index

| File | Contents |
| --- | --- |
| `README.md` | Overview, quick start |
| `docs/ARCHITECTURE.md` | Design, data flow, technical decisions |
| `docs/API.md` | Endpoints and error codes (live docs at `/api/docs`) |
| `docs/SECURITY.md` | Security model and open risks |
| `docs/DEPLOYMENT.md` | VPS deployment, configuration, migrations, backups |
| `docs/ROADMAP.md` | Phases |
| `CONTRIBUTING.md` | Development guidelines |
