# Security model

Contracts are confidential business documents. This document lists the threats we design
against, what is in place, and what is still open.

## Controls in place (Phase 1)

| Area | Control |
| --- | --- |
| Passwords | Argon2id (argon2-cffi defaults), 10–128 characters, rehash on parameter change |
| Sessions | 256-bit random token in an `HttpOnly`, `SameSite=Lax`, `Secure` (production) cookie. Only its SHA-256 hash is stored. Server-side expiry and revocation on logout |
| CSRF | Double-submit token: state-changing requests carrying a session cookie must send `X-CSRF-Token` equal to the `acr_csrf` cookie |
| Brute force | Failed logins throttled per IP+email (5 per 15 min by default). Unknown emails and wrong passwords return the same error and take the same time |
| Authorization | Every contract query is filtered by `owner_id` in the repository layer. Another user's contract returns **404**, not 403, so ids cannot be probed. Covered by tests for every endpoint |
| Upload validation | Extension allow-list (`.pdf`, `.docx`), magic-byte detection, extension/content agreement, DOCX structure check, zip-bomb guard (total uncompressed size), page-count limit, size limit enforced while streaming, in middleware (Content-Length) and in Caddy (`request_body max_size`) |
| File storage | Server-generated keys (`ab/<uuid>.pdf`); user filenames are sanitised for display and never used as paths. Keys are validated against a strict pattern and resolved inside the storage root. Files `0600`, directories `0700`, container runs as non-root |
| Downloads | `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store` |
| Logging | JSON logs contain ids, status codes and timings only: no request bodies, query strings, extracted text, passwords or tokens. Validation errors don't echo submitted input |
| Headers | HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` |
| Secrets | Configuration only through environment variables. `.env` is git-ignored. The frontend holds no secrets; API keys for AI providers will live only in the backend |
| Network | Only Caddy publishes ports. PostgreSQL, the API and Next.js are on an internal Docker network |

## Known risks and open items

1. **Parsing untrusted documents.** PyMuPDF (MuPDF, C) and python-docx/lxml parse
   attacker-supplied files. Mitigations: size/page limits, non-root container, no shell-outs.
   Planned: run extraction in a separate worker process with CPU/memory limits and a timeout,
   and keep PyMuPDF updated.
2. **Login throttling is per process.** It is correct for the default single-worker
   deployment. Running several API processes multiplies the limit, so move the counters to
   the database first.
3. **No email verification or password reset yet.** Anyone can register with any email
   address. Password reset needs SMTP and is planned for Phase 5.
4. **Data at rest is not encrypted by the application.** Use full-disk encryption on the VPS
   and encrypt backups (backups contain every contract).
5. **AI providers (Phase 2).** Sending a contract to an external provider discloses it to that
   provider. Design: explicit per-contract consent naming the provider, provider configurable
   (including self-hosted OpenAI-compatible endpoints), every submission recorded. Prompt
   injection inside contracts is treated as data: model output is schema-validated, quotes are
   verified against the source text, and the model has no tools.
6. **Content Security Policy** is not set yet. It will be added once the frontend's inline
   script requirements under Next.js 16 are pinned down.
7. **Account enumeration via registration.** `POST /api/auth/register` reveals whether an
   email is taken. This is accepted for usability until email verification exists.

## Reporting a vulnerability

Please do not open a public issue. Email the maintainers (address to be published with the
first release) with steps to reproduce. We aim to acknowledge reports within 72 hours.
