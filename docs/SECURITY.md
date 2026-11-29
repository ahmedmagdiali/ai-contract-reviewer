# Security model

Contracts are confidential business documents. This file describes the controls that exist
in the code and the risks that remain. The evidence behind each item, and the full list of
findings with their status, is in [AUDIT.md](AUDIT.md) (last audit: 29 November 2026).

## Controls

### Accounts and sessions
| Control | Implementation |
| --- | --- |
| Passwordless sign-in | 6-digit codes from `secrets`, emailed, valid 10 min, single use, newest code only. Stored as HMAC-SHA256 keyed with `SECRET_KEY` and bound to the address; compared in constant time under a row lock |
| Guessing limits | 5 wrong guesses lock a code; at most 15 wrong guesses per address per 24 h across all codes; 1 code per 60 s and 5 per hour per address; per-IP limits on code requests and failed verifications |
| Account enumeration | Code requests answer identically for known and unknown addresses, and email is sent after the response. Registering an existing address sends a sign-in code. All verification failures share one error. Closed registration returns the same 403 for everyone |
| Sessions | 256-bit token in an `HttpOnly`, `SameSite=Lax`, `Secure` cookie; only its SHA-256 hash is stored; server-side expiry (7 days) and revocation on logout. Production refuses to start without `COOKIE_SECURE=true` |
| CSRF | Double-submit token (`X-CSRF-Token` must equal the `acr_csrf` cookie) on state-changing requests that carry a session. JSON endpoints reject non-JSON content types, so cross-site form posts can't reach them |
| Redirect after sign-in | Only same-origin paths. Backslashes and control characters are refused |

### Authorization
Every contract, page, file, analysis and AI-settings query is filtered by owner in the
repository layer. Another user's resources return **404**, so ids can't be probed. Tests cover
every endpoint.

### Uploads and document processing
| Control | Implementation |
| --- | --- |
| Type checking | Extension allow-list, magic-byte detection, extension/content agreement, DOCX structure check |
| Size and quota | 20 MB per file, enforced while streaming, in middleware (Content-Length) and at Caddy; 500 MB and 50 uploads per day per account |
| Malicious content | DOCX zip-bomb guard; XML parsed with entity resolution disabled; PDF page limit |
| Isolation | Text extraction runs in a separate, short-lived process with a timeout and (Linux) memory limit |
| Page rendering | Output capped at 2,000 px per side and 4 Mpx in total, so a tiny PDF can't force large allocations |
| Storage | Server-generated keys; user filenames never become paths; files `0600`, directories `0700`; containers run as non-root |
| Downloads | `Content-Disposition: attachment`, `nosniff`, `Cache-Control: private, no-store` |

### AI providers
| Control | Implementation |
| --- | --- |
| Consent | Nothing is sent until the user confirms a dialog naming the provider and model; the API requires `consent: true` and records the destination |
| User API keys | Encrypted at rest (Fernet; key derived from `SECRET_KEY`); never returned (only the last 4 characters); never logged |
| User-supplied endpoints (SSRF) | URL validated when saved. At connection time the host is resolved, non-public addresses are refused, and the connection is made to exactly the checked IP (defeats DNS rebinding). Redirects are not followed and proxy environment variables are ignored. Private addresses are allowed only with `AI_ALLOW_PRIVATE_ENDPOINTS=true` |
| Cost limits | 20 analyses per user per day; server-wide daily cap on analyses billed to the operator's key (`AI_SYSTEM_MAX_RUNS_PER_DAY`); one active analysis per contract; connection tests limited to 10 per 15 min per user |
| Output integrity | Schema-validated (one retry on invalid structure). Every quote is checked against the extracted text, and unverifiable quotes are flagged and lose their page number. Numbers in amounts, dates and deadlines must appear in the cited text. Items without a quote are labelled as AI interpretation. Control characters are stripped before storage |
| Prompt injection | Contract text is wrapped as data, and the model has no tools; quotes and numbers are verified. Interpretation can still be influenced, and the not-legal-advice disclaimer is shown |

### Transport, headers and logging
| Control | Implementation |
| --- | --- |
| HTTPS | Caddy with automatic certificates, HTTP→HTTPS redirect, HSTS |
| Headers | CSP (`default-src 'self'`; scripts `'self' 'unsafe-inline'` because of Next.js; `frame-ancestors 'none'`; `object-src 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` |
| Client IP | Only Caddy is published; it replaces `X-Forwarded-For`, so per-IP limits can't be bypassed with spoofed headers |
| Logs | JSON with ids, status codes and timings only. No request bodies, query strings, contract text, AI output, codes, keys or cookies. Exceptions from AI processing are logged by type only. Verified on a full production run (0 matches) |
| Secrets | Environment variables only (`.env` is git-ignored). Production refuses a weak `SECRET_KEY`, the console email backend, the fake AI provider and insecure cookies |

## Known risks (open)

1. **Arabic PDF extraction (High).** Numbers and punctuation at the edges of right-to-left lines
   can be misplaced, and some letter pairs reversed. This has produced a false AI finding. A
   prompt mitigation exists; the real fix (bidirectional line reconstruction or Arabic OCR) is
   pending. Arabic DOCX files are not affected.
2. **Per-IP limits are per process.** They're correct for the default single API process. Move
   them to the database before scaling out. Per-address code limits already live in the database.
3. **The mailbox is the only sign-in factor.** Whoever controls a user's email can sign in.
   Someone who knows an address can also block its sign-in for up to 24 h by guessing codes
   (the price of the guessing cap).
4. **Email delivery is best effort.** A failed SMTP send is logged, not retried.
5. **Page rendering runs in the API process.** It's bounded by the pixel cap, but not isolated
   like extraction.
6. **Prompt injection** can still influence AI interpretation, though not the verified quotes and numbers.
7. **Data at rest** isn't encrypted by the application. Use disk encryption and encrypt backups.
8. **Rotating `SECRET_KEY`** makes stored user API keys unreadable (users re-enter them) and
   invalidates outstanding sign-in codes.
9. **AI providers** process contracts under their own terms. Users who need it can use their
   own provider or a self-hosted model.

## Reporting a vulnerability

Please do not open a public issue. Email the maintainers (address to be published with the
first release) with steps to reproduce. We aim to acknowledge reports within 72 hours.
