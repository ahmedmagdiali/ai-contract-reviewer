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
| `SITE_ADDRESS` | — | Domain for HTTPS, or `:80` for plain-HTTP local testing |
| `POSTGRES_PASSWORD` | — | Required |
| `SECRET_KEY` | — | Required in production, 32+ random characters. Changing it invalidates outstanding sign-in codes only |
| `EMAIL_BACKEND` | `console` | Must be `smtp` in production (the app refuses to start otherwise) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` | —, `465`, `ssl` | `ssl` = implicit TLS (465); `starttls` for 587 |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | — | |
| `MAIL_FROM_ADDRESS`, `MAIL_FROM_NAME` | —, `Contract Reviewer` | Use an address on a domain with SPF, DKIM and DMARC set up, or codes land in spam |
| `LOGIN_CODE_TTL_MINUTES` / `_MAX_ATTEMPTS` / `_RESEND_SECONDS` / `_MAX_PER_HOUR` | `10` / `5` / `60` / `5` | |
| `COOKIE_SECURE` | `false` in the app, `true` in `.env.example` | Must be `true` behind HTTPS |
| `SESSION_TTL_HOURS` | `168` | Session lifetime |
| `MAX_UPLOAD_SIZE_MB` | `20` | Keep `MAX_REQUEST_BODY` (Caddy) a few MB higher |
| `MAX_PDF_PAGES` | `500` | |
| `AUTH_IP_MAX_REQUESTS` / `AUTH_IP_WINDOW_SECONDS` | `20` / `900` | Per-IP limit for code requests and failed verifications |
| `OPENAI_API_KEY` | — | Default AI provider for all accounts. Empty = every user must configure their own in Settings |
| `AI_MODEL` | `gpt-5-mini` | Default model; use **Settings → Test connection** to confirm your key can use it |
| `OPENAI_BASE_URL` | — | Point the default provider at an OpenAI-compatible endpoint |
| `AI_MAX_RUNS_PER_USER_PER_DAY` | `20` | Cost control |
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

Point an uptime monitor at `https://your.domain/api/health`. It returns `503` if the
database is unreachable.

## Hardening checklist

- [ ] `COOKIE_SECURE=true`, strong `POSTGRES_PASSWORD` and `SECRET_KEY`
- [ ] SPF/DKIM/DMARC configured for the `MAIL_FROM_ADDRESS` domain; send yourself a sign-in code to confirm delivery
- [ ] Firewall allows only 22, 80, 443
- [ ] Full-disk encryption or encrypted volume for Docker data
- [ ] Automated, encrypted, off-site backups, with a restore you have actually tested
- [ ] Unattended security updates for the host OS
