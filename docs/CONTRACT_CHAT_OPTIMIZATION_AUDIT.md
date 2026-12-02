# Contract Chat Optimization Audit — Cost, Latency, Quality and Persistent Memory

*Date: 30 November 2026.*

*Scope: the contract chat feature as implemented in the working tree. This was an investigation
only: no application code, prompts, schemas, configuration or infrastructure were changed.*

*Data: synthetic contracts only, built for this audit with known facts. No customer contract was
sent to any provider.*

> **Implementation status (30 Nov 2026, after this audit).** The findings below describe the code
> *at the time of the audit*; line references point to that version. What was implemented, and
> the measured results, are in [CHAT_MODEL_EVALUATION.md](CHAT_MODEL_EVALUATION.md):
>
> | Finding | Status |
> | --- | --- |
> | CC-01 reasoning effort | Done: `AI_CHAT_REASONING_EFFORT` (default `low`), complex setting (default `low`: `medium` measured no better), refusal-aware fallback |
> | CC-02 streaming | Done: SSE endpoint, provider streaming from partial strict JSON, incremental UI with Stop, citations only after verification |
> | CC-03 length | Done: concise-by-default prompt, `AI_CHAT_MAX_OUTPUT_TOKENS` ceiling. `verbosity` not used or evaluated: prompt and reasoning changes already cut output tokens per answer from 1,993 to 846 (gpt-5-mini) |
> | CC-04 instrumentation | Done: route, model, effort, cached/reasoning tokens, time to first text, total time, cost per message (migration 0005) |
> | CC-05 long contracts | Done in a reduced form: pages cited by the latest analysis plus opening excerpts of every page for reviews. No new memory store. *(Superseded, 2 Dec 2026: reviews now send whole pages chosen by legal-concept coverage and analysis pages; opening excerpts were removed. See `contract_chat/context.py` and LONG_ARABIC_RELIABILITY_REPORT.md)* |
> | CC-06 greetings | Done: exact greetings and thanks answered without an AI call |
> | CC-07 history trimming | Not done: kept 12 turns (cached anyway). Added the cited pages of each answer instead |
> | CC-08 chat model | Done: `AI_CHAT_MODEL`, shown in the consent dialog, pinned per chat |
> | CC-09 `prompt_cache_key` | Not done (OpenAI-only; small gain) |
> | CC-10 re-greeting | Done (prompt). No re-greetings in the 72 final-evaluation answers (the only flagged case was an email draft correctly opening with a greeting) |

**How to read this report**
- **Verified:** read in the code, with file and line references.
- **Measured:** observed in a benchmark run, with the method stated.
- **Estimate / Recommendation:** reasoning, labelled as such.
- **Measurement scale:** each benchmark scenario ran **once** (n=1) on gpt-5-mini. Treat the
  numbers as indicative, not statistically robust.
- **Prices:** gpt-5-mini list prices ($0.25 per 1M input tokens, $0.025 per 1M cached input,
  $2.00 per 1M output).

---

## 1. Executive summary

The biggest costs and delays are not where we assumed.

1. **Output tokens are the cost.** They are **~97% of the chat bill** (measured).
   - **Why input is cheap:** OpenAI's automatic prompt caching already applies, because the
     prompt starts with a stable system message and contract text. From the second message
     onwards, 75–95% of input tokens were cached (cost: a tenth of normal).
   - **What drives output:** the model's hidden *reasoning* tokens (30–86% of output) and long
     answers (up to ~5,800 tokens for a whole-contract review).
   - **What's missing:** no reasoning-effort, verbosity, length or output-cap setting is used anywhere.
2. **Latency is almost entirely model thinking time.**
   - **Server:** our own work (database, context, verification) takes **22–42 ms** per message,
     with 15 SQL statements.
   - **Model:** time-to-first-token is **9–22 s** for contract questions at the default
     reasoning level, and total time 13–55 s.
   - **Streaming:** nothing streams, so the user waits for the whole answer.
3. **Lower reasoning effort is the single largest measured lever** (probe sample, n=1 each, Arabic contract):

   | Question | Default reasoning | `low` reasoning | `minimal` reasoning |
   | --- | --- | --- | --- |
   | Clause question: time | 16.5 s | **4.2 s** | 1.6 s |
   | Clause question: cost | $0.0040 | **$0.0008** | $0.0003 |
   | Whole-contract review: first token | 21.7 s | **2.7 s** | 1.0 s |
   | Whole-contract review: total | 55 s | 35 s | 40 s |

   - All three found the same known facts.
   - Minimal answers were noticeably terser: correct, but missing secondary details.
4. **Sending the whole contract on every message is real, but costs little.**
   - **Verified:** every message, including "هلا", loads all pages. Contracts up to 60,000
     characters are sent in full: about 5,800 input tokens for a 12-page Arabic contract.
   - **Measured:** because of caching, a greeting costs ~$0.0018. Routing greetings around the
     contract cut input tokens by 83% and time from 4.1 s to 2.3 s, a real but modest gain.
5. **Persistent contract memory does not pay off for normal-size contracts** (measured, prototype).
   - **Size:** a memory built from the existing analysis modules was ~3,100 tokens, versus ~4,600
     for the 12-page contract.
   - **Over a 7-turn conversation:** memory + targeted pages used 15% fewer input tokens, but
     cost the same ($0.0372 vs $0.0367) and took about the same time.
   - **Plus rolling summaries:** cost 18% more ($0.0434).
   - **Accuracy:** answers were as accurate, but cited original text slightly less often.
6. **Memory does matter for long contracts, as a coverage fix rather than a cost fix.**
   - **Verified:** contracts over 60,000 characters are narrowed to the pages whose words best
     match the question.
   - **Measured:** on a 48-page contract, a "review the whole contract" question found only
     **2 of 4** known key risks, and the model said it was working "from the pages you provided".
   - **Fix:** a memory derived from the existing analysis results, used as a map to pick pages,
     addresses exactly this.
7. **Response quality is good** (36 benchmark answers):
   - correct language and dialect;
   - no disclaimer overuse (0/36);
   - follow-ups ("الكلام الفوق") resolved;
   - the 30-vs-45-day contradiction explained with both quotes;
   - 124 of 125 citations verified (the one unverified quote was flagged as designed).

   Weaknesses: no length guidance in the prompt, occasional re-greeting mid-conversation, and
   whole-contract coverage on long contracts (point 6).

**Top 5 optimizations** (details in §12):
1. Set reasoning effort for chat, with `low` as the default.
2. Stream answers to the browser.
3. Control answer length.
4. Record per-message latency, cached and reasoning tokens, and cost.
5. Use existing analysis results to guide retrieval on long contracts.

---

## 2. Current architecture and request lifecycle (verified)

```
Browser (chat page)                Next.js            FastAPI (API process)                          PostgreSQL         AI provider
───────────────────                ───────            ─────────────────────                          ──────────         ───────────
submit() page.tsx:139
 └ useSendMessage hooks.ts:43
   └ chatApi.send api.ts:14 ─POST /api/contracts/{id}/conversations/{cid}/messages─▶
                          (prod: Caddy → API; dev: Next rewrite proxy)
                                      CsrfMiddleware middleware.py:70  (X-CSRF-Token)
                                      get_current_user services.py:76 ──── session lookup ───────────▶ user_sessions
                                      routes/chat.py:44 send_message
                                      ChatService.send_message services/chat.py:145
   Phase 1 (one transaction)            ├ _conversation(for_update) :155 ── SELECT … FOR UPDATE (join contracts) ─▶
                                        ├ by_client_id :156 (idempotency) ─────────────────────────────▶ chat_messages
                                        ├ chats.messages :165 (ALL messages of the conversation) ──────▶
                                        ├ _check_limits :169 (3–4 COUNT queries) ──────────────────────▶
                                        ├ resolve_provider_config :171 ──────── user_ai_settings ──────▶
                                        ├ _owned_contract :178 ─────────────────────────────────────────▶ contracts
                                        ├ contracts.get_pages :179 (ALL pages, full text) ─────────────▶ contract_pages
                                        ├ history_text :180 (last 12 completed msgs, ≤12,000 chars)
                                        ├ select_pages :181 (all pages if ≤60,000 chars, else keyword-scored subset)
                                        ├ chat_user_prompt :182  →  <contract> + <conversation_history> + <question>
                                        └ INSERT question + pending reply, COMMIT :209 ─────────────────▶
   Phase 2 (no transaction)             build_provider :216 (max_retries=0, output_attempts=1)
                                        provider.generate :220 → OpenAICompatibleProvider._generate
                                          chat.completions.parse(model, [system, user], response_format=ChatAnswer)
                                          openai_provider.py:65 ─────────── one non-streamed request ──────────────────────▶
                                          ◀──────────────────────── full JSON answer (after all reasoning + output) ───────
   Phase 3                              sanitize_output → ground_output (quotes, pages, numbers) :232
                                        _finish :278 → evidence label, UPDATE reply, COMMIT ──────────▶
   ◀──────────── 200 {user_message, assistant_message} ─────────
 onSettled → invalidate queries → GET conversation (refetch) → ChatMessageView chat-message.tsx:23 → RichText rich-text.tsx:7
```

### Files and functions involved

| Step | File : function (line) |
| --- | --- |
| Submission | `frontend/src/app/(app)/contracts/[id]/chat/page.tsx` `submit` (139); `features/chat/hooks.ts` `useSendMessage` (43); `features/chat/api.ts` `send` (14); `lib/api-client.ts` `apiFetch` (50) |
| Endpoint | `backend/app/api/routes/chat.py` `send_message` (44) |
| Auth and CSRF | `core/middleware.py` `CsrfMiddleware` (70); `dependencies/services.py` `get_current_user` (76) |
| Ownership | `repositories/chat.py` `get_conversation` (32), with a join on `contracts.owner_id`; `repositories/contracts.py` `get_for_owner` (21) |
| History | `repositories/chat.py` `messages` (47); `services/contract_chat/context.py` `history_text` (64) |
| Contract text | `repositories/contracts.py` `get_pages` (62) |
| Context | `services/contract_chat/context.py` `select_pages` (31) |
| Prompt | `services/contract_chat/prompting.py` `CHAT_SYSTEM` (11), `chat_user_prompt` (38); `services/contract_analysis/prompting.py` `contract_prompt` (35), `RTL_PDF_NOTE` (27) |
| Provider | `services/ai/resolver.py` `resolve_provider_config` (19), `build_provider` (71); `services/ai/openai_provider.py` `generate` (47), `parse` call (65), JSON-mode fallback `_generate_json_mode` (96) |
| Parsing and validation | `schemas/chat.py` `ChatAnswer` (24), validated by the SDK/Pydantic |
| Verification | `services/contract_analysis/engine.py` `sanitize_output` (31); `services/contract_analysis/grounding.py` `ground_output` (64); `services/chat.py` `_evidence` (67), `_finish` (278) |
| Persistence | `models/chat.py` (`ChatMessage.input_tokens`/`output_tokens` at 83–84) |
| Rendering | `components/chat/chat-message.tsx` `ChatMessageView` (23); `components/chat/rich-text.tsx` `RichText` (7) |

---

## 3. Prompt and context construction (verified)

**What is sent on every message:** exactly two messages.

1. **System:** `CHAT_SYSTEM`, about 580 tokens. It is a constant except for the default-language
   word.
2. **User:**
   - an optional "narrowed" note;
   - the contract title;
   - the RTL extraction note (for Arabic PDFs);
   - `<contract>` holding the selected pages with `[[Page N]]` markers;
   - optionally `<conversation_history>`;
   - `<question>`.
3. **Response format:** the `ChatAnswer` JSON schema, sent as `response_format`.

**Answers to the audit questions:**

| Question | Answer (evidence) |
| --- | --- |
| Does every message load the entire contract? | **Yes.** `get_pages` (services/chat.py:179) reads every page's full text on every message, also for grounding (:190). |
| Does every message send the entire contract? | **Yes when the contract is ≤ 60,000 characters** (`select_pages`, context.py:31, budget `chat_context_max_chars`). Longer contracts send a keyword-scored subset up to 60,000 characters. |
| All extracted pages included? | Yes within the budget; otherwise a subset. |
| Entire conversation history every time? | No. The last 12 completed messages, trimmed to 12,000 characters (`history_text`; config.py:103). All messages are *loaded* from the database each time (repositories/chat.py:47). |
| Previous AI responses included? | **Yes, in full**, inside the history block. |
| System instructions duplicated? | No. One system message per call. The schema's field descriptions partly restate prompt rules (≈380 tokens, cached). |
| Retrieved pages reused? | No application-level reuse. Pages are re-selected every message, and the provider cache reuses the identical prefix (below). |
| Any caching? | **None in the app.** Provider-side automatic prompt caching is active (measured, §5). |
| Embeddings, keyword or full-text search? | Keyword term-frequency scoring in Python, only for contracts over the budget. No embeddings, no PostgreSQL full-text search. |
| Intent-dependent retrieval? | **No.** The same path runs for every message. The answer's `kind` is decided by the model *after* the full context has been sent. |
| Greetings through the full pipeline? | **Yes.** "هلا" sent 5,758 input tokens (measured). |

---

## 4. Token consumption breakdown (measured + estimated split)

**Method:**
- The input total per call is the provider's reported `prompt_tokens` (measured).
- The split by component is an **estimate**: each part's text was counted with the `o200k_base`
  tokenizer.
- "Schema + framing" is the measured total minus those estimates. It's constant at ~382 tokens.

**Arabic 12-page contract, current implementation, 7-turn conversation:**

| Component | Included per message? | Estimated tokens | Can be reduced? |
| --- | --- | ---: | --- |
| System instructions | Always | 582 | Slightly. Constant and cached, so low value |
| JSON schema + message framing | Always | ~382 | Slightly. Constant and cached |
| Contract content | Always (whole contract ≤ 60k chars) | 4,785 | Yes for social/general messages; already cached on later turns |
| Conversation history | From turn 2 | 0 → 3,936 (turn 7) | Yes: trim assistant answers; summarise only long chats |
| Retrieved excerpts | n/a (whole contract) | — | — |
| Current user message | Always | 9–35 | No |
| **Total input** | | **5,758 – 9,700** | |
| **Output** (measured) | | **189 – 5,804**, of which reasoning 128 – 1,984 | **Yes: the main cost lever** |

Other measured contracts:
- **English 12-page:** input 4,779–7,045 (contract ≈ 3,811).
- **English 48-page (narrowed):** input ≈ 12,100–12,400 (selected pages ≈ 11,200, about 40% of
  the 26,600-token contract).

**Where the money goes** (Arabic, turn 5, whole-contract review):

| Part | Tokens | Cost |
| --- | --- | --- |
| Uncached input | 475 | $0.00012 |
| Cached input | 6,656 | $0.00017 |
| Output | 5,804 | **$0.01161 (98%)** |

---

## 5. Latency analysis

| Stage | Measured / verified | Notes |
| --- | --- | --- |
| Database + context + verification + persistence (AI excluded) | **22 ms** median (12 pages), **42 ms** (48 pages); 15 SQL statements, 11–14 ms of SQL | Measured through the real API with an instant fake provider. Negligible |
| Contract page loading / retrieval / prompt build / grounding | Included above | Negligible |
| Model time-to-first-token (TTFT) | **9–22 s** for contract questions at default reasoning; 3.6–4.0 s for greetings | Measured with streaming in the benchmark only. The app doesn't stream, so users see nothing until the total |
| Model total | 4 s (greeting) · 13–24 s (clause/follow-up) · **49–55 s** (whole-contract review) | Measured |
| Effect of reasoning effort | `low`: TTFT 2.4–2.7 s; clause total 4.2 s. `minimal`: TTFT 1.0–2.5 s | Measured, n=1 per cell |
| Frontend | Waits for the full HTTP response (`apiFetch`), then refetches the conversation (`onSettled`, hooks.ts:48) | Verified. One extra GET; negligible |
| Dev-only proxy | The Next.js rewrite proxy timeout was raised to 150 s (next.config.ts) after it cut answers at ~30 s | Verified. Production uses Caddy |

**Streaming support:** none (verified).
- **Backend:** returns one JSON body.
- **Provider abstraction:** `generate()` returns a finished, parsed object (`chat.completions.parse`).
- **Frontend:** uses a mutation that awaits the full response.

So the user waits for reasoning **and** the complete answer. Example: the whole-contract review
shows nothing for 55 s, where streaming would show the first words at about 22 s (default
reasoning) or about 3 s (`low`).

---

## 6. Conversation intent and routing (verified + measured)

There is **one route for every message**: same prompt, same contract context, same history, same
model, one AI call. The `kind` field is the model's own label after generation, so it saves
nothing.

| Category (example) | Prompt | Contract loaded / sent | History | Model / calls | Measured input → output tokens |
| --- | --- | --- | --- | --- | --- |
| Greeting ("هلا", "Hi") | `CHAT_SYSTEM` | Yes / yes, whole | Yes | `AI_MODEL`, 1 | 5,758 → 189 (AR) · 4,779 → 200 (EN) |
| Casual ("كيف حالك؟") | same | same | same | same | ~like a greeting (not separately benchmarked) |
| General knowledge (NDA vs non-compete) | same | same | same | same | 5,810 → 1,929 (AR) · 4,844 → 956 (EN) |
| One clause (termination notice) | same | same | same | same | 6,583 → 1,719 (AR) · 5,377 → 2,233 (EN) |
| Multiple pages (SLA + liability cap) | same | same | same | same | 6,744 → 2,364 (AR) · 5,536 → 2,579 (EN) |
| Whole contract (full risk review) | same | same; **narrowed on long contracts** | same | same | 7,131 → 5,804 (AR) · 12,399 → 4,539 (48-page EN) |
| Follow-up ("from what you said above") | same | same | grows | same | 9,132 → 2,405 (AR) · 7,045 → 2,783 (EN) |
| Drafting (email) | same | same | same | same | see `tests/live` (~similar to a clause question) |
| Hypothetical (15 days late) | same | same | same | same | see `tests/live` (~similar to a clause question) |

**Unnecessary work** (verified):
- The contract is sent for greetings and pure general questions.
- Every message gets the same reasoning effort.
- All pages and all messages are loaded from the database, although that costs about 20 ms.

---

## 7. Response quality and instruction adherence

Based on the 36 benchmark answers, the live test suite (`tests/live`, 8/8 passing earlier) and a
reading of the prompt.

| Aspect | Finding |
| --- | --- |
| Role and personality | Natural and helpful. Greetings returned in dialect ("هلا! شلون أقدر أساعدك…") |
| Language | Answers matched the question's language in every Arabic and English run |
| References ("ده", "الكلام الفوق", "from what you said above") | Resolved in all follow-ups (AR and EN) |
| Repetition | Occasional **re-greeting mid-conversation**: 1/6 later answers in A (AR), 2/6 in the memory prototypes |
| Disclaimers | Not overused: 0/36 answers contained a legal-advice disclaimer |
| Refusals of greetings or general questions | None |
| Facts vs knowledge vs interpretation | Clearly separated. 124/125 citations verified; one unverified quote was flagged, not shown as evidence |
| Invented contract information | None found. All known-fact checks passed except the narrowed whole-contract review (2/4), which was an incompleteness, not an invention |
| Contradictions and uncertainty | 30 vs 45 days explained with both quotes and marked uncertain (AR and EN) |
| **Length** | Answers are long: up to 5,800 output tokens. **The prompt has no length guidance** (verified: no "concise"/length instruction in `CHAT_SYSTEM`) |

**Prompt review:**
- **No conflicting rules:** the accuracy and security rules are consistent with the
  conversational rules.
- **Recommendations (not applied):**
  - add "be concise by default; go deeper when asked or when the question needs it";
  - add "don't greet again after the first exchange";
  - shorten the schema field descriptions that repeat prompt rules (small, cached saving).

---

## 8. AI provider capabilities and limitations (verified)

| Question | Finding |
| --- | --- |
| Default chat model | `AI_MODEL` = `gpt-5-mini` (config.py:73), or the account's own provider/model |
| Same model as analysis? | **Yes.** There is no per-task model setting |
| Temperature, reasoning effort, output cap, verbosity | **None set.** Only `model`, `messages` and `response_format` are passed (openai_provider.py:65). gpt-5-mini therefore runs at its default reasoning effort |
| Prompt caching | Not implemented by the app. **OpenAI automatic caching works** because the prefix (system + contract) is stable: 75–95% of input was cached from the 2nd message onwards. The first message of each conversation was uncached, unless another conversation on the same contract had just warmed the cache (observed in the benchmark). History is not cached on later turns |
| Streaming | Not used (see §5) |
| Duplicate charges on retries | Prevented: chat uses `max_retries=0` and `output_attempts=1`, plus client idempotency keys (services/chat.py:216) |
| Usage and cost recorded per message | **Partly.** Only `input_tokens` and `output_tokens`. No latency, cached tokens, reasoning tokens, model or cost. The provider discards `prompt_tokens_details` and `completion_tokens_details` |

**Compatibility of optimizations across providers:**

| Optimization | OpenAI (system or user key) | OpenAI-compatible endpoints (Ollama, LM Studio, vLLM, OpenRouter…) |
| --- | --- | --- |
| Context routing, page selection, history trimming, length instructions | ✓ | ✓ (application-side) |
| Streaming (`stream=True`) | ✓ | Widely supported, but must be tested per server. Some servers don't support streaming *with* JSON schema. A fallback to non-streamed is required |
| `reasoning_effort` | ✓ (reasoning models) | **Often unsupported or rejected.** Send only when configured for that provider/model |
| `verbosity`, `prompt_cache_key` | ✓ (OpenAI-specific) | Usually unsupported. Must be opt-in |
| Automatic prompt caching | ✓ | Server-dependent (vLLM/Ollama have their own prefix caching; not guaranteed) |
| Structured outputs (`json_schema`) | ✓ | Already falls back to JSON mode on rejection (openai_provider.py:96) |

---

## 9. Caching, retrieval and persistent contract memory

### 9.1 Measured comparison: A vs B vs C

All three are synthetic Arabic 12-page contracts with the same 7 questions. In B and C every
answer was verified against the **original** pages.

| | A: current (whole contract + history) | B: memory + routed, targeted retrieval | C: B + rolling summary of older turns |
| --- | --- | --- | --- |
| Input tokens, 7 turns | 50,858 (32,768 cached) | 43,357 (20,224 cached) **−15%** | 45,615 (20,224 cached) −10%, plus 4 summary calls (4,133 in / 1,229 out) |
| Output tokens | 15,662 | 15,456 | 18,267 |
| Cost, 7 turns | **$0.0367** | **$0.0372** (≈ same) | **$0.0434** (+18%, summaries included) |
| Model time, 7 turns | 154 s | 146 s (−5%) | 169 s (+10%) |
| Greeting | 5,758 in / 4.1 s | **973 in / 2.3 s** | 973 in / 2.2 s |
| Known facts found | 9/10 | 9/10 | 10/10 |
| Citations verified | 27/28 | 16/16 | 17/17 |
| One-time memory build | — | 7 analysis-module calls: 37.8k in / 41.4k out, **$0.092, 145 s**. **$0 if an analysis already exists** | same |

**Why B didn't save money here:**
- The memory (verified facts only, 86 facts) is ~3,100 tokens, against ~4,600 tokens for the whole
  contract. Adding 3 targeted pages for evidence brings B close to A in size.
- A's input is mostly cached already.
- Output dominates cost in every track.

**Accuracy signal:** in one multi-page question, B/C answered from memory with fewer or no quotes.
C returned 0 citations and `not_stated`, although it found all 3 facts. Memory-sourced statements
therefore risk reaching the user without verified evidence, unless the design forces evidence to
come from original pages (below).

**Estimate for long contracts** (not measured end to end):
- **Current:** a 48-page contract (26.6k tokens) is narrowed to ~11–12k tokens per message, and
  coverage suffers (2/4 facts on a whole-contract review, measured).
- **Memory-based:** with a ~3–4k-token memory plus ~1–3k tokens of targeted pages, input would
  fall by roughly 50–70%.
- **What changes:** cost would change little, because input is cached and output dominates. The
  real gains are **coverage** (the memory spans every page) and lower uncached first-message costs.

### 9.2 Recommended memory design (for long contracts and broad questions)

1. **Source.** Derive memory from the **latest completed analysis run** for the contract
   (`analysis_runs` / `analysis_results`). Those already store every module's output as JSONB with
   `source_verified`, page numbers and `module_version`.
   - Generating memory again would duplicate a $0.07–0.09 analysis.
   - Prefer reusing it. If no analysis exists, offer to run one, or generate lazily on the first
     broad question on a long contract.
2. **Storage.** Phase 1 needs **no new table**: build the compact memory text on the fly from the
   latest run, which takes milliseconds.
   - A small `contract_memory` row would only be needed later, to cache the rendered text.
     Suggested fields: `contract_id` PK/FK (cascade), `owner_id`, `analysis_run_id`,
     `extraction_fingerprint` = `contracts.extracted_at` + `sha256`, `module_versions`,
     `status`, `memory_text`, `created_at`.
   - Only **verified** facts with page numbers are kept. No page text is duplicated:
     `contract_pages` stays the single source of original text.
3. **Use.** Memory is a **map, not evidence**.
   - For broad questions, memory tells the model what exists and on which pages.
   - The app then retrieves those **original pages**.
   - Citations still go through `ground_output` against original text.
   - Prompt rule: never cite memory text; if memory conflicts with a page, the page wins.
4. **Invalidation.** Memory is valid only if the run's extraction fingerprint matches the
   contract's current one.
   - Re-extraction or a new analysis supersedes it.
   - A `module_version` bump invalidates it.
   - Deleting a contract cascades: `analysis_runs` already does, and a `contract_memory` row would too.
5. **Isolation.** Memory is read through owner-scoped repositories (owner + contract), like analyses.
   - A memory is reused across that contract's conversations, but never across contracts or users.
   - Backups (`pg_dump`) keep its foreign keys, so restores keep the cascades.

### 9.3 Other caching and retrieval options

| Option | Benefit (expected) | Complexity | Storage | Invalidation |
| --- | --- | --- | --- | --- |
| Keep the stable prefix (system + contract) and add `prompt_cache_key` = contract id (OpenAI only) | Higher hit rate across a contract's conversations; first-message misses are the main uncached cost | Low | None | None |
| Trim assistant answers in history (e.g. first ~600 characters, no quote blocks) | Turn-7 history 3.9k → ~1.5k tokens (estimate) | Low | None | None |
| Rolling conversation summaries | Only worthwhile for very long chats. **Measured +18% cost** at current caps | Medium | One column per conversation | On message delete |
| PostgreSQL full-text search (`tsvector`) | Faster, ranked page search on long contracts. Arabic has no stemming dictionary in core PostgreSQL ('simple' config only); the current Python scoring is comparable and costs 20 ms | Medium | One index per page row | Rebuilt on re-extraction |
| Embeddings / vector DB | **Not justified by evidence.** Clause questions found 1/1 facts with keyword selection; the long-contract gap is *broad* questions, which memory solves | High | Large | Complex |
| Redis | No need: server overhead is 22–42 ms | — | — | — |

---

## 10. Benchmark results

**Setup:**
- **Harness:** a scratch script (not in the repo). It imports the app's own `history_text`,
  `select_pages`, `chat_user_prompt` and `chat_system_prompt`, so track A's prompt is identical to
  production.
- **Calls:** streamed only to measure TTFT and usage details; token counts are identical.
- **Model:** gpt-5-mini via the OpenAI API.
- **Repetitions:** one run per row.

| Scenario (Arabic 12-page, current) | Calls | Input (cached) | Output (reasoning) | TTFT | Total | Cost |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Greeting "هلا" | 1 | 5,758 (0) | 189 (128) | 3.6 s | 4.1 s | $0.0018 |
| 2. General question (NDA vs non-compete) | 1 | 5,810 (5,632) | 1,929 (1,024) | 11.0 s | 19.3 s | $0.0040 |
| 3. One clause (termination notice) | 1 | 6,583 (4,864) | 1,719 (1,344) | 13.3 s | 16.5 s | $0.0040 |
| 4. Multiple pages (SLA + liability cap) | 1 | 6,744 (5,888) | 2,364 (1,664) | 15.5 s | 21.8 s | $0.0051 |
| 5. Whole contract (risk review) | 1 | 7,131 (6,656) | 5,804 (1,984) | 21.7 s | 55.3 s | $0.0119 |
| 6. Follow-up (refers to previous answer) | 1 | 9,132 (4,864) | 2,405 (1,280) | 13.0 s | 23.8 s | $0.0060 |
| 7. Contradiction (30 vs 45 days) | 1 | 9,700 (4,864) | 1,252 (960) | 10.6 s | 13.2 s | $0.0038 |

| Same scenarios, other conditions | Result |
| --- | --- |
| English 12-page | 7 turns: $0.0338, 149 s. Greeting 4.6 s; whole review 49 s |
| English 48-page (narrowed) | Clause: 12,135 in, 15.8 s, fact found. Whole review: 12,399 in, 40.9 s, **2/4 facts** |
| `reasoning_effort=low` | Greeting 3.0 s · clause **4.2 s, $0.0008** · whole review TTFT 2.7 s, total 35 s, $0.0080, 4/4 facts |
| `reasoning_effort=minimal` | Greeting 2.7 s · clause **1.6 s, $0.0003** (correct but terse) · whole review TTFT 1.0 s, total 40 s, 4/4 facts |

**Existing production-like records** (dev database, 14 chat answers on small synthetic contracts):
average 2,467 input and 1,466 output tokens, and ~20 s from question to stored answer.

**Missing instrumentation** (needed for real-world baselines):
- per-message `duration_ms` and TTFT;
- `cached_tokens` and `reasoning_tokens`;
- the model name and computed cost;
- for analyses: cached and reasoning tokens.

---

## 11. Recommended optimized architecture (recommendation)

This preserves the current experience and evidence verification.

```
message ─▶ router (cheap, deterministic first; model `kind` as fallback signal)
            ├ social (exact short greetings/thanks lexicon) ──▶ system + recent history only · reasoning=minimal · no contract
            ├ general / drafting (no contract terms referenced)  ─▶ system + history + contract (cached prefix) · reasoning=low
            │     (keep the contract: drafting often needs it, and it's cached; routing errors here are cheap)
            ├ contract question (default)  ─▶ system + whole contract if ≤ budget (cached) else memory-guided pages · reasoning=low
            └ whole-contract review (broad intent) ─▶ long contract: memory map + pages it points to · reasoning=low/medium
          all routes: stream answer text to the browser → verify citations/numbers on completion → store usage + latency
```

**Principles:**
1. **Reasoning effort is per route and configurable.** It's sent only to providers that support it
   (OpenAI reasoning models), with `low` as the default for chat.
2. **Stream the answer text.** Run verification after completion, and render citations and badges
   when it finishes, as today.
   - JSON-schema answers need incremental extraction of the `answer` field, or a two-part format:
     streamed text, then a short structured citations object.
   - Fall back to non-streamed for endpoints that can't stream with a schema.
3. **Length policy:** concise by default, longer on request or for reviews. Optionally `verbosity`
   (OpenAI only) and a generous `max_completion_tokens` safety cap. The cap must exceed reasoning
   plus answer; truncation already maps to a safe error.
4. **Memory only where it helps:** contracts over the context budget, for broad questions, derived
   from existing analysis results. Evidence always comes from original pages.
5. **History:** keep the last 12 turns but trim assistant answers. Add summaries only if real usage
   shows long chats.
6. **Unchanged:** ownership checks, consent and provider pinning, idempotency, no automatic
   retries, quote/page/number verification, and no-content logging.

**Projected effect** (estimates from the n=1 measurements above, to be confirmed with
instrumentation):
- **Clause or follow-up question:** total time 13–24 s → ~4–8 s, and first words in ~3 s with
  streaming; cost about −60–80%.
- **Whole-contract review:** first words ~3 s instead of ~55 s; cost about −30%.
- **Greeting:** about 2–3 s.
- **Long contracts:** whole-contract coverage should improve. This must be validated with the same
  4-fact check.

---

## 12. Findings and prioritized roadmap

| ID | Severity | Finding | Evidence | Recommendation | Expected benefit | Complexity | Risks / trade-offs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CC-01 | **High** | No reasoning-effort setting; default reasoning drives cost and TTFT | openai_provider.py:65 passes only model/messages/format. Measured reasoning = 30–86% of output | `CHAT_REASONING_EFFORT` (default `low`; `minimal` for social; `medium` optional for reviews), sent only to supporting providers | Clause: 16.5 → 4.2 s, −80% cost; review TTFT 21.7 → 2.7 s (n=1) | Low | Possible quality loss on hard reasoning. Evaluate on a 20–30-question set first; `minimal` was terse |
| CC-02 | **High** | No streaming anywhere | routes/chat.py:44 (JSON), openai_provider.py `parse`, hooks.ts mutation | Server-sent events endpoint; streaming provider method; incremental render; verify on completion | Perceived wait for long answers: 22–55 s → ~3 s to first words (with CC-01) | High | JSON-schema streaming needs partial parsing. Some compatible endpoints can't stream with a schema (needs fallback). More moving parts in error and idempotency handling |
| CC-03 | **High** | Output length uncontrolled; output ≈ 97% of cost | `CHAT_SYSTEM` has no length guidance; no `verbosity` or cap. Measured up to 5,804 output tokens | "Concise by default" rule; optional `verbosity=low` (OpenAI); generous output cap | Lower cost and latency on every answer (size to be measured) | Low | Too-short answers for complex questions. A cap that is too low truncates (already handled as a safe failure) |
| CC-04 | Medium | Missing per-message instrumentation | models/chat.py:83–84; provider discards usage details | Store `duration_ms`, TTFT (once streaming), `cached_tokens`, `reasoning_tokens`, model, cost | Enables the baselines this audit lacked; cost dashboards | Low (one migration) | Slight schema growth |
| CC-05 | Medium (High for long contracts) | Broad questions on long contracts use keyword-narrowed pages, so coverage is lost | context.py:31 (`select_pages`). Measured 2/4 facts on the 48-page review | Memory-guided retrieval from existing analysis results (§9.2); tell the user when coverage is partial | Correctness of whole-contract answers on long contracts | Medium | Depends on analysis existing or being run (+$0.07–0.09 once); memory staleness, handled by the fingerprint |
| CC-06 | Medium | Greetings and pure social messages carry the whole contract | services/chat.py:179–182. Measured 5,758 input tokens for "هلا" | Deterministic social route: history only, `minimal` reasoning | Greeting 4.1 → ~2.3 s; −83% input on those messages | Low | Lexicon misses some phrasings (falls back to the normal route, so this is safe) |
| CC-07 | Low | History includes full previous answers | context.py:64; measured 3.9k tokens by turn 7 | Trim assistant turns in history; keep 12 turns | ~−2k input tokens on long chats (estimate) | Low | Slightly less detail for "what did you say about X" follow-ups |
| CC-08 | Low | Single model for analysis and chat | config.py:73 | Optional `CHAT_MODEL`; include it in the consent snapshot (provider pinning compares the model) | Lets chat use a faster or cheaper model | Low | Consent and provider-changed logic must include it |
| CC-09 | Low | First message per conversation misses the provider cache | Measured: greetings 0 cached | `prompt_cache_key` = contract id (OpenAI); keep the prefix order stable | Lower first-message cost (small) | Low | OpenAI-specific |
| CC-10 | Low | Occasional re-greeting mid-conversation | Measured 1/6 (A), 2/6 (memory prototypes) | Prompt line: greet only at the start | Polish | Low | — |
| CC-11 | Info | Server overhead is negligible | Measured 22–42 ms, 15 statements | No action | — | — | — |
| CC-12 | Info | Persistent memory for normal-size contracts not beneficial | §9.1: cost $0.0372 vs $0.0367; verification coverage slightly lower | Don't apply memory to contracts within the context budget | Avoids complexity with no gain | — | — |

**Roadmap:**
1. **Phase A (low risk, biggest measured gains):**
   - CC-04 instrumentation;
   - CC-01 reasoning effort (with an evaluation set);
   - CC-03 length policy;
   - CC-10 prompt polish.
2. **Phase B:** CC-02 streaming (with non-streaming fallback); CC-06 social route; CC-07 history trimming.
3. **Phase C:** CC-05 memory-guided retrieval for long contracts; CC-09 cache key; CC-08 per-task model.
4. **Revisit with real usage data:** conversation summaries, PostgreSQL full-text search.

### Five highest-impact optimizations
1. **Reasoning effort `low` for chat** (CC-01). Measured: clause questions 4× faster and ~80% cheaper.
2. **Streaming** (CC-02). Perceived wait for long answers drops from up to 55 s to a few seconds.
3. **Length policy** (CC-03). Output is ~97% of cost.
4. **Instrumentation** (CC-04). Real latency and cost per message, which is needed to confirm every other gain.
5. **Memory-guided retrieval on long contracts** (CC-05). It fixes measured coverage loss (2/4 facts)
   while keeping original-page evidence.

---

## Appendix: verified vs assumed

- **Verified in code:** sections 2, 3, 6 and 8, and the evidence columns in section 12.
- **Measured (n=1, synthetic contracts, gpt-5-mini):**
  - token counts, cached and reasoning tokens, TTFT and totals (sections 4, 5, 9.1 and 10);
  - server overhead (section 5);
  - fact checks (sections 7 and 9.1).
- **Estimated:**
  - the per-component token split (tokenizer-based);
  - long-contract memory savings (section 9.1);
  - projected effects (section 11);
  - history-trimming savings (section 12).
- **Not measured:**
  - other providers or models;
  - real customer contracts;
  - latency under concurrent load;
  - quality at `low`/`minimal` beyond 3 probe questions.
