// Regression checks for evidence wording (P5-01). Node's built-in test runner strips the TypeScript
// types of the imported modules, so no test dependency is needed: `npm test`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { ar } from "../src/lib/i18n/dictionaries/ar.ts";
import { en } from "../src/lib/i18n/dictionaries/en.ts";
import { PROVIDER_CHANGED_ERROR, needsReview, pageList, quoteState } from "../src/lib/evidence.ts";

const found = { source_text: "The Supplier shall deliver", page_number: 2, source_verified: true };

test("a found quote with no warnings needs no review", () => {
  assert.equal(quoteState(found), "found");
  assert.equal(needsReview(found), false);
});

test("missing, unfound or questioned evidence needs review", () => {
  assert.equal(quoteState({ ...found, source_text: null }), "no_quote");
  assert.equal(quoteState({ ...found, source_verified: false }), "not_found");
  for (const source of [
    { ...found, source_text: null },
    { ...found, source_verified: false },
    { ...found, unverified_fields: ["amount"] },
    { ...found, not_in_quote_fields: ["description"] },
    { ...found, review_flags: ["unlimited_claim_capped_quote"] },
  ]) {
    assert.equal(needsReview(source), true, JSON.stringify(source));
  }
  assert.equal(needsReview({ ...found, unverified_fields: [], not_in_quote_fields: [], review_flags: [] }), false);
});

test("the required labels exist in both languages", () => {
  assert.match(en.analysis.quoteFound, /^Quote found on page \{page\}$/);
  assert.match(ar.analysis.quoteFound, /^الاقتباس موجود في الصفحة \{page\}$/);
  assert.equal(en.analysis.interpretation, "AI interpretation");
  assert.equal(ar.analysis.interpretation, "تفسير الذكاء الاصطناعي");
  assert.equal(en.analysis.needsReview, "Needs review");
  assert.equal(ar.analysis.needsReview, "يحتاج إلى مراجعة");
  for (const dictionary of [en, ar]) {
    assert.ok(dictionary.analysis.reviewFlags.unlimited_claim_capped_quote);
    for (const field of ["title", "description", "obligation", "summary", "term_length", "notice_period", "renewal_terms"]) {
      assert.ok(dictionary.analysis.fieldNames[field], field);
    }
  }
});

test("quote and answer labels never claim the content is verified or supported", () => {
  const labels = (d) => [
    d.analysis.quoteFound, d.analysis.quoteFoundNoPage, d.chat.evidence.supported, d.chat.evidence.unsupported, d.chat.generating,
  ];
  for (const text of labels(en)) assert.doesNotMatch(text, /verif|support|confirm|correct/i, text);
  for (const text of labels(ar)) assert.doesNotMatch(text, /موثق|موثّق|مدعوم|مؤكد|صحيح|التحقق/, text);
});

test("the explanation of a found quote says the interpretation is not confirmed", () => {
  assert.match(en.analysis.quoteMeaning, /doesn't confirm the AI's interpretation/);
  assert.match(ar.analysis.quoteMeaning, /لا تعني أن تفسير الذكاء الاصطناعي له صحيح/);
});

test("both dictionaries have the same keys", () => {
  const keys = (value, prefix = "") =>
    typeof value === "object" && value !== null
      ? Object.entries(value).flatMap(([key, child]) => keys(child, `${prefix}${key}.`))
      : [prefix.slice(0, -1)];
  assert.deepEqual(keys(ar).sort(), keys(en).sort());
});

test("the provider-changed message matches the backend constant it localises", () => {
  const engine = readFileSync(new URL("../../backend/app/services/contract_analysis/engine.py", import.meta.url), "utf8");
  const backend = [...engine.matchAll(/PROVIDER_CHANGED_ERROR = \(\s*((?:"[^"]*"\s*)+)\)/g)][0][1];
  assert.equal(backend.match(/"([^"]*)"/g).map((part) => part.slice(1, -1)).join(""), PROVIDER_CHANGED_ERROR);
});

test("page lists use the locale's comma", () => {
  assert.equal(pageList([2, 7], "en"), "2, 7");
  assert.equal(pageList([2, 7], "ar"), "2، 7");
});
