# Phase 5B Implementation Report: Consent Path Pinning, Usage Recording, Cross-Module Check, Dependencies

*Date: 4 December 2026. Branch `phase-5b` (local, from `phase-5a`, not pushed). Approved scope: the two
migrations, the dependency update and the free cross-module check. **No paid AI request**: the
paid evaluations (P5-10, P5-11, P5-14 and the P5-12 prompt note) were not approved and weren't run.
No prompt, model or retrieval change.*

## 1. Summary

| Task | Result |
| --- | --- |
| P5-04 Consent pinning, path part | **Done.** The Phase 5A path-only gap is closed for analysis and chat |
| P5-08 Analysis usage and cost | **Done.** Stored per module result; not shown in the UI |
| P5-13 Cross-module consistency | **One more rule:** `missing_clause_found`. 0 of 220 stored missing-clause items flagged |
| P5-17 Dependency hygiene | **Done.** zod 4.3.5 → 4.6.7; `pip-audit` and `npm audit` in CI, both clean |

## 2. Consent pinning by endpoint (P5-04, migration 0006)

- **What's stored:** `provider_endpoint_hash` on `analysis_runs` and `chat_conversations`. It is a
  SHA-256 of the canonical endpoint (`resolver.endpoint_fingerprint`):
  - lower-case scheme and host, explicit port, path without trailing slash;
  - no credentials, query or fragment;
  - no base URL means the OpenAI SDK default (`https://api.openai.com/v1`);
  - the development provider has its own value.
- **Why a hash and not the URL:** an operator's gateway path can hold a deployment name or token
  (the reason the URL was kept out of the label in 5A). The hash identifies a change without
  storing the path.
- **How it's checked:** `matches_consent` compares mode, label and model as before, plus the
  fingerprint when the row has one. Rows created before migration 0006 have none and are compared
  as before.
- **Tests:**
  - the Phase 5A strict xfail (`test_custom_endpoint_path_change_on_the_same_host_is_refused`) is
    now a normal passing test;
  - new: chat path change refused with no AI call, unchanged custom endpoint runs, legacy runs
    without a fingerprint still run, canonical-form and comparison unit tests.
- **Remaining limit:** a change only in the query string isn't distinguished. The query is left out
  on purpose, because it can carry a key.

## 3. Analysis usage and cost (P5-08, migration 0007)

- `analysis_results` gains `cached_input_tokens`, `reasoning_tokens` and `cost_usd`, filled from
  each module's `Generation` and also logged with `analysis_module_finished`.
- The cost follows the chat rule. It is estimated only for the OpenAI API: the user's own OpenAI key,
  or the default provider without `OPENAI_BASE_URL`. Custom endpoints, gateways and the
  development provider get none. Unknown token counts stay null, never zero.
- The values aren't exposed in the API or UI yet. They give P5-10 and P5-11 the measured
  baseline they depend on.

## 4. Cross-module check: missing clause that was found (P5-13)

- **Rule.** Once all modules are grounded, the engine runs `consistency.missing_clause_flags`. A
  missing-clauses item whose name maps to a clause type that the clauses module found with a
  verified quote gets:
  - `review_flags: ["missing_clause_found"]`;
  - `found_pages`.

  The UI then shows "The analysis also found a clause of this type (page N). Check whether it
  covers this…", in English and Arabic.
- **Types matched:** only those whose presence is close to yes/no: force majeure, governing law,
  disputes, confidentiality, data protection, IP, non-compete.
- **Not matched, from the stored analyses:**
  - Liability, indemnity, termination, payment and assignment: their "missing" items are usually a
    missing part of an existing clause ("limitation of liability" beside an uncapped liability
    clause, "mutual indemnities", "termination for convenience"). These are correct findings.
  - Names asking for such a part (mutual, indemnity, guarantees/bonds) are skipped for the same reason.
  - Warranties: the first version matched them and raised 2 flags on the stored analyses. Both were
    false: the model had filed the parties' representations of authority under `warranties`,
    while the missing item asked for service warranties. The category was removed.
- **Measured** (`analysis_score.py --reground`, which now runs the rule):
  - 0 of 220 stored missing-clause items flagged;
  - every other metric unchanged from Phase 5A (the same 35 "not in quote" warnings);
  - gates pass.

  The synthetic corpus never wrongly reports a present clause as missing (the scorer's existing
  gate), so the rule has no true positive there to find. Its positives are covered by unit tests in
  Arabic and English, plus one end-to-end engine test.
- **Limits:**
  - the clause category is the model's own, so a flag still means "check this";
  - names that don't use the fixed vocabulary are missed;
  - other cross-module pairs (for example risks against clauses) aren't checked.

## 5. Dependencies (P5-17)

- zod `^4.3.5` → `^4.6.7` (GHSA-mrhx-c7xc-m3w5, fixed in 4.6.6). `npm audit`: 0 vulnerabilities,
  production and full.
- `pip-audit 2.10.1` on `requirements.txt` and `requirements-dev.txt`: no known vulnerabilities.
  It ran in a throwaway virtual environment and is not a project dependency.
- New CI job `dependency-audit`:
  - `pip-audit` (pinned) on both requirement files;
  - `npm audit --omit=dev --audit-level=high`.

## 6. Test results

| Suite | Result |
| --- | --- |
| Backend `pytest` (real PostgreSQL) | **362 passed, 9 skipped** (345 + 1 xfail before; +17 new, xfail resolved). Skipped: live AI tests |
| Migrations | `upgrade head` → `downgrade 0005` → `upgrade head` clean; `alembic check`: no drift; head `0007` |
| `analysis_score.py --reground` | Gates PASS; 0 `missing_clause_found` flags |
| Frontend lint / `npm test` (8) / production build | Pass / pass / pass |
| `npm audit`, `pip-audit` | Clean |

**Per commit:** each was tested on its own state: consent, chat and analysis tests for the first;
usage, analysis and consent tests for the second; consistency and grounding tests for the third.
The full suite ran on the final HEAD.

## 7. Commits (`phase-5b`)

| Commit | Message |
| --- | --- |
| `8f34fc5` | Pin consent to the full AI endpoint, not just host and port (P5-04) |
| `7638c25` | Record analysis usage and estimated cost per module (P5-08) |
| `aabc115` | Flag a missing clause that the clauses module found (P5-13, cross-module) |
| `4a598b7` | Update zod past the memory-exhaustion advisory; audit dependencies in CI (P5-17) |
| (next) | Docs: Phase 5B report and status updates |

**Deploying:** migrations 0006 and 0007 are additive and nullable. The production migration job
applies them, and older code ignores the columns. Your local dev database (`contracts`) hasn't been
migrated yet: run `alembic upgrade head` before starting the API.

## 8. Still open

- **Paid, not approved:**
  - P5-10: cache-friendly prompt order;
  - P5-11: analysis options and retries;
  - P5-14: candidate P chat A/B;
  - P5-12: the prompt note about unreadable pages.
- **Before an external beta:** account deletion and export (E4), encrypted backups (E6), durable
  email (E7).
- **AR-08, remaining pairs:** risks vs clauses, payments vs dates.
- **AR-05, 06, 11, 12, 15, 16.**
