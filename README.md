# AI Contract Reviewer

An open-source, self-hostable platform for reviewing contracts. Upload a PDF or Word contract,
read it page by page and, as the roadmap progresses, get an AI-assisted review of risks,
obligations, payment terms and key dates, with every finding linked back to its source page.
The interface is in Arabic and English, with full right-to-left support.

> **Not legal advice.** The application provides preliminary assistance only. Always consult a
> qualified lawyer before making legal decisions.

## Status

**Phase 1 (foundation) is complete.** Accounts, secure upload, PDF/DOCX text extraction, the
contracts dashboard and a page-by-page document viewer work end to end. AI analysis is
**not implemented yet**, and the UI says so. See [docs/ROADMAP.md](docs/ROADMAP.md).

| Available now | Planned |
| --- | --- |
| Registration, login, logout (server-side sessions) | AI summary & risk detection (Phase 2) |
| PDF & DOCX upload with content validation | Clauses, obligations, payments, dates, missing clauses (Phase 3) |
| Per-page text extraction, scanned-PDF detection | Ask questions about a contract, with citations (Phase 4) |
| Dashboard, contracts list, contract details | OCR, password reset, S3 storage (Phase 5) |
| Document viewer: extracted text + rendered PDF pages | |
| Arabic / English UI with RTL | |

## Tech stack

**Backend:** Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, PostgreSQL, PyMuPDF,
python-docx, Pytest.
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
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000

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
cp .env.example .env    # set SITE_ADDRESS, POSTGRES_PASSWORD, COOKIE_SECURE=true
docker compose up -d --build
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for VPS setup, migrations, backups and restore.

## Documentation

- [Architecture and technical decisions](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [API reference](docs/API.md)
- [Security model](docs/SECURITY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Contributing](CONTRIBUTING.md)

## Privacy

Uploaded contracts are stored on your server, readable only by the account that uploaded them,
and never written to logs. No document is sent to any AI provider in the current version.
When AI analysis is added, sending a contract will require an explicit action from the user
naming the provider.

## License

To be decided. See [LICENSE](LICENSE).
