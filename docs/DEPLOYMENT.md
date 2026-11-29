# Deployment (Linux VPS)

The production stack is `docker-compose.yml`: PostgreSQL, a one-shot migration job, the API,
the frontend and Caddy. Caddy obtains and renews HTTPS certificates automatically.

## Requirements

- A Linux VPS (2 vCPU / 2 GB RAM is enough to start) with Docker Engine 24+ and the Compose plugin
- A domain name with an `A`/`AAAA` record pointing to the server
- Ports 80 and 443 open (Caddy needs port 80 for the ACME HTTP challenge)

## First deployment

```bash
git clone <repository-url> contract-reviewer && cd contract-reviewer
cp .env.example .env
# Edit .env: SITE_ADDRESS, POSTGRES_PASSWORD, SECRET_KEY (openssl rand -base64 48),
# the SMTP_* / MAIL_FROM_* settings for sign-in emails, COOKIE_SECURE=true
docker compose up -d --build
docker compose ps            # all services should be running/healthy; `migrate` exits 0
curl https://your.domain/api/health
```

Startup order is enforced by Compose: `db` becomes healthy → `migrate` runs
`alembic upgrade head` → `backend` and `worker` (runs AI analyses) start → `frontend` → `caddy`.

## Configuration

All settings are environment variables (see `.env.example`; full list in
`backend/app/core/config.py`).

| Variable | Default | Notes |
| --- | --- | --- |
| `SITE_ADDRESS` | — | Your domain (automatic HTTPS). For a local test use `localhost` (Caddy's internal CA); plain HTTP (`:80`) no longer works in production because cookies require HTTPS |
| `POSTGRES_PASSWORD` | — | Required |
| `SECRET_KEY` | — | Required in production, 32+ random characters. Changing it invalidates outstanding sign-in codes **and makes users' saved AI keys unreadable** |
| `EMAIL_BACKEND` | `console` | Must be `smtp` in production (the app refuses to start otherwise) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` | —, `465`, `ssl` | `ssl` = implicit TLS (465); `starttls` for 587 |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | — | |
| `MAIL_FROM_ADDRESS`, `MAIL_FROM_NAME` | —, `Contract Reviewer` | Use an address on a domain with SPF, DKIM and DMARC set up, or codes land in spam |
| `LOGIN_CODE_TTL_MINUTES` / `_MAX_ATTEMPTS` / `_RESEND_SECONDS` / `_MAX_PER_HOUR` | `10` / `5` / `60` / `5` | |
| `LOGIN_CODE_MAX_FAILED_PER_DAY` | `15` | Wrong guesses per address per 24 h across all codes |
| `ALLOW_REGISTRATION` | `true` | `false` closes sign-up (existing users can still sign in). Recommended for a private beta |
| `COOKIE_SECURE` | `false` in the app, `true` in `.env.example` | **Required** `true` in production (the API refuses to start otherwise) |
| `SESSION_TTL_HOURS` | `168` | Session lifetime |
| `MAX_UPLOAD_SIZE_MB` | `20` | Keep `MAX_REQUEST_BODY` (Caddy) a few MB higher |
| `MAX_PDF_PAGES` | `500` | |
| `MAX_STORAGE_PER_USER_MB` / `MAX_UPLOADS_PER_USER_PER_DAY` | `500` / `50` | Per-account quotas |
| `EXTRACTION_TIMEOUT_SECONDS` / `EXTRACTION_MEMORY_LIMIT_MB` | `120` / `1536` | Limits for the isolated document-parsing process (memory limit enforced on Linux) |
| `AUTH_IP_MAX_REQUESTS` / `AUTH_IP_WINDOW_SECONDS` | `20` / `900` | Per-IP limit for code requests and failed verifications |
| `OPENAI_API_KEY` | — | Default AI provider for all accounts. Empty = every user must configure their own in Settings |
| `AI_MODEL` | `gpt-5-mini` | Default model; use **Settings → Test connection** to confirm your key can use it |
| `OPENAI_BASE_URL` | — | Point the default provider at an OpenAI-compatible endpoint |
| `AI_MAX_RUNS_PER_USER_PER_DAY` | `20` | Per-user cost control |
| `AI_SYSTEM_MAX_RUNS_PER_DAY` | `200` | **Server-wide** daily cap on analyses billed to `OPENAI_API_KEY` (≈ $10–25/day at most on gpt-5-mini). Your spending ceiling with open registration |
| `AI_MAX_INPUT_CHARS` | `300000` | Longer contracts are refused |
| `AI_ALLOW_PRIVATE_ENDPOINTS` | `false` in production | Allow users' custom endpoints on private/local addresses (trusted installs only) |
| `LOG_LEVEL` | `INFO` | |

## Database migrations

Migrations run automatically on every `docker compose up` (the `migrate` service). To run
them by hand:

```bash
docker compose run --rm migrate alembic upgrade head     # apply
docker compose run --rm migrate alembic current          # show current revision
docker compose run --rm migrate alembic downgrade -1     # roll back one revision
```

## Updating

```bash
./scripts/backup.sh                # always back up first
git pull
docker compose up -d --build       # rebuilds images, runs migrations, restarts services
```

## Persistent data

| Volume | Contents |
| --- | --- |
| `db_data` | PostgreSQL data |
| `storage_data` | Uploaded contract files (`/data/storage` in the backend container) |
| `caddy_data` | TLS certificates and keys |

`docker compose down` keeps volumes. **`docker compose down -v` deletes all data.**

## Backups

```bash
./scripts/backup.sh /var/backups/contract-reviewer
```

This writes `<timestamp>/database.dump` (`pg_dump` custom format) and `storage.tar.gz`.
The database and files must be backed up together: a contract row without its file, or a file
without its row, is inconsistent.

Example nightly cron job (keeps 14 days):

```cron
30 2 * * * cd /opt/contract-reviewer && ./scripts/backup.sh /var/backups/contract-reviewer && find /var/backups/contract-reviewer -mindepth 1 -maxdepth 1 -mtime +14 -exec rm -rf {} +
```

Backups contain every contract. Encrypt them before copying them off the server, for
example with `age` or `gpg`, and restrict access.

### Restore

```bash
./scripts/restore.sh /var/backups/contract-reviewer/20260101T023000Z
```

The script asks for confirmation, stops the app, restores the database with
`pg_restore --clean` and replaces the stored files, then starts everything again.

## Logs and monitoring

```bash
docker compose logs -f backend      # JSON lines: request id, method, path, status, duration
docker compose logs -f caddy
```

Point an uptime monitor at two URLs:

| URL | 503 means |
| --- | --- |
| `https://your.domain/api/health` | API or database down |
| `https://your.domain/api/health/queue` | Analyses are waiting more than 10 minutes, so the worker is down or stuck (`docker compose logs worker`) |

Alert on `email_send_failed` (sign-in emails failing) and `ai_system_daily_budget_reached`
(daily AI cap hit) in the backend logs.

### Restarting the worker

`docker compose stop`, `restart` or `up -d` give the worker up to 5 minutes to finish the analysis
it's running (`stop_grace_period`). If a worker is killed anyway, its analysis is marked
failed after 15 minutes (`AI_JOB_TIMEOUT_SECONDS`), and the user can run it again.

## Hardening checklist

- [ ] `COOKIE_SECURE=true`, strong `POSTGRES_PASSWORD` and `SECRET_KEY`
- [ ] Decide on `ALLOW_REGISTRATION` and set `AI_SYSTEM_MAX_RUNS_PER_DAY` to a budget you accept
- [ ] Set a spending limit in your OpenAI account as a second ceiling
- [ ] Uptime monitors on `/api/health` and `/api/health/queue`
- [ ] SPF/DKIM/DMARC configured for the `MAIL_FROM_ADDRESS` domain; send yourself a sign-in code to confirm delivery
- [ ] Firewall allows only 22, 80, 443
- [ ] Full-disk encryption or encrypted volume for Docker data
- [ ] Automated, encrypted, off-site backups, with a restore you have actually tested
- [ ] Unattended security updates for the host OS
