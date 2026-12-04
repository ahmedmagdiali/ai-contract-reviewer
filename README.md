# AI Contract Reviewer

An open-source, self-hostable platform for reviewing contracts. Upload a PDF or Word contract,
read it page by page and, as the roadmap progresses, get an AI-assisted review of risks,
obligations, payment terms and key dates, with every finding linked back to its source page.
The interface is in Arabic and English, with full right-to-left support.

> **Not legal advice.** The application provides preliminary assistance only. Always consult a
> qualified lawyer before making legal decisions.

## Status

**Phases 1–4 are complete; Phase 5 (AI reliability) is in progress.** Upload a contract, run an AI
analysis (summary, risks, obligations, payments, important dates, key clauses, missing clauses),
and chat about it.
- **Quote checks:** every quote is checked against the document and linked to its page.
  - "Quote found" means the quoted words exist in the document. It does not confirm the AI's
    interpretation, and the UI says so.
  - Numbers that aren't in the contract, or not in the item's own quote, are flagged for review.
- **AI source:** each account chooses the server's default OpenAI key, its own OpenAI key, or its
  own OpenAI-compatible model (e.g. Ollama).

See [docs/ROADMAP.md](docs/ROADMAP.md) and
[docs/PRODUCT_EXPANSION_ROADMAP.md](docs/PRODUCT_EXPANSION_ROADMAP.md).

| Available now | Planned |
| --- | --- |
| Passwordless sign-in with emailed one-time codes | Highlighting quotes on the page image |
| PDF & DOCX upload with content validation | OCR for scanned PDFs |
| Per-page text extraction, scanned-PDF detection | |
| AI analysis: summary, risks, obligations, payments, dates, clauses, missing clauses | |
| Quotes checked against the document and linked to pages; numeric and consistency warnings; explicit consent before sending, enforced when the analysis runs | |
| Per-account AI provider: default, own OpenAI key, or own OpenAI-compatible model | |
| Contract chat: streamed answers with page-linked quotes found in the document | AI contract drafting (designed, not started) |
| Dashboard, contracts list, contract details | OCR, passkeys, S3 storage (Phase 5) |
| Document viewer: extracted text + rendered PDF pages | |
| Arabic / English UI with RTL | |

## Tech stack

**Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, PostgreSQL, PyMuPDF,
python-docx, OpenAI SDK, Pytest.
**Frontend:** Next.js 16 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui, TanStack Query,
React Hook Form, Zod.
**Infrastructure:** Docker, Docker Compose, Caddy (automatic HTTPS).

## Quick start (local development)

Prerequisites: Python 3.12+, Node.js 20+, Docker.

```bash
# 1. Database (PostgreSQL 17 on localhost:5432; also creates the `contracts_test` database)
docker compose -f docker-compose.dev.yml up -d

# 2. API on http://localhost:8000
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # EMAIL_BACKEND=console: sign-in codes appear in this terminal
alembic upgrade head
uvicorn app.main:app --reload --port 8000
# In another terminal: the worker that runs AI analyses
python -m app.worker

# 3. Frontend on http://localhost:3000 (in another terminal)
cd frontend
npm install
cp .env.example .env.local        # BACKEND_INTERNAL_URL=http://localhost:8000
npm run dev
```

Open http://localhost:3000. The frontend proxies `/api/*` to the API, so the browser sees a
single origin. If port 8000 is taken, run uvicorn on another port and update
`BACKEND_INTERNAL_URL`.

API documentation: http://localhost:8000/api/docs

## Tests

```bash
cd backend && pytest                      # needs the dev database running (uses contracts_test)
cd frontend && npm run lint && npx tsc --noEmit && npm run build
```

## Production

```bash
cp .env.example .env    # set SITE_ADDRESS, POSTGRES_PASSWORD, SECRET_KEY, SMTP_*, COOKIE_SECURE=true
docker compose up -d --build
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for VPS setup, migrations, backups and restore.

## Documentation

- [Technical report (status, testing, cost per analysis)](docs/TECHNICAL_REPORT.md)
- [Architecture and technical decisions](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [API reference](docs/API.md)
- [Security model](docs/SECURITY.md)
- [Production-readiness audit](docs/AUDIT.md)
- [Deployment](docs/DEPLOYMENT.md)
- [AI analysis reliability audit](docs/AI_ANALYSIS_RELIABILITY_AUDIT.md) and
  Phase [5A](docs/PHASE_5A_IMPLEMENTATION_REPORT.md) and [5B](docs/PHASE_5B_IMPLEMENTATION_REPORT.md)
  implementation reports
- [AI evaluation plan](docs/AI_EVALUATION_PLAN.md)
- [Product expansion roadmap](docs/PRODUCT_EXPANSION_ROADMAP.md) and
  [Phase 5 plan](docs/PHASE_5_IMPLEMENTATION_PLAN.md)
- [Contract drafting design](docs/AI_CONTRACT_DRAFTING_DESIGN.md) (not implemented)
- [Contributing](CONTRIBUTING.md)

## Privacy

Uploaded contracts are stored on your server, readable only by the account that uploaded them,
and never written to logs. A contract's text is sent to an AI provider only after its owner confirms
a dialog naming the exact provider and model:
- **Analysis:** when the owner starts an analysis. The run is refused if the account's provider
  changes before it runs.
- **Chat:** for each message in a chat started with that consent. The question, recent messages
  and the relevant contract text are sent.

User API keys are stored encrypted.

## License

To be decided. See [LICENSE](LICENSE).
