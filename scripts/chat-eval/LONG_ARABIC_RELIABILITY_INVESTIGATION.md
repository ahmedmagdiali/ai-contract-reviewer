# Long Arabic contracts: reliability investigation (Phase 1)

Date: 30 November 2026. Investigation only: no production code was changed for this document.
All data is synthetic. Follow-up results are in
[LONG_ARABIC_RELIABILITY_REPORT.md](LONG_ARABIC_RELIABILITY_REPORT.md).

## 1. Question

The model evaluation ([docs/CHAT_MODEL_EVALUATION.md](../../docs/CHAT_MODEL_EVALUATION.md))
found that `gpt-6-luna` omitted a 90-day non-renewal notice in all 7 reviews of a 48-page Arabic
contract. This document traces where that clause goes in the pipeline, explains the miss, and
lists what the existing benchmark cannot tell us.

## 2. The chat pipeline as implemented (verified in code)

| Step | Where | What happens |
| --- | --- | --- |
| Upload | `services/contracts.py:81` `upload` | Type/size checks, storage, then extraction in a child process (`document_processing/isolation.py`) |
| Extraction | `document_processing/extraction.py:77` | PyMuPDF per page, content-stream order. Pages with Arabic go through `rtl.page_text` (glyph-position reconstruction, `rtl.py:178`) |
| Page storage | `services/contracts.py:197` | One `ContractPage` row per PDF page (`page_number`, `text`). DOCX is one unpaginated page |
| Routing | `contract_chat/routing.py:106` | `social` (fixed reply), `review` (whole-contract review/summary/risk words), `standard` |
| Latest analysis | `repositories/analysis.py` `latest_finished_for_contract` → `contract_chat/analysis_map.py:32` | **Review route only:** verified citation pages of the newest completed/partial run, ordered by module and severity. Ignored if the contract was re-extracted after the run |
| Page selection | `contract_chat/context.py:49` `select_pages` | Whole contract if ≤ 60,000 chars. Otherwise: priority pages (analysis pages for reviews, plus the previous answer's cited pages) in full. Then **reviews**: an opening excerpt of every other page (equal share of the remaining budget). **Other questions:** whole pages ranked by TF-IDF over normalized words (`_ranked`) |
| Prompt | `contract_chat/prompting.py` | Constant system prompt. User message: `<contract>` with `[[Page N]]` markers, an "application note" if narrowed or excerpted, history, question, reply language |
| Model call | `services/chat.py:318` `generate_reply` → `ai/openai_provider.py` `stream` | Strict JSON schema (`ChatAnswer`), streamed. `answer` text is forwarded as it arrives; citations come at the end |
| Verification | `contract_analysis/grounding.py:64` `ground_output` | Each citation must occur (NFKC + punctuation/diacritic-insensitive word match) on the cited page or another page. Otherwise it is flagged and its page dropped. Numbers in contract/mixed answers are checked against the contract and the user's messages |
| Persistence | `services/chat.py` `_finish` | Reply content, kind, evidence label, verified citations, usage, timings |

## 3. The 90-day miss, traced

The legacy benchmark contract `ar_long` (`scripts/chat-eval/contracts.py`) is the 12-clause
Arabic MSA repeated 4 times (48 pages, 109,544 characters). Each page is one clause heading, the
clause, then the **same** filler paragraph.

| Check | Result | How verified |
| --- | --- | --- |
| Extracted correctly? | **Not tested.** The legacy harness builds pages from strings; no PDF, no extraction | `evaluate.py` `page_objs` |
| Stored on the correct page? | Not tested (no database) | same |
| In the analysis results? | **Not tested.** The legacy harness passes no `priority_pages`, so analysis-guided selection was never exercised | `evaluate.py` `run_case` calls `select_pages(..., cover_all=...)` without priorities |
| In the model context? | **Yes.** "قبل 90 يوماً" is at character 195–205 of pages 3, 15, 27 and 39. Every page is excerpted to 1,250 characters, so all four copies are in context | diagnostic (below) |
| Read by the model? | **Yes.** Direct question "كم مدة الإشعار المطلوبة لعدم تجديد العقد؟": 3/3 answered 90 days, citing page 3. Renewal-focused question "وش مخاطر التجديد التلقائي…": 3/3 with 90 days | diagnostic |
| In the final review answer? | **Mentioned, not stated.** 3/3 reviews mention the automatic renewal (and cite page 3) but never the 90-day notice | diagnostic |

The reviews show why. Example: "الإنهاء دون سبب متاح للطرفين: يمكن لأي طرف إنهاء العقد بإشعار 60
يوماً، رغم وجود مدة أولية 24 شهراً وتجديد تلقائي سنوي". In this contract, either party may terminate
for convenience on 60 days' notice. So the 90-day non-renewal deadline is not a trap, and the model
folds renewal into the termination point instead of listing it as a risk.

**Conclusion:** the 90-day miss is not a retrieval or extraction failure. It is a **completeness
or materiality choice** in broad reviews. The legacy check ("does the answer contain 90?")
counted it as a miss. Whether that counts as an error depends on what a review must contain. A
user who asks for "the main risks" may reasonably expect every renewal mechanism. This motivates
two things:
1. A benchmark that scores clause coverage in reviews separately from direct-question accuracy.
2. Review instructions that state what a complete review must cover.

Reproduce:

```bash
PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/evaluate.py diag.json "gpt-6-luna@low-only" 3 "12,17,18"
```

## 4. Gaps in the existing benchmark

1. **Not the whole pipeline.** No PDF, no extraction, no database, no analysis. The
   analysis-guided part of the production strategy has never been measured on Arabic.
2. **Unrealistic layout.** Every clause starts at the top of its page, and the filler is
   identical on every page. Opening excerpts therefore always contain every clause, which flatters
   the current review strategy.
3. **One contract.** One Arabic long contract, one drafting style, Western digits only, one date
   format, no cross-references and one contradiction.
4. **Keyword scoring.** "Contains 90" doesn't show the answer understood the clause (notice
   before the end of term, automatic renewal). An answer that says "90" about something else
   would pass.
5. **Citation scoring is coarse.** "At least one verified quote" doesn't check that the quote
   supports the fact or sits on the right page.
6. **No absence or partial-review tests.** Nothing checks whether a clause missed in excerpts is
   wrongly reported as absent from the contract.
7. **Single model judgement.** n=7 for one model and one contract.

## 5. Other findings during the investigation

- **PDF producer risk (extraction).** A test PDF made with PyMuPDF's HTML engine (embedded Noto
  Naskh) extracts as Arabic presentation forms (U+FExx), and lam maps to unrelated code points
  ("Ǆﻤﺎﺩﺓ" for "المادة"). Stored page text is then unreadable to the model and to quote matching.
  The verifier NFKC-normalizes and would fix the presentation forms, but not the wrong lam
  mapping. Chrome-, Word-style and ReportLab-produced PDFs were validated earlier (63/63 lines).
  This producer is not common for contracts, but it shows extraction quality depends on the
  producer. The benchmark fixtures therefore use Chrome-printed PDFs and check extraction fidelity
  before scoring the model.
- **Category reviews don't count as reviews.** "راجع مخاطر التجديد" ("review the renewal risks")
  doesn't match the `review` patterns. It routes to `standard`, which on a long contract gets the
  top keyword-ranked whole pages, not whole-document coverage. Whether that matters is measured in
  the benchmark.
- **Ranking is word-exact.** `_ranked` uses whole normalized words with no Arabic prefix
  handling. "التجديد", "بالتجديد" and "تجديد" are different terms, and Arabic-Indic digits
  aren't folded to Western ones. Questions phrased differently from the contract may miss the
  right page.

## 6. Recommended next steps (implemented in later phases)

1. **Benchmark:**
   - 24 synthetic Arabic contracts (12/24/48 pages, 4 drafting styles, both digit systems,
     several date formats);
   - clauses at the start, middle and end of pages;
   - cross-references and cross-page conflicts;
   - absent clauses and prompt injection;
   - machine-readable ground truth from the generator;
   - Chrome PDFs run through the real upload, extraction, analysis and chat services.
2. **Scoring:**
   - each fact scored on required meaning elements (with Arabic alternatives), not one keyword;
   - citation credit only when a verified quote on the correct page overlaps the ground-truth
     clause;
   - presence and absence judged from the structured `contract_status`;
   - partial-review honesty checked when context was narrowed.
3. **Compare retrieval:** current, analysis-guided full pages, Arabic-aware page scoring, and a
   hybrid, all on identical cases and models.
4. **Change production code** only for failures the benchmark reproduces.

## 7. Risks and limitations

- Synthetic contracts can't represent every real drafting style. Template-generated clauses are
  more regular than real ones.
- Regex-based meaning checks can still under- or over-credit paraphrases. Failures are read by
  hand, as in the previous evaluation.
- Model behaviour changes over time; results are dated.
