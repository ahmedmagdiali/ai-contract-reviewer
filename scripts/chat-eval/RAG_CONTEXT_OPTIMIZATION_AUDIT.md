# Arabic contract RAG: context-size optimisation audit

Date: 30 November 2026. Retrieval only, with **no model or API calls** and **synthetic data only**:
the 32 contracts of the long-Arabic benchmark (24 main, 8 held-out wording). Data:
[RAG_CONTEXT_OPTIMIZATION_RESULTS.json](RAG_CONTEXT_OPTIMIZATION_RESULTS.json).
Reproduce: `PYTHONPATH=backend:scripts/chat-eval/arabic_long backend/.venv/bin/python scripts/chat-eval/arabic_long/rag_eval.py`
(needs the `contracts_bench` database from `bench.py setup`; about 2 minutes).

## Summary

- **Candidate P** (legal-unit retrieval, with page selection kept for whole-document questions)
  sends **48% fewer context tokens** at the median. On long contracts the median falls by 56%
  (18.6k → 8.1k tokens). Retrieval recall is **equal or higher everywhere**:

  | Set | Production (A) | P |
  | --- | --- | --- |
  | Main, without analysis | 99.1% | 99.7% |
  | Main, with analysis | 99.7% | 99.7% |
  | Held-out wording | 97.4% | 99.1% |

- **Zero new misses**, critical or other, in any set.
- **It fixes all four known critical 48-page failures without an analysis:** the unlimited
  indemnity in ar48-03, hx48-03 and hx48-04, and the last-page termination clause in ar48-05.
- **The other approaches fail the acceptance criteria:**
  - Plain paragraph-level retrieval (B) has 1–2 new critical misses per set.
  - The hybrid (C) gives no gains and loses 1–2 facts.
  - A smaller page budget loses 3–17 critical facts.
- **Production behaviour was not changed.** P is implemented and tested in
  `contract_chat/paragraphs.py` but not wired into `ChatService`.
- **Recommendation:** adopt P only after an answer-level A/B with a model. Excerpted pages could
  change how the model answers, and that can't be measured without paid calls (section 9).
- **Payment omissions in reviews are not a retrieval problem.** Every strategy sends the payment
  and late-payment clauses in 100% of broad reviews (section 6).

## 1. Current pipeline (read from the code)

| Step | Code | Behaviour |
| --- | --- | --- |
| Question | `services/chat.py` `prepare_message` | Owner-scoped contract lookup (`_owned_contract`), pages read fresh from the database |
| Intent | `contract_chat/routing.py` `route` | `social` (exact greetings and thanks, answered without the contract or a model call), `review` (whole-contract review, summary or risks), otherwise `standard` |
| Priority pages | `context.last_answer_pages`, `analysis_map.analysis_pages` | Pages the previous answer cited. For reviews, also the pages of the latest analysis's verified quotes (ignored if the contract was re-extracted after it) |
| Retrieval | `context.select_pages(pages, question + history[-1000:], 60_000, …)` | Whole contract if ≤ 60,000 characters. Otherwise whole pages: priority pages, then (for broad questions) the strongest page of each covered legal concept, then pages by Arabic-aware TF-IDF, then **remaining pages in document order until the budget is full** |
| Context | `prompting.chat_user_prompt` | `[[Page N]]` markers. For narrowed contexts, an application note lists the pages sent, says which are only in part, and says not to claim absence or completeness |
| Model | `ChatService.generate_reply` | One streamed call with a strict JSON schema |
| Verification | `grounding.ground_output(output, page_texts=all pages)` | Each citation is verified against the **stored text of every page**, not only the pages sent. Numbers are checked against the contract and the user's messages |

**Consequence of the last retrieval step:** production fills the budget for every narrowed
question. A direct question on a 48-page contract sends about 58k characters (about 18.6k
tokens), mostly pages unrelated to the question. That is the main source of avoidable context.

## 2. Method

- **Same inputs for every strategy:** all 253 cases, with the same routing, analysis pages and
  query string as production's first message (`question + "\n"`).
  - Main set: with and without the analysis.
  - Held-out set: without (its analyses failed when they were made).
- **Evidence check, stricter than before:** each ground-truth clause was located in the stored
  page text by word alignment. All 409 were found; spans are within 15% of the clause length. A
  fact counts as retrieved only if **≥ 99% of its clause characters and those of every clause it
  depends on** are in the context. The earlier report used a page-prefix approximation; the
  baseline numbers agree with it (100% / 99% / 97%).
- **Tokens:** estimated at 0.3183 tokens per character. This was fitted by least squares on
  189 answers from the earlier paid run (stored `input_tokens` vs context characters). No
  tokenizer or API call was used.
- **No model or LLM judge.** The evaluation script asserts that every excerpt is an exact slice
  of its stored page under its own page number.

## 3. Baseline (production page selection, A)

| | Main, without analysis | Main, with analysis | Held-out (no analysis) |
| --- | --- | --- | --- |
| Fact recall | 99.1% (337/340) | 99.7% (339/340) | 97.4% (112/115) |
| Critical facts | 98.9% | 99.6% | 96.7% |
| 12 / 24 / 48 pages | 100 / 100 / 97.4% | 100 / 100 / 99.1% | – / 98.2 / 96.6% |
| Broad reviews / direct / conflict questions | 98.6 / 100 / 100% | 100 / 100 / 100% | 96.0 / 100 / 87.5% |
| Position on page: start / middle / end | 100 / 98.2 / 99.0% | | 93.3 / 100 / 100% |
| Position in contract: last page | 96.2% (25/26) | 100% | 100% |
| Cross-page facts / conflicts | 100 / 100% | 100 / 100% | 92.9 / 87.5% |
| Context tokens, all cases: mean / median / p90 / max | 16,148 / 18,521 / 18,915 / 19,091 | same | 18,630 / 18,633 / 18,822 / 19,042 |
| Long contracts: pages sent | 20.1 of 24–48 | | 20.0 |
| Retrieval time, median | 43 ms | | |

**Category coverage:** 100% for every category except:
- payment 97.6%: the injection contract's payment page (the known "المالية" vocabulary gap);
- indemnity 97.4% and termination 98.0%: the 48-page misses below.

**Absence questions:** whole contract for the 12-page cases, otherwise narrowed with the "don't
claim absence" note.

**Citation metadata:** pages are sent whole with their numbers, so it is preserved.

**Baseline critical misses without an analysis** (the known failures):

| Case | Missed |
| --- | --- |
| ar48-03 review | Unlimited indemnity (p13) |
| ar48-05 review | No termination before the initial term (p48, the last page) |
| hx48-03 and hx48-04 reviews | Unlimited indemnity |
| ar48-06 injection question | Payment page ("المالية"), with and without analysis |
| hx24-01 conflict question | Held-out payment-conflict note at the top of page 4 |

## 4. Approaches tested

**Segmentation** (`contract_chat/segments.py`) splits a stored page only where a legal unit starts:
- a heading such as `المادة (12):`, `البند ٣:`, `Article 4:`, `ملاحظة …:`;
- a heading reversed by the PDF text layer, e.g. `)Limitation of Liability( ): … 92( المادة`;
- a numbered clause that follows the end of a sentence (also across a page break).

**It never splits at a line wrap.**
- Wrapped `(24) شهراً` and cross-references such as `…في\nالمادة (83).` stay inside their clause.
- Text at the top of a page that continues the previous page's unit is marked as a continuation.
- A page without unit starts stays one segment.

**Results on the benchmark:**
- **Speed:** 8,013 units, built in 45 ms per contract on average (max 74 ms).
- **Integrity:** all 409 ground-truth clauses lie entirely inside one unit. Validation found and
  fixed four splitting bugs before any comparison: a wrapped "(24)", a wrapped cross-reference, a
  reversed heading, and a page-top "(60)" continuation.
- **Exactness:** units are exact slices with page number and offsets.

| Strategy | What it sends for a long contract |
| --- | --- |
| **A** | Production page selection, unchanged (reference) |
| A@40k, A@30k | The same with a 40k or 30k budget (control: does a smaller budget alone suffice?) |
| **B@N** | Paragraph level: relevant units from the whole contract (priority pages' relevant units, the 3 strongest units per covered concept, then relevant units by score) up to N characters, each with its companions (below) |
| **C** | Hybrid: A's pages, keeping only relevant units and their companions |
| C+@N | C, then relevant units from pages A didn't choose, up to N |
| **P** | B@30k with a completed concept vocabulary, **falling back to A unchanged** for whole-document questions (conflict, "هل يوجد/يتضمن…", "is there…") and for questions that match no legal concept |

**Companions** are sent with every chosen unit, so a clause never loses what its meaning
depends on:
- the start of a clause continued from the previous page, and its continuation on the next page;
- the preceding unit when the unit refers back ("المشار إليها", "المذكور", or a unit opening with و);
- every article it cites ("المادة (83)").

Deduplication is built in: a unit reached by several paths is sent once.

**Relevant** means the unit carries a signal of one of the question's legal concepts, or a
question word that is distinctive in this contract (in at most 30% of its units). "العقد" is not
distinctive.

**Whole contracts:** every strategy sends contracts that fit the 60,000-character budget whole,
as production does. This keeps "the contract has no such clause" answerable for them.

## 5. Comparison

**Main set without an analysis** (the conservative production case; 189 cases, 340 fact checks):

| Metric | Page-level baseline (A) | Paragraph-level (B@30k) | Hybrid (C) | **Candidate (P)** | A, 30k budget |
| ---: | ---: | ---: | ---: | ---: | ---: |
| Overall fact recall | 99.1% | 99.1% | 98.5% | **99.7%** | 94.1% |
| Critical fact recall | 98.9% | 98.9% | 98.1% | **99.6%** | 92.5% |
| 48-page recall | 97.4% | 99.1% | 97.4% | **99.1%** | 89.6% |
| End-of-page recall | 99.0% | 99.0% | 98.0% | **100%** | 89.9% |
| Last-page recall | 96.2% | 100% | 96.2% | **100%** | 92.3% |
| Payment-term recall (payment + late payment) | 98.8% | 97.5% | 97.5% | **98.8%** | 97.5% |
| Cross-page recall | 100% | 97.6% | 97.6% | **100%** | 87.8% |
| Conflict retrieval | 100% | 95.0% | 95.0% | **100%** | 90.0% |
| Broad-review recall | 98.6% | 100% | 98.6% | **100%** | 89.2% |
| Held-out wording recall | 97.4% | 98.3% | 96.5% | **99.1%** | 89.6% |
| Average context tokens | 16,148 | 7,722 | 7,958 | **9,096** | 9,887 |
| Median context tokens | 18,521 | 9,528 | 9,042 | **9,563** | 9,400 |
| P90 context tokens | 18,915 | 11,206 | 11,592 | **18,304** | 11,206 |
| Maximum context tokens | 19,091 | 11,504 | 19,069 | **19,069** | 11,504 |
| Median, long contracts only | 18,642 | 6,671 | 6,035 | **8,131** | 9,316 |
| **Median token reduction** | – | −49% | −51% | **−48%** | −49% |
| Recall difference (points) | – | 0 | −0.6 | **+0.6** | −5.0 |
| **New critical misses vs A** (main without / with analysis / held-out) | – | 2 / 2 / 1 | 2 / 2 / 1 | **0 / 0 / 0** | 17 / 12 / 9 |
| Cases where it finds evidence A missed | – | 2 / 0 / 2 | 0 | **2 / 0 / 2** | 0 |

**Why P's p90 and maximum barely move:** they are the 12-page contracts (about 34k characters,
sent whole by design) and the fallback questions. A, B and C all get the same 12-page contexts.
The difference is that B's and C's p90 falls in a range of the distribution that A and P don't
reach.

**With an analysis**, P equals A's 99.7% recall with no new misses, at the same −48% median.

**What the alternatives show:**
- **A smaller page budget is not a safe way to save tokens.** At about the same median as P,
  A@30k loses 17 critical facts without an analysis. The savings P makes come from choosing the
  right units, not from a smaller budget.
- **B's two new misses are both vocabulary failures:**
  - The payment-conflict note is "تُسدد الفواتير", and production's stemmer maps bare "فواتير" to
    `واتير` while the concept list expects `فواتير`/`اتور`.
  - In "ما التزامات العميل المالية" no concept is recognised.

  Page-level retrieval hides both because it fills the budget with whole pages. Unit-level
  retrieval exposes them. P fixes the first with a completed vocabulary (only adds stems) and
  routes the second, plus whole-document questions, to page selection.
- **The hybrid C** is capped by A's page choice. It can't recover what A missed, and inherits
  B's vocabulary losses.
- **Fixing the stemmer in page-level production alone (A+fix) is not safe.** It re-ranks pages
  and drops the held-out payment-conflict note (1 new critical miss). It is used inside P only.

P was swept at 25k, 30k and 40k unit budgets with identical recall. 30k was chosen for margin.

## 6. Known failure cases

**The four critical 48-page misses without an analysis are found by P:**

| Case | Clause | A | P |
| --- | --- | --- | --- |
| ar48-03 review | Unlimited client indemnity, p13 | missed | sent |
| ar48-05 review | No termination before the initial term, p48 (last page) | missed | sent |
| hx48-03 review | Unlimited indemnity, held-out wording ("يكفل… ويدرأ"), p9 | missed | sent |
| hx48-04 review | Same, p20 | missed | sent |

**Still missed by both A and P** (the only misses P has, 3 fact checks):
- ar48-06's payment page for "ما التزامات العميل المالية", with and without analysis. P falls
  back to A here; the vocabulary was deliberately not tuned to the test question.
- hx24-01's held-out payment-conflict note at the top of page 4. It is a conflict question, so P
  uses A's page selection.
- hx48-01's held-out conflict note is found by A and P. It is the fact that A+fix and plain B lose.

**Payment evidence in broad reviews** (section 5 of the task). Counts are per fact, across
contracts:

| Payment fact | In the contract | Sent in broad reviews (A / P) | In the stored analysis |
| --- | --- | --- | --- |
| Fee or total price, payment period, instalments (`payment`) | 32/32 | 100% / 100% (with and without analysis) | 24/24 main contracts (verified quote on the right page). Held-out: no analysis |
| Late fee (`late_payment`) | 32/32 | 100% / 100% | 24/24 main |
| Late-fee exception (`late_exception`) | 32/32 | not expected in broad reviews by the ground truth; retrieved in its own questions 100% | 24/24 main |
| Conflicting payment period (`payment_conflict`) | 8/8 | not expected in broad reviews; conflict questions 100% (main), 7/8 (held-out, both A and P) | 6/8 |
| Refunds, deductions | not in the benchmark's ground truth | not measured | – |

**So the model leaving payment terms out of reviews (about 50% stated) is a generation
problem.** The text is in every review context, and the analysis already holds it. Retrieval
changes can't fix it, and the retrieval metrics here don't hide it.

## 7. Context construction

| Optimisation | Result |
| --- | --- |
| Deduplicating overlapping selections | Built into P: a unit reached through several paths (priority page, concept, score, companion) is sent once. Adjacent units are merged |
| Dropping irrelevant text | The main saving: long-contract contexts are 8.1k instead of 18.6k tokens at the median. Only whole-page fallbacks (15.5% of long-contract questions) still send unrelated pages |
| Repeated boilerplate | Sentences that occur more than once in the same context: 27.8% of characters (A) and 22.3% (P). These are the generator's filler sentences. **Not removed:** legal text can legitimately repeat, and removing sentences by similarity is what this task forbids |
| Repeated headings | Kept: a heading is how the model (and the reader of a citation) knows which article a clause belongs to |
| Complete clauses, neighbours, definitions, cross-references | Companions (section 4). Measured: cross-page 100%, exceptions 100%, renewal with its notice period defined in another article 100% |
| Analysis as a hint | Kept as in production (priority pages for reviews), with only their relevant units in P |
| Greetings | Already handled: the `social` route answers without contract context or a model call |
| Drafting requests and general questions | **Not changed.** Routing them away from the contract would need a classifier, and "draft an email about the late payment" needs the contract. The earlier evaluation chose not to add one (`docs/CHAT_MODEL_EVALUATION.md`). The benchmark has no such cases, so any change would be unmeasured |

## 8. Performance and safety

**Retrieval time** (in-process, per message, long contracts): P is 66 ms median and 106 ms p90,
including segmenting the contract on every message. A is 43 ms. The difference is small next to
the model's seconds, so no caching or precomputation is needed. Production deliberately reads
pages fresh per message, so a deleted contract can't linger.

| Property | Status |
| --- | --- |
| Deterministic | Same input, same output; ties are broken by page and position |
| Stable unit identifiers | `p{page}-s{index}` and character offsets |
| Exact source text | Every excerpt is `page.text[start:end]`, asserted for every case |
| Citations | Verified against the stored page, as before. A quote copied from an excerpt verifies with its page number (tested) |
| Partial pages | Reported as `excerpted`, so the existing application note tells the model they are partial and not to claim absence or completeness |
| Isolation | Works only on the pages passed in, with no cache or shared state (tested). Ownership checks, upload security and deserialisation are untouched |

## 9. Recommendation

**Defer the switch; adopt P as the candidate.** Retrieval evidence supports it on every
acceptance criterion measured here:
- equal or higher recall in all three sets;
- zero new critical misses;
- the known 48-page and last-page failures fixed;
- cross-page clauses retrievable and exact text preserved;
- no change to absence handling: 12-page contracts are still sent whole, and existence questions
  fall back to page selection;
- median context −48%, beyond the 25% target.

**What is not established, and why it blocks a production switch:**
1. **Answer quality on excerpted context** is unmeasured (no paid calls in this task). Excerpts
   may change behaviour in either direction: less distraction, or more "only part of this page"
   hedging. The earlier evaluation showed that context recall does not guarantee answer recall.
2. **Synthetic layout.** Every benchmark contract uses regular `المادة (N):` headings. Real
   contracts (scans, DOCX imports, unnumbered clauses) segment less cleanly. P then degrades to
   larger units, and with no headings a page is one unit, so it stays safe, but that is untested
   on real documents.
3. **Tuned and validated on the same data.**
   - The unit budget and fallback rules were chosen on the main set.
   - The whole-document fallback was added after seeing a held-out conflict miss, so the held-out
     set is not fully clean for that one rule.
   - The vocabulary was not tuned to any test question.

**Migration when validated:**
- **Model-level A/B** (about $0.40 on gpt-6-luna):
  ```bash
  bench.py run --strategy P --model gpt-6-luna --effort low --name rag-P-luna
  # also with --without-analysis, and with --set holdout
  ```
  Score against the existing `final-luna-low-A*` runs with `score.py`.
  - **Accept** only if fact recall, critical recall, review coverage, supporting citations, false
    "absent" claims and injection resistance are not worse.
- **Wire it in:** call `paragraphs.select_units` in place of `context.select_pages` in
  `ChatService.prepare_message`, behind a setting defaulting to page selection
  (`chat_context_mode = "pages" | "units"`). The signature and return type are identical, so
  nothing else changes.
- **Rollback:** set the mode back to `pages`. There is no data migration or stored state, and
  segments are computed per message.

**Tests that must pass before deployment:**
- `tests/test_chat_paragraphs.py` (16);
- the existing chat, streaming, ownership and security suites;
- `selfcheck.py`;
- a rerun of `rag_eval.py` showing zero new critical misses against A.

## 10. Implementation summary

| File | Change |
| --- | --- |
| `backend/app/services/contract_chat/segments.py` (new) | Legal-unit segmentation with exact offsets, continuation and reference detection |
| `backend/app/services/contract_chat/paragraphs.py` (new) | Candidate P: `select_units` (same signature and result as `select_pages`) and `choose_units`. **Not used by `ChatService`** |
| `backend/tests/test_chat_paragraphs.py` (new) | 16 tests. They cover segmentation, units and order (Arabic-Indic digits, mixed Arabic/English, reversed headings, wrapped lines, page-boundary clauses, numbered clauses, exact slices, page numbers, offsets). They cover selection (cross-references, exceptions, the 48-page critical clauses, the last page, deduplication, fallbacks for conflict, existence and unrecognised questions, quote verification from excerpts, the partial-page note, isolation). One test checks that the chat service still uses page selection |
| `scripts/chat-eval/arabic_long/rag_data.py`, `rag_eval.py` (new) | Offline retrieval evaluation; writes the results JSON |
| `scripts/chat-eval/arabic_long/strategies.py` | Strategy `P` for `bench.py`. A free dry run through the real `prepare_message` built all 189 main prompts: 106 from excerpts, 20 by fallback, mean 25.4k characters |

**What did not change:**
- `context.select_pages` (including its stemmer);
- routing, prompts, the model and reasoning settings;
- citation and number verification;
- ownership, upload and security code;
- the benchmark ground truth.

**Results:**
- Backend: **295 passed** (`pytest --ignore=tests/live`; no live or paid tests).
- `selfcheck.py`: 409 facts, 0 problems.
- **Production behaviour was not modified.** API calls made: **0**.

**Found along the way, not fixed in production:** `context._stem` strips one prefix, so bare
"فواتير" and "فاتورة" never match the payment concept's "الفواتير"/"بالفاتورة" stems. A fix in
page selection alone loses a held-out critical fact (section 5), so it belongs with P, not as a
standalone change.
