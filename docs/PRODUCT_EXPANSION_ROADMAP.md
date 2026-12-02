# Product Expansion Roadmap: from AI Contract Reviewer to AI Contract Platform

*Date: 2 December 2026; statuses updated after Phase 5A the same day. This roadmap replaces the forward-looking part of `ROADMAP.md` (Phases 1–4
there are delivered). It is a plan. Labels follow AI_ANALYSIS_RELIABILITY_AUDIT.md: VERIFIED,
MEASURED, INFERRED, PROPOSED.*

## 1. Where the product is today (VERIFIED)

| Capability | State |
| --- | --- |
| Upload, extraction (PDF incl. Arabic RTL rebuild, DOCX), viewer | Done, audited |
| Analysis: 7 modules with quote and number verification | Done. On synthetic Arabic long contracts: 98.7% fact recall, 98.2% quotes verified (MEASURED, this audit) |
| Contract chat: streaming, consent and pinning, verification, usage/cost | Done. Tested by 295 backend tests passing. Arabic long-contract evaluation done |
| Paragraph-level retrieval (candidate P) | Built and tested, **not wired in**. Awaits a model A/B |
| Drafting, editing, versions, comparison, templates, obligations tracking | Not started |
| Account deletion, data export, OCR, durable email, analysis cost tracking | Not started |
| Git state | 4 commits. The chat, retrieval and evaluation work is **uncommitted** (MEASURED 2 Dec 2026): 31 modified tracked files (+1,016/−280 lines) and 152 untracked files (not counting these planning documents), including about 7,300 lines of Python/TypeScript (1,750 of them in `backend/app`), plus benchmark fixtures and results. That's a delivery risk: commit it in reviewed pieces before Phase 5 code starts |

## 2. Fixes that must not wait for Phase 8

| ID | Fix | Why early | Phase |
| --- | --- | --- | --- |
| E1 | Commit the uncommitted chat, retrieval and evaluation work in reviewed commits | A large working tree can't be reviewed, bisected or rolled back | **Done** (Phase 5A, local branch `phase-5a`) |
| E2 | Honest verification labels + quote-scoped number checks (AR-01, AR-02) | Users read "verified" as "correct". Highest legal-reliability risk found | **Done** (Phase 5A); entailment still unchecked |
| E3 | Analysis provider pinning (AR-04) | Consent integrity; drafting will reuse the same pattern | **Partly done** (Phase 5A); path-only changes need a schema change |
| E4 | Account deletion and data export | Expected by beta users handling confidential contracts; drafting adds more personal data | 5–6 (before a public beta) |
| E5 | Rate limits on re-extraction and page rendering (S-04) | A cheap DoS: each call runs up to 120 s of extraction or a render in the API | **Done** (Phase 5A), process-local |
| E6 | Encrypted off-site backups as a script default, not a doc note (S-06) | Backups hold every contract in clear (`scripts/backup.sh:21`) | Before private beta |
| E7 | Durable email (retry via the job table) and delivery monitoring | Sign-in depends only on email (AUDIT M7) | Before private beta |

## 3. Security and production readiness

Status of each control (VERIFIED in code unless marked):

| ID | Area | State | Private beta | Public launch |
| --- | --- | --- | --- | --- |
| S-01 | Authentication (passwordless codes, HMAC, limits, sessions) | Strong; 7-day absolute session, no idle timeout (AUDIT L3) | OK | Add idle timeout; consider passkeys |
| S-02 | Authorization and tenant isolation | Owner-scoped repositories, 404 for others, tests on every endpoint (AUDIT, SECURITY.md) | OK | OK; extend the same tests to drafts |
| S-03 | CSRF | Double-submit token on cookie requests; JSON content type enforced | OK | OK |
| S-04 | Abuse of expensive endpoints | **Phase 5A:** per-user rate limits and per-process concurrency caps (429 `server_busy`) on re-extraction and page images. Uploads still extract inside the request (bounded by the daily upload quota) | OK | Move limits to the DB when scaling out |
| S-05 | SSRF (custom AI endpoints) | Connect-time IP check, no redirects, no proxies (AUDIT H3) | OK | OK |
| S-06 | Backups | `pg_dump` + tar of storage, unencrypted by the script; encryption only advised in DEPLOYMENT.md | **Fix (E6)** | Fix + tested restore drill |
| S-07 | Encryption at rest | Not done by the application; user API keys Fernet-encrypted | Disk encryption on the VPS (operator) | Same, documented in the privacy policy |
| S-08 | AI provider consent | Chat and analysis pinned to mode + label (host:port) + model (Phase 5A). Path-only endpoint changes not detected | OK for beta | Add `provider_endpoint` column |
| S-09 | Prompt injection | Data blocks, no tools, verification. Interpretation can still be steered (AR-15, AUDIT M5) | Accept with disclaimer | Measure on the injection set; keep the disclaimer |
| S-10 | Confidentiality in logs | Type-only logging; 0 matches in a 1,272-line production log scan (AUDIT) | OK | Re-run the scan in CI on the E2E journey |
| S-11 | Data retention and deletion | Contracts deletable; **no account deletion, no export, no retention policy** (routes VERIFIED: only `GET/PATCH /auth/me`) | Operator-assisted deletion acceptable if written in the beta terms | **Blocker (E4)** |
| S-12 | Email reliability | Best effort, no retry (`services/email/sender.py:71-78`) | **Fix (E7)** | Fix + SPF/DKIM/DMARC verified |
| S-13 | Rate limiting topology | Per-IP limits in process (AUDIT M6) | OK (single process) | Move to the DB before scaling out |
| S-14 | Cost limits | Per-user and server-wide daily caps for analysis and chat | OK | Add per-account monthly caps and alerts |
| S-15 | Concurrency | One active analysis per contract; one pending chat reply per conversation; one worker | OK | Load test (not done; AUDIT "not covered") |
| S-16 | Streaming cancellation | Stop closes the provider stream; the reply is stored as stopped. A stopped stream may still be billed (SECURITY.md risk 12) | OK | OK |
| S-17 | Document parsing isolation | Child process with timeout and RLIMIT_AS (Linux only) | OK | OK |
| S-18 | PDF rendering isolation | In the API process, pixel-capped (AUDIT M9 open) | OK with E5 | Move into the isolation worker |
| S-19 | Dependencies | `npm audit --omit=dev` (2 Dec 2026): 1 high, `zod` < 4.6.6 (memory exhaustion on oversized constrained collections). Zod validates forms in the user's own browser only (INFERRED low real impact). **pip-audit not run**: not installed, and installing a tool was out of scope | Update zod | pip-audit + npm audit in CI |
| S-20 | Scanned pages | Disclosed in the API and UI before and after analysis (Phase 5A); the model isn't told yet | OK | OCR decision |
| S-21 | Legal-knowledge ingestion (new) | n/a until Phase 6b | – | Operator-only, checksums, human review |
| S-22 | Template poisoning (new) | n/a | – | Templates in the repo via code review; user templates owner-scoped |
| S-23 | Draft version isolation and immutability (new) | n/a | – | Owner + draft scoping on every query; no update path for versions |
| S-24 | Public API docs | `/api/docs` public (AUDIT L2) | OK | Disable in production |

**Drafting risk assessed separately from review:**
- **More sensitive input.** Drafting collects business terms and personal data of counterparties
  before any document exists.
- **Generated legal text users may sign.** This is the larger risk: a wrong clause becomes a
  binding obligation, whereas a wrong review finding is advice.
- **New attack surface:** templates, legal knowledge and exports.

Controls:
- the deterministic "never invent" checks;
- placeholders;
- approval states;
- high-risk flags;
- no statutory citations without verified sources;
- lawyer review of templates before public release (AI_CONTRACT_DRAFTING_DESIGN.md sections 7–10).

## 4. Phases

### Phase 5: AI reliability and accuracy

- **Objectives:** make what "verified" means truthful; make analysis cost measurable and lower;
  build the regression suite every later phase relies on.
- **Deliverables:**
  - P5-01 to P5-06 (first batch, PHASE_5_IMPLEMENTATION_PLAN.md);
  - analysis instrumentation;
  - cache-friendly analysis prompts (after an A/B);
  - explicit analysis options;
  - missing-clause cross-check;
  - the analysis scorer in CI;
  - English and bilingual sets;
  - the candidate P model A/B;
  - extraction tests for Word/LibreOffice PDFs.
- **Dependencies:** E1 (commit current work); budget approval for paid runs (about $60–110 in
  total, AI_EVALUATION_PLAN.md section 8).
- **Priority:** highest. Drafting reuses verification, consent pinning and evaluation.
- **Complexity:** medium; most items are small, local changes with tests.
- **Risks:**
  - stricter number checks raise warning noise (measure on stored outputs first);
  - prompt reordering could change quality (A/B before shipping).
- **Acceptance criteria:**
  - AR-01 to AR-04 and AR-10 fixed with tests;
  - analysis recall on set A not lower than 98.7% any-stated;
  - quote verification ≥ 97%;
  - cost per analysis recorded;
  - quality gates of AI_EVALUATION_PLAN.md section 9 automated.
- **Exit criteria:** Tier 0 regression in CI; one Tier 1 run per changed AI behaviour with results
  committed; documentation drift (AR-14) resolved.

### Phase 6: AI contract drafting (MVP)

- **Objectives:** NDA, service and consulting drafts in Arabic and English for the Saudi
  jurisdiction, with provenance, placeholders, deterministic checks and review by the existing
  analysis.
- **Deliverables:**
  - draft entities and migrations;
  - templates reviewed by a lawyer;
  - intake, questions, outline and generation;
  - the checks engine;
  - snapshot → analysis;
  - clause-level rewrite proposals;
  - DOCX export;
  - the drafting evaluation set.
- **Dependencies:**
  - Phase 5 (pinning, honest labels, evaluation suite);
  - decisions 1–7 in AI_CONTRACT_DRAFTING_DESIGN.md section 15;
  - a qualified reviewer for templates;
  - E4 (account deletion) before external users draft.
- **Priority:** high (product direction).
- **Complexity:** high; it is the largest new module.
- **Risks:**
  - invented terms;
  - users treating drafts as compliant;
  - Arabic DOCX rendering;
  - template quality.
- **Acceptance criteria:**
  - 0 invented values across the 30-scenario evaluation;
  - 100% placeholder discipline;
  - all blocking checks pass or are explicitly overridden;
  - round trip export → upload → analysis recovers the confirmed terms;
  - isolation and consent tests pass.
- **Exit criteria:** templates approved by a lawyer; a sample of drafts reviewed; MVP behind a
  feature flag for beta users.

### Phase 6b: legal knowledge base (can run in parallel with late Phase 6)

- **Objectives:** a verified, versioned source of statutory provisions before any draft cites
  law.
- **Deliverables:**
  - the `legal_sources`, `legal_provisions` and `knowledge_reviews` model;
  - the operator ingestion workflow;
  - the review UI (minimal);
  - citation verification.
- **Dependencies:** a legal adviser to confirm official sources, licensing and the reviewer role.
- **Priority:** medium (MVP drafts make no citations).
- **Complexity:** medium.
- **Risks:** outdated provisions, licensing, reviewer availability.
- **Acceptance criteria:** no provision cited without an unexpired review; source changes mark
  dependants for review.
- **Exit criteria:** one jurisdiction (SA) with the provisions used by MVP templates reviewed.

### Phase 7: contract editing, versioning and comparison

- **Objectives:** clause-level editing for drafts and uploaded contracts, immutable versions,
  redlines, accept/reject, re-analysis after changes.
- **Deliverables:**
  - conversion of uploaded contracts into the clause tree (reusing
    `contract_chat/segments.py`);
  - version compare by clause id;
  - redline view and change attribution;
  - accept or reject of AI proposals;
  - restore;
  - evidence invalidation (analysis and citations bound to a version);
  - DOCX export with tracked changes (decision).
- **Dependencies:** Phase 6 clause tree; AR-10 (stale marking) generalised.
- **Priority:** high after Phase 6.
- **Complexity:** high (diffing Arabic text, stable ids for uploaded documents).
- **Risks:** segmentation errors on irregular documents (the RAG audit warns that real scans and
  Word imports segment less cleanly than the benchmark).
- **Acceptance criteria:**
  - clause ids stable across edits;
  - a citation from version n is never shown as verified on version n+1 unless it re-verifies;
  - the redline matches a reference diff on test documents.
- **Exit criteria:** editing round trip measured on uploaded synthetic and real-format (Word,
  LibreOffice) documents.

### Phase 8: production hardening

- **Objectives:** operate safely at public scale.
- **Deliverables:**
  - OCR decision and implementation (Arabic + English), or a documented refusal;
  - rendering isolation;
  - IP limits in the DB;
  - session idle timeout;
  - per-account monthly AI caps and alerts;
  - load tests;
  - pip-audit and npm audit in CI;
  - third-party penetration test;
  - privacy policy and terms;
  - monitoring of the queue, errors and cost.
- **Dependencies:** Phases 5–7 stable.
- **Priority:** high before public launch.
- **Complexity:** medium.
- **Risks:** OCR quality on Arabic scans; cost of external tests.
- **Acceptance criteria:** S-01 to S-24 at "public launch" state; restore drill passed; load test
  at the target concurrency without errors.
- **Exit criteria:** no open High findings; external test report addressed.

### Phase 9: private beta

- **Objectives:** real users, invited, with signed beta terms, and measured quality on their usage
  patterns, never on their documents without consent.
- **Deliverables:**
  - invite-only registration (`ALLOW_REGISTRATION=false`);
  - an in-app feedback channel per finding and answer ("wrong", "missing", "helpful");
  - an operator usage dashboard (cost, latency, failures);
  - beta terms covering AI providers and retention.
- **Dependencies:** E2–E7; Phase 6 MVP behind a flag; private-beta items in section 3.
- **Priority:** after Phases 5–6.
- **Complexity:** low–medium.
- **Risks:** confidential documents sent to providers; support load; email deliverability.
- **Acceptance criteria:** at most 2% AI failure rate; no data-isolation incident; feedback
  triaged weekly.
- **Exit criteria:** quality and cost within the gates for 4 consecutive weeks; the legal
  adviser's sign-off on public positioning.

### Phase 10: contract lifecycle management

- **Objectives:** obligations, deadlines and renewals tracked after signature.
- **Deliverables:**
  - obligations, renewal and notice-deadline records created from verified analysis items (dates
    and obligations modules), confirmed by the user;
  - reminders through the job table (email);
  - a calendar view;
  - a renewal pipeline;
  - a template library;
  - a portfolio search.
- **Dependencies:** durable email (E7); Phase 7 versions (track which version is signed);
  analysis numeric checks (AR-02) so dates are trustworthy.
- **Priority:** medium.
- **Complexity:** medium.
- **Risks:** a missed reminder has legal consequences, so reminders need delivery guarantees and
  user confirmation of each date.
- **Acceptance criteria:** every tracked date is user-confirmed and linked to a verified quote;
  reminder delivery measured.
- **Exit criteria:** reminders delivered with ≥ 99.9% success over a month; no unconfirmed date
  tracked.

## 5. Dependencies at a glance

```
E1 commit ─► Phase 5 (labels, pinning, eval suite) ─► Phase 6 drafting MVP ─► Phase 7 editing/versions
                     │                                    │ └► Phase 6b legal knowledge
                     └► E4–E7 ─────────────► Phase 9 private beta ◄── Phase 8 hardening (public)
                                                            Phase 10 lifecycle ◄── E7, Phase 7, AR-02
```
