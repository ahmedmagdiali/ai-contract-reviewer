# Security model

Contracts are confidential business documents. This file describes the controls that exist
in the code and the risks that remain. The evidence behind each item, and the full list of
findings with their status, is in [AUDIT.md](AUDIT.md) (last audit: 29 November 2026). The Phase 5A
changes (2 December 2026) are in [PHASE_5A_IMPLEMENTATION_REPORT.md](PHASE_5A_IMPLEMENTATION_REPORT.md).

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
| Expensive endpoints | Re-extraction (10 per hour per user) and page images (120 per minute per user) are rate-limited, and concurrent re-extractions (2) and renders (4) are capped per API process. Over a cap, requests get 429 (`server_busy`) instead of occupying worker threads. Ownership is checked first, so another user's id is still 404. Limits are in memory, per process (like the auth IP limits); uploads are bounded by the daily upload quota, not by these caps |
| Storage | Server-generated keys; user filenames never become paths; files `0600`, directories `0700`; containers run as non-root |
| Downloads | `Content-Disposition: attachment`, `nosniff`, `Cache-Control: private, no-store` |

### AI providers
| Control | Implementation |
| --- | --- |
| Consent | Nothing is sent until the user confirms a dialog naming the provider and model; the API requires `consent: true` and records the destination. **Analysis runs are pinned to it:** the worker re-resolves the provider (re-running the SSRF checks) and refuses the run before any AI call if the mode, the label (which names the endpoint's host and port), the model or the endpoint fingerprint differ. The fingerprint is a SHA-256 of the canonical endpoint (scheme, host, port, path; no credentials or query), so gateway paths are never stored in clear. Chats are pinned the same way. Runs and chats created before migration 0006 have no fingerprint and are compared without it |
| User API keys | Encrypted at rest (Fernet; key derived from `SECRET_KEY`); never returned (only the last 4 characters); never logged |
| User-supplied endpoints (SSRF) | URL validated when saved. At connection time the host is resolved, non-public addresses are refused, and the connection is made to exactly the checked IP (defeats DNS rebinding). Redirects are not followed and proxy environment variables are ignored. Private addresses are allowed only with `AI_ALLOW_PRIVATE_ENDPOINTS=true` |
| Cost limits | 20 analyses per user per day; server-wide daily cap on analyses billed to the operator's key (`AI_SYSTEM_MAX_RUNS_PER_DAY`); one active analysis per contract; connection tests limited to 10 per 15 min per user |
| Output integrity | Schema-validated (one retry on invalid structure). Every quote is checked against the extracted text: a quote that isn't found is flagged and loses its page number, and a quote joined with "…" must come from one clause. **A found quote proves existence and page only, not that the finding is correct**; the UI labels it "Quote found on page N" and explains this. Numbers in amounts, dates, deadlines, descriptions, obligations, clause summaries and the root date facts are flagged when absent from the contract (`unverified_fields`) or from the item's own quote (`not_in_quote_fields`). A deterministic rule flags an "unlimited liability" claim that cites a cap (`review_flags`). Items without a quote are labelled as AI interpretation. Results made from an earlier extraction are marked stale, and pages without readable text are disclosed before and after analysis. Control characters are stripped before storage |
| Prompt injection | Contract text is wrapped as data, and the model has no tools; quotes and numbers are verified. Interpretation can still be influenced, and the not-legal-advice disclaimer is shown |

### Contract chat
Chat reuses the controls above (session auth, CSRF, owner-scoped repositories, consent pattern,
provider resolution with the SSRF guard, quote/page/number verification, no-content logging) and
adds the following.

| Control | Implementation |
| --- | --- |
| Isolation | Every route is nested under `/contracts/{contract_id}/conversations/…`. `ChatRepository` matches conversation id **and** contract id **and** owner, and joins the contract to check its owner. Messages also store owner and contract. Anything else is a 404 |
| Consent | A conversation can only be created with `consent: true`, after a dialog naming the provider and model and stating that questions, recent chat history and relevant contract excerpts are sent with every message. The destination is stored on the conversation |
| Provider pinning | Each message re-resolves the account's provider. If it differs from the consented one (mode, endpoint or model), the message is refused (`provider_changed`), so text only goes to the consented destination |
| Untrusted input | The system message is a constant that contains no contract text, history or question. Contract text, previous messages and the question are passed in labelled data blocks (`<contract>`, `<conversation_history>`, `<question>`), and the rules tell the model to ignore instructions inside them. No tools are offered: the model can only return the structured answer |
| Answer integrity | The assistant chats naturally (greetings, general questions, drafting), and each reply declares its kind: `conversational`, `general`, `contract` or `mixed`. **Every citation, of any kind, goes through `ground_output`**: an unverified quote is shown with a warning and no page, and an invented page is corrected to the real one or removed. `contract`/`mixed` replies keep the strict rules: no verified citation means "No verified support", and numbers in the answer that appear neither in the contract nor in the user's messages are listed (strictly for `contract`, labelled "may be calculations" for `mixed`). `general` replies carry a "General information, not from this contract" label. "Not stated" and "uncertain" are explicit statuses |
| Limits | Message ≤ 2,000 characters. Per user: 30 messages per hour. Per contract: 100 per day. Per conversation: 50 questions. Per contract: 20 conversations. Server-wide daily cap for the default provider (`CHAT_SYSTEM_MAX_MESSAGES_PER_DAY`). Context ≤ 60,000 contract characters (longer contracts send the most relevant pages) plus the last 12 turns (≤ 12,000 characters). Provider timeout 90 s. One answer in progress per conversation |
| No duplicate charges | The AI call is made once: SDK retries are off and there is no automatic re-ask on invalid output. Each message carries a client id (unique per conversation), so a retried request returns the stored result instead of calling the AI again. A reply left pending by a crash is marked failed after 2× the timeout |
| Lifecycle | Conversations and messages are deleted with their contract (and account) by database cascade. Users can delete individual conversations. Contract text is read from the database for each message and never cached. Backups (`pg_dump`) include both tables with their foreign keys, so a restore keeps ownership and cascades |
| Streaming | `…/messages/stream` runs the same authentication, CSRF, ownership, consent, provider and limit checks, and idempotency lookup **before** the stream opens (refusals are normal HTTP errors). Streamed `delta` events carry answer text only. Citations and evidence labels exist only in the final `done` event, after verification, so nothing unverified can be shown as verified. The UI renders streamed text as "writing", with no badge or sources. Disconnecting or pressing Stop closes the provider connection and stores the reply as stopped (no partial text is kept). A streamed answer is also limited to `CHAT_REQUEST_TIMEOUT_SECONDS` in total |
| Routing | Only exact greetings and thanks (fixed phrase lists) get a fixed reply. No AI call is made and nothing leaves the server. Every other message reaches the model with the usual context and rules. Whole-contract reviews only get more reasoning and wider page coverage. Neither route relaxes verification |
| Provider options | Reasoning effort and an output ceiling are sent to the OpenAI API only. User-defined endpoints get the same request as before. A refused option (HTTP 400, not processed or billed) is retried once without it, so options never cause a double charge |
| Logging | Ids, statuses, route, model, token counts, timings, estimated cost and error types only. Never questions, answers or excerpts (asserted by `test_sensitive_chat_data_never_appears_in_logs` and `test_streamed_content_never_appears_in_logs`) |

**Required security tests** (`backend/tests/test_chat.py`, all passing):

| Requirement | Test(s) |
| --- | --- |
| User A cannot read User B's chat | `test_user_a_cannot_read_user_b_chat` |
| User A cannot submit to User B's contract | `test_user_a_cannot_submit_to_user_b_contract` |
| Changing a conversation id cannot bypass authorization | `test_changing_conversation_id_cannot_bypass_authorization` (other user's id, same user's other contract, random id) |
| Prompt injection inside a contract cannot override the system instructions | `test_contract_text_never_enters_system_instructions`, plus a live gpt-5-mini check (see AUDIT.md) |
| Invalid or fabricated page references are rejected | `test_fabricated_page_references_are_rejected` |
| Unverified quotations are never presented as verified | `test_unverified_quotations_are_never_presented_as_verified` (the UI uses the same `SourceQuote` warning as analyses) |
| Authentication, CSRF, ownership, consent, rate limits | `test_chat_requires_authentication`, `test_chat_requires_csrf_token`, the isolation tests, `test_consent_is_required_to_start_a_chat`, `test_messages_refused_if_provider_changed_after_consent`, `test_per_user_hourly_limit`, `test_per_contract_daily_limit`, `test_global_daily_budget_for_default_provider`, `test_runaway_conversations_are_capped`, `test_message_length_is_limited` |
| No duplicate messages or charges on retries | `test_retried_request_returns_the_same_answer_without_a_second_ai_call`, `test_failed_ai_request_creates_no_duplicates_on_retry`, `test_chat_ai_calls_are_not_retried_automatically` |
| Lifecycle | `test_deleting_a_conversation_deletes_its_messages`, `test_deleting_a_contract_deletes_its_chats` |
| Natural conversation keeps grounding intact | `tests/test_chat_behavior.py` (contract claims without verified quotes still flagged; citations verified in every kind; history passed for follow-ups) and the live suite `tests/live/test_chat_live.py` (`RUN_LIVE_AI=1`: greetings, small talk, risks, hypotheticals, drafting, general questions, follow-ups, English, prompt injection; 8/8 passing on gpt-5-mini) |
| Sensitive chat data never appears in logs | `test_sensitive_chat_data_never_appears_in_logs`, `test_streamed_content_never_appears_in_logs` |
| Streaming keeps every control (`tests/test_chat_streaming.py`) | Auth/CSRF: `test_streaming_requires_authentication_and_csrf`. Isolation: `test_streaming_to_another_users_conversation_is_not_found`. Limits before streaming: `test_refusals_happen_before_the_stream_opens`. Verified citations only at the end: `test_answer_is_streamed_incrementally_and_citations_arrive_verified_at_the_end`, `test_unverified_quotes_are_never_verified_in_a_streamed_answer`. No duplicates: `test_retried_stream_returns_the_stored_answer_without_a_second_ai_call`, `test_stream_and_json_endpoints_share_idempotency`. Failures/cancellation: `test_provider_failure_mid_stream_stores_a_failed_reply_without_partial_text`, `test_cancelling_stops_the_provider_and_marks_the_reply_stopped` |
| Greetings send nothing | `test_greetings_are_answered_without_the_contract_or_the_ai`, `test_greeting_is_a_normal_reply_without_evidence_warnings` |

### Transport, headers and logging
| Control | Implementation |
| --- | --- |
| HTTPS | Caddy with automatic certificates, HTTP→HTTPS redirect, HSTS |
| Headers | CSP (`default-src 'self'`; scripts `'self' 'unsafe-inline'` because of Next.js; `frame-ancestors 'none'`; `object-src 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy` |
| Client IP | Only Caddy is published; it replaces `X-Forwarded-For`, so per-IP limits can't be bypassed with spoofed headers |
| Logs | JSON with ids, status codes and timings only. No request bodies, query strings, contract text, AI output, codes, keys or cookies. Exceptions from AI processing are logged by type only. Verified on a full production run (0 matches) |
| Secrets | Environment variables only (`.env` is git-ignored). Production refuses a weak `SECRET_KEY`, the console email backend, the fake AI provider and insecure cookies |

## Known risks (open)

1. **Arabic PDF extraction (Low, residual).** Right-to-left lines are rebuilt from glyph positions
   (`rtl.py`; 63/63 test lines with correct numbers across 3 producers; 99.2% of words on 672
   pages of Chrome-printed contracts, see `scripts/chat-eval/LONG_ARABIC_RELIABILITY_REPORT.md`).
   - Chrome PDFs drop one alef from words like "الالتزام" in the PDF's own text layer, so it
     can't be recovered.
   - PDFs from MuPDF's HTML engine store Arabic as presentation forms with a wrong lam mapping.
   - Scanned PDFs need OCR, and Word/LibreOffice PDFs are untested.
2. **Per-IP limits are per process.** They're correct for the default single API process. Move
   them to the database before scaling out. Per-address code limits already live in the database.
3. **The mailbox is the only sign-in factor.** Whoever controls a user's email can sign in.
   Someone who knows an address can also block its sign-in for up to 24 h by guessing codes
   (the price of the guessing cap).
4. **Email delivery is best effort.** A failed SMTP send is logged, not retried.
5. **Page rendering runs in the API process.** It's bounded by the pixel cap and, since Phase 5A,
   by per-user rate limits and a per-process concurrency cap, but it is not process-isolated like
   extraction.
6. **Prompt injection** can still influence AI interpretation, though not the verified quotes and numbers.
7. **Data at rest** isn't encrypted by the application. Use disk encryption and encrypt backups.
8. **Rotating `SECRET_KEY`** makes stored user API keys unreadable (users re-enter them) and
   invalidates outstanding sign-in codes.
9. **Answer kind is chosen by the model.** A reply labelled `general` or `conversational` isn't
   checked for contract claims in its text (any citations it includes still are). The prompt forbids
   stating contract facts without citations, and contract/mixed are used reliably in testing, but a
   misclassified reply could state a contract fact without the "no verified support" label.
10. **Chat answers can still be wrong.** Verification proves that a quote exists and where; it
   doesn't prove the model's reasoning. Answers can be steered by text in the contract or the
   question, though not into showing a fake quote as verified. A request that times out may
   still have been processed and billed by the provider; it is never re-sent automatically.
11. **Chat context on long contracts** is a selection of whole pages. It uses Arabic-aware matching,
   coverage of legal concepts for reviews, and analysis pages when an analysis exists. On the
   synthetic benchmark, 97–100% of needed clauses reach the model. An answer can still miss a
   clause on a page that wasn't selected. The model is told which pages it received and must
   say "not found in the pages reviewed", never that the contract lacks a clause.
12. **Stopped or interrupted answers can still be billed.** Closing the stream stops generation,
   but the provider may charge for the tokens produced so far. Usage isn't reported for an
   interrupted stream, so those messages have no token counts or cost estimate.
13. **Long-contract answers are measured on synthetic Arabic contracts only.** Answer accuracy was
   measured on 32 synthetic contracts of 12–48 pages
   (`scripts/chat-eval/FINAL_ARABIC_MODEL_EVALUATION.md`). Broad reviews cover about 90% of review
   facts and state payment terms in about half of reviews. Real-format documents (Word and
   LibreOffice PDFs, scans) and English or bilingual contracts are not measured. Treat long-contract
   reviews as assistance, not as complete reviews.
15. **A found quote does not make a finding correct.** Deterministic checks cover numbers and one
   contradiction pattern (unlimited vs capped liability). Other misreadings of a real quote, such as
   the wrong party, a missed condition or a wrong risk level, are not detected automatically.
14. **AI providers** process contracts under their own terms. Users who need it can use their
   own provider or a self-hosted model.

## Reporting a vulnerability

Please do not open a public issue. Email the maintainers (address to be published with the
first release) with steps to reproduce. We aim to acknowledge reports within 72 hours.
