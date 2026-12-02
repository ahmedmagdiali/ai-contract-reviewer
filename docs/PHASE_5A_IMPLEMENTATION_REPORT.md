# Phase 5A Implementation Report: Reliability, Consent Integrity and Regression Foundation

*Date: 2 December 2026. Branch `phase-5a` (local, not pushed). No paid AI request, model change,
prompt change, retrieval change, migration or new dependency.*

## 1. Executive summary

- **Git baseline.** The previously uncommitted chat, retrieval and evaluation work is now in five
  reviewed local commits:
  - the scan found no secrets, environment files or local paths;
  - every intermediate commit passes the backend suite on a clean database;
  - baseline `44bede8`.
- **Honest evidence labels.** Analysis and chat no longer say "verified" or "supported" because a
  quote exists:
  - a found quote reads "Quote found on page N" / "الاقتباس موجود في الصفحة N";
  - each analysis explains once that this doesn't confirm the AI's interpretation;
  - items with any server warning carry "Needs review" / "يحتاج إلى مراجعة".
- **Numeric grounding is quote-scoped and covers more fields.**
  - Numbers missing from the contract are `unverified_fields`.
  - Numbers in the contract but not in the item's own quote are `not_in_quote_fields`.
  - Descriptions, obligations, clause summaries and the root date facts are now checked.
- **Ellipsis quotes must come from one clause.**
- **First deterministic contradiction check.** It flags an "unlimited liability" claim that cites
  a capped quote.
- **Consent pinning for analysis.** A run is refused before any AI call when the provider's mode,
  host/port or model changed after consent.
  - **Not fully fixed:** a path-only change on the same host is not detected. That needs a schema
    change (section 12).
- **Stale and incomplete coverage made visible.**
  - Results from an earlier extraction are marked stale.
  - Pages without readable text are shown before analysis, in the results, and beside
    missing-clause findings.
- **Expensive endpoints protected.** Re-extraction and page rendering have per-user rate limits
  and per-process concurrency caps.
- **Regression scorer.** `analysis_score.py` reproduces the audit baseline exactly and runs free in
  CI with gates.
- **Measured on the 24 stored synthetic analyses** (1,660 quotes):
  - the new rules change no quote's found/not-found status;
  - they remove 8 earlier numeric false positives;
  - they add 35 "not in the quoted text" warnings on 28 items. Each was reviewed: none marks a
    wrong number, and all are true statements that the number comes from another clause;
  - the contradiction rule fires on none of them.
- **Limits of these checks.** They are warnings with known blind spots. **They are not semantic
  verification**, and nothing here shows that an AI finding is legally correct.

## 2. Baseline Git commit (P5-00)

**Inspection (2 Dec 2026):**
- 31 modified tracked files and 152 untracked files on `main` at `fa1e9dd`.
- `backend/.env` and `frontend/.env.local` are ignored. No `.env` file was staged.
- **Secret scan** (patterns for OpenAI/AWS/GitHub/Slack keys, private keys, key/secret/password
  assignments): only the test placeholders `sk-proj-abcdef…3456` and `local-key-1234` matched, and
  both were already in `HEAD`. Values were masked during review.
- **Personal data:** only `example.com` test addresses and `benchmark@synthetic.invalid`.
- **Other checks:**
  - no local paths;
  - PDF fixtures carry no author or path metadata (32 HeadlessChrome PDFs, title `about:blank`);
  - every evaluation artifact is marked synthetic;
  - raw run output (`scripts/chat-eval/arabic_long/results/`) stays git-ignored.
- **Validation before committing:**
  - backend 295 passed / 9 skipped (live AI);
  - frontend lint, type-check and build pass;
  - `alembic current` = 0005 (head) and `alembic check` reports no drift.

**Commits on the new local branch `phase-5a`** (`main` untouched):

| Commit | Content | Backend tests at that commit |
| --- | --- | --- |
| `762c5c5` | Arabic PDF extraction fix (rtl.py + tests) | 176 passed (on a fresh temporary database; the shared test DB was already at migration 0005, unknown to this commit) |
| `9d38687` | Contract chat (backend, frontend, migrations 0004–0005, tests) | 279 passed |
| `d94e66e` | Paragraph-level context candidate (not wired) | 295 passed |
| `3635338` | Chat evaluation harness and long Arabic benchmark | 295 passed |
| **`44bede8`** | **Docs (baseline checkpoint)** | 295 passed |

The chat backend and frontend are one commit, because the frontend depends on the new API and
splitting them would leave a broken intermediate state.

## 3. Implemented tasks

| Task | What was done | Status |
| --- | --- | --- |
| P5-09 Analysis regression scorer | `scripts/chat-eval/arabic_long/analysis_score.py`, fixture `fixtures/analysis_pages.json.gz`, CI step, JSON report `scripts/chat-eval/PHASE_5A_ANALYSIS_SCORE.json` | Done |
| P5-02 Numeric grounding (AR-02) | `grounding.py`: quote-scoped numbers, more fields, root date facts, references ignored, number words and month names | Done, with known limits |
| P5-03 Ellipsis quotes (AR-03) | One-clause rule using `segments.py` boundaries; fragment ≥ 12 chars; ≤ 300-char gap on pages without headings | Done |
| Early P5-13 (AR-01 part 2) | `consistency.py`: `unlimited_claim_capped_quote` flag | Done (one rule) |
| P5-04 Consent pinning (AR-04) | Worker refuses a run whose destination changed; shared `matches_consent` with chat | Partly done (path-only gap) |
| P5-05 Stale analyses (AR-10) | `staleness.py`; `stale` in run responses; chat analysis map uses the same rule; UI banner | Done |
| Early AR-09 | `pages_without_text` on contract detail, re-extraction and run responses; consent dialog, results banner, missing-clause hedge | Partly done (no prompt note, no OCR) |
| P5-07 Rate limits | Per-user limits + per-process concurrency caps on re-extraction and page images | Done (process-local) |
| P5-01 Honest labels (AR-01 part 1) | Analysis and chat wording, "Needs review" badge, one-line explanation, new warnings, localised provider-changed error; `npm test` | Done |
| P5-06 Docs (AR-14) | README, ROADMAP, SECURITY, ARCHITECTURE, DEPLOYMENT, API corrected; dated notes on TECHNICAL_REPORT, AUDIT, CONTRACT_CHAT_OPTIMIZATION_AUDIT and the reliability audit | Done |
| Drafting design amendments | Immutable inputs per version, severity/override policy, semantic binding, snapshot lifecycle, accepted MVP directions | Done (documentation only) |
| Evaluation plan update | Stage gates, claim-level precision, misclassified kinds, existence vs support, clustered uncertainty, adjudication, untouched held-out | Done (documentation only) |

**Not implemented (out of scope or deferred):**
- prompt changes, including telling the model about unreadable pages;
- analysis usage instrumentation (P5-08, needs a migration);
- prompt-cache ordering (P5-10);
- the candidate P switch;
- OCR;
- drafting.

## 4. Files modified

**Implementation** (`git diff --stat 44bede8..9a6f5b8`: 35 files, +1,692/−109):

- **Backend, new files:**
  - `app/services/contract_analysis/consistency.py`
  - `app/services/contract_analysis/staleness.py`
- **Backend, changed files:**
  - `app/services/contract_analysis/grounding.py`, `engine.py`
  - `app/services/ai/resolver.py`
  - `app/services/chat.py`
  - `app/services/contract_chat/analysis_map.py`
  - `app/services/analysis.py`, `contracts.py`, `rate_limiter.py`
  - `app/repositories/contracts.py`
  - `app/schemas/analysis.py`, `contract.py`
  - `app/api/routes/contracts.py`
  - `app/core/config.py`
  - `app/dependencies/services.py`
- **Backend tests:**
  - new: `test_grounding_reliability.py` (29), `test_analysis_consent.py` (8 + 1 xfail),
    `test_analysis_freshness.py` (7), `test_document_limits.py` (6);
  - changed: `conftest.py` (clears the new limits cache).
- **Frontend:**
  - new: `src/lib/evidence.ts`, `tests/evidence.test.mjs` (8);
  - changed: `components/analysis/source-quote.tsx`, `analysis-sections.tsx`, `analysis-panel.tsx`,
    `start-analysis-button.tsx`, the analysis page, both dictionaries, `types/api.ts`,
    `package.json` (`test` script only; no dependency).
- **Evaluation:**
  - `scripts/chat-eval/arabic_long/analysis_score.py`
  - `fixtures/analysis_pages.json.gz` (194 KB)
- **CI:** `.github/workflows/ci.yml` (selfcheck, scorer, `npm test`).

**Documentation commit:**
- `README.md`
- `docs/`: `ROADMAP.md`, `SECURITY.md`, `ARCHITECTURE.md`, `DEPLOYMENT.md`, `API.md`,
  `TECHNICAL_REPORT.md`, `AUDIT.md`, `CONTRACT_CHAT_OPTIMIZATION_AUDIT.md`,
  `AI_ANALYSIS_RELIABILITY_AUDIT.md`, `AI_CONTRACT_DRAFTING_DESIGN.md`, `AI_EVALUATION_PLAN.md`,
  `PHASE_5_IMPLEMENTATION_PLAN.md`, `PRODUCT_EXPANSION_ROADMAP.md`, this report
- `scripts/chat-eval/README.md`
- `scripts/chat-eval/PHASE_5A_ANALYSIS_SCORE.json`

## 5. Grounding reproductions, before and after

The cases are those of AI_ANALYSIS_RELIABILITY_AUDIT.md section 8. Synthetic text, run locally;
each is now a unit test.

| Case | Before (commit `44bede8`) | After |
| --- | --- | --- |
| R1 "Unlimited liability" citing "shall not exceed 50,000 SAR" | `source_verified: true`, no flag | `source_verified: true`, `review_flags: ["unlimited_claim_capped_quote"]`. Title and risk level unchanged |
| R2 `notice_period: "45 days before expiry"` (not in the contract) | Not checked | `unverified_fields: ["notice_period"]` |
| R3 `date_text: "60 days"` quoting the 90-day renewal clause | `unverified_fields: []` (60 is elsewhere on the page) | `not_in_quote_fields: ["date_text"]` |
| R4 "Either party may terminate ... 90 days" | `source_verified: true` | `source_verified: false` (7-character fragment) |
| R5 description "capped at 5,000,000 SAR" quoting 50,000 | Not checked | `unverified_fields: ["description"]` |

## 6. Analysis regression metrics

Source: `PYTHONPATH=.:../scripts/chat-eval/arabic_long python ../scripts/chat-eval/arabic_long/analysis_score.py --reground`
run from `backend/`; the report is `scripts/chat-eval/PHASE_5A_ANALYSIS_SCORE.json`. The data are
24 stored gpt-5-mini analyses of synthetic Arabic contracts (one run, default reasoning) and 304
ground-truth facts.

**The audit baseline is reproduced exactly** from the stored annotations:

| Metric | Audit | Reproduced |
| --- | --- | --- |
| Facts / completed analyses | 304 / 24 | 304 / 24 |
| Item-stated recall | 93.1% | 93.1% |
| Any-stated recall | 98.7% | 98.7% |
| Clause-cited coverage | 99.7% | 99.7% |
| Quotes found | 1,630 / 1,660 | 1,630 / 1,660 |

**Additional metrics (stored annotations = re-grounded, since the model outputs are the same):**
- **Critical fact recall:** 157/157 any-stated, clause-cited 100%.
- **Major facts:**
  - any-stated 97.3%; the misses are the 4 "duration" facts, all quoted. Likely scorer limits:
    split date and term items, and Hijri dates;
  - clause-cited 99.3%.
- **Missing-clause accuracy:**

  | Clause | Correctly reported missing | Not reported | False "missing" | Correctly present |
  | --- | --- | --- | --- | --- |
  | Force majeure | 5 | 1 | 0 | 18 |
  | Liability cap | 3 | 0 | 0 | 21 |

**What the metrics mean:**

| Metric | What it measures | What it does **not** measure |
| --- | --- | --- |
| Quote existence (98.19%) | The quoted words occur in the document | Whether the claim is right |
| Clause-cited coverage (99.7%) | A found quote overlaps the fact's clause | Semantic correctness of the attached claim |
| Fact recall | The fact's required elements appear in the analysis (regex, scorer v2) | Whether the analysis also says wrong things |
| Claim entailment | **Not measured** (null in the report) | |
| Fact precision | **Not measured** (null in the report) | |

**Methodology notes:**
- **Frozen page text.** Re-grounding needs the page text the analyses were grounded against.
  - Re-extracting the committed PDFs with today's code gives 582/1,660 found quotes. Commit
    `762c5c5` changed extraction (it removes Chrome's placeholder spaces, e.g. "المز وّد" →
    "المزوّد"), and the stored quotes copy the old text.
  - Extracting with the `rtl.py` of `fa1e9dd` reproduces every stored annotation (1,630/1,660, 0
    item differences). That text is the committed fixture.
  - `--current-extraction` remains available as a report-only check.
  - **Implication outside the benchmark:** production contracts re-extracted after an extraction
    change will have stale analyses. That is now flagged (P5-05).
- **Replay only.** Replaying stored outputs tests deterministic verification changes. It does not
  test a changed model or prompt.

## 7. New warnings on the stored analyses

Each item counts once per field: 1,356 quoted items have at least one checked field (1,130 before,
because descriptions etc. weren't checked).

| Warning | Before | After | Change |
| --- | --- | --- | --- |
| `unverified_fields` (number not in the document, page-scoped before) | 10 items | **0** | 8 false positives removed; 2 reclassified |
| `not_in_quote_fields` (in the contract, not in the item's quote) | n/a | **28 items, 35 fields**: title 11, description 15, summary 6, deadline 2, obligation 1 (2.1% of checked items) | New |
| Root date facts not in the contract | n/a | 0 of 48 checked roots | New |
| `review_flags` | n/a | 0 | New |
| Quotes found | 1,630 | 1,630 | No change; only 3 stored quotes use "…", all still found |

**The 10 earlier warnings, reviewed one by one:**
- **8 were false positives:**
  - 4 ISO dates against prose with a month name ("1 يوليو 2027"), now handled by month names;
  - 3 deadlines "10 أيام" against "عشرة أيام", now handled by single number words;
  - 1 "(صفحة 3)" page reference, now ignored.
- **2 combine numbers from two clauses.** Both numbers are elsewhere in the contract, so they are
  now `not_in_quote_fields`.

**The 28 new warnings, reviewed one by one** (the list is in the JSON report):

| Kind | Items | Example | Verdict |
| --- | --- | --- | --- |
| Conflict findings quoting one side of the conflict | 13 | "تعارض في مهلة سداد الفواتير (30 يوماً مقابل 45 يوماً)" quoting the 45-day note | Correct finding; true statement that 30 isn't in the quote |
| Summaries or descriptions combining several clauses | 11 | A clause summary with the term, termination notice and renewal notice, quoting the term clause | Correct content; true statement |
| Notice period defined in another article (cross-reference) | 4 | Renewal "مهلة إشعار 120 يوماً" quoting "خلال مهلة الإشعار المحددة في المادة…" | Value matches the ground truth in all 4 (90, 60, 120, 120) |

- **On this benchmark, 0 of 28 warnings mark a wrong number.** In the sense of error detection
  they are false positives. As statements ("this number is not in the quoted text") they are
  accurate.
- **Wording.** The UI wording is therefore informational ("may come from another clause. Check
  against the document"), not an error claim.
- **What isn't shown yet.** That the rule catches real errors in practice: the stored outputs
  contain no seeded wrong numbers. It is shown only by the synthetic unit cases R2, R3 and R5.
- **Contradiction rule.** It fired 0 times on 1,630 found quotes, so no false positives here. Its
  true-positive ability is likewise shown only on unit cases.

## 8. False positives and known limitations

**Numbers:**
- A number present in the quote is accepted even if it belongs to another mechanism in the same
  sentence. Quote scope narrows the risk; it doesn't prove the binding.
- Amounts written as compound words ("خمسون ألف") aren't parsed; single number words and month
  names are.
- Hijri month names with two words (ربيع الأول, جمادى الآخرة) aren't mapped, and "صفر" is
  deliberately skipped (it also means zero).
- Reference stripping treats "و" after a reference as a list continuation, so in "البند 5 و30
  يوماً" the 30 would be ignored.
- Chat answers keep their existing contract-wide number check (user numbers allowed, calculations
  labelled for `mixed`). Chat citations carry no claim fields, so the new field checks don't apply
  to chat.

**Ellipsis quotes:**
- Clause boundaries come from `segments.py` heading and numbered-line rules. On pages without
  recognised headings, a 300-character distance rule applies instead.
- An ellipsis across numbered sub-clauses of one article is rejected (they are separate units).

**Contradiction rule:**
- It covers one pattern only: an unlimited-liability claim against a capped quote.
- It stays silent when the quote has any exception wording (including "ولا"), when the claim is
  about indemnity, fraud, gross negligence, confidentiality, data or IP, or when claim and quote
  name different parties (fixed role vocabulary).
- It misses contradictions phrased differently, the wrong party, wrong conditions and wrong risk
  levels.

**Consent:**
- A path-only change to an endpoint on the same host is not detected (section 9, strict xfail
  test).

**Staleness:**
- A re-extraction committed in the instant between `started_at` and the worker's page read marks
  the run stale although it read the new text (the safe direction).

**Unreadable pages:**
- "No readable text" means fewer than 20 non-whitespace characters, the same threshold as the
  document-level scanned check. A page holding only a footer counts as unreadable (a conservative
  warning).

**Rate limits:**
- They are in memory and per process (like the auth IP limits); with several API processes each
  keeps its own counters.
- Uploads still extract inside the request; they are bounded by the upload quotas, not by the new
  caps.

## 9. Security and consent results

**Consent pinning (`tests/test_analysis_consent.py`):** every refusal makes no AI call and ends the
run `failed` with a fixed, localised message.

| Required case | Result |
| --- | --- |
| Account changes provider after queueing (system → own OpenAI key) | Refused, 0 AI calls |
| Custom endpoint changes after queueing (`localhost:11434` → `127.0.0.1:8080`) | Refused |
| Custom model changes | Refused |
| Operator changes the default model | Refused |
| Operator changes the default destination (`a.example.com` → `b.example.com`) | Refused |
| Operator switches the default to the development provider | Refused |
| Same destination, rotated key | Runs (7 module calls) |
| Unchanged default provider | Runs normally |
| Custom endpoint path change on the same host | **Not detected**: strict `xfail` (`test_custom_endpoint_path_change_on_the_same_host_is_refused`) |

**Why the path gap remains:**
- The run stores `provider_mode`, `provider_label` and `model`.
- `provider_label` is built from the URL's host and port only (`resolver._label`). Scheme and path
  aren't recorded, so the label isn't a canonical endpoint identity.
- Putting the full URL into the user-visible label was rejected: operator gateway paths can
  contain deployment names or tokens.

**Smallest fix (needs approval, not done):**
- A nullable `provider_endpoint` column (canonical `scheme://host:port/path`, no credentials, no
  query) on `analysis_runs` and `chat_conversations`, compared in `matches_consent`.
- Legacy rows (null) fall back to today's comparison.

**Other security checks:**
- **Isolation:** another user's contract, run, staleness and coverage still return 404
  (`test_other_users_cannot_read_staleness_or_coverage`, the existing isolation tests).
- **Limits are applied after ownership.** A user who exhausted their limit still gets 404, not
  429, for another user's ids (`test_ownership_is_checked_before_limits`).
- **Thread exhaustion.**
  - Per-user limits alone don't prevent it: many users, or one user with many accounts, can still
    fill the default thread pool of about 40 threads with 120-second re-extractions.
  - Process-wide caps (2 re-extractions, 4 renders) refuse extra requests with 429 `server_busy`
    instead of queueing, so they can never hold more than 6 threads.
  - Refusals don't consume the user's rate budget, and slots are released on errors (tests).
- **Logging.** The new code logs ids and statuses only (`analysis_provider_changed` logs run id
  and mode).

## 10. Test results

| Suite | Result |
| --- | --- |
| Backend `pytest` (full, real PostgreSQL) | **345 passed, 9 skipped, 1 xfailed** (295 before; +50 new). Skipped: live AI tests (`RUN_LIVE_AI` unset). Xfail: the documented path-only consent gap |
| Chat, analysis, grounding, consent, ownership, extraction tests | Included above, all passing |
| `analysis_score.py --reground` | Gates PASS (exit 0); a forced stricter gate exits 1 (checked) |
| Benchmark selfcheck | 409 facts, 0 problems |
| Frontend `npm test` (node --test, new) | 8 passed |
| Frontend lint / `tsc --noEmit` / production build | Pass / pass / pass |
| `alembic check` | No new upgrade operations (no schema change) |
| Intermediate commits (each in a clean worktree) | 176 → 279 → 295 → 295 → 295 (baseline); 295 → 324 → 332 → 345 (implementation) |

No test was removed or weakened. The existing grounding tests pass unchanged; the only test edited
is `conftest.py`, which clears the new limits cache between tests.

## 11. Git commits

| Commit | Message |
| --- | --- |
| `762c5c5` | Arabic PDF extraction: placeholder spaces and alef-first lam-alef ligatures |
| `9d38687` | Contract chat: streamed, verified answers with consent pinning and usage tracking |
| `d94e66e` | Paragraph-level chat context candidate (not wired into the chat service) |
| `3635338` | Chat evaluation harness and long Arabic benchmark |
| `44bede8` | Docs: chat, evaluation and Phase 5 planning documents (**baseline**) |
| `82dd382` | Free analysis regression scorer (P5-09) |
| `43c6fdc` | Grounding: quote-scoped numbers, one-clause ellipsis quotes, claim/quote contradiction flag |
| `130ecfb` | Pin analysis runs to the consented AI destination (P5-04) |
| `bcd4c8d` | Stale analyses, unreadable-page disclosure, limits on expensive document endpoints |
| `9a6f5b8` | UI: honest evidence labels, review warnings, stale and unreadable-page notices |
| (next) | Docs: Phase 5A report, status updates and documentation drift |

Nothing was pushed, and no history was rewritten.

## 12. Remaining findings

| Finding | State after 5A |
| --- | --- |
| AR-01 | Partly fixed: labels and one rule. No general entailment check; a found quote can still carry a wrong claim |
| AR-02 | Fixed for the listed fields; binding a number to its mechanism is not proven |
| AR-03 | Fixed |
| AR-04 | Partly fixed: path-only endpoint changes need the `provider_endpoint` column (approval required) |
| AR-09 | Partly fixed: disclosed to the user, not to the model; no OCR |
| AR-10 | Fixed |
| AR-05/06/07 (analysis cost, options, usage) | Open |
| AR-08 (cross-module consistency) | Open, apart from the R1 rule |
| AR-11/12/15/16 | Open |
| S-11 account deletion/export, S-06 backups, S-12 email retries | Open (before beta or public launch, per the roadmap) |
| S-19 dependency audit | Open: zod advisory; pip-audit not run |

## 13. Updated task statuses

Recorded in PHASE_5_IMPLEMENTATION_PLAN.md ("Task status") and PRODUCT_EXPANSION_ROADMAP.md
(sections 2 and 3):
- **Done:** P5-00, P5-01, P5-02, P5-03, P5-05, P5-06, P5-07, P5-09.
- **Partly done:** P5-04, P5-12, P5-13.
- **Not started:** the rest.

## 14. Design decisions made during implementation

1. **Document-scope `unverified_fields`.** The field used to mean "not on the cited page"; it now
   means "not anywhere in the contract", which matches its UI text ("Not found in the contract
   text"). Numbers that are in the contract but not in the quote get the new `not_in_quote_fields`.
   The public field name and shape are unchanged; a page-scope failure now shows the weaker
   warning instead.
2. **Descriptive fields only add `unverified_fields` when they contain numbers.** Items without
   numeric content keep their previous shape (existing tests and stored outputs unchanged).
3. **Clause boundaries for "…" reuse `segments.py`.** Grounding now imports it from
   `contract_chat`; it has no other dependencies. No retrieval behaviour changed.
4. **Staleness uses `started_at`, not `created_at`.** A run queued before a re-extraction but
   processed after it read the new text and is current. Chat's analysis map now uses the same rule:
   such a run is used as a page map, where it was previously ignored. This is a consistency fix,
   not a retrieval strategy change. Finished runs without `started_at` fall back to `created_at`.
5. **Concurrency caps refuse rather than queue.** A waiting request would hold the thread the cap
   protects.
6. **A frozen analysis-time page text fixture** (194 KB, gzip) instead of re-extracting at scoring
   time, so re-grounding isolates verification changes from extraction changes.
7. **No frontend test framework.** Node's built-in runner imports the TypeScript modules directly
   (type stripping), so `npm test` adds no dependency.
8. **Consent comparison stays on the label.** The label holds host and port. The full URL wasn't
   moved into it, because gateway paths can be sensitive; the schema change is proposed instead.

## 15. Recommended Phase 5B scope

In priority order, each needing the approval noted:
1. **`provider_endpoint` column** for `analysis_runs` and `chat_conversations`, closing the
   path-only consent gap. It is a migration, so it needs approval. Free.
2. **Analysis usage and cost recording (P5-08).** A migration; free.
3. **Tell the model about unreadable pages (AR-09 prompt part)** and **cache-friendly prompt order
   with `prompt_cache_key` (P5-10).** These are production prompt changes; run them as one paid
   A/B on set A, about $6–8 within an approved cap.
4. **Explicit analysis reasoning, output ceiling and no timeout retries (P5-11).** Paid
   evaluation, about $8–12.
5. **Cross-module consistency (rest of P5-13).** Missing clause vs a found clause of the same
   category. Free, deterministic, measured with the scorer.
6. **Candidate P chat A/B (P5-14).** About $0.40.
7. **Account deletion and export (E4) and encrypted backups (E6)** before any external beta.
8. **zod update and pip-audit/npm audit in CI (P5-17).** A dependency change; needs approval.
9. **Claim-level precision and support labelling** on a sample, per the revised evaluation plan.
   Human time, no AI cost.
