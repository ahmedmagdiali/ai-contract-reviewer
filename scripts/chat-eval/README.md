# Chat model evaluation

Runs the contract chat on **synthetic** contracts (`contracts.py`, no customer data) through the
application's own code (routing, page selection, history, prompt, provider streaming, quote
verification). Only the model and its options change between configurations, so results are
comparable. Results and conclusions: [docs/CHAT_MODEL_EVALUATION.md](../../docs/CHAT_MODEL_EVALUATION.md).

Run from the repository root (uses `OPENAI_API_KEY` from `backend/.env`; costs about $1–3 for a full run):

```bash
# CONFIGS: names from CONFIGS in evaluate.py; REPEATS: runs per case; optional CASES: "11,12,13"
PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/evaluate.py results.json "gpt-6-luna@low-only,gpt-5-mini@low-only" 2
backend/.venv/bin/python scripts/chat-eval/report.py results.json
```

Fact checks are regular expressions over the answer text (`CASES`); they miss paraphrases, so
read the answers (they are in the results file) before drawing conclusions. `rescore.py` re-applies
changed checks to stored answers without calling the API. `old_prompt.py` is the system prompt
before the November 2026 chat optimisation, used for the before/after baseline.

## Long Arabic contracts (`arabic_long/`)

A second benchmark, focused on long Arabic contracts. It runs the **real services** (upload, PDF
extraction, analysis, chat) against a separate `contracts_bench` database:
- 32 synthetic contracts (12/24/48 pages, 4 drafting styles, both digit systems, 4 date formats,
  cross-references, cross-page conflicts, absent clauses, prompt injection, plus 8 held-out
  wording variants), printed to PDF with Chrome;
- independent ground truth: 409 facts with page, position and required answer elements;
- deterministic scoring.

Model results, failure review and the production recommendation are in
[FINAL_ARABIC_MODEL_EVALUATION.md](FINAL_ARABIC_MODEL_EVALUATION.md) (data:
`FINAL_ARABIC_MODEL_EVALUATION.json`, with the exact commands). Extraction and retrieval results are in
[LONG_ARABIC_RELIABILITY_REPORT.md](LONG_ARABIC_RELIABILITY_REPORT.md); the Phase 1 trace is in
[LONG_ARABIC_RELIABILITY_INVESTIGATION.md](LONG_ARABIC_RELIABILITY_INVESTIGATION.md).

```bash
export PYTHONPATH=backend; PY=backend/.venv/bin/python; D=scripts/chat-eval/arabic_long
docker compose -f docker-compose.dev.yml up -d db                 # the benchmark uses its own contracts_bench database
$PY $D/selfcheck.py && $PY $D/bench.py setup --no-analysis        # free: analyses restored from fixtures
$PY $D/bench.py run --model gpt-6-luna --effort low --strategy A --name final-luna-low-A   # ~$0.35 uncached
$PY $D/score.py final-luna-low-A --failures 30                    # --scorer v1: scoring before the manual review
PYTHONPATH=backend:$D $PY $D/final_report.py                      # rebuilds FINAL_ARABIC_MODEL_EVALUATION.json
```

| Script | Purpose | Cost |
| --- | --- | --- |
| `generate.py` | Contracts, ground truth and cases (`fixtures/contracts`) | free |
| `render_pdfs.mjs` | PDFs with Chrome (`fixtures/pdf`, committed) | free, needs Chrome + playwright-core |
| `bench.py setup` | Database, uploads, analyses (snapshots in `fixtures/analysis`, restored for free) | analyses only if a snapshot is missing |
| `bench.py run` | One configuration: `--model --effort --strategy A0/A/B/C/D [--without-analysis] [--set holdout] [--dry-run]` | `--dry-run` is free (retrieval only) |
| `score.py` | Scores (`--retrieval` for context recall of dry runs, `--scorer v1` for the first scorer) | free |
| `final_report.py` | Final JSON: both scorer versions, breakdowns, uncached cost, markup leaks, failure types | free |
| `rag_eval.py` (+`rag_data.py`) | Retrieval-only comparison of context strategies (pages, paragraphs, hybrid, candidate P): clause coverage character by character and context tokens. Results: [RAG_CONTEXT_OPTIMIZATION_AUDIT.md](RAG_CONTEXT_OPTIMIZATION_AUDIT.md) | free, no model calls |
| `analysis_score.py` | Scores the stored analyses against the ground truth (recall by category and severity, clause-cited coverage, quote existence, numeric warnings, missing-clause accuracy) with gates and a non-zero exit. `--reground` replays copies of the stored outputs through the current grounding against `fixtures/analysis_pages.json.gz` (the analysis-time page text); it tests verification changes, not prompt or model changes. Runs in CI. Latest report: `PHASE_5A_ANALYSIS_SCORE.json` | free, no model calls |
| `check_extraction.py`, `selfcheck.py` | Extraction fidelity; ground truth ↔ scorer consistency | free |
