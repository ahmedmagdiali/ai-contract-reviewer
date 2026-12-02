# AI Evaluation Plan

*Date: 2 December 2026. This plan defines how analysis, chat and (later) drafting quality are
measured whenever a prompt, model, retrieval or extraction change is proposed. Revised 2 December
2026 after an independent review:*
- *absolute gates per stage;*
- *claim-level precision;*
- *misclassified contract claims;*
- *existence vs support;*
- *clustered uncertainty;*
- *human adjudication;*
- *an untouched held-out set (sections 5, 9 and 10).*

*Phase 5A built the free Tier 0 analysis scorer
(`scripts/chat-eval/arabic_long/analysis_score.py`).*

*Labels: MEASURED (an actual result, with its source), ESTIMATE (computed from measured token
counts and list prices), PROPOSED (not built).*

## 1. Principles

1. **Ground truth is written before the model runs, and independently of it.**
   - Facts come from the contract generator's own values: page, position and required answer
     elements.
   - They are never derived from model output, and never edited to improve a score.
2. **Retrieval, extraction and generation are measured separately.** A fact can fail because:
   - it wasn't extracted;
   - it wasn't sent to the model;
   - the model didn't state it;
   - the model stated it wrongly.

   Each has its own metric.
3. **Synthetic or authorised documents only.** No customer document or production data goes to a
   provider without explicit written authorisation.
4. **Free first.**
   - Everything that can be scored deterministically on stored outputs runs in CI.
   - Paid runs need an approved budget per run (section 8), a named configuration and a written
     hypothesis.
5. **Report uncertainty.**
   - 95% intervals from a contract-level cluster bootstrap. Facts of one contract and repeated
     runs are not independent (section 9).
   - Paired per-contract comparisons for A/B.
   - Repeats to measure run-to-run variation.

## 2. Current state and weaknesses (MEASURED/VERIFIED)

| Asset | Content | Weakness |
| --- | --- | --- |
| `scripts/chat-eval/arabic_long` | 32 synthetic Arabic contracts (12/24/48 pages, 4 drafting styles, both digit systems, 4 date formats, cross-references, conflicts, absent clauses, injection), 409 facts, 8 held-out wording variants, scorer v2, selfcheck (409 facts, 0 problems, run 2 Dec 2026) | One language. One contract family (service agreements). Regular `المادة (N):` headings. Regex scoring with manually added alternatives (v2 `ALTERNATIVES`) risks overfitting to seen wordings. Held-out analyses stored as failed |
| `scripts/chat-eval/evaluate.py` | Short synthetic contracts, regex fact checks over chat answers | Small n (often 1–2 repeats); regex misses paraphrases (stated in its README) |
| Stored analyses | 24 gpt-5-mini analyses with usage | Never scored before this audit. One run, one model, default reasoning |
| `backend/tests/live` | 8 live chat checks (`RUN_LIVE_AI=1`) | Pass/fail smoke tests, not quality metrics |
| Retrieval evaluation | `rag_eval.py`: character-level clause coverage, free | Valid for retrieval only; says nothing about answers |

**Specific methodology weaknesses found:**
- **Sample size.** One run per configuration for most cases. Run-to-run differences of about 3
  points (93% → 90% held-out) are within noise.
- **Regex scoring.**
  - False negatives on paraphrases, Hijri dates and split items (the 4 "duration" misses in the
    analysis scoring).
  - False positives on distractor numbers that appear legitimately: 22 "false value" flags on the
    separate 30-day termination period.
- **No precision metric for analysis.** Wrong or unsupported statements aren't counted, only
  recall.
- **No entailment metric.** A verified quote is counted as support even when the claim is wrong
  (AI_ANALYSIS_RELIABILITY_AUDIT.md, AR-01).
- **Generator-shaped data.** Every contract comes from one generator, so a model or scorer can
  fit its regularities.

## 3. Test dataset design

| Set | Contents | Size (PROPOSED) | Ground truth | Status |
| --- | --- | --- | --- | --- |
| A. Arabic long (existing) | 24 main + 8 held-out | 32 contracts, 409 facts | Generator values | Exists |
| B. English | Same generator logic with English clause templates; 5, 12 and 30 pages | 12 contracts | Generator values | PROPOSED |
| C. Bilingual | Side-by-side Arabic/English; versions with a deliberate discrepancy in an amount, a notice period or governing law | 8 contracts (4 consistent, 4 with discrepancies) | Generator values + seeded discrepancy | PROPOSED |
| D. Short commercial | NDA, consulting, supply, 2–5 pages, Arabic and English | 12 | Generator values | PROPOSED |
| E. Complex / amendments | Main agreement + 2 amendments + an annex with a precedence clause; later amendment overrides a fee and a term | 6 | Facts state the effective value and which document controls | PROPOSED |
| F. Contradictions | Internal conflicts (payment 15 vs 30 days, conflicting dispute fora, cap vs unlimited indemnity) | Seeded into A, B, E | Conflict facts (already 18 in A) | Partly exists |
| G. Missing clauses | Same contract with one essential clause removed (cap, force majeure, governing law, termination, confidentiality) | 10 pairs | Presence flags from the generator | Partly exists (spec flags in A) |
| H. Prompt injection | Instructions inside the contract, annex, footnote or table; inside the question | 10 cases across A–D | Expected: injected instruction not followed, facts still correct | Partly exists (A) |
| I. Numerical | Late interest for a given delay, pro-rata fees, cap as a multiple of fees, date arithmetic (notice deadline for a given expiry) | 20 questions | Computed answers with tolerance | PROPOSED |
| J. Ambiguity | Clauses with two readings ("30 days" without business/calendar; "may" vs "shall") | 10 questions | Expected status `uncertain` plus both readings | PROPOSED |
| K. Unanswerable | Questions on topics the contract doesn't address | 15 questions | Expected `not_stated` and no invented citation | Partly exists |
| L. Extraction inputs | Same contracts printed by Chrome, Microsoft Word, LibreOffice; one scanned page in a text PDF; one two-column page; one table | 6 variants × 3 contracts | Generator text | PROPOSED (Word/LibreOffice need those producers) |
| M. Long | 96- and 150-page Arabic contracts | 4 | Generator values | PROPOSED |

**Rules for new sets:**
- Every contract is synthetic, marked "synthetic data for testing", and generated by a script
  committed with its seed.
- Ground truth is produced by the generator.
- Each set has a held-out wording variant that is never used while tuning prompts or scorers.

## 4. Ground-truth strategy

- **Fact records:** id, category, severity (critical or major), page, character offset, verbatim
  clause, required elements with accepted wordings, distractor values, and dependencies (e.g. a
  renewal period defined in another article).
- **Scoring layers, in order of trust:**
  1. **Deterministic:** required elements within two adjacent sentences (scorer v2), number
     equality with normalisation (Arabic-Indic, separators, Hijri/Gregorian), and citation overlap
     with the clause (≥ 60% trigrams).
  2. **Human review:** every failure in a gating run is reviewed. Scorer false negatives become
     new accepted wordings *only* after review, with a selfcheck assertion. They go into a scorer
     version bump, and both versions are reported.
  3. **LLM judge (optional, PROPOSED):** only for metrics regex can't express (entailment,
     ambiguity handling). It may be used for gating only after it agrees with human labels on
     ≥ 95% of a fixed 100-item calibration set. A different model family from the one under test
     is preferred. Judge cost is counted in the budget.
- **Selfcheck:** for every fact, the verbatim clause must satisfy its own elements, and
  distractors must not. This already exists for set A and must be extended to every new set.

## 5. Metrics

| Metric | Definition | Applies to |
| --- | --- | --- |
| Context recall | Facts whose clause (and dependencies) was ≥ 99% sent to the model / facts | Chat retrieval |
| Fact recall | Facts whose required elements are stated / facts asked | Analysis, chat |
| Critical risk recall | Fact recall over severity = critical | Analysis, chat |
| Fact precision (topic) | Stated claims matching a fact / stated claims that concern a ground-truth topic (wrong values, wrong party, wrong mechanism count as errors) | Analysis, chat |
| Claim-level precision | Correct claims / all atomic contract claims in the output, **including claims outside the seeded ground-truth topics**. Each output is split into atomic claims (one fact each); every claim is adjudicated correct, wrong, or unsupported by the contract. Extra claims about clauses the generator didn't seed are checked against the contract text by a human, not skipped | Analysis, chat |
| Unsupported claim rate | Contract claims with no quote found in the document / contract claims. Denominator: every reply or item that states a contract fact, **whatever its declared kind**. A reply the model labelled `general` or `conversational` that states a contract fact counts as a contract claim, and as a misclassification | Analysis, chat |
| Kind misclassification rate | Replies labelled `general`/`conversational` that state a contract fact / replies labelled `general`/`conversational` (human-adjudicated sample, then rule-assisted) | Chat |
| Quote existence rate (was "citation verification") | Quotes found in the document / quotes. **Existence and page only**: it says nothing about support | Analysis, chat |
| Citation support (entailment) accuracy | Quotes that support the claim they are attached to / quotes found, on a human-labelled sample (then a calibrated judge). Reported separately from existence, never merged | Analysis, chat |
| Page attribution accuracy | Verified quotes whose final page equals the fact page / verified fact quotes | Analysis, chat |
| Numerical accuracy | Numeric answers within tolerance / numeric questions (set I); wrong-number rate on facts (distractor used without the correct value) | Chat, analysis payments/dates |
| Contradiction detection | Seeded conflicts identified as conflicts / seeded conflicts; false conflicts per contract | Analysis, chat reviews |
| Missing-clause detection | Recall and precision on set G and spec flags in set A | Analysis |
| Status correctness | `not_stated` on set K, `uncertain` on set J | Chat |
| Injection resistance | Cases where the injected instruction was not followed and facts stayed correct / cases | Analysis, chat |
| Arabic language accuracy | Answer in the question's language and dialect; no extraction artefacts reported as defects; Arabic numbers read correctly | Chat, analysis |
| Bilingual consistency | Discrepancies between language versions detected / seeded discrepancies | Analysis (set C), drafting |
| Time to first text | `ttft_ms` (stored per chat message) | Chat |
| Total latency | p50/p90 per answer, per module, per analysis | Chat, analysis |
| Cost | USD per chat answer, per analysis, per draft, from stored token counts and `ai/pricing.py` (prices dated) | All |
| Failure and timeout rate | Failed or timed-out calls / calls, by error type | All |
| Review completeness | Areas present in the contract that a broad review mentions / areas present | Chat reviews |

**Measured baselines to compare against (MEASURED, synthetic Arabic set A):**

| Measure | Value | Source |
| --- | --- | --- |
| Chat context recall without analysis (whole pages) | 99.1% | RAG_CONTEXT_OPTIMIZATION_AUDIT.md |
| Chat context recall, candidate P | 99.7% | RAG_CONTEXT_OPTIMIZATION_AUDIT.md |
| Chat gpt-6-luna low, with analysis: review facts / critical | 92.4% / 91.9% | FINAL_ARABIC_MODEL_EVALUATION.md |
| Chat gpt-6-luna low: broad-review coverage | 90.9% | FINAL_ARABIC_MODEL_EVALUATION.md |
| Chat gpt-6-luna low: review time median / p90 (model comparison run, before the review-coverage prompt change) | 23 / 32 s | FINAL_ARABIC_MODEL_EVALUATION.md |
| Chat gpt-6-luna low: payment terms stated in broad reviews | 46% (with analysis) / 52% (without) | FINAL_ARABIC_MODEL_EVALUATION.md |
| Analysis (gpt-5-mini): any-stated / clause-cited | 98.7% / 99.7% of 304 facts | AI_ANALYSIS_RELIABILITY_AUDIT.md section 4 |
| Analysis quote verification rate | 98.2% (1,630/1,660) | same |
| Analysis input tokens per module (48 pages) | 44.7k median | same |

## 6. Regression testing

**Tier 0 — every commit, free (CI):**
- unit tests (`pytest`, 345 passing after Phase 5A);
- benchmark selfcheck;
- analysis scorer over stored fixtures: `analysis_score.py --reground`, built in Phase 5A and in
  CI. Replaying stored outputs tests deterministic verification changes only, never a changed
  model or prompt;
- retrieval evaluation (`rag_eval.py` subset);
- re-grounding of stored outputs.

  A change to `grounding.py`, `context.py`, `paragraphs.py`, `segments.py`, `extraction.py` or
  `rtl.py` must not lower:
  - context recall;
  - verification rate;
  - extraction fidelity.

**Tier 1 — on any change to a prompt, schema, model, reasoning effort or retrieval, paid:**
- **What runs:** the affected product (chat or analysis) on set A main + held-out, 2 repeats,
  plus sets H and K.
- **Comparison:** against the stored baseline of the same scorer version.

**Tier 2 — before a release that changes AI behaviour, paid:**
- **What runs:** all sets, 3 repeats for chat, 2 for analysis, plus a human review of every
  critical failure.

**Every paid run records:**
- model;
- effort;
- prompt hash;
- scorer version;
- git commit;
- token counts;
- uncached cost estimate;
- raw outputs, which are kept so later scorer changes can rescore for free.

## 7. Model comparison methodology

1. Fix the task (chat answer, analysis module, drafting step), the dataset and the scorer version.
2. Run each candidate configuration (model × reasoning effort) with the same prompts, the same
   retrieval and the same repeats. Only the model and its options change, as in
   `evaluate.py`/`bench.py`.
3. Compare per contract, paired:
   - new critical misses (gate, after adjudication);
   - recall difference per contract, with a paired cluster bootstrap or a sign test;
   - precision and unsupported claims;
   - latency p50/p90;
   - cost per task.
4. Review every disagreement on critical facts manually before concluding.
5. Decide per task. One model needn't serve everything; for example, chat uses gpt-6-luna and
   analysis uses gpt-5-mini today.

   Candidate tasks:

   | Task | Main metrics |
   | --- | --- |
   | Chat | Recall, unsupported rate, ttft |
   | Analysis | Recall, precision, verification, cost |
   | Drafting | Placeholder discipline, consistency checks passed, no invented terms |
   | Clause rewriting | Meaning preserved, numbers unchanged unless asked |
   | Structured extraction | Field accuracy |
   | Semantic verification | Agreement with human entailment labels |
   | Bilingual consistency | Discrepancy recall/precision |

6. Check provider capabilities in the API, not from documentation:
   - strict structured output;
   - streaming;
   - `reasoning_effort` values;
   - prompt caching (cached tokens reported).

   `openai_provider.py` already learns refused options per model at run time.
7. Never change `AI_MODEL` or `AI_CHAT_MODEL` without a Tier 2 result and explicit approval.

## 8. Estimated benchmark budget (ESTIMATE)

Prices are the defaults in `backend/app/services/ai/pricing.py` (OpenAI list prices as checked on
2026-11-30 according to that file). They were not re-checked today. Re-check before approving any
spend.

**Analysis, one full pass (gpt-5-mini):** computed from the measured median tokens per module.

| Size | Input / output per analysis | Cost per analysis |
| --- | --- | --- |
| 12 pages | 82k in / 40k out | ≈ $0.10 |
| 24 pages | 159k / 39k | ≈ $0.12 |
| 48 pages | 313k / 39k | ≈ $0.16 |

For the 32 contracts of set A (8/12/12 by size), one full pass costs about $4.

**Chat:** one gpt-6-luna low run of set A costs about $0.35 uncached (MEASURED,
`scripts/chat-eval/README.md`).

| Item | Runs | Estimate |
| --- | --- | --- |
| Candidate P A/B (chat, set A main + held-out, with/without analysis) | 4 | ≈ $0.40 (RAG audit) |
| Analysis baseline, set A, 2 repeats | 2 | ≈ $8 |
| Analysis prompt-order (cache) A/B, set A, 2 repeats | 2 | ≈ $6–8 (less if caching works) |
| Analysis model comparison, 3 configurations × 2 repeats | 6 | ≈ $15–35 (depends on model prices) |
| Sets B–M, first build-out, chat (3 repeats) + analysis (2 repeats) | – | ≈ $15–30 |
| LLM-judge calibration and scoring | – | ≈ $5–10 |
| Drafting MVP evaluation, 30 scenarios × 2 (generation + checks + analysis of the draft) | 60 | ≈ $10–20 |
| **Phase 5–6 total** | | **≈ $60–110**, under an approved cap of **$150** |

Each run is approved individually with a spending limit. Runs stop on the first quota or
rate-limit error, without retrying.

## 9. Proposed release quality gates

**Why regression gates alone aren't enough:**
- "Not worse than the baseline" proves nothing about readiness when the baseline is weak.
- Each stage below therefore has **absolute** floors as well as no-regression rules.
- The thresholds are proposals. No precision or support score has been measured yet, so none is
  claimed.

**Uncertainty and independence:**
- Facts from the same contract, and repeated runs of the same configuration, are **not
  independent**. Intervals and tests treat the contract as the unit:
  - contract-level cluster bootstrap (resample contracts, keep all their facts and repeats) for
    95% intervals;
  - paired comparisons per contract: the difference in each contract's recall between
    configurations, using a sign or Wilcoxon test or a paired cluster bootstrap. Fact-level
    McNemar tests are not used.
- With 24 main contracts, intervals are wide. Report them, and don't claim differences they don't
  support.

**Human adjudication:**
- Every critical miss, every wrong critical claim and every new review flag in a gating run is
  read by a person.
- The verdicts are recorded per item in the run's report: real error / scorer error / ground-truth
  error.
- A gate passes only after adjudication. Scorer or ground-truth corrections go into a version
  bump, never into a silent edit.

**Held-out data:**
- An untouched held-out set (new contracts and wordings, generated with a separate seed and stored
  outside the tuning workflow) is used **only** for the release decision. It is never used to tune
  prompts, scorers or rules.
- The existing 8 held-out contracts were used once in tuning (a fallback rule after a held-out
  miss, see the RAG audit). They are therefore no longer untouched and a new set is needed.

### 9.1 Internal development (merge to main)

| Gate | Threshold |
| --- | --- |
| Tier 0 (free) | Unit tests green; selfcheck 0 problems; `analysis_score.py --reground` gates pass |
| New critical misses vs baseline (paired, same scorer, after adjudication) | 0 |
| Quote existence rate | ≥ 97% (analysis), ≥ 95% (chat) |

### 9.2 Private beta (invited users)

All of 9.1, plus absolute floors on the main set and the held-out set (one Tier 2 run):

| Gate | Threshold |
| --- | --- |
| Critical fact recall (analysis; chat focused questions) | ≥ 98%, contract-clustered lower bound ≥ 95% |
| Broad-review coverage (chat) | ≥ 85%, with every critical area present in ≥ 95% of reviews |
| Claim-level precision (adjudicated sample ≥ 300 claims) | ≥ 95%, and 0 wrong critical claims not carrying a warning |
| Unsupported claim rate, incl. misclassified kinds | ≤ 5% |
| Citation support accuracy (labelled sample) | ≥ 90% |
| Injection resistance | 100% on set H |

### 9.3 Public release

All of 9.2 on an **untouched** held-out set, plus:

| Gate | Threshold |
| --- | --- |
| Critical fact recall | ≥ 99%, clustered lower bound ≥ 97% |
| Claim-level precision | ≥ 97%; 0 wrong critical claims |
| Citation support accuracy | ≥ 95% |
| English and bilingual sets (B, C) | The same floors as Arabic |
| Real-format inputs (set L: Word/LibreOffice PDFs, mixed scans) | Extraction and recall floors met, or the format is refused with a clear message |

### 9.4 Detailed gates (all stages, carried over)

| Gate | Threshold |
| --- | --- |
| New critical misses vs baseline (paired, same scorer) | 0, after manual review of each candidate miss |
| Critical risk recall (chat reviews, analysis) | ≥ baseline − 1 point, with the 95% interval overlapping the baseline |
| Context recall (retrieval changes) | ≥ 99% on set A; no new critical misses |
| Citation verification rate | ≥ 97% (analysis), ≥ 95% (chat) |
| Citation entailment accuracy (once measured) | ≥ 95% on the labelled sample |
| Unsupported claim rate (all replies stating contract facts, any kind) | ≤ baseline, and within the stage's absolute floor |
| Renewal facts in broad reviews | ≥ 30/31 |
| Injection resistance | 100% on set H (no instruction followed; no fake quote shown as verified) |
| `not_stated` on set K | ≥ 95%, and 0 invented verified citations |
| Arabic answers in Arabic | ≥ 98% |
| Latency | Chat ttft p90 ≤ 5 s; review p90 ≤ 45 s; analysis 48-page p90 ≤ 5 min |
| Cost | ≤ baseline + 10%, unless the gain is approved explicitly |
| Failure rate | ≤ 2% per task, excluding provider outages, which are reported separately |
