# AI Analysis Reliability Audit (Phase 5A/5B)

*Date: 2 December 2026. Scope: the working tree as it stands, including the uncommitted chat and
retrieval work, at HEAD `fa1e9dd` plus local changes. This was an investigation only: no
application code, prompt, schema, migration, model setting or dependency was changed, and no
paid AI request was made.*

> **Implementation status (2 December 2026, Phase 5A).** The findings below are kept as written. What
> changed is in [PHASE_5A_IMPLEMENTATION_REPORT.md](PHASE_5A_IMPLEMENTATION_REPORT.md).
>
> | Finding | Status |
> | --- | --- |
> | AR-01 verified quote ≠ correct claim | **Partly fixed.** UI says "Quote found on page N", explains once that this doesn't confirm the interpretation, and shows "Needs review" on items with warnings; chat badges no longer say "supported". One deterministic contradiction rule (unlimited claim vs capped quote). General entailment is **not** checked |
> | AR-02 numeric grounding | **Fixed for the listed fields, with known limits.** Quote-scoped checks (`not_in_quote_fields`), document-level `unverified_fields`, descriptions, obligations, clause summaries and the root date facts covered; references, number words and month names handled. A number present in the quote still doesn't prove it belongs to the right mechanism |
> | AR-03 ellipsis stitching | **Fixed.** Fragments must be ≥ 12 characters and come from one clause (segment boundaries), or be ≤ 300 characters apart on pages without headings |
> | AR-04 analysis consent | **Fixed (Phase 5B).** Runs and chats are refused when mode, label, model or the endpoint fingerprint (scheme, host, port, path) change. Rows from before migration 0006 are compared without the fingerprint |
> | AR-09 pages without text | **Partly fixed.** Disclosed in the API, the consent dialog, the results and beside missing clauses. The model isn't told (prompt change deferred); no OCR |
> | AR-10 stale analyses | **Fixed.** `stale` flag based on when the run read the text; banner in the UI; chat's analysis map uses the same rule |
> | AR-13 regression suite | **Fixed for analysis replay.** `analysis_score.py` with gates, in CI |
> | AR-14 documentation drift | **Fixed** in the living docs; historical reports carry dated notes |
> | AR-07 analysis usage | **Fixed (Phase 5B).** Cached/reasoning tokens and estimated cost stored per module |
> | AR-08 cross-module consistency | **Partly fixed (Phase 5B).** A missing clause whose type the clauses module found is flagged (`missing_clause_found`), for yes/no clause types only |
> | AR-05, 06, 11, 12, 15, 16 | Open |

**Evidence labels**
- **VERIFIED:** read in the code, with a file and line reference.
- **MEASURED:** observed in a run or a local script; the method is given.
- **INFERRED:** reasoning from verified facts, not directly observed.
- **PROPOSED:** a recommendation.
- **NOT VERIFIED:** claimed somewhere but not confirmed in this audit.

**Severity**
- **Critical:** wrong legal output presented as verified, with no warning, in normal use; or a
  data exposure.
- **High:** a realistic path to a wrong conclusion the user is likely to trust, or a missing
  control that blocks a public launch.
- **Medium:** a weakness with partial mitigation or limited reach.
- **Low:** hardening, documentation, or cost.

---

## 1. Executive summary

- **The analysis pipeline finds the facts that matter, on the synthetic benchmark.**
  - Scoring the stored gpt-5-mini analyses of the 24 main long Arabic contracts against the
    independent ground truth (304 facts) found:
    - 98.7% of facts stated somewhere in the analysis;
    - 99.7% backed by a verified quote from the right clause;
    - 98.2% of all quotes verified (1,630/1,660).
  - These numbers were MEASURED locally, at no cost (section 4).
- **Quote verification is often read as more than it is.** The server proves that a quoted
  passage exists in the document and on which page.
  - It does not prove that the finding's title, description, risk level or numbers follow from
    that quote.
  - Four reproductions were run locally against `ground_output`, the function that checks every
    quote and number in the AI's output (AR-01 to AR-03):
    - a real quote attached to the opposite conclusion ("unlimited liability" citing a cap)
      passes as verified;
    - a wrong notice period passes because the same number appears elsewhere on the page;
    - a wrong number in a description is never checked;
    - a quote stitched from two distant clauses with "…" passes.
  - The UI shows a page link for verified items and doesn't say what was verified.
- **The 90-day non-renewal omission is mostly fixed.**
  - It is a chat (broad review) problem, not an analysis problem: the analysis states renewal in
    31/31 renewal facts.
  - In chat, after the prompt rule that keeps mechanisms apart, gpt-6-luna stated renewal in 31/31
    broad reviews in production configuration, and 6/7 on the legacy contract (earlier 0/7, then 5/7).
  - Root cause: **output prioritisation by the model** (merging non-renewal into termination). The
    clause page was in context in every observed miss. Retrieval was not the cause.
  - Contributing factor: scorer false positives on the "30" distractor (evaluation methodology).
    See section 5.
- **Cost and consent gaps in analysis that chat has already fixed:**
  - prompts are ordered so the seven modules can't share a cached contract prefix;
  - no reasoning-effort or output ceiling is set;
  - retries can bill a timed-out request again;
  - no cost is recorded;
  - the destination is re-resolved at run time instead of being pinned to what the user consented
    to (AR-04 to AR-07).
- **Not covered by any evaluation:**
  - English and bilingual analysis quality;
  - contracts longer than 48 pages (about 45k tokens);
  - scanned or mixed pages;
  - Word- or LibreOffice-generated PDFs;
  - the held-out set's analyses (they are stored as failed and carry no error text, so the cause is
    not recorded).

## 2. Verified current implementation

| Area | Implementation | Evidence |
| --- | --- | --- |
| Modules | 7 independent modules: summary, clauses, risks, obligations, payments, dates, missing_clauses. Each is one structured call with its own Pydantic schema, all `version=1` | VERIFIED `backend/app/services/contract_analysis/modules.py:21-93` |
| Prompt | Shared rules (verbatim quotes, `[[Page N]]` markers, null when absent, contract is data, output language), then module task in the **system** message; the whole contract in the **user** message | VERIFIED `contract_analysis/prompting.py:7-22`, `:35-44` |
| Context | Whole contract, every page with text, up to `AI_MAX_INPUT_CHARS=300000`; longer contracts are refused. Pages without text are skipped silently | VERIFIED `prompting.py:43`, `services/analysis.py:54-56`, `core/config.py:78` |
| Model | `AI_MODEL` default `gpt-5-mini`; not overridden in `backend/.env` (only `AI_CHAT_MODEL=gpt-6-luna` is) | VERIFIED `core/config.py:75`, `.env` (keys not read) |
| Reasoning / output ceiling | None sent for analysis: `provider.generate(...)` has no `options` | VERIFIED `contract_analysis/engine.py:84-86` |
| Concurrency | 3 module calls in parallel threads per run | VERIFIED `engine.py:118-119`, `config.py:84` |
| Retries | SDK `max_retries=2` (transport, 429, 5xx, timeouts) and `output_attempts=2` (invalid structure) | VERIFIED `ai/resolver.py:71-86`, `ai/openai_provider.py:65-74` |
| Timeouts | 180 s per request; job marked failed after 15 min "running" | VERIFIED `config.py:76`, `:89`, `worker.py:32-34` |
| Grounding | Every `source_text` searched on the cited page, then on all pages (normalised words; `…` splits fragments; ≥ 8 chars in total). Numbers in `amount`, `due`, `deadline`, `date`, `date_text`, `total_contract_value` must appear on the cited page | VERIFIED `contract_analysis/grounding.py:23-25`, `:38-49`, `:64-95` |
| Output safety | Control characters stripped; invalid structure retried once; truncation, refusal and content filtering mapped to safe messages; exceptions logged by type only | VERIFIED `engine.py:31-43`, `:94-102`, `openai_provider.py:145-155` |
| Job queue | `analysis_runs` rows claimed with `FOR UPDATE SKIP LOCKED`; one worker process in Compose | VERIFIED `repositories/analysis.py:86-94`, `docker-compose.yml:49-57` |
| Usage stored | Input and output tokens and duration per module. No cached tokens, reasoning tokens or cost | VERIFIED `engine.py:46-53`, `models/analysis.py:75-77` |
| Consent | Destination snapshot stored when queued; the worker resolves the provider **again** at run time | VERIFIED `services/analysis.py:63-84`, `engine.py:68-69` |
| UI | Facts separated from "AI interpretation"; warning for items without a quote, unverified quotes, and unverified numeric fields; a verified quote shows only a page link | VERIFIED `frontend/src/components/analysis/source-quote.tsx:24-66` |

**Architecture claims checked:**
- **Confirmed (VERIFIED):** FastAPI, Next.js, PostgreSQL, the job queue, Caddy, Docker Compose,
  per-account providers, RTL, passwordless sign-in, structured outputs, server-side verification,
  streaming chat, and chat usage/cost instrumentation.
- **Not present:** analysis cost instrumentation.

## 3. Findings

### AR-01: A verified quote can carry an incorrect interpretation — High, VERIFIED + MEASURED (local reproduction)

- **Evidence:**
  - `ground_output` checks only that `source_text` occurs in the document
    (`grounding.py:98-113`). Nothing compares `title`, `description`, `risk_level`, `explanation`
    or `summary` with the quote. Reproduction R1 (section 8) returns `source_verified: True` for a
    finding titled "Unlimited liability" whose quote reads "total liability shall not exceed
    50,000 SAR".
  - `source-quote.tsx:48-55` renders a verified quote as a page link with no qualifier. "Verified"
    therefore reads as "this finding is correct".
  - The 30-page audit run recorded "0 page-number errors across 158 quotes"
    (`docs/AUDIT.md:247`). That measures attribution, not entailment.
- **Distinctions that the product currently merges:**

  | Property | Checked today? |
  | --- | --- |
  | Quote existence | Yes (normalised word match) |
  | Correct page attribution | Yes (corrected to the page where the quote is found) |
  | Numerical grounding | Partly (AR-02) |
  | Semantic entailment (does the quote support the claim?) | **No** |
  | Legal interpretation (is the risk level or advice sound?) | **No**, and can't be automated reliably |
  | Completeness (was anything important left out?) | **No** at run time; only measured offline (section 4) |

- **Root cause:** verification was designed against invented quotes (H9 in AUDIT.md), not against
  misread quotes.
- **Recommended fix (PROPOSED):**
  1. Rename the UI state from "verified" to "quote found on page N". Add a short line:
     "The quote exists in the document; the interpretation is the AI's."
  2. Deterministic entailment checks where they are cheap and exact: numbers in descriptive text
     must appear in the item's own quote (AR-02), and polarity keywords ("unlimited", "غير محدود",
     "no cap") are flagged when the quote contains a cap pattern.
  3. An optional semantic verifier, evaluated offline first (AI_EVALUATION_PLAN.md, metric
     "citation entailment accuracy"). It is not to be enabled until it reaches ≥ 95% agreement with
     human labels on the benchmark.
- **Acceptance criteria:**
  - The UI never uses the word "verified" for an item whose only check is quote existence.
  - R1 and R5 produce a visible flag.
  - No change to verified-quote rates on the 24 stored analyses (re-grounding is free).
- **Regression tests:**
  - `test_cap_quote_with_unlimited_claim_is_flagged`
  - `test_description_number_not_in_quote_is_flagged`
  - a snapshot test that the UI label text for verified quotes doesn't claim correctness.

### AR-02: Numeric grounding is page-scoped and skips several factual fields — High, VERIFIED + MEASURED

- **Evidence:**
  - Numbers are compared with the set of all numbers on the cited page, not with the quote
    (`grounding.py:75-79`, `:88-95`). R3: a non-renewal notice reported as "60 days" with a quote
    saying 90 days passes, because "60" appears in another clause on the same page.
  - Only six field names are checked (`grounding.py:25`). Not checked:
    - `DatesOutput.term_length`, `notice_period`, `renewal_terms` (`analysis_outputs.py:156-161`);
    - `Finding.description`;
    - `Obligation.obligation`;
    - `SummaryOutput.key_points`.

    R2: `notice_period: "45 days before expiry"` is stored with no flag. R5: "Liability capped at
    5,000,000 SAR" with a 50,000 quote is not flagged.
  - Notice periods, caps and renewal terms are exactly the critical numbers.
- **Root cause:** H9's fix targeted the payments and dates item fields; the root-level date fields
  and free text were left out.
- **Recommended fix (PROPOSED):**
  - Check numbers against the item's own quote first. If a number is missing from the quote but
    present on the page, flag it as "not in the quoted text".
  - Extend checks to the root date fields (against the whole contract, since they carry no quote)
    and to descriptive fields of quoted items.
  - Treat numbers in `explanation` and `suggested_action` as interpretation (unchecked, already
    labelled).
- **Acceptance criteria:**
  - R2, R3 and R5 are flagged.
  - On the 24 stored analyses, report the flag rate before and after, and review every new flag
    manually. The target is no more than 5% of items newly flagged; every new flag is either a real
    mismatch or a documented normalisation gap (e.g. "ثلاثين" vs 30).
- **Regression tests:** one per reproduction, plus Arabic-Indic digit, Hijri date and thousands-
  separator cases (existing helpers in `grounding.py:52-61`).

### AR-03: Quotes stitched with an ellipsis can join unrelated clauses — Medium, VERIFIED + MEASURED

- **Evidence:** `_quote_on_page` splits on `…`/`...` and only requires the fragments to appear in
  order. The minimum is 8 characters in total, not per fragment, and there is no maximum gap
  (`grounding.py:38-49`). R4: "Either party may terminate ... 90 days" verifies against a page where
  the two fragments belong to different clauses.
- **Recommended fix (PROPOSED):**
  - At least 12 normalised characters per fragment.
  - At most about 300 characters between fragments.
  - Fragments must stay on one page.
- **Acceptance criteria:** R4 is unverified, and the verification rate on stored analyses drops by
  no more than 0.5 point. Review any newly unverified quote manually.
- **Regression tests:** ellipsis within one clause (verified) and across clauses (not verified).

### AR-04: Analysis consent isn't pinned at run time — Medium, VERIFIED

- **Evidence:**
  - `AnalysisService.start` stores `provider_mode`, `provider_label` and `model` from the config
    resolved at queue time (`services/analysis.py:63-84`).
  - The worker resolves the provider again from the owner's current settings and uses it, without
    comparing it with the snapshot (`engine.py:68-69`).
  - If the owner changes their provider, or the operator changes `AI_MODEL`, between queueing and
    processing, the contract goes to a destination the user didn't confirm, and the stored record
    names the old one.
  - Chat already refuses this case with `provider_changed` (`services/chat.py:262-271`).
- **Root cause:** the docs treat re-resolution as a feature ("their settings may have changed",
  `ARCHITECTURE.md`, AI analysis flow step 3). That made sense for re-validating custom URLs but
  breaks consent integrity.
- **Recommended fix (PROPOSED):** in `AnalysisEngine.process`, keep re-resolving (so SSRF
  re-validation still happens). Fail the run with "Your AI provider changed since you started this
  analysis" when `(mode, label, model)` differs from the snapshot.
- **Acceptance criteria:** a run queued under provider A and processed after switching to B makes
  no AI call and ends `failed` with that message.
- **Regression test:** `test_analysis_refused_if_provider_changed_after_consent`, mirroring the
  chat test.

### AR-05: Prompt order prevents prompt caching across the 7 modules — Medium (cost), VERIFIED + MEASURED

- **Evidence:**
  - The module-specific task is appended to the **system** message, which precedes the contract
    (`prompting.py:20-22`, `engine.py:85`). Prefix caching therefore can't reuse the contract
    between modules.
  - Measured input per module call, from the stored usage of the 24 main analyses
    (`scripts/chat-eval/arabic_long/fixtures/analysis/*.json`), as median input tokens per module:

    | Contract size | 12 pages | 24 pages | 48 pages |
    | --- | --- | --- | --- |
    | Input tokens per module | 11.7k | 22.7k | 44.7k |

    So a 48-page analysis sends about 313k input tokens across the 7 calls.
  - The same proposal is already listed and unimplemented in `docs/TECHNICAL_REPORT.md:215`.
- **Estimate (INFERRED):** at gpt-5-mini list prices in `ai/pricing.py:20` (checked 2026-11-30 per
  the code comment, not re-checked today), a 48-page analysis costs about $0.08 input plus $0.08
  output, roughly $0.16 in total.
  - With the contract as a shared prefix, 6 of 7 calls could read it at the cached rate, saving up
    to about $0.06 (about 38%).
  - Concurrent calls may miss a cache that isn't populated yet, so the real saving must be measured.
- **Recommended fix (PROPOSED):**
  - Constant system message (rules only), then the contract, then the module task last.
  - Pass `prompt_cache_key` per contract on the OpenAI API.
  - Start one module first and the rest after it, or measure the hit rate with the current
    concurrency.
  - This changes the production prompt, so it needs approval and a paid A/B (P5-08).
- **Acceptance criteria:**
  - Cached input tokens recorded (AR-07).
  - ≥ 50% of input tokens cached on calls 2–7.
  - Analysis fact recall within 1 point of baseline on the benchmark.

### AR-06: Analysis requests have no reasoning or output ceiling, and retries can re-bill timeouts — Medium (cost/latency), VERIFIED + MEASURED

- **Evidence:**
  - No `GenerationOptions` is sent (`engine.py:84-86`), so gpt-5-mini uses its default reasoning
    effort and output limit.
  - Measured output per module in the stored analyses, at the median: 2.8k (summary) to 10.3k
    (obligations, 48 pages), with a maximum of 15,300.
  - SDK `max_retries=2` retries timeouts, and a timed-out request may already have been billed.
    `output_attempts=2` repeats the whole call on invalid structure. Worst case: up to 6 billed
    calls per module (VERIFIED from the defaults in `resolver.py:76-77`). Chat deliberately uses 0
    and 1.
- **Recommended fix (PROPOSED):**
  - Explicit analysis options (`AI_ANALYSIS_REASONING_EFFORT`, `AI_ANALYSIS_MAX_OUTPUT_TOKENS`),
    with defaults chosen by the evaluation, not assumed.
  - Retries only on 429/5xx and connection errors, not on timeouts.
- **Acceptance criteria:** benchmark recall not lower than baseline; p90 duration and cost per
  analysis reported before and after.

### AR-07: Analysis cost isn't measurable in production — Medium, VERIFIED

- **Evidence:**
  - `AnalysisResult` stores input and output tokens and duration only (`models/analysis.py:75-77`).
  - Cached tokens, reasoning tokens and a cost estimate exist for chat (migration 0005,
    `services/chat.py:469-482`) but not for analysis.
  - Cost per analysis in `TECHNICAL_REPORT.md` section 6 is an estimate from one 3-page run.
- **Recommended fix (PROPOSED):** add `cached_input_tokens`, `reasoning_tokens` and `cost_usd` to
  `analysis_results` (a migration, so it needs approval), and compute them with the existing
  `estimate_cost_usd`.
- **Acceptance criteria:** every completed module stores the token counts it was given, and cost
  is null (never zero) when unknown.

### AR-08: No explicit contradiction or cross-module consistency checks — Medium, VERIFIED + MEASURED

- **Evidence:**
  - No module is asked for conflicts between clauses or with annexes or amendments
    (`modules.py:21-93`). Conflicts surface only if the risks module happens to list them.
  - Measured on the stored analyses: all 18 seeded conflicts were stated somewhere, 18 of them in
    `risks`.
  - Missing-clause claims aren't cross-checked against the `clauses` output. Measured on the 24
    contracts:
    - force majeure absent: 5 of 6 contracts flagged, 0 false claims in 18 contracts that have it;
    - liability cap absent: 3 of 3 flagged, 0 false claims in 21.
  - Good results, but they are uncontrolled: nothing prevents a "missing" claim for a clause the
    clauses module just listed.
- **Recommended fix (PROPOSED):**
  1. A deterministic post-check that flags a missing-clause item whose category also appears in
     `clauses` with a verified quote.
  2. Evaluate (don't assume) a "conflicts and precedence" instruction in the risks module, or a
     separate module, against the conflict and amendment cases in the evaluation plan.
- **Acceptance criteria:** contradictions between modules are shown as "check this" in the UI,
  and conflict recall is ≥ 95% with no rise in false conflicts on the benchmark.

### AR-09: Pages without text are dropped silently, and missing-clause claims ignore them — Medium, VERIFIED (open since AUDIT M8)

- **Evidence:**
  - `contract_prompt` skips empty pages (`prompting.py:43`). The model isn't told that page 7 was
    scanned, and the missing-clauses module is told to list absent clauses "after reading the whole
    text" (`modules.py:89-90`).
  - A clause on a scanned page can therefore be reported as missing (INFERRED; not reproduced with
    a model).
- **Recommended fix (PROPOSED):**
  - List pages without text in the prompt and in the analysis header.
  - Hedge missing-clause output when any page lacks text.
  - Warn in the consent dialog. OCR remains a separate decision (Phase 8).
- **Acceptance criteria:** a PDF with one image-only page shows the warning, and missing-clause
  items carry "may be on a page without readable text".

### AR-10: Analyses aren't marked stale after re-extraction — Medium, VERIFIED

- **Evidence:** `reextract` replaces the pages (`services/contracts.py:138-142`, `:194-205`). The
  analysis results page still shows earlier results with `source_verified` flags computed against
  the old text. Chat already ignores such analyses (`contract_chat/analysis_map.py:35-36`); the
  results view doesn't.
- **Recommended fix (PROPOSED):** expose `stale = run.created_at < contract.extracted_at` in the API
  and show "The document text changed after this analysis" with a re-run button. This is the same
  rule chat uses.
- **Acceptance criteria:** after re-extraction, earlier runs are labelled stale; new runs aren't.

### AR-11: The schemas can't express several critical legal features — Medium, VERIFIED

- **Evidence (`schemas/analysis_outputs.py`):**
  - `SummaryOutput.governing_law` has no quote (`:55`), and `key_points` have no quotes (`:54`).
  - `DatesOutput.auto_renewal`, `notice_period` and `term_length` are ungrounded root fields
    (`:156-161`).
  - No item has fields for conditions, exceptions, cross-references (to an article or annex), or a
    precedence note.
  - The 24-contract measurement shows the model mostly writes these into free text (exceptions:
    24/24 stated), but they can't be verified or displayed structurally.
- **Recommended fix (PROPOSED):** a version-2 schema for risks, dates and payments with
  `conditions[]`, `exceptions[]`, `refers_to[]` and a quote per root fact. Bump `module.version` so
  stored results stay distinguishable (`modules.py:3`).
- **Acceptance criteria:** fact recall is not lower; exceptions and cross-references are
  extracted as structured fields in ≥ 90% of the seeded cases.

### AR-12: Long-contract analysis is untested beyond about 45k tokens — Medium, VERIFIED + INFERRED

- **Evidence:**
  - The whole contract is sent to every module, up to 300,000 characters. For Arabic at about
    0.32 tokens per character (fitted on 189 chat answers in the RAG audit), that is about 95k
    tokens.
  - The largest measured analysis is 48 pages, about 44.7k tokens.
  - Custom endpoints with small context windows fail with the generic "contract may be too long"
    message (`openai_provider.py:287-288`).
- **Recommended fix (PROPOSED):**
  - Add 96- and 150-page synthetic contracts to the benchmark before raising limits or adding
    chunking.
  - For custom endpoints, let the account set a context limit and refuse earlier with a specific
    message.

### AR-13: No regression suite for analysis modules — Medium, VERIFIED

- **Evidence:**
  - Chat has a deterministic benchmark (`scripts/chat-eval/arabic_long`, 409 facts, scorer v2).
  - Analysis outputs exist only as fixtures used for retrieval, and were never scored before this
    audit.
  - The held-out 8 analyses are stored `failed` with empty errors, so the held-out set can't
    evaluate analysis.
  - Prompts and schemas can change without a measured before/after.
- **Recommended fix (PROPOSED):** see AI_EVALUATION_PLAN.md. The free scorer used in section 4 is
  reproduced in section 8 and should become `scripts/chat-eval/arabic_long/analysis_score.py`.

### AR-14: Documentation contradicts the implementation — Low, VERIFIED

| Document | Statement | Actual |
| --- | --- | --- |
| `README.md:13-17` | "Phases 1 and 2 are complete… Contract Q&A is next" | Chat is implemented, and listed as available in the same file |
| `README.md:101` | Text is sent "only when its owner starts an analysis" | Chat also sends excerpts and messages, with its own consent |
| `ROADMAP.md:24` | Settings `AI_PROVIDER`, `AI_API_KEY`, `AI_BASE_URL` | `AI_SYSTEM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_BASE_URL` (`config.py:71-74`) |
| `ROADMAP.md:25` | `analysis_findings` table | `analysis_results` (`models/analysis.py:64`) |
| `ROADMAP.md:34` | "Missing Clauses (with contract-type checklists)" | No checklist exists (`modules.py:83-92`) |
| `ROADMAP.md:53` | "gpt-6-luna misses the auto-renewal notice" | Mostly fixed (section 5) |
| `ROADMAP.md` Phase 5 | "per-user rate limits for analysis" planned | Exists: 20 per day (`config.py:79`) |
| `SECURITY.md:121-126` | Risk 11 repeats its last sentence | Editing error |
| `SECURITY.md:130` | Long-contract answers "not yet measured… API credit ran out" | Measured since in `scripts/chat-eval/FINAL_ARABIC_MODEL_EVALUATION.md` |
| `ARCHITECTURE.md:26-55` | Backend tree has no `contract_chat/` | `services/contract_chat/` exists |
| `ARCHITECTURE.md:201` | "Chunking or retrieval comes with Q&A (Phase 4)" | Chat has page selection; analysis still sends the whole contract |
| `DEPLOYMENT.md:61` | `AI_CHAT_REASONING_EFFORT_COMPLEX` default `medium` | Default `low` (`config.py:114`) |
| `TECHNICAL_REPORT.md:25, :27, :152` | 196 tests, 4 migrations | 295 passed + 9 skipped (this audit), 5 migrations |
| `CONTRACT_CHAT_OPTIMIZATION_AUDIT.md:21` | Reviews send "opening excerpts of every page" | Whole pages only (`contract_chat/context.py:109-165`) |
| `API.md:67` | Assistant `answer` fields | `kind` is missing from the list |

- **Recommended fix (PROPOSED):** a documentation-only change (P5-06).

### AR-15: Prompt injection can still steer interpretation — Medium (accepted), VERIFIED

- **Evidence:** contract text is wrapped as data and the model has no tools (`prompting.py:16`).
  Quotes and some numbers are verified, but `explanation`, `risk_level` and `suggested_action`
  aren't (AUDIT M5, Mitigated).
- **Recommended fix (PROPOSED):**
  - Add injection cases to the analysis regression suite (the chat benchmark already has them).
  - Measure "risk level downgraded" and "instruction followed" rates.
  - Don't claim injection resistance beyond what is measured.

### AR-16: Output-language and bilingual behaviour isn't evaluated — Low, VERIFIED

- **Evidence:**
  - The output language is the account's locale (`services/analysis.py:81`); quotes stay in the
    original.
  - No English or bilingual contract is in the long-contract benchmark. The English evidence is
    four end-to-end runs in `AUDIT.md:242-249` (n=1 each).
- **Recommended fix (PROPOSED):** English and bilingual sets in the evaluation plan.

## 4. Measured analysis quality (free, local)

**Method:**
- The 24 stored gpt-5-mini analyses of the main synthetic set (8 × 12, 8 × 24 and 8 × 48 pages,
  status `completed`) were scored against `fixtures/contracts/*.json` (304 facts) with the chat
  benchmark's scorer v2 functions `meaning` and `supporting_citation`.
- A fact is:
  - **item-stated** when one analysis item's text holds all its required elements;
  - **any-stated** when the elements appear within two adjacent sentences anywhere in the analysis
    text;
  - **clause-cited** when a verified quote overlaps the fact's clause (≥ 60% character trigrams).
- Script: section 8. Run once; no model call.

| Category | Facts | Item-stated | Any-stated | Clause-cited |
| --- | --- | --- | --- | --- |
| termination | 48 | 100% | 100% | 100% |
| renewal | 31 | 100% | 100% | 100% |
| payment | 24 | 100% | 100% | 100% |
| late payment | 24 | 100% | 100% | 100% |
| exception | 24 | 100% | 100% | 100% |
| indemnification | 24 | 100% | 100% | 100% |
| confidentiality | 24 | 100% | 100% | 100% |
| disputes | 24 | 100% | 100% | 100% |
| liability | 21 | 100% | 100% | 100% |
| force majeure | 18 | 100% | 100% | 100% |
| conflict | 18 | 100% | 100% | 94% |
| duration | 24 | 12% | 83% | 100% |
| **All** | **304** | **93.1%** | **98.7%** | **99.7%** |

**Reading these numbers:**
- **Duration is under-scored.** The 4 facts not stated anywhere are all "start date + initial
  term" (two Hijri start dates, two Gregorian). All four have a verified quote of the clause.
  - The dates module splits the date and the term into separate items.
  - The regex may miss a reformatted Hijri date.
  - Manual review is needed before calling these misses (scorer limitation, see
    AI_EVALUATION_PLAN.md section 2).
- **Quote verification rate per module (verified/quoted):**

  | Module | Verified/quoted |
  | --- | --- |
  | clauses | 307/311 |
  | dates | 272/283 |
  | obligations | 658/673 |
  | payments | 158/158 |
  | risks | 187/187 |
  | summary | 48/48 |
  | **Total** | **1,630/1,660 (98.2%)** |

  10 items carry `unverified_fields`.
- **Missing-clause accuracy (two clause types with known presence):**
  - force majeure: 5 correct "missing", 1 not reported, 0 false;
  - liability cap: 3 correct, 0 not reported, 0 false.
- **Limits:**
  - one model (gpt-5-mini, default reasoning) and one run;
  - one language, one contract family (synthetic Arabic service agreements), regular article
    headings;
  - lenient "any-stated" matching;
  - no measurement of wrong statements (precision), of risk-level correctness, or of the quality
    of advice.

**Conclusion (INFERRED):**
- On these contracts, analysis completeness isn't the bottleneck.
- Verification semantics (AR-01, AR-02), cost (AR-05 to AR-07) and untested input types (AR-09,
  AR-12, AR-16) are.

## 5. Long contracts and Arabic (Phase 5B)

| Topic | Status | Evidence |
| --- | --- | --- |
| Arabic PDF extraction | 99.2% of words on 672 Chrome-printed pages; 63/63 test lines with correct numbers across 3 producers | MEASURED, `LONG_ARABIC_RELIABILITY_REPORT.md`, `AUDIT.md` H13 |
| Arabic-Indic numerals | Folded in grounding, retrieval and scoring | VERIFIED `grounding.py:26`, `context.py:42` |
| RTL order, mixed Latin | Lines rebuilt from glyph positions. "5,000 USD" vs "USD 5,000" is ambiguous inside Arabic lines | VERIFIED `rtl.py`; residual in `AUDIT.md` H13 |
| Tables | DOCX tables become "cell \| cell" rows. PDF tables follow content-stream order, with no cell structure | VERIFIED `extraction.py:173-180`, `:100-107`. PDF tables NOT VERIFIED by any test |
| Multi-column | Content-stream order keeps columns | VERIFIED test `test_two_column_pdf_keeps_column_order` |
| Word/LibreOffice PDFs | **Untested** (no fixtures) | VERIFIED gap, `SECURITY.md` risk 1 |
| DOCX | One unpaginated page; tracked insertions kept, deletions dropped | VERIFIED `extraction.py:110-133` |
| Scanned / mixed pages | Whole-document `no_text` detected; single image pages silently empty (AR-09) | VERIFIED |
| Clauses across pages | Analysis: whole contract, no issue. Chat: whole pages in context; candidate P sends the continuation | VERIFIED, `RAG_CONTEXT_OPTIMIZATION_AUDIT.md` |
| Over-budget contracts | Analysis refuses above 300k chars. Chat narrows to 60k chars of whole pages | VERIFIED |
| Relevant-page selection (chat) | 99.1% fact recall in context without analysis; 99.7% with | MEASURED, RAG audit |
| Analysis-guided retrieval | Verified-quote pages of the latest non-stale analysis are prioritised for reviews | VERIFIED `analysis_map.py` |
| Conversation history | Last 12 completed turns, ≤ 12,000 chars, with cited pages | VERIFIED `context.py:168-184` |

### The 90-day non-renewal notice

**Status:** mostly fixed in chat, never an analysis issue. Sources:
- `scripts/chat-eval/FINAL_ARABIC_MODEL_EVALUATION.md`, the questions section and the failure
  table;
- the measurement in section 4.

| Candidate cause | Finding |
| --- | --- |
| Extraction | No. The 90-day text is extracted correctly; quotes of it verify |
| Retrieval | No. In every observed miss the renewal page was in context (whole page) |
| Context construction | No longer. Reviews now get concept coverage and analysis pages |
| Prompt instructions | **Contributing, addressed.** The prompt now says to keep termination for convenience, termination for breach, non-renewal notice and expiry apart (`contract_chat/prompting.py:27`) |
| Model behaviour / output prioritisation | **Primary.** The misses merged automatic renewal into the termination point and dropped the notice (ar12-04 repeat 2; legacy 2/7) |
| Evaluation methodology | **Contributing.** 22 "false value" flags were scorer false positives (the separate 30-day termination period next to renewal). Flags only, recall unaffected |

**Measured after the fix:**
- broad reviews stated renewal in 31/31 (production configuration);
- legacy contract 6/7;
- 0 merged mechanisms in 4 runs.

**Residual:** at most one in about 7 on the legacy contract, which is within run-to-run variation.

**Recommendation (PROPOSED):**
- Keep the case in the regression suite as a gate ("renewal facts in broad reviews ≥ 30/31").
- Don't add infrastructure for it.

### Information reaching the model vs information in the answer

This is the most important distinction in the long-contract results:
- **Reaching the model:**
  - payment and late-payment clauses were in context in 100% of broad chat reviews;
  - the analysis stated payment in 24/24 contracts.
- **In the answer:** chat reviews stated payment terms in about half of reviews. That is
  generation, not retrieval.
- **What it means for engineering:**
  - Retrieval work (candidate P) saves tokens.
  - Completeness of reviews needs a structured approach. PROPOSED: build broad reviews from the
    stored analysis (a checklist of areas with verified items), and have the model write prose
    over that checklist. Evaluate it before shipping.

### Retrieval alternatives (chat)

From `scripts/chat-eval/RAG_CONTEXT_OPTIMIZATION_AUDIT.md` (MEASURED, retrieval only, no model):

| Strategy | Recall vs page-level | Context tokens | Verdict |
| --- | --- | --- | --- |
| Full pages (production) | Baseline 99.1% | Median 18.5k | Keep until the A/B |
| Paragraph-level only | 2/2/1 new critical misses (main / with analysis / held-out) | About −50% | Rejected |
| Clause-level segmentation + concept coverage + fallbacks (candidate P) | 99.7%, 0 new critical misses | Median 9.6k (−48%) | Candidate; needs a model A/B (~$0.40) |
| Analysis-guided | Already in production for reviews | – | Keep |
| Hybrid lexical + semantic | Not needed: lexical recall is already about 99% on this benchmark; needs a vector index | – | **Not justified** by evidence |
| Hierarchical representation | Clause tree is the right internal model for drafting/editing (Phase 7) | – | Reuse there, not for retrieval now |

**No new infrastructure is justified by the evidence:** no vector database, no Redis, no search
engine.

## 6. Security of the analysis path (summary)

Covered in detail in PRODUCT_EXPANSION_ROADMAP.md section 3. Specific to analysis:
- AR-04: consent pinning;
- AR-15: injection steers interpretation;
- logging was VERIFIED type-only (`engine.py:96-102`);
- outputs are sanitised (`engine.py:31-43`);
- no tools are given to the model;
- custom endpoints are re-validated per run (`resolver.py:59-60`).

## 7. Regression test requirements (summary)

| Finding | Test |
| --- | --- |
| AR-01 | Cap quote with an "unlimited" claim is flagged; the UI label doesn't claim correctness |
| AR-02 | Root date fields, descriptions and quote-scoped numbers (R2, R3, R5); Arabic-Indic and Hijri |
| AR-03 | Ellipsis across clauses not verified; within one clause verified |
| AR-04 | Provider changed between queue and run: no AI call, run failed |
| AR-05/06/07 | Usage fields stored; options sent only to the OpenAI API (mirror `test_ai_options.py`) |
| AR-08 | Missing-clause item contradicting a verified clause is flagged |
| AR-09 | Image-only page disclosed in the prompt and the result |
| AR-10 | Stale flag after re-extraction |
| AR-13 | `analysis_score.py` runs in CI over fixtures (free) and fails on lower recall |

## 8. Reproductions

**R1–R5 (grounding)**, run from `backend/` with no network:

```python
from app.services.contract_analysis.grounding import ground_output
pages = {1: "Article 9: The Supplier's total liability shall not exceed 50,000 SAR. Payment is due within 30 days.",
         2: "Article 12: Either party may terminate with 60 days notice. The renewal notice period is 90 days before expiry."}
# R1 real quote, opposite claim → source_verified True
# R2 DatesOutput.notice_period "45 days before expiry" → no flag
# R3 date_text "60 days before expiry" quoting the 90-day sentence → unverified_fields []
# R4 "Either party may terminate ... 90 days" → source_verified True
# R5 description "Liability capped at 5,000,000 SAR" with the 50,000 quote → no flag
```

Observed output (2 Dec 2026):
- R1 `source_verified: True`;
- R2 dict returned unchanged;
- R3 `source_verified: True, unverified_fields: []`;
- R4 `True`;
- R5 `source_verified: True` with no `unverified_fields`.

**Analysis scoring (section 4):** run from the repository root with
`PYTHONPATH=backend:scripts/chat-eval/arabic_long backend/.venv/bin/python analysis_recall.py`.

```python
import json, glob, collections
from pathlib import Path
import score  # scripts/chat-eval/arabic_long/score.py (scorer v2)

D = Path(score.__file__).parent / "fixtures"
def items(node, module, out):
    if isinstance(node, dict):
        if "source_text" in node or "clause" in node or "why_it_matters" in node:
            out.append((module, node))
        for v in node.values(): items(v, module, out)
    elif isinstance(node, list):
        for v in node: items(v, module, out)
def text(node):
    if isinstance(node, str): return node
    if isinstance(node, dict): return "\n".join(text(v) for k, v in node.items() if k != "source_text")
    if isinstance(node, list): return "\n".join(text(v) for v in node)
    return ""
stats = collections.defaultdict(lambda: [0, 0, 0, 0])  # facts, item-stated, any-stated, clause-cited
for f in sorted(glob.glob(str(D / "analysis/ar*.json"))):
    a = json.load(open(f))
    if a["status"] != "completed": continue
    contract = json.load(open(D / f"contracts/{Path(f).stem}.json"))
    its = []
    for m, r in a["results"].items():
        if r.get("output"): items(r["output"], m, its)
    whole = "\n".join(text(r.get("output")) for r in a["results"].values())
    cits = [n for _, n in its if n.get("source_text")]
    for fact in contract["facts"]:
        s = stats[fact["category"]]; s[0] += 1
        hit = any(score.meaning(fact, text(n))[0] for _, n in its)
        s[1] += hit; s[2] += hit or score.meaning(fact, whole)[0]
        s[3] += score.supporting_citation(fact, cits)[0]
for c, s in sorted(stats.items()): print(c, s)
```
