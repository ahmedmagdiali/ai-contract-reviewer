# Phase 5 Implementation Plan: AI Reliability and Accuracy

*Date: 2 December 2026.*

- *Status (updated 4 December 2026): **Phase 5A done** (PHASE_5A_IMPLEMENTATION_REPORT.md); **Phase 5B
  free batch done** (PHASE_5B_IMPLEMENTATION_REPORT.md): P5-04 completed, P5-08, more of P5-13 and P5-17.
  Paid evaluations (P5-10, P5-11, P5-14, the P5-12 prompt note) were not approved and remain plan only.*

## Task status

| Task | Status | Notes |
| --- | --- | --- |
| P5-00 Git baseline | **Done** | Branch `phase-5a`, 5 baseline commits; baseline `44bede8` |
| P5-01 Honest labels | **Done** | Analysis and chat; `npm test` checks the wording |
| P5-02 Numeric grounding | **Done, with known limits** | A number in the quote may still belong to another mechanism; amounts in words beyond single words aren't parsed |
| P5-03 Ellipsis hardening | **Done** | Clause boundaries from `segments.py`; distance rule without headings |
| P5-04 Consent pinning | **Done** (5B) | Endpoint fingerprint (SHA-256 of scheme/host/port/path) on runs and chats, migration 0006. A query-string-only change isn't distinguished |
| P5-05 Stale analyses | **Done** | `started_at`-based rule, shared with chat |
| P5-06 Documentation drift | **Done** | Living docs corrected; dated notes on historical reports |
| P5-07 Rate limits | **Done** | Plus per-process concurrency caps; process-local |
| P5-09 Analysis scorer | **Done** | In CI with gates; frozen analysis-time page text fixture |
| P5-12 Disclose pages without text | **Partly done (UI/API, pulled forward)** | Prompt note deferred (needs approval + paid check) |
| P5-13 Consistency checks | **Partly done** | `unlimited_claim_capped_quote` (5A); `missing_clause_found` cross-module rule (5B, 0 of 220 stored items flagged). Other cross-module pairs remain |
| P5-08 Analysis usage and cost | **Done** (5B) | Cached/reasoning tokens and estimated cost per module result, migration 0007; not shown in the UI |
| P5-17 Dependency hygiene | **Done** (5B) | zod 4.6.7; `pip-audit` and `npm audit` CI job; both clean on 4 Dec 2026 |
| P5-10, P5-11, P5-14 | Not started | Paid evaluations, not approved |
| P5-15, P5-16, P5-18 to P5-20 | Not started | Later |
- *Finding ids (AR-xx, S-xx) refer to AI_ANALYSIS_RELIABILITY_AUDIT.md and
  PRODUCT_EXPANSION_ROADMAP.md section 3.*
- *Complexity scale:*
  - S: under a day;
  - M: 1–3 days;
  - L: more than 3 days.

## Recommended first batch

**P5-00, P5-01, P5-02, P5-03, P5-04, P5-05, P5-06, P5-07 and P5-09.**

**Why these:**
- They close the two High findings (what "verified" means, number checks), consent integrity and
  a cheap DoS.
- They need no migration, no prompt change, no model change, no new dependency and no paid AI
  call.
- Every one is measurable for free, by re-grounding the 24 stored analyses and running the unit
  tests.
- Each can be reverted independently.

**Estimated effort:** about 5–7 developer-days.

## Backlog (priority order)

### P5-00: Commit the current working tree in reviewed pieces

| Field | Content |
| --- | --- |
| Problem | Chat, retrieval and evaluation work is uncommitted: 31 modified tracked files (+1,016/−280) and 152 untracked files (about 7,300 lines of source) |
| Evidence | `git status` and `git diff --shortstat`, 2 Dec 2026 (roadmap section 1) |
| Solution | Split into reviewable commits: chat backend, chat frontend, migrations 0004–0005, evaluation scripts and fixtures, retrieval candidate P (not wired), docs. Run the full test suite on each |
| Benefit | Review, bisect and rollback become possible; Phase 5 diffs stay small |
| Files | Whole tree |
| Dependencies | Owner's approval to commit (this audit didn't commit) |
| Complexity | S |
| Security | Check that no `.env`, keys, or result files containing provider output with secrets are added. `.gitignore` already excludes `.env` |
| Tests | `pytest` (295 passed today), frontend lint, type-check and build |
| Acceptance | Clean `git status`; CI green |
| Rollback | n/a |

### P5-01: Honest verification labels (AR-01, part 1)

| Field | Content |
| --- | --- |
| Problem | A verified quote is shown like a verified finding; the claim itself isn't checked |
| Evidence | `frontend/src/components/analysis/source-quote.tsx:48-55`; reproduction R1 (audit section 8) |
| Solution | Label verified quotes "Quote found on page N" / "الاقتباس موجود في الصفحة N", with one line: "The interpretation is the AI's; check it against the quote". Same wording in chat citations. No backend change |
| Benefit | Removes the main way users over-trust output |
| Files | `source-quote.tsx`, chat citation component, `lib/i18n/dictionaries/{en,ar}.ts` |
| Dependencies | None |
| Complexity | S |
| Security | None (copy only) |
| Tests | Component test or snapshot asserting the label text; i18n key parity (existing typed dictionaries) |
| Acceptance | No UI string uses "verified" for an item whose only check is quote existence. Arabic and English reviewed by a native speaker |
| Rollback | Revert commit |

### P5-02: Quote-scoped and extended number checks (AR-02)

| Field | Content |
| --- | --- |
| Problem | Numbers are checked against the whole page, and several factual fields aren't checked at all |
| Evidence | `backend/app/services/contract_analysis/grounding.py:25`, `:75-79`, `:88-95`; reproductions R2, R3, R5 |
| Solution | (1) For quoted items, numbers in factual fields must appear in the item's own quote. If not in the quote but on the page, the field is listed as `not_in_quote_fields` (a weaker warning); if not on the page, it stays in `unverified_fields` as today. (2) Add `description` (quoted items), `obligation`, and the root `DatesOutput.term_length`, `notice_period` and `renewal_terms` (checked against the whole contract). (3) UI: show `not_in_quote_fields` as "this number isn't in the quoted text" |
| Benefit | Catches wrong caps, notice periods and amounts that currently pass |
| Files | `grounding.py`, `source-quote.tsx`, `analysis-sections.tsx`, i18n, `types/api.ts` |
| Dependencies | P5-09 (to measure the flag rate before shipping) |
| Complexity | M |
| Security | None; reduces the risk of trusting wrong output |
| Tests | One test per reproduction (R2, R3, R5); Arabic-Indic digits; Hijri date; "5,000" vs "5000"; numbers in the user's question (chat) still allowed; existing grounding tests unchanged |
| Acceptance | R2, R3 and R5 flagged. Re-grounding the 24 stored analyses: newly flagged items ≤ 5%, each reviewed and classified (real mismatch, or normalisation gap fixed or documented). The quote verification rate is unchanged |
| Rollback | Revert commit. Stored results keep the flags written at run time; no data migration |

### P5-03: Ellipsis quote hardening (AR-03)

| Field | Content |
| --- | --- |
| Problem | Fragments joined by "…" can come from unrelated clauses |
| Evidence | `grounding.py:23`, `:38-49`; reproduction R4 |
| Solution | At least 12 normalised characters per fragment; at most about 300 characters between consecutive fragments (a constant, tuned on stored outputs) |
| Benefit | A stitched quote can't pass as one passage |
| Files | `grounding.py` |
| Dependencies | P5-09 |
| Complexity | S |
| Security | None |
| Tests | Within-clause ellipsis verified; cross-clause ellipsis not verified; short-fragment quote not verified |
| Acceptance | R4 unverified; verification rate on stored analyses drops ≤ 0.5 point, with every change reviewed |
| Rollback | Revert commit |

### P5-04: Pin analysis to the consented provider (AR-04)

| Field | Content |
| --- | --- |
| Problem | The worker sends the contract to whatever provider the owner has at run time, not the one named in the consent dialog |
| Evidence | `backend/app/services/analysis.py:63-84`; `backend/app/services/contract_analysis/engine.py:68-69`; compare `services/chat.py:262-271` |
| Solution | After resolving, compare `(mode, label, model)` with the run snapshot. If they differ, fail the run with "Your AI provider changed since you started this analysis. Start it again to use the new provider." before any AI call. Keep re-validating custom endpoints |
| Benefit | Consent and the stored audit record are always accurate; the pattern is reused by drafting |
| Files | `engine.py`, `tests/test_analysis.py` |
| Dependencies | None |
| Complexity | S |
| Security | Closes a consent-integrity gap |
| Tests | `test_analysis_refused_if_provider_changed_after_consent` (fake provider asserts no call); `test_operator_model_change_between_queue_and_run_is_refused` |
| Acceptance | Both tests pass; existing analysis tests unchanged |
| Rollback | Revert commit |

### P5-05: Mark analyses stale after re-extraction (AR-10)

| Field | Content |
| --- | --- |
| Problem | Results computed against old page text are shown without warning after re-extraction |
| Evidence | `services/contracts.py:138-142`; chat already ignores such runs (`contract_chat/analysis_map.py:35-36`) |
| Solution | Add `stale: bool` to the run read schemas (computed: `run.created_at < contract.extracted_at`); show a banner with "Run again" |
| Benefit | No outdated quotes or page links presented as current |
| Files | `schemas/analysis.py`, `api/routes/analysis.py` or the service, `analysis-panel.tsx`, i18n, `types/api.ts` |
| Dependencies | None |
| Complexity | S |
| Security | None |
| Tests | Stale after re-extract; not stale for a run created after extraction |
| Acceptance | Tests pass; banner shown in both locales |
| Rollback | Revert commit (computed field, no schema change) |

### P5-06: Fix documentation drift (AR-14)

| Field | Content |
| --- | --- |
| Problem | 15 documented statements contradict the code (audit AR-14 table) |
| Evidence | AR-14 table with file:line references |
| Solution | Correct README status and privacy text, ROADMAP settings, table and checklist claims, SECURITY.md risks 11 and 13, the ARCHITECTURE tree and analysis context note, the DEPLOYMENT default, TECHNICAL_REPORT counts, the CONTRACT_CHAT_OPTIMIZATION_AUDIT status line and the API `kind` field. Link the new Phase 5 documents |
| Benefit | Docs can be trusted again; fewer wrong operator settings |
| Files | `README.md`, `docs/*.md` |
| Dependencies | P5-00 (so docs describe committed code) |
| Complexity | S |
| Security | None |
| Tests | `test_documented_production_env_example_is_valid` still passes |
| Acceptance | Every AR-14 row resolved |
| Rollback | Revert commit |

### P5-07: Rate limits for re-extraction and page rendering (S-04)

| Field | Content |
| --- | --- |
| Problem | `POST /contracts/{id}/extract` (up to 120 s of isolated extraction, synchronous in the request) and page rendering have no limits |
| Evidence | `api/routes/contracts.py:53-75`; `services/contracts.py:138-142`, `:172-182` |
| Solution | Per-user limits using the existing `RateLimiter` (as for AI connection tests). For example, 10 re-extractions per hour per user, and 120 page images per minute per user, configurable. Return the standard 429 |
| Benefit | Removes a cheap way to exhaust the API thread pool |
| Files | `services/contracts.py` or a dependency, `core/config.py` (new settings with defaults), `dependencies/services.py`, tests |
| Dependencies | None |
| Complexity | S |
| Security | Availability. The limiter is per process (same caveat as S-13) |
| Tests | 429 after the limit; another user unaffected |
| Acceptance | Tests pass; defaults documented in DEPLOYMENT.md |
| Rollback | Revert commit, or raise the limits through settings |

### P5-08: Record analysis usage and cost (AR-07)

| Field | Content |
| --- | --- |
| Problem | Cached tokens, reasoning tokens and cost aren't stored for analysis |
| Evidence | `models/analysis.py:75-77`; `engine.py:46-53` |
| Solution | Migration 0006 adding `cached_input_tokens`, `reasoning_tokens` and `cost_usd` to `analysis_results`; fill them from `Generation` and `estimate_cost_usd`; show the total per run to the owner (optional) |
| Benefit | The cost per analysis becomes measured, which is a prerequisite for P5-10 and P5-11 |
| Files | migration, `models/analysis.py`, `engine.py`, `schemas/analysis.py` |
| Dependencies | Approval of a schema change |
| Complexity | S |
| Security | None (no content) |
| Tests | Usage stored; null when unknown; cost only for OpenAI API runs (mirror chat) |
| Acceptance | Migration upgrade, downgrade and upgrade pass; `alembic check` clean |
| Rollback | Downgrade migration (additive columns) |

### P5-09: Analysis scorer in CI (AR-13)

| Field | Content |
| --- | --- |
| Problem | Analysis quality has no regression measurement |
| Evidence | Audit section 4: first scoring of stored analyses, done ad hoc |
| Solution | `scripts/chat-eval/arabic_long/analysis_score.py` (from audit section 8), producing recall by category, clause-cited rate, verification rate, missing-clause accuracy, and a re-grounding mode that re-runs `ground_output` on stored outputs with the current code. Add to CI as a free check with thresholds |
| Benefit | Every grounding or prompt change gets a before/after number for free |
| Files | New script; CI workflow; scripts README |
| Dependencies | None |
| Complexity | S |
| Security | Synthetic fixtures only |
| Tests | The script itself runs in CI; thresholds: any-stated ≥ 98%, clause-cited ≥ 99%, verification ≥ 97% |
| Acceptance | CI fails when a threshold is broken |
| Rollback | Remove the CI step |

### P5-10: Cache-friendly analysis prompts (AR-05)

| Field | Content |
| --- | --- |
| Problem | Module-specific system prompts placed before the contract prevent prefix caching across 7 calls |
| Evidence | `contract_analysis/prompting.py:20-22`; `engine.py:85`; 44.7k input tokens per module on 48 pages (MEASURED) |
| Solution | Constant system message, then the contract, then the module task; `prompt_cache_key` per contract on the OpenAI API; measure cache hits with concurrency 3, and with one warm-up call followed by 6 parallel calls |
| Benefit | ESTIMATE: up to about 38% lower cost on long contracts; must be measured |
| Files | `prompting.py`, `engine.py`, `modules.py` (version bump) |
| Dependencies | P5-08 (to see cached tokens); approval of a production prompt change; paid A/B (≈ $6–8) |
| Complexity | M |
| Security | Unchanged: the contract stays in the user message, and the rules stay in the system message |
| Tests | Unit test of prompt structure; A/B on set A with 2 repeats each |
| Acceptance | Recall within 1 point of baseline with no new critical misses; ≥ 50% of input tokens cached on calls 2–7 |
| Rollback | Revert (stored results carry the module version) |

### P5-11: Explicit analysis generation options and retry policy (AR-06)

| Field | Content |
| --- | --- |
| Problem | Default reasoning effort, no output ceiling, timeouts retried (possible double billing) |
| Evidence | `engine.py:84-86`; `ai/resolver.py:76-77`; measured output up to 15,300 tokens per module |
| Solution | Settings `AI_ANALYSIS_REASONING_EFFORT` and `AI_ANALYSIS_MAX_OUTPUT_TOKENS` (defaults from the evaluation, not assumed); SDK retries limited to 429/5xx/connection errors |
| Benefit | Predictable cost and latency |
| Files | `core/config.py`, `engine.py`, `ai/openai_provider.py` (retry classification) |
| Dependencies | P5-08; paid evaluation of 2–3 effort levels (≈ $8–12) |
| Complexity | M |
| Security | Cost control |
| Tests | Options sent only to the OpenAI API (mirror `test_ai_options.py`); timeout not retried |
| Acceptance | Gates of AI_EVALUATION_PLAN.md section 9 |
| Rollback | Settings to empty (model defaults) |

### P5-12: Disclose pages without text (AR-09)

| Field | Content |
| --- | --- |
| Problem | Image-only pages are dropped silently; missing-clause claims ignore them |
| Evidence | `contract_analysis/prompting.py:43`; `modules.py:89-90`; AUDIT M8 |
| Solution | List text-less pages in the analysis prompt note and the run header. Consent dialog warning. Missing-clause items get "may be on page(s) without readable text" when any page is empty |
| Benefit | No false "missing clause" from scanned pages |
| Files | `prompting.py`, `engine.py`, `schemas/analysis.py`, UI |
| Dependencies | Approval of a prompt change; Tier 1 check that the note doesn't change recall |
| Complexity | S |
| Security | None |
| Tests | A PDF fixture with one image-only page |
| Acceptance | Warning visible; missing-clause hedge present; recall unchanged |
| Rollback | Revert |

### P5-13: Cross-module consistency and polarity checks (AR-08, AR-01 part 2)

| Field | Content |
| --- | --- |
| Problem | Missing-clause items aren't checked against clauses found; the polarity of a claim isn't checked against its quote |
| Evidence | `modules.py:21-93`; audit section 4 (missing-clause accuracy); R1 |
| Solution | Deterministic flags: (a) a missing-clause category also present in `clauses` with a verified quote; (b) "unlimited"/"غير محدود"/"no cap" claims whose quote contains a cap pattern (a number + limit wording). Shown as "check this" |
| Benefit | Catches the most damaging contradictions cheaply |
| Files | New `contract_analysis/consistency.py`, `engine.py`, UI |
| Dependencies | P5-09 (measure false-flag rate) |
| Complexity | M |
| Security | None |
| Tests | Positive and negative cases in Arabic and English |
| Acceptance | ≤ 2% of items flagged on stored analyses, each reviewed; R1 flagged |
| Rollback | Revert |

### P5-14: Model A/B for paragraph-level chat context (candidate P)

| Field | Content |
| --- | --- |
| Problem | Chat sends a median of 18.5k context tokens on long contracts; candidate P halves that with equal or better clause recall, but its effect on answers is unmeasured |
| Evidence | `scripts/chat-eval/RAG_CONTEXT_OPTIMIZATION_AUDIT.md`; `contract_chat/paragraphs.py` (not wired) |
| Solution | `bench.py run --strategy P` on main and held-out, with and without analysis; compare with stored luna runs. If gates pass, add `CHAT_CONTEXT_MODE=pages\|units` (default `pages`) and switch only on approval |
| Benefit | About −48% chat input tokens on long contracts (retrieval-measured) |
| Files | `services/chat.py` (one call behind a setting), `core/config.py` |
| Dependencies | Paid run (≈ $0.40); approval |
| Complexity | S (code) + evaluation |
| Security | Excerpts are exact page slices; verification still runs against all stored pages (already tested) |
| Tests | Existing `test_chat_paragraphs.py` (16) + a setting test |
| Acceptance | No new critical misses; review completeness not lower; "only part of this page" hedging rate reported |
| Rollback | Set `CHAT_CONTEXT_MODE=pages` |

### P5-15: English and bilingual evaluation sets (AR-16)

| Field | Content |
| --- | --- |
| Problem | No English or bilingual long-contract evaluation |
| Evidence | AI_EVALUATION_PLAN.md section 2 |
| Solution | Extend `generate.py` with English templates and bilingual pairs with seeded discrepancies; ground truth from generator values; selfcheck assertions |
| Benefit | Required before drafting bilingual output |
| Files | `scripts/chat-eval/arabic_long/generate.py`, new fixtures |
| Dependencies | None for generation; paid baseline runs (≈ $10) |
| Complexity | M |
| Security | Synthetic only |
| Tests | Selfcheck 0 problems |
| Acceptance | Sets B and C built, with baselines recorded |
| Rollback | n/a |

### P5-16: Extraction corpus for Word, LibreOffice and mixed scanned PDFs

| Field | Content |
| --- | --- |
| Problem | The most common PDF producers are untested; mixed scanned pages are untested |
| Evidence | `SECURITY.md` risk 1; `TECHNICAL_REPORT.md` section 8 |
| Solution | Produce the set A contracts with Microsoft Word and LibreOffice (operator machine), plus one image-only page per file; measure with `check_extraction.py` |
| Benefit | Evidence for or against the OCR and extraction work in Phase 8 |
| Files | Fixtures, `check_extraction.py` |
| Dependencies | Access to Word and LibreOffice |
| Complexity | M |
| Security | Synthetic only |
| Tests | Extraction fidelity thresholds per producer |
| Acceptance | Word accuracy measured per producer |
| Rollback | n/a |

### P5-17: Dependency hygiene (S-19)

| Field | Content |
| --- | --- |
| Problem | `zod` < 4.6.6 has a high-severity advisory (npm audit); Python dependencies are unaudited |
| Evidence | `npm audit --omit=dev`, 2 Dec 2026; pip-audit unavailable |
| Solution | Update zod within its major version; add `npm audit` and `pip-audit` to CI (pip-audit as a CI-only tool, not a runtime dependency) |
| Benefit | Known vulnerabilities surfaced automatically |
| Files | `frontend/package.json`, lockfile, CI workflow |
| Dependencies | Approval to change dependencies |
| Complexity | S |
| Security | Direct |
| Tests | Lint, type-check, build, form validation tests |
| Acceptance | `npm audit` clean at high; pip-audit report reviewed |
| Rollback | Revert the lockfile |

### P5-18: Schema v2 for conditions, exceptions and references (AR-11)

| Field | Content |
| --- | --- |
| Problem | Exceptions, conditions, cross-references and quotes for root facts can't be represented or verified |
| Evidence | `schemas/analysis_outputs.py:50-57`, `:156-161` |
| Solution | `conditions[]`, `exceptions[]` and `refers_to[]` on risks, dates and payments items; a quote for `governing_law` and the root date facts; module versions bumped |
| Benefit | Structured display; lays the ground for drafting checks and lifecycle tracking |
| Files | `analysis_outputs.py`, `modules.py`, UI |
| Dependencies | P5-09, P5-10 (do both prompt changes in one A/B) |
| Complexity | M |
| Security | None |
| Tests | Schema strict-mode compatibility; grounding of new quote fields |
| Acceptance | Recall not lower; ≥ 90% of seeded exceptions in structured fields |
| Rollback | Previous module version |

### P5-19: Long-contract limits (AR-12)

| Field | Content |
| --- | --- |
| Problem | Behaviour above about 45k tokens is untested; custom endpoints fail late on small contexts |
| Evidence | `config.py:78`; `openai_provider.py:287-288` |
| Solution | 96- and 150-page synthetic contracts in the benchmark; optional per-account context limit for custom endpoints, with an early, specific refusal |
| Benefit | Known limits instead of assumed ones |
| Files | Generator, `services/analysis.py`, AI settings |
| Dependencies | Paid runs (≈ $2–4) |
| Complexity | M |
| Security | None |
| Tests | Refusal test for small-context endpoints |
| Acceptance | Recall reported by size |
| Rollback | n/a |

### P5-20: Broad chat reviews built from the analysis checklist

| Field | Content |
| --- | --- |
| Problem | Broad chat reviews state payment terms in only about half of answers although the clauses are in context |
| Evidence | FINAL_ARABIC_MODEL_EVALUATION.md (46% / 52%); RAG audit (100% in context) |
| Solution | When a non-stale analysis exists, pass the list of areas with verified items as a checklist for the review route; evaluate. Not the default until measured |
| Benefit | Review completeness |
| Files | `contract_chat/prompting.py`, `services/chat.py` |
| Dependencies | Approval of a prompt change; paid A/B (≈ $1) |
| Complexity | M |
| Security | The analysis is used as a map only; quotes still verified |
| Tests | Unit test for checklist construction; A/B on set A reviews |
| Acceptance | Payment in ≥ 80% of broad reviews; no new critical misses |
| Rollback | Setting off |

## Sequencing

```
Week 1: P5-00 → P5-09 → (P5-01, P5-03, P5-04, P5-05, P5-07 in parallel) → P5-02 → P5-06
Week 2: P5-08 → P5-17 → P5-14 (paid, ≈ $0.40) → P5-12 / P5-13
Week 3+: P5-10 + P5-18 (one A/B) → P5-11 → P5-15, P5-16, P5-19 → P5-20
```

Each paid step needs explicit approval with a spending limit. Stop on the first quota error.
