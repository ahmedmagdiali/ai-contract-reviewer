"""Free regression scoring of the stored analyses against the benchmark ground truth (no model calls).

    PYTHONPATH=backend:scripts/chat-eval/arabic_long backend/.venv/bin/python \
        scripts/chat-eval/arabic_long/analysis_score.py [--reground] [--json report.json] [--examples N] [--no-gates]

Inputs (all committed, synthetic): `fixtures/analysis/*.json` (gpt-5-mini analyses of the 24 main
contracts, with the server's grounding annotations as stored at the time), `fixtures/contracts/*.json`
(the generator's ground truth), and `fixtures/analysis_pages.json.gz`: the page text those analyses
were grounded against (extraction of `fixtures/pdf` with the RTL code of commit fa1e9dd).

What is measured, and what is not:
- Fact recall: a ground-truth fact is *item-stated* when a single analysis item's text holds all its
  required elements (scorer v2 `meaning`), *any-stated* when they occur within two adjacent sentences
  anywhere in the analysis. Lenient for any-stated; regex-based for both.
- Clause-cited coverage: some quote the server found in the document overlaps the fact's clause
  (≥ 60% character trigrams). It says the clause was quoted, NOT that any claim built on it is correct.
- Quote existence: quotes found in the document / quotes. Existence and page only, never meaning.
- Numeric warnings: items whose numbers were not found in the document (`unverified_fields`) or not in
  their own quote (`not_in_quote_fields`), and deterministic contradictions (`review_flags`): claim vs
  quote, and a missing clause whose type the clauses module found (`missing_clause_found`).
- Missing-clause accuracy: for the two clause types whose presence the generator records (force
  majeure, liability cap).
- NOT measured: claim entailment (whether a quote supports the claim attached to it), fact precision
  (wrong or extra claims), risk-level and advice quality. They are reported as null.

`--reground` strips the stored annotations from a copy of each output and runs the CURRENT
`ground_output` against the frozen analysis-time page text (re-grounding with unchanged code
reproduces every stored annotation). That tests changes to deterministic verification only: it replays old model outputs, so it says nothing
about how a changed prompt or model would behave. Stored page numbers are the ones the server kept
after grounding (the model's original claim is not stored), so page attribution can't be re-tested.
`--current-extraction` grounds against today's extraction of `fixtures/pdf` instead. Quotes were
copied from the old extraction, so extraction changes show up as quotes no longer found; this is
reported, never gated. Fixture files are never written.

Exit code 1 when a regression gate fails (disable with --no-gates).
"""

import argparse
import copy
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import score

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
ANNOTATIONS = ("source_verified", "unverified_fields", "not_in_quote_fields", "review_flags", "found_pages")
# Gates: a little below the measured baseline (2 Dec 2026), so a real regression fails and noise doesn't.
GATES = {
    "any_stated": 0.98,
    "critical_any_stated": 0.98,
    "clause_cited": 0.99,
    "quote_existence": 0.97,
    "missing_clause_false_claims": 0,
}
# Re-grounding may lower quote existence by at most this much vs the stored annotations, unless the
# quotes it rejects are reviewed and found invalid (see the Phase 5A report).
MAX_REGROUND_DROP = 0.005


def _items(node, module, out, path=""):
    if isinstance(node, dict):
        if "source_text" in node or "why_it_matters" in node:
            out.append((module, path, node))
        for key, value in node.items():
            _items(value, module, out, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _items(value, module, out, f"{path}/{index}")


def _text(node) -> str:
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        return "\n".join(_text(v) for k, v in node.items() if k != "source_text" and k not in ANNOTATIONS)
    if isinstance(node, list):
        return "\n".join(_text(v) for v in node)
    return ""


def _strip(node):
    if isinstance(node, dict):
        return {k: _strip(v) for k, v in node.items() if k not in ANNOTATIONS}
    if isinstance(node, list):
        return [_strip(v) for v in node]
    return node


def _frozen_pages() -> dict[str, dict[int, str]]:
    with gzip.open(FIXTURES / "analysis_pages.json.gz", "rt", encoding="utf-8") as file:
        data = json.load(file)["pages"]
    return {cid: {int(n): text for n, text in pages.items()} for cid, pages in data.items()}


def _extracted_pages(contract_id: str) -> dict[int, str]:
    from app.services.document_processing.extraction import PdfTextExtractor

    result = PdfTextExtractor(max_pages=500).extract(FIXTURES / "pdf" / f"{contract_id}.pdf")
    return {page.page_number: page.text for page in result.pages}


def load(reground: bool, current_extraction: bool = False):
    from app.services.contract_analysis.consistency import missing_clause_flags
    from app.services.contract_analysis.grounding import ground_output

    frozen = _frozen_pages() if reground and not current_extraction else {}
    runs = []
    for path in sorted((FIXTURES / "analysis").glob("*.json")):
        stored = json.loads(path.read_text())
        if stored["status"] != "completed":
            continue
        contract = json.loads((FIXTURES / "contracts" / path.name).read_text())
        outputs = {m: r["output"] for m, r in stored["results"].items() if r.get("status") == "completed" and r.get("output")}
        regrounded = None
        if reground:
            pages = _extracted_pages(path.stem) if current_extraction else frozen[path.stem]
            regrounded = {m: ground_output(_strip(copy.deepcopy(o)), pages, has_native_pages=True) for m, o in outputs.items()}
            missing_clause_flags(regrounded)  # cross-module, as the engine runs it after all modules
        runs.append({"id": path.stem, "contract": contract, "stored": outputs, "regrounded": regrounded})
    return runs


def _pct(n: int, d: int):
    return None if d == 0 else round(n / d, 4)


def measure(runs, which: str) -> dict:
    per_category = defaultdict(Counter)
    per_severity = defaultdict(Counter)
    quotes = defaultdict(Counter)
    numeric = Counter()
    flags = Counter()
    missing = {"force_majeure": Counter(), "liability_cap": Counter()}
    misses = []
    for run in runs:
        outputs = run[which]
        items = []
        for module, output in outputs.items():
            _items(output, module, items)
        whole = "\n".join(_text(o) for o in outputs.values())
        cited = [n for _, _, n in items if n.get("source_text")]
        for module, _, node in items:
            if node.get("source_text"):
                quotes[module]["quoted"] += 1
                quotes[module]["found"] += bool(node.get("source_verified"))
            if "unverified_fields" in node:
                numeric["items_checked"] += 1
                numeric["not_in_document"] += bool(node["unverified_fields"])
                for field in node["unverified_fields"]:
                    numeric[f"not_in_document:{field}"] += 1
            if node.get("not_in_quote_fields"):
                numeric["not_in_quote"] += 1
                for field in node["not_in_quote_fields"]:
                    numeric[f"not_in_quote:{field}"] += 1
            for flag in node.get("review_flags") or []:
                flags[flag] += 1
        for root in outputs.values():  # root-level numeric checks (e.g. dates.notice_period)
            if isinstance(root, dict) and "unverified_fields" in root:
                numeric["roots_checked"] += 1
                numeric["roots_not_in_document"] += bool(root["unverified_fields"])
                for field in root["unverified_fields"]:
                    numeric[f"root_not_in_document:{field}"] += 1
        for fact in run["contract"]["facts"]:
            item_hit = any(score.meaning(fact, _text(n))[0] for _, _, n in items)
            any_hit = item_hit or score.meaning(fact, whole)[0]
            clause = score.supporting_citation(fact, cited)[0]
            for bucket in (per_category[fact["category"]], per_severity[fact["severity"]], per_category["ALL"]):
                bucket["facts"] += 1
                bucket["item_stated"] += item_hit
                bucket["any_stated"] += any_hit
                bucket["clause_cited"] += clause
            if not any_hit:
                misses.append({"contract": run["id"], "fact": fact["id"], "severity": fact["severity"], "meaning": fact["meaning"]})
        spec = run["contract"]["spec"]
        names = [m.get("clause", "") for m in (outputs.get("missing_clauses") or {}).get("missing", [])]
        for key, pattern, present in (
            ("force_majeure", r"قاهر|force majeure", spec["force_majeure"]),
            ("liability_cap", r"limitation of liability|حد\S* (ال)?مسؤولي|سقف", spec["liability_cap"]),
        ):
            claimed = any(re.search(pattern, name, re.I) for name in names)
            outcome = ("correct_missing" if not present else "false_missing") if claimed else ("not_reported" if not present else "correct_present")
            missing[key][outcome] += 1

    def rates(counter):
        return {
            "facts": counter["facts"],
            "item_stated": _pct(counter["item_stated"], counter["facts"]),
            "any_stated": _pct(counter["any_stated"], counter["facts"]),
            "clause_cited": _pct(counter["clause_cited"], counter["facts"]),
        }

    found = sum(c["found"] for c in quotes.values())
    quoted = sum(c["quoted"] for c in quotes.values())
    return {
        "contracts": len(runs),
        "fact_recall": {k: rates(v) for k, v in sorted(per_category.items())},
        "by_severity": {k: rates(v) for k, v in sorted(per_severity.items())},
        "quote_existence": {
            "found": found, "quoted": quoted, "rate": _pct(found, quoted),
            "by_module": {m: {"found": c["found"], "quoted": c["quoted"]} for m, c in sorted(quotes.items())},
        },
        "numeric_warnings": dict(sorted(numeric.items())),
        "review_flags": dict(flags),
        "missing_clause_accuracy": {k: dict(v) for k, v in missing.items()},
        "not_measured": {
            "claim_entailment": None,
            "fact_precision": None,
            "reason": "Deterministic replay can't judge whether a quote supports a claim or whether extra claims are wrong; see docs/AI_EVALUATION_PLAN.md.",
        },
        "facts_not_stated": misses,
    }


def compare(runs) -> dict:
    """Item-level differences between stored and re-grounded annotations."""
    changes = Counter()
    examples = defaultdict(list)
    for run in runs:
        for module in run["stored"]:
            before, after = [], []
            _items(run["stored"][module], module, before)
            _items(run["regrounded"][module], module, after)
            for (_, path, old), (_, _, new) in zip(before, after):
                where = {"contract": run["id"], "module": module, "path": path, "quote": (new.get("source_text") or "")[:160]}
                if bool(old.get("source_verified")) != bool(new.get("source_verified")) and new.get("source_text"):
                    key = "quote_now_found" if new.get("source_verified") else "quote_no_longer_found"
                    changes[key] += 1
                    examples[key].append(where)
                for field in set(new.get("unverified_fields") or []) - set(old.get("unverified_fields") or []):
                    changes[f"new_not_in_document:{field}"] += 1
                    examples[f"new_not_in_document:{field}"].append({**where, "value": new.get(field)})
                for field in new.get("not_in_quote_fields") or []:
                    changes[f"new_not_in_quote:{field}"] += 1
                    examples[f"new_not_in_quote:{field}"].append({**where, "value": new.get(field)})
                for flag in new.get("review_flags") or []:
                    changes[f"new_review_flag:{flag}"] += 1
                    examples[f"new_review_flag:{flag}"].append({**where, "title": new.get("title"), "description": new.get("description")})
        for module, root in run["regrounded"].items():
            old_root = run["stored"][module]
            for field in set(root.get("unverified_fields") or []) - set(old_root.get("unverified_fields") or []):
                changes[f"new_root_not_in_document:{field}"] += 1
                examples[f"new_root_not_in_document:{field}"].append({"contract": run["id"], "module": module, "value": root.get(field)})
    return {"changes": dict(sorted(changes.items())), "examples": dict(examples)}


def gates(report: dict) -> list[str]:
    current = report["regrounded"] or report["stored"]
    failed = []
    for name, value in (
        ("any_stated", current["fact_recall"]["ALL"]["any_stated"]),
        ("critical_any_stated", current["by_severity"]["critical"]["any_stated"]),
        ("clause_cited", current["fact_recall"]["ALL"]["clause_cited"]),
        ("quote_existence", current["quote_existence"]["rate"]),
    ):
        if value is None or value < GATES[name]:
            failed.append(f"{name} {value} < {GATES[name]}")
    false_missing = sum(v.get("false_missing", 0) for v in current["missing_clause_accuracy"].values())
    if false_missing > GATES["missing_clause_false_claims"]:
        failed.append(f"missing_clause_false_claims {false_missing} > 0")
    if report["regrounded"] and report["extraction"] == "analysis-time snapshot":
        drop = report["stored"]["quote_existence"]["rate"] - report["regrounded"]["quote_existence"]["rate"]
        if drop > MAX_REGROUND_DROP:
            failed.append(f"quote_existence dropped by {drop:.4f} after re-grounding (> {MAX_REGROUND_DROP})")
    return failed


def summary(report: dict, examples: int) -> str:
    lines = []
    for label in ("stored", "regrounded"):
        data = report[label]
        if not data:
            continue
        q = data["quote_existence"]
        lines.append(f"== {label} annotations ({data['contracts']} contracts)")
        lines.append(f"{'category':16} facts  item-stated  any-stated  clause-cited")
        for category, r in data["fact_recall"].items():
            lines.append(f"{category:16} {r['facts']:5}  {r['item_stated']:11.1%}  {r['any_stated']:10.1%}  {r['clause_cited']:12.1%}")
        for severity, r in data["by_severity"].items():
            lines.append(f"severity {severity:7} {r['facts']:5}  {r['item_stated']:11.1%}  {r['any_stated']:10.1%}  {r['clause_cited']:12.1%}")
        lines.append(f"quote existence (found in document, meaning NOT checked): {q['found']}/{q['quoted']} = {q['rate']:.2%}")
        lines.append("numeric warnings: " + json.dumps(data["numeric_warnings"]))
        lines.append("review flags: " + json.dumps(data["review_flags"]))
        lines.append("missing-clause accuracy: " + json.dumps(data["missing_clause_accuracy"]))
        lines.append(f"facts not stated anywhere: {len(data['facts_not_stated'])}")
    if report.get("comparison"):
        lines.append("== changes from re-grounding")
        for key, count in report["comparison"]["changes"].items():
            lines.append(f"  {key}: {count}")
            for example in report["comparison"]["examples"].get(key, [])[:examples]:
                lines.append(f"      {json.dumps(example, ensure_ascii=False)[:400]}")
    lines.append("gates: " + ("PASS" if not report["gates_failed"] else "FAIL " + "; ".join(report["gates_failed"])))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--reground", action="store_true", help="re-run current grounding on copies of the stored outputs")
    parser.add_argument("--current-extraction", action="store_true", help="with --reground: today's extraction of the PDFs (report only)")
    parser.add_argument("--json", type=Path, help="write the machine-readable report here")
    parser.add_argument("--examples", type=int, default=3, help="examples to print per re-grounding change")
    parser.add_argument("--no-gates", action="store_true", help="always exit 0")
    args = parser.parse_args()

    runs = load(args.reground, args.current_extraction)
    report = {
        "scorer": score.VERSION["scorer"],
        "extraction": "current extraction of fixtures/pdf" if args.current_extraction else "analysis-time snapshot",
        "inputs": "fixtures/analysis (gpt-5-mini, stored), fixtures/contracts (ground truth)",
        "stored": measure(runs, "stored"),
        "regrounded": measure(runs, "regrounded") if args.reground else None,
        "comparison": compare(runs) if args.reground else None,
    }
    report["gates"] = GATES
    report["gates_failed"] = gates(report)
    print(summary(report, args.examples))
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    if report["gates_failed"] and not args.no_gates:
        sys.exit(1)


if __name__ == "__main__":
    main()
