# AI Contract Drafting: Design (Phase 6)

*Date: 2 December 2026.*
- *Status: **design only, not implemented.***
- *Labels: VERIFIED (true of today's code, with a reference), PROPOSED (design),
  NOT VERIFIED (an assumption that needs checking before it is relied on).*

## 1. Product requirements

**Who it is for:**
- SMEs and organisations without in-house lawyers.
- They need a sound first draft and want to know what is missing or risky.
- They should take high-stakes agreements to a qualified lawyer.

**Requirements:**

| # | Requirement |
| --- | --- |
| R1 | Never invent party details, dates, amounts or agreed commercial terms. Unresolved values are explicit placeholders (`[اسم الطرف الثاني]`, `[Party B name]`) |
| R2 | Every value in a draft has a recorded provenance: *confirmed by the user*, *template default*, *AI suggestion* (shown as such until confirmed), or *unresolved* |
| R3 | Balanced drafting, or drafting that favours a named party, chosen explicitly |
| R4 | Arabic, English, or both. Bilingual drafts are kept clause-aligned, and inconsistencies between versions are reported |
| R5 | Deterministic checks before any human review: placeholders, defined terms, numbering, cross-references, currency/amounts/dates/schedules, conflicting obligations |
| R6 | The existing analysis engine reviews every draft. Its risks become suggested improvements |
| R7 | Clause-level editing and AI rewriting, with immutable version history and states *draft → reviewed → approved by the user* |
| R8 | No statutory citation unless it comes from a verified, human-approved legal source (section 9). No claim that a document is "legally compliant" |
| R9 | High-risk or regulated agreements are flagged for qualified legal review before export |
| R10 | DOCX export (MVP), PDF later. The exported file states the version and that it was prepared with AI assistance |

## 2. MVP scope

**In the MVP (PROPOSED):**

| Contract type | Why first |
| --- | --- |
| **Non-disclosure agreement** (mutual and one-way) | Short, high demand, low regulatory exposure, easy to evaluate |
| **Service agreement** | Closest to the existing benchmark (all 32 synthetic contracts are service agreements). The analysis engine is measured on it (AI_ANALYSIS_RELIABILITY_AUDIT.md section 4) |
| **Consulting agreement** | Same structure as services, with deliverables and IP; little new risk |

**MVP parameters:**
- **Languages:** Arabic and English, single-language drafts first. Bilingual (both versions) is
  the last MVP increment, behind its own consistency checks.
- **Jurisdiction:** Saudi Arabia as the only selectable jurisdiction.
  - The jurisdiction drives template selection, the governing-law and dispute clauses (from user
    choices), date conventions (Hijri/Gregorian display) and review flags.
  - It does **not** insert statutory references in the MVP (R8).
- **Out of the MVP**, each with its reason:

  | Type | Reason |
  | --- | --- |
  | Employment | Regulated; mandatory terms must come from verified legal sources (section 9) |
  | Construction | Long annexes, technical schedules, often public-procurement rules |
  | Partnership | Corporate-law formalities; usually needs registration |
  | Supply, sales and purchase | Logistics, Incoterms, warranties; next after the MVP |
  | Software development, maintenance | Next after the MVP; reuse service + IP clauses |
  | Custom contracts | No template. Outline proposed by the model and flagged "no reviewed template". After the MVP |

## 3. User workflows

```
1 Type ─ 2 Jurisdiction ─ 3 Language ─ 4 Parties & roles ─ 5 Perspective (balanced / favour A / favour B)
   │
6 Requirements: form fields per template + optional free-text description
   │   (free text → AI proposes values, shown as "suggested", each needs confirmation)
7 Gaps & contradictions: deterministic required-field check + AI-detected conflicts
8 Follow-up questions (prioritised; "skip" leaves a placeholder)
9 Outline (template skeleton + optional clauses toggled, with reasons)
10 Draft generation (background job) ─► version 1 (status: draft)
11 Deterministic checks ─► issue list per clause
12 Analysis (existing engine, with consent) ─► 13 Risks + suggested improvements
14 Clause editing: user edit or "rewrite this clause" (AI proposal shown as a diff, accepted or rejected)
15 Every accepted change ─► new immutable version; compare any two versions
16 Approve (user) ─► export DOCX (PDF later), with the version and AI-assistance notice
```

**Rules:**
- Consent is asked once per draft, naming the provider and model, as chat does. It covers sending
  the user's requirements and the draft text. The draft is pinned to that destination.
- A free-text description is user input, not instructions. Text pasted from another contract is
  data (same injection rules as the contract chat).
- Placeholders block "approve" unless the user explicitly keeps them ("export with blanks").

## 4. Proposed architecture

The feature stays inside the modular monolith, reusing existing components (VERIFIED references):

| Need | Reuse |
| --- | --- |
| Auth, sessions, CSRF | `core/middleware.py`, `dependencies/` |
| Ownership | Owner-scoped repositories and nested routes; 404 for others (`repositories/chat.py` pattern) |
| Provider and consent | `ai/resolver.py`, the consent and pinning pattern in `services/chat.py:262-271` |
| Structured outputs | `ai/provider.py` (`AIProvider.generate`, strict schemas), `openai_provider.py` |
| Quote and number verification | `contract_analysis/grounding.py`, reused for intake evidence and numeric discipline |
| Background work | PostgreSQL job table + `worker.py` (`FOR UPDATE SKIP LOCKED`) |
| Usage and cost | `ai/pricing.py`, chat's usage fields |
| Analysis and chat on a draft | Existing engine, unchanged, via a contract snapshot (section 6) |
| Storage of exports | `services/storage/local.py` (opaque keys, 0600 files) |
| Viewer | Existing text viewer for snapshots. A clause view is new frontend work, without a new framework |

**New backend packages (PROPOSED):**

```
backend/app/services/drafting/
  templates.py      Load approved templates (versioned, checksummed); no user-editable templates in the MVP
  document.py       Clause-tree model, numbering, cross-reference resolution, rendering to text
  intake.py         Requirements: confirmed values, AI-suggested values, provenance
  questions.py      Required-field gaps (deterministic) + AI follow-up questions
  generation.py     Outline + clause generation (AI calls, strict schemas)
  checks.py         Deterministic consistency and completeness checks
  bilingual.py      Clause-aligned comparison of language versions
  snapshot.py       Version → Contract snapshot for analysis/chat
  export_docx.py    DOCX writer (python-docx, already a dependency)
  engine.py         Job runner for drafting runs (called by worker.py)
backend/app/services/legal_knowledge/   (Phase 6b, not in the MVP; section 9)
```

**Module boundaries:**
- `drafting` depends on `ai`, `storage` and `contract_analysis.grounding`.
- `contract_analysis` and `contract_chat` don't depend on `drafting`; they see a draft only as a
  contract snapshot.
- `legal_knowledge` exposes read-only, approved provisions to `drafting`.

## 5. Proposed data model

Drafts get **their own entities**. Analysis and chat reuse the **contract entity through
snapshots**.

| Table | Key columns | Notes |
| --- | --- | --- |
| `drafts` | id, owner_id, title, contract_type, jurisdiction (e.g. `SA`), languages (`["ar"]`, `["ar","en"]`), perspective (`balanced`/`party:<role>`), template_id, template_version, status (`intake`/`drafting`/`review`/`approved`/`archived`), provider_mode/label/model, consented_at, created_at, updated_at | Owner-scoped; consent snapshot as in chat |
| `draft_parties` | id, draft_id, role, name, details (jsonb: registration no., address, representative), provenance | Values with provenance `unresolved` render as placeholders |
| `draft_inputs` | id, draft_id, key (template variable, e.g. `fees.amount`), value (jsonb), provenance (`user_confirmed`/`template_default`/`ai_suggested`/`unresolved`), evidence (quote from the user's description), confirmed_at | The "term sheet". Only `user_confirmed` and `template_default` values may appear in clause text without a placeholder |
| `draft_versions` | id, draft_id, number, parent_id, document (jsonb clause tree), content_sha256, origin (`generation`/`user_edit`/`ai_rewrite_accepted`/`restore`), change_summary, state (`draft`/`reviewed`/`approved`), approved_by, approved_at, created_at | **Immutable**: new edits create a new row; restore copies an older document into a new version |
| `draft_runs` | id, draft_id, owner_id, kind (`outline`/`generate`/`rewrite`), status, version_id, input (jsonb), output (jsonb), error, token and cost fields, timestamps | Job queue rows, same pattern as `analysis_runs`; one active run per draft |
| `draft_checks` | id, version_id, check, severity, clause_id, message, details (jsonb) | Deterministic results, recomputed per version (cheap) |
| `draft_exports` | id, version_id, format, storage_key, sha256, created_at | Files in existing storage; deleted with the draft |
| `contracts` (+1 column) | `source_draft_version_id` (nullable FK) | The snapshot link: a version analysed or chatted about becomes a contract row whose pages are rendered from the clause tree |
| `templates` | id, contract_type, jurisdiction, language, version, status (`draft`/`approved`/`retired`), body (jsonb skeleton: clauses, variables, optional clauses, review flags), checksum, approved_by, approved_at | Operator-managed in the MVP. Loaded from reviewed files in the repo (`backend/app/services/drafting/templates/*.json`), so changes go through code review |

**Clause-tree document (`draft_versions.document`):**

```json
{
  "schema": 1,
  "language": "ar",
  "defined_terms": {"term_client": {"ar": "العميل", "en": "the Client", "defined_in": "cl_parties"}},
  "blocks": [
    {"id": "cl_payment", "type": "article", "heading": "المقابل المالي وشروط الدفع",
     "children": [
       {"id": "cl_payment_1", "type": "paragraph",
        "runs": [{"text": "يدفع العميل للمزوّد مبلغ "}, {"var": "fees.amount"}, {"text": " خلال "},
                 {"var": "fees.due_days"}, {"text": " يوماً من تاريخ استلام الفاتورة، وفق "},
                 {"ref": "cl_invoicing"}, {"text": "."}],
        "provenance": "generation", "template_clause": "service.payment.v1"}]}
  ]
}
```

- **Stable ids:** a clause keeps its `id` across versions, so diffs, comments, check results and
  analysis citations attach to the clause, not to page numbers.
- **Computed numbering:** article and clause numbers are computed when rendering. Cross-references
  are `{"ref": id}`, so they can't point to a wrong number, and a deleted target is a check
  failure.
- **Variables:** values are `{"var": key}`, resolved from `draft_inputs` at render time. An
  unresolved variable renders as a placeholder.

**Trade-offs considered:**

| Option | For | Against | Decision |
| --- | --- | --- | --- |
| Store drafts as `contracts` rows | Reuses everything immediately | A contract is an uploaded, immutable source with extracted pages. Drafts need versions, provenance and editing. Mixing them makes quotas, deletion and "verified against the document" ambiguous | Rejected |
| New draft entity + snapshots into `contracts` | Analysis/chat stay unchanged; clear lifecycle | One extra column; snapshots duplicate text (small) | **Proposed** |
| A generic versioned-document abstraction for uploads and drafts | One model for Phase 7 redlining of uploaded contracts too | Large refactor of working, tested code before drafting proves useful | Defer to Phase 7; the clause tree is designed so uploads can be converted into it later |

## 6. Proposed API endpoints

All endpoints are under `/api`, authenticated, CSRF-protected and owner-scoped (others' ids → 404).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/drafting/templates` | Available types × jurisdictions × languages (approved templates only) |
| POST | `/drafts` | `{contract_type, jurisdiction, languages, perspective, title}` |
| GET / DELETE | `/drafts`, `/drafts/{id}` | List, read, delete (cascades versions, runs, exports, snapshots' links) |
| POST | `/drafts/{id}/consent` | `{consent: true}`. Records the provider/model snapshot; required before any AI step |
| PUT | `/drafts/{id}/parties`, `/drafts/{id}/inputs` | Confirm or edit values (provenance → `user_confirmed`) |
| POST | `/drafts/{id}/intake` | `{description, client_message_id}`: AI proposes values from free text (stored as `ai_suggested` with evidence); idempotent like chat |
| GET | `/drafts/{id}/questions` | Missing required fields (deterministic) + AI follow-up questions (cached per input revision) |
| POST | `/drafts/{id}/outline` | Queue an outline run |
| POST | `/drafts/{id}/generate` | Queue a generation run → new version |
| GET | `/drafts/{id}/runs/{run_id}` | Poll a run |
| GET | `/drafts/{id}/versions`, `/drafts/{id}/versions/{n}` | History, one version (rendered text + clause tree + checks) |
| GET | `/drafts/{id}/versions/{a}/compare/{b}` | Clause-level diff by clause id |
| POST | `/drafts/{id}/versions/{n}/edits` | `{base_version, operations[]}`: user edits → new version (optimistic concurrency: 409 if `base_version` isn't the latest) |
| POST | `/drafts/{id}/versions/{n}/clauses/{clause_id}/rewrite` | `{instruction}`: AI proposal returned as a diff, **not applied** |
| POST | `/drafts/{id}/versions/{n}/clauses/{clause_id}/accept` | Apply a proposal → new version |
| POST | `/drafts/{id}/versions/{n}/checks` | Run deterministic checks (free, synchronous) |
| POST | `/drafts/{id}/versions/{n}/analyze` | `{consent: true}`: snapshot → contract → existing analysis run (existing daily limits apply) |
| POST | `/drafts/{id}/versions/{n}/state` | `{state: reviewed or approved}`; approval requires zero blocking checks or an explicit override recorded with the user id |
| POST | `/drafts/{id}/versions/{n}/export` | `{format: "docx"}` → file download (`Content-Disposition: attachment`, `no-store`) |

**Limits (PROPOSED):**
- drafts per user per day;
- generation runs per draft per day;
- a server-wide daily cap for the default provider (like `AI_SYSTEM_MAX_RUNS_PER_DAY`);
- rewrite proposals per hour.

## 7. AI pipeline, prompts and structured outputs

Each step is one strict-schema call through `AIProvider.generate`. The system message is constant
per step and never contains user text. User inputs, templates and draft text are labelled data
blocks (the chat pattern, VERIFIED `contract_chat/prompting.py:1-6`).

| Step | Input | Output schema (strict) | Server-side control |
| --- | --- | --- | --- |
| Intake | Template variable list, user description | `fields[{key, value, evidence_text}]`, `contradictions[{keys, explanation}]`, `unknown_keys[]` | `evidence_text` must occur in the description (reuse `grounding.normalize`); otherwise the value is dropped. Every value stored as `ai_suggested` |
| Questions | Missing keys, contradictions, contract type | `questions[{key, question, why, priority}]` (max N) | Only keys in the template; deterministic required fields always asked first |
| Outline | Template skeleton, perspective, confirmed inputs | `optional_clauses[{template_clause, include, reason}]`, `custom_clauses[{title, purpose}]` | Standard types can only toggle approved optional clauses; custom clauses are marked "not from a reviewed template" |
| Clause generation (per article, batched) | Template clause guidance, variables (keys only + confirmed values), defined terms, perspective, language | `clauses[{template_clause, runs[{text} or {var} or {ref}], used_vars[], new_defined_terms[], assumptions[], statutory_references[]}]` | See the checks below. `statutory_references` must be empty in the MVP; any non-empty value is dropped and flagged |
| Rewrite | One clause, instruction, neighbouring clause ids | Same clause schema + `change_explanation` | The diff must touch only that clause; numbers may change only if the instruction or a confirmed input says so |
| Bilingual alignment | Clause in language A, clause in language B | `differences[{kind, detail}]` | Deterministic comparison first (variables, numbers, refs); the model only explains |

**Enforcing "never invent" (deterministic, PROPOSED `checks.py`):**
1. **Literal values.** Every number, date, currency amount, percentage and proper name in the
   generated text must come from a confirmed input, a template default, or a placeholder.
   - Detection reuses `grounding.numbers_in` against the allowed set.
   - Any other number is an **invented-value** failure (blocking).
2. **Placeholders.** Unresolved variables are listed. Approval or export is blocked unless the
   user chooses "export with blanks".
3. **Defined terms:** used but not defined, defined but unused, defined twice, and Arabic
   definite-form or English capitalisation variants (`العميل`/`عميل`, `Client`/`client`).
4. **Numbering and cross-references.** Every `{ref}` resolves; there are no free-text references
   like "المادة (12)" in runs (they must be refs).
5. **Amounts and dates:**
   - one currency per draft unless stated;
   - schedule instalments sum to the total when both exist;
   - start < end;
   - notice period < term;
   - payment due days consistent between clauses.
6. **Conflicting obligations.** The same variable must not take two different values. Rule-based
   pairs per template: termination notice vs renewal notice; liability cap vs indemnity carve-outs
   are listed, not silently merged.
7. **Bilingual parity.** Same clause ids, same variables, same numbers and same refs per clause.
8. **Statutory text.** Patterns such as "نظام", "لائحة", "المادة … من نظام", "Royal Decree" and
   "Law No." in generated runs are flagged for review, because citations must come from
   `legal_knowledge` (section 9).

**After the checks:**
- the existing analysis engine runs on the snapshot;
- each risk with a verified quote maps to the clause containing the quote (clause-id ranges in
  the rendered text);
- "Suggested improvement" offers a rewrite proposal for that clause.

## 8. Approval states and versioning

- **Version states:**
  - *draft*: generated or edited.
  - *reviewed*: checks run and analysis seen; set by the user.
  - *approved*: the user confirms they accept the document. This is not a legal sign-off.
- **The UI and export say:** "Prepared with AI assistance. Not reviewed by a lawyer unless you
  arrange it. Not a guarantee of legal compliance." A flagged high-risk type shows "Qualified
  legal review recommended before signing" on every screen and in the export.
- **Versions are immutable.** Each has a content hash, an origin and a parent. Restore creates a
  new version. Approving version n doesn't change n+1.
- **Change attribution:** `origin` (generation, user edit, accepted AI rewrite, restore) plus the
  user id for user actions and the run id for AI actions.
- **Evidence invalidation:** analysis results and checks belong to a version id. A new version
  shows "analysis is from version n" until it is re-run (the same idea as AR-10 for uploads).

## 9. Jurisdiction-aware legal knowledge

**Principle:** current legal requirements must not come from model memory. The MVP therefore
makes **no statutory references at all**. Jurisdiction-specific content is limited to:
- the reviewed template wording;
- user-selected governing law and dispute forum;
- risk flags.

**Phase 6b architecture (PROPOSED, before any statutory text is shown):**

| Table | Fields |
| --- | --- |
| `legal_sources` | id, jurisdiction, instrument title (ar/en), issuing authority, instrument number/date, official URL, retrieved_at, checksum of the retrieved text, licence/terms of use, status (`in_force`/`amended`/`repealed`), effective_from, effective_to, superseded_by |
| `legal_provisions` | id, source_id, article reference, text (original language), translation (if any, marked unofficial), version, effective_from/to |
| `knowledge_reviews` | id, provision_id, reviewer (qualified), decision, notes, reviewed_at, next_review_due |
| `template_provision_links` | template clause ↔ provision, with the reason |

**Rules:**
- Only provisions with an approved, unexpired review can be cited in a draft.
- A citation in a draft is a reference to a provision id. Its text is checked against the stored
  provision with the same grounding used for contract quotes.
- When a source changes (new checksum, amendment, repeal), dependent provisions and template
  links become *needs review*. Drafts citing them show a warning.

**Ingestion workflow:**
1. Fetch from the official source, by an operator, never automatically into production.
2. Store the raw text and its checksum.
3. Segment it into provisions (reusing `contract_chat/segments.py` heading logic).
4. A qualified reviewer approves each provision used by a template.
5. Publish the new knowledge version.
6. Re-review on a schedule, and after any announced amendment.

**Sources and licensing (NOT VERIFIED):**
- Saudi legislation is published by government bodies; the Bureau of Experts at the Council of
  Ministers publishes laws and regulations online.
- The exact official URLs, update practices, the authoritative language, and the terms that allow
  storing and redistributing the text must be confirmed with a qualified Saudi legal adviser
  before ingestion.
- This design deliberately names no specific law or article as a requirement.

**Regulated or high-risk flags (PROPOSED, reviewed by a lawyer before use):**
- employment;
- real estate;
- construction and public procurement;
- partnership and corporate;
- financial services;
- healthcare;
- cross-border personal data;
- government counterparties;
- unusually large values (an operator threshold).

A flag blocks nothing but requires an explicit acknowledgement before export.

## 10. Security requirements

| Risk | Requirement |
| --- | --- |
| Draft isolation | Owner-scoped repositories. Routes nested under `/drafts/{id}`. Each version, run, check and export query matches draft id **and** owner. Tests mirror `test_user_a_cannot_read_user_b_chat` |
| Consent and provider pinning | Consent per draft naming provider/model. Every AI step refuses if the resolved provider differs (fix the same gap in analysis first: AR-04) |
| Prompt injection | Descriptions, pasted reference text and existing drafts are data blocks; constant system messages; no tools; deterministic checks catch invented values whatever the model was told |
| Template poisoning | Templates live in the repository and change only by code review. They are loaded by checksum, are never edited by users in the MVP, and are never built from model output. Later user templates are owner-scoped, are never shared without review, and are passed as data, never instructions |
| Legal-knowledge poisoning | Operator-only ingestion, checksums, mandatory human review, no automatic web fetching at run time |
| Export safety | DOCX built from the clause tree with python-docx (text only, no user XML, no macros, no external relationships). Files stored with opaque keys and `0600`, downloaded as attachments with `no-store` |
| Version tampering | Versions immutable (no UPDATE path in the repository). Content hash stored. Approvals record user id and time |
| Logging | Ids, statuses, counts, timings and cost only; never inputs, clause text or descriptions (assert as chat does) |
| Cost | Daily per-user and server-wide caps, one active run per draft, output ceilings, no automatic re-ask on timeouts |
| Retention and deletion | Drafts, versions, runs, exports and snapshot contracts deleted with the draft and the account (requires account deletion; see the roadmap) |

## 11. DOCX and PDF export

- **DOCX (MVP):**
  - Generated from the clause tree with **python-docx**, already a backend dependency (VERIFIED
    `extraction.py:14`), so nothing new is added.
  - Arabic needs right-to-left paragraph (`w:bidi`) and run (`w:rtl`) properties, set through
    python-docx's XML access, and an Arabic-capable font named in the styles.
  - NOT VERIFIED: the rendering quality in Microsoft Word, LibreOffice and Google Docs must be
    tested with real files before release.
  - Numbering is written as text, computed from the tree, so it matches the app exactly. Word's
    automatic numbering is avoided.
- **PDF (after the MVP), options to decide:**
  1. **LibreOffice headless** converting the DOCX, in its own container or isolated process.
     - For: fidelity with the DOCX, good Arabic shaping (NOT VERIFIED).
     - Against: a large new runtime component, so infrastructure approval is required.
  2. **Chrome/Playwright** printing HTML.
     - For: the benchmark PDFs are produced this way already, and extraction of Chrome PDFs is
       measured (99.2% word accuracy).
     - Against: it needs a browser on the server.
  3. **PyMuPDF's HTML engine.** No new dependency, but `SECURITY.md` records that PDFs from
     MuPDF's HTML engine store Arabic as presentation forms with a wrong lam mapping. A
     re-uploaded export would extract badly. **Not recommended.**
- **Round trip:** an exported file uploaded again must analyse to the same facts. This is a test
  case: export → upload → extraction → analysis.

## 12. Failure handling

| Failure | Behaviour |
| --- | --- |
| Provider error or timeout in a run | Run `failed` with a safe message; the previous version stays current; no automatic retry of timeouts (avoids double billing) |
| Invalid structured output | One retry (as analysis does), then failed |
| Invented values or other blocking check failures | The version is created and shown with blocking issues; approval and export blocked until fixed or explicitly overridden |
| Partial generation (some articles failed) | Version marked incomplete with the failed articles listed; "regenerate these articles" creates a new version |
| Worker crash | Stale-run sweep (existing pattern in `worker.py:32-34`) |
| Concurrent edits | `base_version` check → 409 with the latest version id |
| Provider changed since consent | Refused (`provider_changed`) |
| Daily limits | 429 with a clear code, as analysis and chat do |

## 13. Cost considerations (ESTIMATE)

At gpt-5-mini list prices (`ai/pricing.py`, not re-checked today), assuming a 6–8 page service
agreement:

| Step | Calls | Estimate |
| --- | --- | --- |
| Intake + questions + outline | 3 | ≈ $0.01 |
| Clause generation, about 15–20 articles batched in 4–6 calls | 4–6 | ≈ $0.05–0.10 |
| Analysis of the draft (existing engine, about 7 pages) | 7 | ≈ $0.06–0.08 |
| **Per draft** | | **≈ $0.12–0.20**, plus ≈ $0.005 per rewrite |

Measure these in the evaluation before setting limits. Caching the template and inputs as a shared
prefix across article calls follows the same lesson as AR-05.

## 14. Testing strategy

- **Unit tests (free):**
  - clause-tree rendering;
  - numbering and reference resolution;
  - every deterministic check, with positive and negative cases, Arabic and English;
  - provenance rules;
  - DOCX writer (open the produced file with python-docx and compare the text).
- **Security tests:**
  - isolation across users and drafts;
  - CSRF;
  - consent and provider pinning;
  - log content;
  - export headers;
  - immutable versions (no update path);
  - template checksum mismatch refused.
- **Evaluation (paid, budgeted in AI_EVALUATION_PLAN.md):** 30 scenarios with incomplete,
  contradictory and adversarial intake. Metrics:
  - invented values: target 0;
  - placeholder discipline: 100%;
  - checks passed after generation;
  - analysis of the draft finds the seeded risk of a one-sided perspective;
  - bilingual discrepancies detected;
  - round-trip export → upload → analysis.
- **Human review:** a qualified lawyer reviews the MVP templates and a sample of generated drafts
  before any public release.

## 15. Open architectural decisions (need approval)

1. Draft entity + contract snapshot (proposed), or a generic versioned document now.
2. Job table: a separate `draft_runs` table (proposed, mirrors `analysis_runs`), or a generic
   `ai_jobs` table shared with analysis.
3. Templates in the repository (proposed for the MVP), or in the database with an admin UI.
4. MVP types: NDA, service and consulting (proposed). Confirm that employment is excluded until
   legal knowledge exists.
5. PDF export engine: LibreOffice, Chrome, or DOCX only for the MVP (proposed: DOCX only).
6. Who the qualified reviewer for templates and legal knowledge is, and the review cadence.
7. Whether bilingual drafting is in the MVP or the first increment after it.
8. Model per drafting step, decided by the evaluation, not assumed.
