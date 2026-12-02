"""Builds FINAL_ARABIC_MODEL_EVALUATION.json from stored benchmark runs (no model calls).

    PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/final_report.py

Scores every run with scorer v1 (before the manual review) and v2 (after it), and adds what
score.py doesn't report: broad-review coverage with and without the payment fact, renewal in broad
reviews, cost without prompt-cache discounts (runs share cached prefixes, so billed cost depends on
run order), leaked citation markup, and failed answers split into API errors and model errors.
"""

import json
import re
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import score
from app.services.ai.pricing import DEFAULT_PRICES

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "FINAL_ARABIC_MODEL_EVALUATION.json"

# name: (model, effort, strategy, analysis, case set, purpose)
RUNS = {
    "final-luna-low-A": ("gpt-6-luna", "low", "A", True, "main", "A: production model and retrieval"),
    "final-luna-low-A-r2": ("gpt-6-luna", "low", "A", True, "main", "A, second repeat (noise)"),
    "final-luna-low-A-noanalysis": ("gpt-6-luna", "low", "A", False, "main", "B: no prior analysis"),
    "final-luna-low-A-noanalysis-r2": ("gpt-6-luna", "low", "A", False, "main", "B, second repeat (noise)"),
    "final-luna-low-A0-noanalysis": ("gpt-6-luna", "low", "A0", False, "main", "C: previous retrieval, no analysis"),
    "final-gpt54mini-low-A": ("gpt-5.4-mini", "low", "A", True, "main", "D: alternative model"),
    "final-gpt54nano-low-A": ("gpt-5.4-nano", "low", "A", True, "main", "D: alternative model"),
    "final-gpt5mini-low-A": ("gpt-5-mini", "low", "A", True, "main", "D: alternative model"),
    "final-luna-medium-A": ("gpt-6-luna", "medium", "A", True, "main", "E: medium reasoning"),
    "final-gpt54mini-medium-A": ("gpt-5.4-mini", "medium", "A", True, "main", "E: medium reasoning"),
    "final-luna-low-A-holdout": ("gpt-6-luna", "low", "A", False, "holdout", "F: held-out wording (holdout analyses failed, so none used)"),
    # Phase 7: review-coverage prompt (prompting.py), same configuration as the baselines above.
    "final-luna-low-A-prompt2": ("gpt-6-luna", "low", "A", True, "main", "review-coverage prompt"),
    "final-luna-low-A-prompt2-r2": ("gpt-6-luna", "low", "A", True, "main (reviews only)", "review-coverage prompt, second repeat of reviews"),
    "final-luna-low-A-noanalysis-prompt2": ("gpt-6-luna", "low", "A", False, "main", "review-coverage prompt, no analysis"),
    "final-luna-low-A-noanalysis-prompt2-r2": ("gpt-6-luna", "low", "A", False, "main (reviews only)", "review-coverage prompt, no analysis, second repeat of reviews"),
    "final-luna-low-A-prompt2-holdout": ("gpt-6-luna", "low", "A", False, "holdout", "review-coverage prompt, held-out wording"),
}
_MARKUP = re.compile(r"cite\s*turn|turn\d+(file|search)|【\d+:\d+†|†")
_API_ERROR = re.compile(r"rate limit|quota|unavailable|timed out|connection", re.I)


def pct(values) -> dict:
    values = list(values)
    return {"pct": round(100 * sum(values) / len(values), 1), "n": sum(values), "of": len(values)} if values else None


def run_report(name: str, contracts: dict, manifest: dict) -> dict:
    model, effort, strategy, analysis, case_set, purpose = RUNS[name]
    records = [json.loads(line) for line in (HERE / "results" / f"{name}.jsonl").read_text().splitlines()]
    out = {"model": model, "effort": effort, "strategy": strategy, "analysis_available": analysis, "case_set": case_set,
           "purpose": purpose, "started": manifest.get(name, {}).get("start"), "ended": manifest.get(name, {}).get("end")}
    for version in ("v1", "v2"):
        score.VERSION["scorer"] = version
        scored = [score.score_record(r, contracts[r["contract"]]) for r in records]
        out[f"summary_{version}"] = score.summarize(scored)
    # Everything below uses scorer v2.
    breakdowns = {
        "category": lambda s, f: f["category"], "length": lambda s, f: s["length"], "position": lambda s, f: f["position"],
        "style": lambda s, f: s["style"], "digits": lambda s, f: s["digits"], "dialect": lambda s, f: s["dialect"],
        "case_type": lambda s, f: s["type"], "severity": lambda s, f: f["severity"], "hard": lambda s, f: f["hard"] or "-",
    }
    out["by"] = {k: score.breakdown(scored, fn) for k, fn in breakdowns.items()}
    out["by_category_in_broad_reviews"] = score.breakdown([s for s in scored if s["type"] == "review"], lambda s, f: f["category"])
    broad = [f for s in scored if s["type"] == "review" for f in s["facts"]]
    out["broad_review"] = {
        "coverage": pct(f["meaning"] for f in broad),
        "coverage_excluding_payment_fact": pct(f["meaning"] for f in broad if f["fact"] != "payment"),
        "critical_coverage_excluding_payment_fact": pct(f["meaning"] for f in broad if f["fact"] != "payment" and f["severity"] == "critical"),
        "renewal_facts_stated": pct(f["meaning"] for f in broad if f["category"] == "renewal"),
        "reviews_missing_a_renewal_fact": sorted(s["case"] for s in scored if s["type"] == "review" and any(f["category"] == "renewal" and not f["meaning"] for f in s["facts"])),
    }
    usage = [r["usage"] for r in records if r["status"] == "completed" and r["usage"].get("input_tokens") is not None]
    price = DEFAULT_PRICES.get(model)
    uncached = [(u["input_tokens"] * float(price.input) + u["output_tokens"] * float(price.output)) / 1e6 for u in usage] if price else []
    out["cost"] = {
        "billed_total_usd": round(sum(float(u["cost_usd"] or 0) for u in usage), 4),
        "billed_per_answer_usd": round(mean(float(u["cost_usd"] or 0) for u in usage), 5) if usage else None,
        "uncached_per_answer_usd": round(mean(uncached), 5) if uncached else None,
        "uncached_per_broad_review_usd": round(mean(c for c, r in zip(uncached, [r for r in records if r["status"] == "completed" and r["usage"].get("input_tokens") is not None]) if r["route"] == "review"), 5) if uncached else None,
        "cached_input_share": round(sum(u["cached_input_tokens"] or 0 for u in usage) / max(1, sum(u["input_tokens"] for u in usage)), 2),
    }
    reviews = [r["usage"]["duration_ms"] for r in records if r["route"] == "review" and r["usage"].get("duration_ms")]
    out["latency_s"] = {"broad_and_focused_review_median": round(median(reviews) / 1000, 1) if reviews else None,
                        "review_p90": round(sorted(reviews)[int(len(reviews) * 0.9) - 1] / 1000, 1) if reviews else None}
    out["citation_markup_leaked_into_answer"] = pct(bool(_MARKUP.search(r["answer"] or "")) for r in records if r["status"] == "completed")
    failed = [r for r in records if r["status"] != "completed"]
    out["failed_answers"] = {
        "api_or_infrastructure": [{"case": r["case"], "error": r["error"]} for r in failed if _API_ERROR.search(r["error"] or "")],
        "model": [{"case": r["case"], "error": r["error"]} for r in failed if not _API_ERROR.search(r["error"] or "")],
    }
    out["critical_failures_v2"] = [{"case": s["case"], "failures": s["critical_failures"],
                                    "missed": [{"fact": f["fact"], "missing": f["missing"], "in_context": f["in_context"]} for f in s["facts"] if not f["meaning"]]}
                                   for s in scored if s["critical_failures"]]
    return out


def main() -> None:
    contracts = {p.stem: json.loads(p.read_text()) for p in (HERE / "fixtures" / "contracts").glob("*.json")}
    manifest: dict = defaultdict(dict)
    log = HERE / "results" / "manifest.txt"
    if log.exists():
        for line in log.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[1] in ("start", "end"):
                manifest[parts[0]][parts[1]] = parts[2]
    report = {
        "date": "2026-11-30", "synthetic_data_only": True,
        "scorer": "v2 is used for conclusions; v1 is the scorer before the manual review (see score.py)",
        "runs": {name: run_report(name, contracts, manifest) for name in RUNS if (HERE / "results" / f"{name}.jsonl").exists()},
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    for name, r in report["runs"].items():
        s1, s2 = r["summary_v1"], r["summary_v2"]
        print(f"{name:<32} recall {s2['fact_recall']:<15} (v1 {s1['fact_recall']}) critical {s2['critical_recall']:<15} "
              f"broad review {r['broad_review']['coverage']['pct']}% excl. payment {r['broad_review']['coverage_excluding_payment_fact']['pct']}% "
              f"uncached/answer ${r['cost']['uncached_per_answer_usd']} markup {r['citation_markup_leaked_into_answer']['n']}")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
