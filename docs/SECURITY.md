# Security model

Contracts are confidential business documents. This document lists the threats we design
against, what is in place, and what is still open.

## Controls in place (Phase 1)

| Area | Control |
| --- | --- |
| Sign-in | Passwordless: 6-digit codes from `secrets`, emailed, valid 10 minutes, single use, newest code only. Stored as HMAC-SHA256 keyed with `SECRET_KEY` and bound to the address, so a database leak doesn't reveal codes. Compared in constant time under a row lock. Registration creates the account only after the code is verified |
| Sessions | 256-bit random token in an `HttpOnly`, `SameSite=Lax`, `Secure` (production) cookie. Only its SHA-256 hash is stored. Server-side expiry and revocation on logout |
| CSRF | Double-submit token: state-changing requests carrying a session cookie must send `X-CSRF-Token` equal to the `acr_csrf` cookie |
| Brute force | 5 wrong guesses lock a code (a guess succeeds with probability ≤ 5 / 1,000,000 per code); at most 5 codes per address per hour and one per 60 s; per-IP limits on code requests and failed verifications |
| Account enumeration | Code requests return the same response for known and unknown addresses, and email is sent after the response, so timing is equal. Registering an existing address sends a sign-in code instead of an error. All verification failures share one error code |
| Authorization | Every contract query is filtered by `owner_id` in the repository layer. Another user's contract returns **404**, not 403, so ids cannot be probed. Covered by tests for every endpoint |
| Upload validation | Extension allow-list (`.pdf`, `.docx`), magic-byte detection, extension/content agreement, DOCX structure check, zip-bomb guard (total uncompressed size), page-count limit, size limit enforced while streaming, in middleware (Content-Length) and in Caddy (`request_body max_size`) |
| File storage | Server-generated keys (`ab/<uuid>.pdf`); user filenames are sanitised for display and never used as paths. Keys are validated against a strict pattern and resolved inside the storage root. Files `0600`, directories `0700`, container runs as non-root |
| Downloads | `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store` |
| Logging | JSON logs contain ids, status codes and timings only: no request bodies, query strings, extracted text, codes or tokens (the `console` email backend, which logs codes, is refused in production). Validation errors don't echo submitted input |
| Headers | HSTS, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` |
| Secrets | Configuration only through environment variables. `.env` is git-ignored. The frontend holds no secrets |
| AI provider keys | Users' keys are encrypted at rest (Fernet, key derived from `SECRET_KEY` via HKDF), never returned by the API (only the last 4 characters), never logged. Provider error messages are replaced with fixed, safe text |
| AI data flow | A contract is sent only after its owner confirms a dialog naming the provider and model; the API also requires `consent: true` and records the destination and time on the run. Per-user daily limit and one active run per contract |
| User-supplied endpoints (SSRF) | Custom AI endpoint URLs must be http(s), without credentials, query or fragment, and resolve only to public addresses (checked when saved and before each run) unless `AI_ALLOW_PRIVATE_ENDPOINTS=true` |
| AI output | Schema-validated; every quote is verified against the extracted text and unverifiable quotes are flagged without a page; contract text is wrapped as data and the model has no tools |
| Network | Only Caddy publishes ports. PostgreSQL, the API and Next.js are on an internal Docker network |

## Known risks and open items

1. **Parsing untrusted documents.** PyMuPDF (MuPDF, C) and python-docx/lxml parse
   attacker-supplied files. Mitigations: size/page limits, non-root container, no shell-outs.
   Planned: run extraction in a separate worker process with CPU/memory limits and a timeout,
   and keep PyMuPDF updated.
2. **Per-IP limits are per process.** Per-address code limits live in PostgreSQL and hold
   everywhere. Running several API processes multiplies only the IP limits.
3. **The mailbox is the only factor.** Whoever controls a user's email can sign in as them.
   Passkeys are planned as an optional stronger method.
4. **Email delivery is best effort.** A failed SMTP send is logged (without content) but not
   retried. The user can request a new code after 60 s.
5. **Data at rest is not encrypted by the application.** Use full-disk encryption on the VPS
   and encrypt backups (backups contain every contract).
6. **AI providers.** Sending a contract to an external provider discloses it to that provider
   under the provider's terms. Users who need it can use their own provider or a self-hosted model.
   A contract can still steer the model's *interpretation* through prompt injection, but quotes are verified
   and the disclaimer is shown on every analysis.
8. **DNS rebinding.** A custom endpoint's hostname is checked when saved and before each run, but
   could resolve differently at connection time. Keep `AI_ALLOW_PRIVATE_ENDPOINTS=false` on
   multi-tenant servers and restrict the worker's outbound network if you need a hard guarantee.
9. **Rotating `SECRET_KEY`** makes stored user API keys unreadable (users must re-enter them).
7. **Content Security Policy** is not set yet. It will be added once the frontend's inline
   script requirements under Next.js 16 are pinned down.

## Reporting a vulnerability

Please do not open a public issue. Email the maintainers (address to be published with the
first release) with steps to reproduce. We aim to acknowledge reports within 72 hours.
