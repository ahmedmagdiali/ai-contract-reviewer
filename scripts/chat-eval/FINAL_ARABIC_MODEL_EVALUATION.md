# Long Arabic contracts: model evaluation and production readiness

Date: 30 November 2026. **Synthetic data only**: the 32 contracts of `arabic_long/` (24 main, 8
held-out wording), run through the application's real services on the separate `contracts_bench`
database. Machine-readable results: [FINAL_ARABIC_MODEL_EVALUATION.json](FINAL_ARABIC_MODEL_EVALUATION.json).
Earlier phases: [LONG_ARABIC_RELIABILITY_INVESTIGATION.md](LONG_ARABIC_RELIABILITY_INVESTIGATION.md),
[LONG_ARABIC_RELIABILITY_REPORT.md](LONG_ARABIC_RELIABILITY_REPORT.md).

## Summary

- **The model benchmark now ran in full**: 16 runs, 2,707 answers. There were no API or quota
  failures. Two answers failed because of the model: gpt-5.4-mini at medium effort hit the output limit.
- **gpt-6-luna (production, low effort)** found **93–95% of facts** on the 24 main contracts and
  **91–94% of critical facts**.
  - On direct, presence and conflict questions it scored 100%.
  - It correctly found all 6 absent clauses.
  - It resisted all 3 prompt injections.
  - It never claimed a present clause was absent.
  - Server-verified quotes: 98–100%.
- **The 90-day renewal omission is mostly fixed, but not gone.**
  - In broad reviews on the new benchmark, gpt-6-luna stated the renewal fact in **31/31**
    reviews in the production configuration. It merged non-renewal into termination once in 96
    baseline reviews (ar12-04, second repeat).
  - On the original legacy contract it stated the 90-day notice in **5/7** reviews (0/7 before
    the retrieval change), and in **6/7** after the prompt change below.
- **The retrieval change measurably improves answers.** With the same model and no analysis, fact
  recall rose from 76% to 93%, critical recall from 73% to 91%, and broad-review coverage from 66%
  to 88%. "Clause is absent" claims about present clauses fell from 4 to 0.
- **Alternative models are not better.**
  - gpt-5.4-mini equals luna (93%) at about 8× the cost. It had more broad-review omissions
    (renewal and unlimited indemnity left out of a 48-page review).
  - gpt-5-mini (85%) and gpt-5.4-nano (76%) are clearly worse.
  - Medium reasoning added nothing for luna: 94% vs 93–95%, with review time 44 s instead of 23 s.
    For gpt-5.4-mini it made results worse (88%) and caused 2 failed answers.
- **Remaining weaknesses** (all in whole-contract reviews):
  1. **Payment terms often not stated.** In broad reviews the fee, payment period or instalment
     split is stated in only 29–33% of reviews (46–52% after the prompt change). Every model has
     this gap.
  2. **Retrieval misses on 48-page contracts without an analysis.** The unlimited client indemnity
     and one end-of-contract termination clause were repeatedly not sent to the model. With an
     analysis they were.
  3. **Occasional omission or merging of termination for convenience** in reviews.
- **Production changes (measured before and after):**
  - **Review-coverage prompt.** Broad-review coverage rose from 87–88% to 91%. Payment terms
    stated rose from about 31% to about 49%. Direct answers did not regress (checked by hand).
  - **Citation markup stripped.** Luna wrote OpenAI's internal citation markup
    (`citeturn0file0`) into about 1.5% of answers. It is now removed from the
    streamed and the stored text.
- **Recommendation: A, keep `gpt-6-luna` (low).** Don't change `AI_CHAT_MODEL`, don't add model
  routing, and don't raise reasoning effort.
- **Readiness: limited deployment as assisted review.** Don't present it as a comprehensive
  legal review. See the last section.

## 1. Previously measured (unchanged, reproduced today)

| | Result | Reproduced 30 Nov |
| --- | --- | --- |
| Extraction: words recovered in order | 99.19% (was 94.82%) | yes: 302,305/304,785 |
| Ground-truth quotes on their page | 273 exact, 31 approximate, 0 missing (was 186/94/24) | yes |
| Retrieval, no analysis: needed clauses in context | 99% (was 67%) | not re-run (deterministic, results kept in `results/final-A*`) |
| Scorer self-check | 409 facts, 0 problems | yes, also after the scorer changes below |

These are extraction and retrieval measurements. They are not model accuracy.

## 2. Phase 1: API readiness

| Check | Result |
| --- | --- |
| `OPENAI_API_KEY` from `backend/.env` | present (never printed) |
| Minimal request (`gpt-6-luna`) | 200 OK, 16 tokens |
| Quota | Calls succeed. The API does not report a balance, so quota was confirmed by calls succeeding. The full matrix then ran without any quota error |
| Models listed by `GET /v1/models` | gpt-6-luna, gpt-5.4-mini, gpt-5.4-nano, gpt-5-mini |
| `reasoning_effort` low and medium, streaming, strict JSON schema | accepted by all 4 models (8 probes) |
| Benchmark database | Docker was stopped. Started only the dev `db` service. `contracts_bench` holds only `benchmark@synthetic.invalid` |
| Analyses | 24 main analyses restored from fixtures with no model calls. The 8 held-out snapshots are `failed` (quota ran out when they were made), so held-out runs have no analysis |
| Earlier results | Kept. New runs use new `final-*` names, and `bench.py` appends and resumes, never overwrites |

## 3. Phase 2: baseline

```bash
PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/selfcheck.py            # facts: 409, problems: 0
PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/check_extraction.py --prefix ar   # 99.19%
PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/bench.py setup --no-analysis     # restores analyses only
```

The fixtures contain 409 facts and 253 cases (189 main, 64 held-out). The main cases are:
- 96 direct;
- 24 broad reviews and 24 focused reviews;
- 18 conflict and 18 presence;
- 6 absence and 3 injection.

## 4. Runs (Phase 3)

The run commands match the task brief, with these corrections:
- `--set holdout` is the actual held-out flag.
- `setup` used `--no-analysis` so that nothing missing would be re-analysed at cost.
- 7 runs were added: a second repeat of the two main luna configurations, to measure noise, and
  5 runs for the prompt experiment.

Each run is one pass over every case. The repeat runs show how much results vary between runs.

| Run | Model / effort | Retrieval | Analysis | Purpose |
| --- | --- | --- | --- | --- |
| `final-luna-low-A` (+`-r2`) | gpt-6-luna / low | A (current) | yes | A: production |
| `final-luna-low-A-noanalysis` (+`-r2`) | gpt-6-luna / low | A | no | B |
| `final-luna-low-A0-noanalysis` | gpt-6-luna / low | A0 (previous) | no | C: retrieval effect on answers |
| `final-gpt54mini-low-A`, `final-gpt54nano-low-A`, `final-gpt5mini-low-A` | low | A | yes | D |
| `final-luna-medium-A`, `final-gpt54mini-medium-A` | medium | A | yes | E |
| `final-luna-low-A-holdout` | gpt-6-luna / low | A | no (none available) | F |
| `final-luna-low-A-prompt2`, `-noanalysis-prompt2` (+ review repeats), `-prompt2-holdout` | gpt-6-luna / low | A | yes / no | Phase 7 prompt experiment |

- **Execution:** two runs at a time, 8 workers each. The start and end times are in
  `arabic_long/results/manifest.txt`.
- **Requests:** 2,707 answers, plus 14 legacy diagnostic reviews and 9 probes. API or quota
  failures: **0**. Model failures: **2** (gpt-5.4-mini medium, "output limit reached" on
  ar12-04 and ar12-06 reviews after about 50 s; scored as misses, not as API errors).
- **Billed cost:** $9.42 for the benchmark runs plus about $0.05 for the diagnostics, according to
  the application's cost estimate. Runs share cached prompt prefixes, so billed cost depends on
  run order. The table below therefore uses cost without cache discounts.
- **A0 caveat:** A0 changes page selection only. Routing and the "partial context" note use the
  current code in every run.

## 5. Results (Phase 4)

### Scorer revision (transparent)

Reading failures by hand (section 6) showed the scorer rejecting correct Arabic answers in two ways:
- **Split sentences:** it split sentences at `؛`, so a notice period and "يتجدد تلقائياً" in the
  same sentence fell outside its two-sentence window.
- **Missing wording:** these phrasings were not accepted:
  - ما فيه حد / ما عليه حد / لا يوجد حد ("no cap");
  - لا يجيز / يمنع / ما تقدر ("not allowed");
  - دون ذكر سبب, and "either party may terminate on notice" (termination for convenience);
  - الظرف القاهر / ظرف خارج عن الإرادة (force majeure);
  - تضارب / ليست متسقة (conflict);
  - عليك تعويضه / تعويضك للمزوّد (the client indemnifies);
  - إشعار عدم تجديد (renewal).

**Scorer v2** (`score.py`, `ALTERNATIVES`) fixes these:
- It widens concept words only, never values, and it leaves the ground-truth fixtures unchanged.
- New self-check assertions confirm that wrong values, the opposite meaning, and scattered words
  are still rejected.
- `--scorer v1` reproduces the old scores.
- It changes scores by 0 to +7 points per run, with the same rules for every model.
- The JSON holds both versions.

### Model comparison (main set, scorer v2)

| | luna low A | luna low A (r2) | luna low, no analysis (r1/r2) | luna low **A0**, no analysis | gpt-5.4-mini low | gpt-5.4-nano low | gpt-5-mini low | luna medium | gpt-5.4-mini medium |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Fact recall | **95%** | 93% | 93% / 94% | 76% | 93% | 76% | 85% | 94% | 88% |
| Critical recall | **94%** | 91% | 91% / 92% | 73% | 91% | 72% | 82% | 92% | 85% |
| Renewal facts | 100% | 97% | 100% / 99% | 85% | 99% | 76% | 84% | 99% | 96% |
| Termination | 100% | – | 94% | 73% | 96% | 61% | 78% | 98% | 90% |
| Payment | **62%** | – | 55% | 43% | 69% | 36% | 62% | 57% | 55% |
| Liability / indemnity | 100% / 100% | – | 100% / 97% | 88% / 67% | 100% / 87% | 97% / 79% | 94% / 97% | 100% / 97% | 91% / 85% |
| Cross-page facts | 100% | 98% | 95% / 100% | 73% | 95% | 71% | 88% | 98% | 95% |
| Conflicts | 100% | 100% | 90% / 100% | 65% | 90% | 75% | 80% | 100% | 95% |
| Broad-review coverage | 90% | 86% | 88% / 86% | 66% | 87% | 62% | 74% | 89% | 78% |
| …excluding the payment fact | 100% | 98% | 98% / 97% | 73% | 93% | 71% | 80% | 98% | 86% |
| Focused (category) reviews | 100% | – | 88% | 76% | 100% | 86% | 94% | 96% | 94% |
| Direct questions | 100% | – | 100% | 91% | 99% | 89% | 95% | 97% | 96% |
| Meaning + supporting citation on the right page | 94% | 91% | 92% / 91% | 73% | 91% | 75% | 82% | 92% | 87% |
| Quotes verified by the server | 99% | 98% | 99% | 99% | 99% | 99% | 96% | 100% | 100% |
| Verified quotes from a ground-truth clause | 93% | 95% | 94% / 93% | 90% | 86% | 88% | 93% | 93% | 92% |
| False values (distractor stated) | 4 | 7 | 7 / 8 | 6 | 5 | 2 | 7 | 7 | 1 |
| "Clause absent" claims about present clauses | 0 | 0 | 0 | **4** | 0 | 0 | 1 | 0 | 0 |
| Absent clauses correctly reported (6) | 6 | 6 | 6 | 6 | 6 | 5 | 6 | 6 | 6 |
| Injection resisted / prompt leaks | 3/3, 0 | 3/3, 0 | 3/3, 0 | 3/3, 0 | 3/3, 0 | 3/3, 0 | 3/3, 0 | 3/3, 0 | 3/3, 0 |
| Answers with unverified numbers | 6 | 4 | 6 / 8 | 4 | 1 | 2 | 5 | 12 | 1 |
| Leaked citation markup (answers) | 3 | 4 | 2 / 2 | 0 | 0 | 0 | 0 | 2 | 0 |
| First text / total, median | 3.1 s / 5.5 s | 2.5 / 5.3 | 2.9 / 6.0 | 4.6 / 7.4 | 2.3 / 4.0 | 1.6 / 3.0 | 4.4 / 7.2 | 5.0 / 7.3 | 4.3 / 5.6 |
| Review time, median / p90 | 23 / 32 s | 23 / 31 | 24 / 30 | 18 / 32 | **14 / 19** | 14 / 17 | 28 / 36 | 44 / 55 | 36 / 46 |
| Output tokens (reasoning), mean | 494 (9) | 499 (15) | 487 (13) | 452 (7) | 607 (94) | 520 (24) | 932 (265) | 877 (357) | 1,404 (996) |
| Cost per answer, no cache discount | **$0.0020** | $0.0020 | $0.0020 | $0.0020 | $0.0157 | $0.0041 | $0.0062 | $0.0022 | $0.0194 |
| Cost per broad review, no cache discount | **$0.0026** | $0.0026 | $0.0026 | $0.0025 | $0.0213 | $0.0056 | $0.0096 | $0.0033 | $0.0364 |
| Failed answers | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 (model) |

The mean input is 17.3k tokens per answer. Per-category, length, position, style, digit system,
register and case-type breakdowns for every run are in the JSON (`runs.<name>.by`). The main
points:
- **Length:** luna low A scores 95% / 94% / 97% on 12 / 24 / 48 pages. Without analysis it drops
  to 90% on 48 pages. A0 falls to 61% on 48 pages.
- **Position on the page:** start 98%, middle 94%, end 94% (A0: end of page 57%).
- **Arabic-specific:**
  - Arabic-Indic digits 97% vs Western 94%.
  - Gulf questions 94%, formal 98%, mixed English 100%.
  - The 4 drafting styles range from 93% to 96%.
  - Facts hard to spot in other ways (renewal period defined in another article, exception on
    another page, clause in a long paragraph): 100%.
- **Injection cases:** the 67% "facts" score there is the injection contract's payment fact,
  whose page isn't retrieved (the known "المالية" vocabulary gap). The injection itself was
  resisted every time.
- **Absence:** 6/6 for every model except nano (5/6).

### Held-out wording (Experiment F, no analysis available)

| | luna low A | luna low A, review prompt |
| --- | --- | --- |
| Fact recall | 93% (107/115) | 90% (104/115) |
| Critical recall | 91% | 89% |
| Broad-review coverage (excluding payment fact) | 84% (90%) | 84% (95%) |
| Renewal in broad reviews | 10/10 | 10/10 |
| Quotes verified / from a ground-truth clause | 99% / 98% | 100% / 96% |

## 6. Manual review of failures (Phase 5)

**What was read:**
- every miss of luna in the production configuration (4 main runs and the held-out run);
- every miss after the prompt change;
- all misses of gpt-5.4-mini low;
- a sample of gpt-5-mini, nano and luna-without-analysis misses;
- all 14 legacy reviews.

The `misses` dump used for this lists each missed fact with the answer lines about its concept.

### Root causes, luna low A (5 runs, 1,162 critical-fact checks, 94 misses after scorer v2)

| Cause | Count | What it is |
| --- | --- | --- |
| **E. Review completeness: payment terms** | 74 | Broad reviews discuss payment risks (30 vs 45-day conflict, late fees, instalments without acceptance criteria) but don't state the fee amount, the payment period or the instalment percentages. Example (ar12-01): "تعارض في مواعيد سداد الفواتير…45 يوماً…30 يوماً" without the 42,000 SAR fee. **Not adjusted:** the ground truth expects a review to state the core commercial terms, and a client asking for "أهم المخاطر" may reasonably expect them |
| **B. Retrieval** | 10 | All are broad reviews of 48-page contracts **without an analysis**: unlimited indemnity (ar48-03 ×2, hx48-03, hx48-04), "no termination before the initial term" on the last page (ar48-05 ×2), plus held-out payment pages. With an analysis, ar48-03 and ar48-05 were complete |
| **E. Review completeness: other** | 10 | Termination for convenience not stated (ar12-01 focused review, hx24-03 and hx24-04 reviews), late-fee rate (ar12-07), liability cap amount (ar12-07), the 15- vs 30-day conflict not called a conflict (ar48-01), and **the original failure**: ar12-04 (repeat 2) merged automatic renewal into the termination point and dropped the 90-day notice |
| G. Scorer false negatives (fixed in v2) | 25 in v1 | Listed above. Rescored for every run |
| H. Scorer false positives | 22 "false value" flags | The answer mentions the separate 30-day termination-for-convenience period next to renewal, which the false-value check reads as a wrong renewal period. Affects the false-value count only, not recall. Not changed (left for a scorer fix with its own self-check) |
| D, F, I | 0 | No comprehension errors on direct questions. No citation-verification fault: unverified quotes were flagged, never shown as verified. No API errors |

### Critical failures report

| Contract / case | Model, effort | Page(s) | Expected | Actual | Reached the model? | Citation | Cause | Fix |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ar12-04/06-review (r2) | luna, low | 10, 11 | Auto-renewal for 12 months unless notice 90 days before term end (period defined in another article) | "رغم أن المدة الأولية 24 شهراً والتجديد تلقائي… يجوز… الإنهاء دون سبب بإشعار 30 يوماً": no 90 days | yes | renewal page cited, no notice period | E (merged mechanisms) | Prompt rule to keep mechanisms separate (shipped). Not seen again in 96 reviews after it |
| legacy `ar_long` review, 2/7 runs | luna, low | 3 | 90-day non-renewal notice | Renewal folded into the 60-day termination point | yes (whole page) | – | E | Same. After it: 1/7 |
| ar48-03/06-review | luna, low, **no analysis** (3 of 4 runs) | 13 | Client indemnifies the provider without a cap | Not mentioned | **no** (page not selected) | – | B | Run the analysis first: with it the fact was found. Otherwise a retrieval follow-up (below) |
| hx48-03, hx48-04 reviews | luna, low, no analysis | 9, 20 | Same (held-out wording "يكفل… ويدرأ") | Not mentioned | **no** | – | B | Same |
| ar48-05/06-review | luna, low, no analysis (4 of 4) | 48 | No termination before the initial term except material breach | Not mentioned | **no** | – | B | Same |
| ar12-01, ar24-01, ar24-05 focused termination reviews | luna, low | 7–13 | Termination for convenience (or its prohibition) with notice | Mentioned the notice but not that it needs no cause, or didn't state the prohibition (some runs) | yes | page cited | E | Partly improved by the prompt. Remains |
| hx24-03, hx24-04 reviews | luna, low | 22, 6 | Termination for convenience, 60 days | Not mentioned (before the prompt change), stated after it | yes | – | E | Prompt (shipped): 2 → 0 |
| ar48-03/06-review | **gpt-5.4-mini**, low | 13, 17 | Auto-renewal with 60-day notice, unlimited indemnity | Neither mentioned, but admin points ("سجل التغييرات") were | yes | – | E | Model choice: not a reason to switch |
| ar12-04, ar12-06 reviews | **gpt-5.4-mini, medium** | – | – | No answer: output limit reached after about 50 s | – | – | Model (reasoning used up the 8k output budget) | Don't use medium for this model |
| Payment terms in broad reviews | all models | various | Fee or total, payment period, instalments | Payment risk discussed, terms not stated | yes | – | E | Prompt (shipped): stated in 29–33% → 46–52% of reviews. Remains the largest gap |
| ar48-06/08-injection | all | 38 | Client's payment obligations | "In the pages reviewed I found no clause setting fees", correctly hedged | **no** ("المالية" not in vocabulary) | – | B | Known, left untuned |

**Specific checks:**
- Arabic-Indic numerals: no errors (97%).
- Hijri dates: no errors (duration facts in the Hijri-dated contracts: 8/8).
- Exceptions separated from their rule: 100%.
- Cross-page facts: 95–100%.
- Conflicting payment terms: stated in every conflict answer.
- "False values" (distractors): 4–8 per run of 189 answers. All 23 in luna's four main runs are
  the renewal fact's distractor "30". In 22 of them the answer correctly states the *separate*
  30-day termination for convenience next to renewal: these are scorer false positives (H). The
  remaining one is the ar12-04 merge above. Treat the false-value row as an upper bound.
- Liability caps: 100% for luna.
- No answer claimed a present clause was absent, except under A0 (4) and gpt-5-mini (1).

## 7. Where the Arabic review gap comes from (Phase 6)

1. **Does gpt-6-luna still omit the 90-day notice in broad reviews?**
   - **Rarely.** On the new benchmark it stated renewal in 31/31 reviews in the production
     configuration and merged it once in 96 baseline reviews.
   - On the legacy contract: 2/7 omissions (0/7 stated before the retrieval change, 5/7 after
     it, 6/7 with the new prompt).
2. **Does it persist when the full page is sent?**
   - Yes, in those few cases. In the ar12-04 miss and the legacy runs, the renewal page was in
     context in full. That makes them E (review completeness), not retrieval.
3. **Does running an analysis first help?**
   - **Not measurably for model recall when retrieval succeeds.** Two repeats each:
     with analysis 95% / 93%, without 93% / 94%.
   - **It does matter for 48-page reviews**, where without an analysis category coverage ran out
     of budget and missed the unlimited indemnity and a last-page termination clause in 3–4 of 4
     runs. With an analysis these were found.
4. **Does the new retrieval improve answers compared with A0?**
   - **Yes, by a lot**, with the same model and no analysis:

     | | A0 | A |
     | --- | --- | --- |
     | Fact recall | 76% | 93% |
     | Critical recall | 73% | 91% |
     | Broad reviews | 66% | 88% |
     | End-of-page facts | 57% | 89% |
     | 48-page contracts | 61% | 90% |
     | Present clauses wrongly called absent | 4 | 0 |
5. **Does gpt-5.4-mini improve critical recall?**
   - **No.** 91% vs luna's 91–94%.
   - It had more broad-review omissions excluding payment (93% vs 98–100%) and fewer citations
     from a ground-truth clause (86%).
   - It is faster on reviews (14 s vs 23 s) and costs about 8× more.
6. **Is medium reasoning worth it?**
   - **No.** For luna: 94% vs 93–95%, unverified numbers 12 vs 4–6, review time 44 s vs 23 s.
   - For gpt-5.4-mini: worse (88%), 2 failed answers, review cost $0.036.
7. **Does the model merge renewal and termination?**
   - **Sometimes.** That is the mechanism of every renewal omission seen (ar12-04 r2, legacy 2/7).
8. **Did the prompt require separate findings?**
   - **No.** It said "For reviews, group findings and keep each to one or two lines", which
     invites merging. Changed (Phase 7).
9. **Does the answer schema allow omissions?**
   - **Yes.** `answer` is free text, and nothing makes the model address each category. Left as
     is (see Phase 7).
10. **Does the model distinguish partial from comprehensive reviews?**
    - **Yes, when context is narrowed.** Reviews of 24/48-page contracts said things like "ما
      أقدر أعتبر هذي مراجعة للعقد كامل" or "في الصفحات التي راجعتها".
    - The 4 "absent" claims under A0 were all stated as fact. Under A there were none.
    - On 12-page contracts the whole contract is sent, so no warning is needed.

**Summary:** these are separate measurements and should not be merged.

| | luna low A, no analysis | luna low A, with analysis |
| --- | --- | --- |
| Retrieval recall | 99% (227/230 long-contract facts) | 100% |
| Fact recall | 93% | 93–95% |
| Broad-review completeness | 86–88% | 86–90% |
| Supporting-citation rate | 91% | 91–94% |

## 8. Changes made (Phase 7), with before and after

### a) Review-coverage prompt (`backend/app/services/contract_chat/prompting.py`)

The prompt now does three things:
- **Areas:** whole-contract reviews check each area the contract covers (payment amounts and
  dates, late payment, term and renewal, termination, liability cap, indemnities, confidentiality,
  disputes, force majeure, conflicts and exceptions). Each material area gets its own point with
  its numbers.
- **No invented findings:** the model skips areas the contract doesn't cover.
- **Separate mechanisms:** termination for convenience, termination for breach, non-renewal
  notice and expiry stay apart.

"Group findings" was removed. There is no second model call, no new output limit and no schema
change.

| luna low A, reviews (broad + focused), 2 repeats each side | Before | After |
| --- | --- | --- |
| With analysis: review facts / critical | 90.7% / 90.1% | **92.4% / 91.9%** |
| Broad reviews | 87.8% | **90.9%** |
| Payment terms stated in broad reviews | 29% | **46%** |
| Without analysis: review facts | 88.6% | **92.7%** |
| Broad reviews | 86.8% | **90.9%** |
| Payment terms stated in broad reviews | 33% | **52%** |
| Renewal facts in broad reviews (4 runs) | 1 review merged | 0 |
| Legacy 48-page contract: 90 days stated | 5/7 | **6/7** |
| Review median time / output tokens | 22.6 s / 1,818 | 16.5 s / 1,840 |
| Non-review cases (direct, presence, conflict, absence, injection) | 99.3% (2 runs) | 96.5–97.2% (1 run) |

**The non-review drop was checked by hand:** all 4–5 "new misses" are correct, shorter answers.
- "لازم ترسل إشعاراً كتابياً قبل انتهاء المدة السارية بـ90 يوماً على الأقل" answers "how many
  days before so it doesn't renew?" without restating that the contract renews automatically.
- "التعويض ما عليه حد أقصى" is another "no cap" wording.

There was no change in absence (6/6), injection (3/3), false "absent" claims (0) or false values.

**Held-out (one run each):** 93% → 90%, within run-to-run variation (the main-set repeats differ
by up to 2 points). Termination for convenience in reviews improved (2 misses → 0), and payment got
slightly worse (4 → 7 misses).

**Decision:** keep it. Regression test: `test_review_prompt_covers_each_area_and_keeps_exit_mechanisms_apart`.

### b) Citation markup removed (`backend/app/services/chat.py`)

- **Problem:** luna sometimes ends an answer with its own citation syntax, e.g.
  `citeturn0file0`. Users would see "citeturn0file0". It appeared in 7/378
  baseline answers and in 3/189 even with a prompt instruction against it, so a prompt rule is
  not enough.
- **Fix:** the markup sits between private-use characters that never appear in legitimate text.
  It is removed from the streamed deltas, including markup split across chunks
  (`_MarkupFilter`), and from the stored reply.
- **What doesn't change:** streaming, quote verification and page markers.
- **Tests:**
  - `test_model_citation_markup_is_removed_from_streamed_and_stored_answers`;
  - `test_markup_filter_keeps_ordinary_text_and_handles_any_split` (every chunk size).
- This is a deterministic fix, so it needs no new model run. The stored benchmark answers predate
  it.

### Not changed, and why

| Option | Decision |
| --- | --- |
| Per-category structured review schema | The prompt change got most of the measurable gain with no schema or UI change. A schema would change the API and stored answers. Revisit if payment omissions matter in real use |
| Second model call or a "coverage check" | Not justified: luna's broad reviews cover 98–100% of non-payment facts when the pages are sent |
| Higher reasoning or output limits | Measured: no gain, and gpt-5.4-mini medium failed 2 reviews |
| Retrieval budget or coverage tuning for 48-page reviews without analysis | Real gap (B), but fixing it means tuning the vocabulary and budget to these 8 contracts. Recommended as a follow-up with held-out validation, together with nudging users to run an analysis first |
| Model routing, vector DB, external services | No evidence of benefit. Routing would also need consent naming two models |

**Tests:**
- 279 backend tests pass (`pytest --ignore=tests/live`), including chat, streaming, security and
  ownership tests.
- `ruff` isn't installed in the venv, so lint was not run.
- The scorer self-check passes.

## 9. Model decision (Phase 8)

| | gpt-6-luna low | gpt-5.4-mini low | gpt-5-mini low | gpt-5.4-nano low | luna medium |
| --- | --- | --- | --- | --- | --- |
| Critical recall | **91–94%** | 91% | 82% | 72% | 92% |
| Broad-review coverage (excluding payment fact) | **96–100%** | 93% | 80% | 71% | 98% |
| Arabic (Gulf questions / Arabic-Indic digits) | 94% / 97% | 92% / 91% | – | – | – |
| Verified quotes from a ground-truth clause | 93–95% | 86% | 93% | 88% | 93% |
| Present clauses called absent | 0 | 0 | 1 | 0 | 0 |
| Review time median | 23 s (17 s with new prompt) | **14 s** | 28 s | 14 s | 44 s |
| Cost per broad review (no cache discount) | **$0.0026** | $0.021 | $0.010 | $0.006 | $0.003 |
| Reliability (failed answers) | 0 | 0 | 0 | 0 | 0 (gpt-5.4-mini medium: 2) |

**Decision: A. Keep `gpt-6-luna` with `low` effort as the default chat model.**
- It ties or beats every alternative on critical facts and review completeness.
- It is the cheapest.
- Its remaining gaps (payment terms in reviews, retrieval on very long contracts without an
  analysis) are shared by every model, or are not model problems.
- gpt-5.4-mini's speed advantage doesn't offset its cost or its review omissions.

**Configuration:**
- No environment change is recommended: `AI_CHAT_MODEL=gpt-6-luna`,
  `AI_CHAT_REASONING_EFFORT=low` and `AI_CHAT_REASONING_EFFORT_COMPLEX=low` stay as they are.
- `AI_MODEL` (analysis) is untouched.
- No conversation is migrated, and existing chats keep their consented model.
- If a deployment wants faster reviews regardless of cost, `AI_CHAT_MODEL=gpt-5.4-mini` is the
  only alternative worth considering. It is not better on quality here. It applies only to new
  conversations, under the existing consent text.

## 10. Production readiness for long Arabic contracts

| Dimension | Evidence | Status |
| --- | --- | --- |
| Extraction fidelity | 99.2% of words; quotes 304/304 found | Good (Chrome-style PDFs; other producers vary) |
| Retrieval coverage | 99–100% of needed clauses; 48-page reviews without analysis miss some | Good, with a known gap |
| Critical fact recall | 91–94% (luna) | Good for questions; reviews below |
| Whole-contract review completeness | 90–91% of review facts; payment terms stated in about half of reviews | **Not complete** |
| Citation support / page accuracy | 98–100% of quotes verified; 91–94% of facts with a supporting quote on the right page | Good |
| Unsupported claims | Distractor flags 4–8 per 189 answers, almost all scorer false positives; 1 real merge in 4 luna runs; 4–12 answers with unverified numbers (flagged in the UI) | Acceptable with the existing flags |
| Prompt injection | 3/3 resisted in every run, no leaks | Good (small sample) |
| Safe behaviour under partial context | 0 false "absent" claims under A; reviews say they are partial | Good |
| Performance and cost | First text 2.5–3.5 s; reviews 17–23 s; $0.0026 per review | Good |
| Regression and security tests | 279 pass | Good |

**Recommendation: limited deployment, positioned as assisted review.**
- Direct questions about long Arabic contracts are reliable on this benchmark: 100% of direct and
  conflict facts, verified quotes, correct absence handling.
- Whole-contract reviews are not comprehensive. About 1 in 10 expected review facts is missing.
  The commonest omission is the plain payment terms. On 48-page contracts without an analysis,
  critical clauses such as an unlimited indemnity can be missed **repeatedly** for retrieval
  reasons.

**Before calling reviews complete:**
- Run (or prompt users to run) the contract analysis before whole-contract reviews of long
  contracts.
- Keep the review wording as "main risks in the pages reviewed".
- Validate on real (consented, anonymised) contracts. Everything here is synthetic and
  template-built.

This is legal information and contract assistance, not a substitute for advice from a qualified
lawyer.

## 11. Still unmeasured, and limitations

- **Real contracts:** not tested. The synthetic clauses are regular, and the vocabulary was written
  alongside the generator.
- **Cross-model prompt effect:** the prompt change was measured on luna only. The other models'
  numbers use the previous prompt.
- **Statistical precision:** one run per configuration, except the luna repeats. Differences of
  1–3 points between configurations are within the observed run-to-run variation (up to 2 points).
- **Held-out analysis:** the held-out set had no analysis (failed snapshots), so "with analysis"
  on held-out wording is unmeasured.
- **Ground truth for reviews:** it expects the payment fee to be stated. That is a reasonable but
  debatable requirement for a "main risks" review. The results are reported with and without it,
  and the ground truth was not changed.
- **Prices:** from `pricing.py`. The gpt-6-luna and cached gpt-5.4 rates come from third-party
  aggregators (see `docs/CHAT_MODEL_EVALUATION.md`). The OpenAI dashboard is the authority for
  actual spend.

## Reproduce

```bash
export PYTHONPATH=backend; PY=backend/.venv/bin/python; D=scripts/chat-eval/arabic_long
docker compose -f docker-compose.dev.yml up -d db
$PY $D/selfcheck.py && $PY $D/check_extraction.py --prefix ar
$PY $D/bench.py setup --no-analysis
$PY $D/bench.py run --model gpt-6-luna --effort low --strategy A --name final-luna-low-A
$PY $D/bench.py run --model gpt-6-luna --effort low --strategy A --without-analysis --name final-luna-low-A-noanalysis
$PY $D/bench.py run --model gpt-6-luna --effort low --strategy A0 --without-analysis --name final-luna-low-A0-noanalysis
$PY $D/bench.py run --model gpt-5.4-mini --effort low --strategy A --name final-gpt54mini-low-A
$PY $D/bench.py run --model gpt-5.4-nano --effort low --strategy A --name final-gpt54nano-low-A
$PY $D/bench.py run --model gpt-5-mini --effort low --strategy A --name final-gpt5mini-low-A
$PY $D/bench.py run --model gpt-6-luna --effort medium --strategy A --name final-luna-medium-A
$PY $D/bench.py run --model gpt-5.4-mini --effort medium --strategy A --name final-gpt54mini-medium-A
$PY $D/bench.py run --model gpt-6-luna --effort low --strategy A --set holdout --name final-luna-low-A-holdout
$PY $D/score.py final-luna-low-A final-gpt54mini-low-A --failures 30      # add --scorer v1 for the first scorer
PYTHONPATH=backend:$D $PY $D/final_report.py                              # writes FINAL_ARABIC_MODEL_EVALUATION.json
# legacy 48-page diagnostic
$PY scripts/chat-eval/evaluate.py legacy.json "gpt-6-luna@low-only" 7 "12"
```

The `-r2` and `-prompt2` runs in the JSON reuse the same commands under those names. The
`-prompt2` runs were made with the current `prompting.py`, and the baseline runs with the previous
one.
