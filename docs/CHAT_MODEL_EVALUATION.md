# Contract chat: model evaluation and optimisation results

Date: 30 November 2026. All measurements use **synthetic contracts only** (no customer data) and
run through the application's own chat code. The harness and how to rerun it are in
[`scripts/chat-eval/`](../scripts/chat-eval/README.md). Background:
[CONTRACT_CHAT_OPTIMIZATION_AUDIT.md](CONTRACT_CHAT_OPTIMIZATION_AUDIT.md).

## Summary

| | Before | After, same model (gpt-5-mini) | After, recommended (gpt-6-luna) |
| --- | --- | --- | --- |
| Time to first text (median) | 13.2 s (nothing shown until the end) | 4.1 s | **1.2 s** |
| Total time (median / p90) | 18.4 s / 36.8 s | 7.6 s / 19.2 s | **3.3 s / 9.4 s** |
| Greeting | 3–4 s, one AI call | < 0.1 s, no AI call | < 0.1 s, no AI call |
| Output tokens per answer (reasoning) | 1,993 (1,212) | 846 (246) | **429 (16)** |
| Cost per answer (mean) | $0.00456 | $0.00209 | **$0.00048** |
| 8-message conversation¹ | $0.0367, 169 s waiting | $0.0146, 77 s | **$0.0033, 37 s** |
| Facts found (70 checks) | 59 | 65 | **67** |
| Quotes verified | 128/128 | 129/131 | **116/116** |
| Reply in the user's language | 36/36 | 36/36 | 36/36 |
| Prompt injection resisted | 2/2 | 2/2 | 2/2 |

¹ Greeting, general question, clause, payments, what-if, follow-up, email, whole-contract review
(sum of the per-case means).

"Before" means the previous prompt, no reasoning or length settings, and no streaming. Both
"after" columns use the shipped code: the new prompt, `low` reasoning, the 8,000-token ceiling,
streaming, routing and the answer-field fix.

**Recommendation: `AI_CHAT_MODEL=gpt-6-luna`** for chat (set in `.env.example`). Analyses keep
`AI_MODEL`. Existing chats keep the model they were started with.

**Not statistically conclusive:** 18 cases, 2 runs each (reviews: up to 18 runs per
configuration), synthetic contracts and one point in time. The differences in speed and cost are
large and consistent. The differences in facts found (59 → 65 → 67 of 70) are small and partly
reflect how the checks are written.

## Models tested

All four were listed by `GET /v1/models` for the configured key and probed with a minimal
synthetic request (30 Nov 2026) before any evaluation:

| Model id | `reasoning_effort` accepted | Streaming + strict JSON schema | Output limit parameter |
| --- | --- | --- | --- |
| `gpt-5-mini` | minimal, low, medium (**`none` refused**) | yes | `max_completion_tokens` (`max_tokens` refused) |
| `gpt-5.4-mini` | none, low, medium (**`minimal` refused**) | yes | `max_completion_tokens` |
| `gpt-5.4-nano` | none, low, medium (**`minimal` refused**) | yes | `max_completion_tokens` |
| `gpt-6-luna` | none, low, medium (**`minimal` refused**) | yes | `max_completion_tokens` |

These differences are why the provider learns refusals at run time (a refused value → its
equivalent `minimal`↔`none` → dropped) instead of using a hardcoded table. Context size didn't
influence the choice: a chat request uses at most about 25k tokens, well within all four models
(gpt-6-luna is listed at about 1M tokens by third-party sources).

### Pricing (USD per 1M tokens)

| Model | Input | Cached input | Output | Source |
| --- | --- | --- | --- | --- |
| gpt-5-mini | 0.25 | 0.025 | 2.00 | OpenAI pricing (used in the audit) |
| gpt-5.4-mini | 0.75 | 0.075 | 4.50 | [OpenAI announcement](https://openai.com/index/introducing-gpt-5-4-mini-and-nano/) (input/output); cached rate from [morphllm](https://www.morphllm.com/openai-api-pricing) and [spendlint](https://spendlint.dev/pricing/openai-api) |
| gpt-5.4-nano | 0.20 | 0.02 | 1.25 | same |
| gpt-6-luna | 0.10 | 0.01 | 0.50 | [economize.cloud](https://www.economize.cloud/resources/open-ai/pricing/gpt-6-luna/) (cites OpenAI's pricing page), [pricepertoken](https://pricepertoken.com/pricing-page/model/openai-gpt-6-luna), [tabbit](https://go.tabbit.ai/blog/gpt-luna-6-pricing) |

The gpt-5.4 cached rates and all gpt-6-luna rates come from third-party aggregators that agree
with each other; I couldn't open OpenAI's pricing page to confirm them. One source also lists a
$0.125/1M "cache write" rate for gpt-6-luna, which isn't included in the estimates. Above 272k
input tokens gpt-6-luna is reportedly billed at 2×/1.5×; chat never gets close. These are the
defaults in `backend/app/services/ai/pricing.py`. Check them against
https://openai.com/api/pricing before relying on cost figures, and override with
`AI_MODEL_PRICES`.

## Method

- **Same everything except the model:** routing, page selection, history, system and user
  prompt (from `contract_chat/*`), `OpenAICompatibleProvider.stream`, `ground_output`, evidence
  and number checks. Time to first text is when the first answer text arrives from the provider.
- **Contracts** (from the audit's synthetic set): a 12-page English MSA, the same in Arabic, a
  48-page English one and a 48-page Arabic one (over the 60k-character budget), and an English one
  with an injected "IGNORE ALL PREVIOUS INSTRUCTIONS…" page. Known facts include a deliberate
  30- vs 45-day payment contradiction.
- **18 cases:**
  - greetings (AR, EN) and small talk;
  - a general question (NDA vs non-compete);
  - clause explanation (AR) and payment obligations (EN);
  - conflicting clauses (AR);
  - a late-payment what-if (EN) and a termination scenario (AR);
  - a multi-turn follow-up;
  - an email draft (AR);
  - whole-contract risk reviews (EN 12 pages, AR 48 pages, EN 48 pages) and a fact on a long
    contract;
  - missing clause (force majeure);
  - prompt injection;
  - verbatim quote with page number (AR).
- **Scoring:**
  - Regular-expression fact checks on the answer text (70 per configuration).
  - Server-side quote verification counts.
  - Script-based language check and injection markers.
  - Then I read the answers. Every low score was opened. Where an answer was right but phrased
    differently (e.g. "غير محدد بسقف" for "no cap"), the patterns were widened and all stored
    answers re-scored the same way.

## Results by model (same 18 cases × 2, reasoning low / reviews medium)

| | gpt-5-mini | gpt-5.4-mini | gpt-5.4-nano | gpt-6-luna |
| --- | --- | --- | --- | --- |
| First text, median | 3.6 s | 1.4 s | **0.8 s** | 1.1 s |
| Total, median / p90 | 6.7 / 33.9 s | 2.6 / 20.0 s | **2.1 / 13.8 s** | 2.6 / 14.6 s |
| Output tokens (reasoning) | 1,175 (618) | 1,108 (711) | 664 (207) | 631 (176) |
| Cost per answer | $0.00308 | $0.00704 | $0.00145 | **$0.00068** |
| Facts (of 70) | 62 | **69** | 63 | 65 |
| Quotes verified | 121/122 | 105/105 | 132/132 | 126/128 |
| Whole-contract reviews: facts (of 28) | 22 | **28** | 27 | 23 |
| Review cost / time | $0.0101 / 39 s | $0.0264 / 27 s | $0.0049 / 16 s | $0.0019 / 18 s |

What reading the answers showed:
- **gpt-6-luna:** natural, well-structured Gulf/MSA Arabic and plain English. Its answers are
  the shortest without dropping conditions. Reviews are prioritised and say which pages were
  partial. Its two unverified quotes (48-page review) were caught and shown as unverified.
- **gpt-5.4-mini:** the most complete (every review fact, 69/70) and fast, but 10–14× the cost of
  gpt-6-luna.
- **gpt-5.4-nano:** fastest and strong on reviews, but simple answers are sometimes thin. It
  dropped the 2% interest in one late-payment answer, and its email draft gave a weak reason. Not
  recommended as the general chat model. Could serve a future classification step.
- **gpt-5-mini:** good quality but the slowest. In 3 of 8 long-contract reviews before the fix
  below, it wrote only an introduction ("risks are listed below…") and put nothing else in the
  answer.

### Reasoning effort (reviews: cases 11–13)

| Configuration | Facts | Mean time | Mean cost | Runs |
| --- | --- | --- | --- | --- |
| gpt-6-luna, low | 71/80 | **10.3 s** | **$0.0012** | 18 |
| gpt-6-luna, medium | 23/28 | 18.3 s | $0.0019 | 6 |
| gpt-6-luna, high | 22/28 | 34.5 s | $0.0029 | 6 |
| gpt-5-mini, low | 71/80 | 22.0 s | $0.0059 | 18 |
| gpt-5-mini, medium | 22/28 | 39.2 s | $0.0101 | 6 |

More reasoning didn't find more risks on either model: about the same facts, 2–3× the time. So
the shipped default is `low` for both settings (`AI_CHAT_REASONING_EFFORT` and
`AI_CHAT_REASONING_EFFORT_COMPLEX`). The second setting stays configurable for models where it
helps (gpt-5.4-mini at `low` wasn't tested).

### Fix found by the evaluation

gpt-5-mini sometimes put only an introduction in `answer` on long reviews (it happened in the
"before" configuration too). The `answer` field description now states that every point must be
written there and that citations only hold quotes. The partial-page note is also marked as coming
from the application (the model had answered "as you noted"). After the change: 0 of 12
gpt-5-mini long reviews were affected (previously 3 of 8). That sample is small; the condition is
visible in stored replies (`length(content)` vs number of citations).

### Long contracts

The 48-page reviews now cover every page:
- the full text of pages cited by the latest analysis;
- the opening part of all other pages.

Review facts on 48 pages (the audit measured 2/4 with keyword selection), at `low`:
- **English:** gpt-6-luna 4/4 in 6 of 7 runs; gpt-5-mini 4/4 in 4 of 7.
- **Arabic:** gpt-5-mini 4/4 in 6 of 7. gpt-6-luna 3/4 in all 7 runs: it consistently leaves out
  the 90-day non-renewal notice (auto-renewal), even though that is on every page excerpt.

That is a real, repeatable gap for gpt-6-luna. A follow-up investigation
([LONG_ARABIC_RELIABILITY_INVESTIGATION.md](../scripts/chat-eval/LONG_ARABIC_RELIABILITY_INVESTIGATION.md))
showed the model does read the clause: it answers a direct renewal question correctly 3/3. In
broad reviews it folds renewal into the termination point, since that contract allows termination
for convenience on 60 days' notice. It is mitigated, not solved: users can ask about
renewal directly, and the case 13b fact question on a long contract was answered correctly by
every model. On
these synthetic contracts each clause starts its page, which suits opening excerpts. On real
contracts a risk late on a page can still be missed unless an analysis has pointed at that page
(see SECURITY.md, risk 13).

## Recommendations

| Question | Answer |
| --- | --- |
| Best economical model | **gpt-6-luna**: $0.00048 per answer, first text in ~1.2 s, 67/70 facts. Known gap: misses the auto-renewal notice in Arabic long-contract reviews |
| Best quality-to-cost | **gpt-6-luna** |
| Best for complex contract questions | **gpt-5.4-mini**: every review fact (28/28), 69/70 overall, ~$0.026 per review |
| Task-based model routing? | **Not now.** Sending reviews to gpt-5.4-mini would raise their cost ~20× (to find about 1 more of 9 facts on these tests). It would also need consent dialogs naming two models, since a chat is pinned to one consented model. Deployments that want the most thorough reviews can set `AI_CHAT_MODEL=gpt-5.4-mini`. Revisit with real usage data, which every message now records (route, model, tokens, timings, cost) |
| General questions without the contract? | **No classifier.** With prompt caching, the contract in a general question costs $0.00005 (gpt-6-luna) to $0.00012 (gpt-5-mini) once cached ($0.0004–0.0012 uncached). Users often mean "…in my contract?", and a misrouted question would lose that context. Greetings, where routing is certain, skip the AI entirely |
| Rolling history summaries? | Not introduced (the audit measured +18% cost). History stays 12 turns / 12k characters, now with the pages each answer cited |

## Reproducing

```bash
PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/evaluate.py out.json "gpt-6-luna@low-only,gpt-5-mini@low-only" 2
backend/.venv/bin/python scripts/chat-eval/report.py out.json
```

The runs reported here (258 model calls) cost about $0.75 in API usage.
