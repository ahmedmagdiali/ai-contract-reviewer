"""Retrieval-only comparison of context strategies on the long-Arabic benchmark (NO model calls).

    PYTHONPATH=backend:scripts/chat-eval/arabic_long backend/.venv/bin/python scripts/chat-eval/arabic_long/rag_eval.py

For every case it builds the context each strategy would send (same routing, analysis lookup and
query as production `prepare_message` for a first message) and checks, character by character,
whether each needed ground-truth clause (and the clauses it depends on) is entirely in that context.
Writes scripts/chat-eval/RAG_CONTEXT_OPTIMIZATION_RESULTS.json.

Strategies:
  A        production page selection (`select_pages`, 60,000-character budget), unchanged
  A@N      the same with an N-character budget (control: fewer pages, no paragraph logic)
  B        paragraph level: legal units (`segments.py`) from the whole contract
  C        hybrid: A's pages, keeping only relevant units (plus continuations and references)
  C+       C, then relevant units from pages A didn't select, up to the same budget
Contracts within the budget are always sent whole by every strategy (as production does).
"""

import json
import math
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import rag_data
from app.models.contract import ContractPage
from app.services.contract_chat import context as ctx
from app.services.contract_chat.routing import route
from app.services.contract_chat import paragraphs
from app.services.contract_chat.segments import Segment, references, segment_pages

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "RAG_CONTEXT_OPTIMIZATION_RESULTS.json"
BUDGET = 60_000  # production chat_context_max_chars
SEPARATOR = len("\n…\n")  # between non-adjacent excerpts of one page
# Questions whose answer depends on the whole document: conflicts, existence ("is there a clause…").
_GLOBAL = re.compile(r"تعارض|تناقض|اختلاف|متسق|يتعارض|هل (يوجد|يوجد في|في|فيه|يتضمن|ينص)|conflict|inconsisten|is there|does the contract", re.I)
# Words that point back at the previous unit ("the late fee referred to above").
_BACK_REFERENCE = re.compile(r"المشار إليه|المشار اليه|المذكور|المذكورة|أعلاه|اعلاه|السابقة|السابق ذكره")


def tokens_per_char() -> tuple[float, str]:
    """Calibrated on the earlier paid benchmark (stored usage), so no tokenizer or API call is needed."""
    path = HERE / "results" / "final-luna-low-A.jsonl"
    if not path.exists():
        return 0.29, "default (results file missing)"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    pts = [(r["context"]["chars"], r["usage"]["input_tokens"]) for r in rows if r.get("context") and r["usage"].get("input_tokens")]
    mx, my = statistics.mean(x for x, _ in pts), statistics.mean(y for _, y in pts)
    slope = sum((x - mx) * (y - my) for x, y in pts) / sum((x - mx) ** 2 for x, _ in pts)
    return slope, f"least squares on {len(pts)} answers: input_tokens = {slope:.4f} × context chars + {my - slope * mx:.0f}"


class Units:
    """Segments of one contract, with the same Arabic-aware scoring as production page selection."""

    def __init__(self, pages: list) -> None:
        self.segments = segment_pages(pages)
        self.by_page = defaultdict(list)
        for s in self.segments:
            self.by_page[s.page_number].append(s)
        self.by_number = defaultdict(list)
        for s in self.segments:
            if s.number is not None and not s.continues:
                self.by_number[s.number].append(s)
        self.terms = {s.key: Counter(ctx._terms(s.text)) for s in self.segments}
        self.df = Counter(t for c in self.terms.values() for t in c)
        self.n = len(self.segments)
        self.last_page = max(self.by_page)

    def score(self, s: Segment, weights: dict[str, float]) -> float:
        c = self.terms[s.key]
        return sum(w * (1 + math.log(c[t])) * math.log(1 + self.n / self.df[t]) for t, w in weights.items() if c[t])

    def signal(self, s: Segment, concept: str) -> int:
        c = self.terms[s.key]
        return sum(c[t] for t in ctx._CONCEPTS[concept])

    def expand(self, s: Segment) -> list[Segment]:
        """What must travel with a unit: the start of a clause continued from the previous page, the
        continuation on the next page, the unit a back-reference points to, and referenced articles."""
        out = []
        page = self.by_page[s.page_number]
        if s.continues and s.page_number - 1 in self.by_page:
            out.append(self.by_page[s.page_number - 1][-1])
        if s is page[-1] and s.page_number + 1 in self.by_page and self.by_page[s.page_number + 1][0].continues:
            out.append(self.by_page[s.page_number + 1][0])
        body = s.text.split("\n", 1)[-1] if s.number is not None else s.text
        if _BACK_REFERENCE.search(body) or (s.number is None and not s.continues and body.lstrip().startswith("و")):
            previous = page[s.index - 1] if s.index > 0 else (self.by_page[s.page_number - 1][-1] if s.page_number - 1 in self.by_page else None)
            if previous is not None:
                out.append(previous)
        own = {s.number}
        for number in references(body) - own:
            out.extend(self.by_number.get(number, []))
        return out


FIXED_CONCEPTS = {c: words | {t for w in ctx._CONCEPT_WORDS[c].split() for t in ctx._terms("ال" + w)} for c, words in ctx._CONCEPTS.items()}


class concept_fix:
    """Concept vocabulary with the definite-article stem of each word too ("الفواتير" stems to فواتير,
    bare "فواتير" to واتير; production only had the latter). Only adds terms."""

    def __enter__(self):
        self.saved, ctx._CONCEPTS = ctx._CONCEPTS, FIXED_CONCEPTS

    def __exit__(self, *exc):
        ctx._CONCEPTS = self.saved


def strategy_paragraph_safe(pages, units, query, priority, cover_all, budget):
    """B with two fallbacks to production page selection: questions about the whole document
    (conflicts, "is there…"), and questions that match no legal concept (nothing to gate on)."""
    with concept_fix():
        _, concepts, _, _ = query_plan(query, cover_all, units)
    if not cover_all and (_GLOBAL.search(query) or not concepts):
        return strategy_pages(pages, query, priority, cover_all, BUDGET)[0]  # exactly production
    with concept_fix():
        return strategy_paragraph(pages, units, query, priority, cover_all, budget)


def query_plan(query: str, cover_all: bool, units: Units):
    """Production's weights and covered concepts (context.select_pages), plus the distinctive query terms."""
    query_terms = ctx._terms(query)
    concepts = {c for c, words in ctx._CONCEPTS.items() if words.intersection(query_terms)}
    weights = dict.fromkeys(query_terms, 1.0)
    for c in concepts:
        for t in ctx._CONCEPTS[c]:
            weights.setdefault(t, 0.5)
    if cover_all:
        covered = set(ctx._CONCEPTS)
    elif concepts and ctx._BROAD.search(" ".join(query_terms)):
        covered = concepts.union(*(ctx._RELATED.get(c, ()) for c in concepts))
    else:
        covered = set()
    # A query word in more than 30% of units ("العقد") says nothing about which unit is relevant.
    distinctive = {t for t in query_terms if 0 < units.df[t] <= 0.3 * units.n}
    return weights, concepts | covered, covered, distinctive


def relevant(s: Segment, units: Units, concepts: set[str], distinctive: set[str]) -> bool:
    c = units.terms[s.key]
    return any(c[t] for t in distinctive) or any(units.signal(s, k) for k in concepts)


class Picker:
    """Collects units with their expansions, deduplicated, within a character budget."""

    def __init__(self, units: Units, budget: int) -> None:
        self.units, self.budget, self.chosen, self.used = units, budget, {}, 0

    def take(self, s: Segment, *, force: bool = False) -> bool:
        group = [s] + [e for e in self.units.expand(s) if e.key not in self.chosen and e.key != s.key]
        if s.key in self.chosen:
            group = group[1:]
        size = sum(len(g.text) for g in group)
        if not group or (not force and self.used + size > self.budget):
            return False
        for g in group:
            self.chosen[g.key] = g
        self.used += size
        return True


def as_context(units: Units, chosen: dict[str, Segment]) -> dict[int, list[tuple[int, int]]]:
    spans = defaultdict(list)
    for s in sorted(chosen.values(), key=lambda s: (s.page_number, s.start)):
        if spans[s.page_number] and spans[s.page_number][-1][1] == s.start:
            spans[s.page_number][-1] = (spans[s.page_number][-1][0], s.end)  # adjacent units merge
        else:
            spans[s.page_number].append((s.start, s.end))
    return dict(spans)


def strategy_pages(pages, query, priority, cover_all, budget):
    context = ctx.select_pages([ContractPage(page_number=p.page_number, text=p.text) for p in pages], query, budget,
                               priority_pages=priority, cover_all=cover_all)
    return {p.page_number: [(0, len(p.text))] for p in context.pages}, context


def strategy_paragraph(pages, units, query, priority, cover_all, budget):
    weights, concepts, covered, distinctive = query_plan(query, cover_all, units)
    pick = Picker(units, budget)
    # 1. Relevant units of priority pages (previous answer's citations; analysis pages for reviews).
    for number in priority:
        for s in units.by_page.get(number, []):
            if relevant(s, units, concepts, distinctive):
                pick.take(s)
    # 2. Covered concepts: their three strongest units each, so no clause type is left out.
    for concept in sorted(covered):
        strongest = sorted((s for s in units.segments if units.signal(s, concept)), key=lambda s: (-units.signal(s, concept), s.page_number, s.index))
        for s in strongest[:3]:
            pick.take(s)
    # 3. Every other relevant unit, best match first, while the budget lasts.
    candidates = [s for s in units.segments if relevant(s, units, concepts, distinctive)]
    for s in sorted(candidates, key=lambda s: (-units.score(s, weights), s.page_number, s.index)):
        pick.take(s)
    return as_context(units, pick.chosen)


def strategy_hybrid(pages, units, query, priority, cover_all, budget, fill: bool):
    weights, concepts, covered, distinctive = query_plan(query, cover_all, units)
    selected, _ = strategy_pages(pages, query, priority, cover_all, BUDGET)
    pick = Picker(units, budget)
    for number in sorted(selected):
        for s in units.by_page[number]:
            if relevant(s, units, concepts, distinctive):
                pick.take(s, force=True)  # never drops what production would have sent and found relevant
    if fill:
        rest = [s for s in units.segments if s.page_number not in selected and relevant(s, units, concepts, distinctive)]
        for concept in sorted(covered):
            for s in sorted((s for s in rest if units.signal(s, concept)), key=lambda s: (-units.signal(s, concept), s.page_number))[:3]:
                pick.take(s)
        for s in sorted(rest, key=lambda s: (-units.score(s, weights), s.page_number, s.index)):
            pick.take(s)
    if not pick.chosen:  # nothing relevant: fall back to production's pages
        return selected
    return as_context(units, pick.chosen)


def covered(spans: dict, page: int, start: int, end: int) -> bool:
    inside = sum(max(0, min(end, b) - max(start, a)) for a, b in spans.get(page, []))
    return inside >= 0.99 * (end - start)


def context_chars(spans: dict) -> int:
    return sum(b - a for parts in spans.values() for a, b in parts) + sum(SEPARATOR * (len(parts) - 1) for parts in spans.values())


def contract_position(page: int, total: int) -> str:
    if page == total:
        return "last page"
    third = page / total
    return "first third" if third <= 1 / 3 else "middle third" if third <= 2 / 3 else "last third"


def run(data: dict, configs: dict) -> dict:
    rows = []
    units_cache: dict[str, Units] = {}
    seg_time = {}
    for cid, c in data.items():
        t = time.perf_counter()
        units_cache[cid] = Units(c["pages"])
        seg_time[cid] = (time.perf_counter() - t) * 1000
    for cid, c in data.items():
        pages, units = c["pages"], units_cache[cid]
        total_chars = sum(len(p.text) for p in pages)
        text = {p.page_number: p.text for p in pages}
        for case in c["cases"]:
            message_route = route(case["question"])
            if message_route == "social":
                continue
            query = f"{case['question']}\n"  # first message: no history
            for analysis in ([True, False] if not c["holdout"] else [False]):
                priority = c["analysis_pages"] if analysis and message_route == "review" else []
                for name, fn in configs.items():
                    t = time.perf_counter()
                    if total_chars <= BUDGET:
                        spans = {p.page_number: [(0, len(p.text))] for p in pages}
                    else:
                        spans = fn(pages, units, query, priority, message_route == "review")
                    ms = (time.perf_counter() - t) * 1000
                    # Every excerpt is an exact slice of the stored page, under its own page number.
                    assert all(0 <= a < b <= len(text[p]) for p, parts in spans.items() for a, b in parts)
                    facts = []
                    for fid in case["expect"].get("facts", []):
                        fact = c["facts"][fid]
                        needed = [fact] + [c["facts"][d] for d in fact["depends_on"]]
                        ok = all(covered(spans, f["page"], *c["spans"][f["id"]][:2]) for f in needed)
                        facts.append({"fact": fid, "ok": ok, "category": fact["category"], "severity": fact["severity"],
                                      "position": fact["position"], "contract_position": contract_position(fact["page"], len(pages)),
                                      "depends": bool(fact["depends_on"]), "page": fact["page"], "analysis_page": fact["page"] in c["analysis_pages"]})
                    rows.append({"strategy": name, "case": case["id"], "contract": cid, "type": case["type"], "route": message_route,
                                 "holdout": c["holdout"], "analysis": analysis, "length": c["spec"]["pages"],
                                 "whole_contract": total_chars <= BUDGET, "chars": context_chars(spans),
                                 "pages": len(spans), "excerpts": sum(len(p) for p in spans.values()),
                                 "units": sum(1 for s in units.segments for a, b in spans.get(s.page_number, []) if a <= s.start and s.end <= b),
                                 "ms": round(ms, 2), "facts": facts, "absent": case["expect"].get("absent"),
                                 "spans": {str(k): v for k, v in spans.items()},
                                 "fallback_to_pages": not (total_chars <= BUDGET) and all(v == [(0, len(text[k]))] for k, v in spans.items())})
    return {"rows": rows, "segmentation_ms": seg_time}


def pct(values) -> dict | None:
    values = list(values)
    return {"pct": round(100 * sum(values) / len(values), 1), "n": sum(values), "of": len(values)} if values else None


def summarize(rows: list[dict], ratio: float) -> dict:
    facts = [f for r in rows for f in r["facts"]]
    long_rows = [r for r in rows if not r["whole_contract"]]
    chars = [r["chars"] for r in rows]
    long_chars = [r["chars"] for r in long_rows]

    def dist(values):
        values = sorted(values)
        return {"mean": round(statistics.mean(values)), "median": round(statistics.median(values)),
                "p90": values[max(0, math.ceil(0.9 * len(values)) - 1)], "max": values[-1]} if values else None

    def tok(d):
        return {k: round(v * ratio) for k, v in d.items()} if d else None

    by = lambda key: {str(k): pct(f["ok"] for f in fs) for k, fs in sorted(_group(facts, rows, key).items(), key=lambda kv: str(kv[0]))}
    reviews = [f for r in rows if r["type"] == "review" for f in r["facts"]]
    return {
        "fact_recall": pct(f["ok"] for f in facts),
        "critical_recall": pct(f["ok"] for f in facts if f["severity"] == "critical"),
        "long_contract_recall": pct(f["ok"] for r in long_rows for f in r["facts"]),
        "recall_48_pages": pct(f["ok"] for r in rows if r["length"] == 48 for f in r["facts"]),
        "end_of_page_recall": pct(f["ok"] for f in facts if f["position"] == "end"),
        "last_page_recall": pct(f["ok"] for f in facts if f["contract_position"] == "last page"),
        "payment_recall": pct(f["ok"] for f in facts if f["category"] in ("payment", "late_payment")),
        "payment_in_broad_reviews": pct(f["ok"] for f in reviews if f["category"] in ("payment", "late_payment")),
        "cross_page_recall": pct(f["ok"] for f in facts if f["depends"]),
        "conflict_recall": pct(f["ok"] for f in facts if f["category"] == "conflict"),
        "broad_review_recall": pct(f["ok"] for f in reviews),
        "by_length": by(lambda r, f: r["length"]), "by_case_type": by(lambda r, f: r["type"]),
        "by_category": by(lambda r, f: f["category"]), "by_page_position": by(lambda r, f: f["position"]),
        "by_contract_position": by(lambda r, f: f["contract_position"]),
        "by_analysis_page": by(lambda r, f: "cited by analysis" if f["analysis_page"] else "not cited"),
        "context_chars_all_cases": dist(chars), "context_tokens_all_cases": tok(dist(chars)),
        "context_chars_long_contracts": dist(long_chars), "context_tokens_long_contracts": tok(dist(long_chars)),
        "pages_sent_mean_long": round(statistics.mean(r["pages"] for r in long_rows), 1) if long_rows else None,
        "excerpts_sent_mean_long": round(statistics.mean(r["excerpts"] for r in long_rows), 1) if long_rows else None,
        "units_sent_mean_long": round(statistics.mean(r["units"] for r in long_rows), 1) if long_rows else None,
        "absence_cases_whole_contract": pct(r["whole_contract"] for r in rows if r["absent"]),
        "retrieval_ms": dist([r["ms"] for r in long_rows]) if long_rows else None,
    }


def _group(facts, rows, key):
    groups = defaultdict(list)
    for r in rows:
        for f in r["facts"]:
            groups[key(r, f)].append(f)
    return groups


def compare(rows: list[dict], base: str, other: str) -> dict:
    index = {(r["case"], r["analysis"], f["fact"]): f for r in rows if r["strategy"] == base for f in r["facts"]}
    lost, gained = [], []
    for r in rows:
        if r["strategy"] != other:
            continue
        for f in r["facts"]:
            b = index[(r["case"], r["analysis"], f["fact"])]
            item = {"case": r["case"], "analysis": r["analysis"], "fact": f["fact"], "severity": f["severity"], "page": f["page"]}
            if b["ok"] and not f["ok"]:
                lost.append(item)
            elif f["ok"] and not b["ok"]:
                gained.append(item)
    return {"new_misses": lost, "new_critical_misses": [x for x in lost if x["severity"] == "critical"], "new_hits": gained}


PAYMENT_FACTS = ("payment", "late_payment", "late_exception", "payment_conflict")


def _trigrams(text: str) -> set[str]:
    t = re.sub(r"\s+", "", ctx.normalize(text).translate(ctx._DIGITS).translate(ctx._LETTERS))
    return {t[i : i + 3] for i in range(len(t) - 2)}


def payment_report(data: dict, rows: list[dict], strategies: tuple[str, ...]) -> dict:
    """Per payment fact: in the contract (ground truth), sent in broad reviews (per strategy and
    analysis availability), and present in the stored analysis (a verified quote of that clause on its page)."""
    sent = {(r["strategy"], r["case"], r["analysis"], f["fact"]): f["ok"] for r in rows for f in r["facts"]}
    out = []
    for cid, c in data.items():
        snapshot = HERE / "fixtures" / "analysis" / f"{cid}.json"
        results = json.loads(snapshot.read_text())["results"] if snapshot.exists() else {}
        review = next((case["id"] for case in c["cases"] if case["type"] == "review"), None)
        for fid in PAYMENT_FACTS:
            fact = c["facts"].get(fid)
            if fact is None:
                continue
            clause = _trigrams(fact["clause"])

            def in_module(node) -> bool:
                if isinstance(node, dict):
                    if node.get("source_verified") and node.get("page_number") == fact["page"]:
                        grams = _trigrams(node.get("source_text") or "")
                        if grams and len(grams & clause) / len(grams) >= 0.6:
                            return True
                    return any(in_module(v) for v in node.values())
                if isinstance(node, list):
                    return any(in_module(v) for v in node)
                return False

            entry = {"contract": cid, "fact": fid, "page": fact["page"], "severity": fact["severity"], "holdout": c["holdout"],
                     "in_contract": True,
                     "in_analysis_payments_module": in_module((results.get("payments") or {}).get("output")),
                     "in_analysis_any_module": any(in_module(r.get("output")) for r in results.values()),
                     "expected_in_broad_review": bool(review and fid in next(x for x in c["cases"] if x["id"] == review)["expect"].get("facts", []))}
            for name in strategies:
                for analysis in (True, False):
                    key = (name, review, analysis, fid)
                    if key in sent:
                        entry[f"sent_in_broad_review[{name}, {'analysis' if analysis else 'no analysis'}]"] = sent[key]
            out.append(entry)
    return {"facts": out, "note": "Refund and deduction provisions: not in the benchmark's ground truth (not measured)."}


def boilerplate_share(data: dict, rows: list[dict], name: str) -> float:
    """Share of sent characters in sentences that occur more than once in the same context."""
    total = repeated = 0
    for r in rows:
        if r["strategy"] != name or r["whole_contract"]:
            continue
        pages = {p.page_number: p.text for p in data[r["contract"]]["pages"]}
        sentences = [x.strip() for page, parts in r["spans"].items() for a, b in parts for x in re.split(r"(?<=[.؟!])\s+", pages[int(page)][a:b]) if x.strip()]
        counts = Counter(sentences)
        total += sum(len(x) for x in sentences)
        repeated += sum(len(x) for x in sentences if counts[x] > 1)
    return round(100 * repeated / total, 1) if total else 0.0


def main() -> None:
    ratio, how = tokens_per_char()
    data = rag_data.load()
    configs = {
        "A": lambda pages, units, q, pr, ca: strategy_pages(pages, q, pr, ca, BUDGET)[0],
        "A@40k": lambda pages, units, q, pr, ca: strategy_pages(pages, q, pr, ca, 40_000)[0],
        "A@30k": lambda pages, units, q, pr, ca: strategy_pages(pages, q, pr, ca, 30_000)[0],
    }
    for budget in (20_000, 30_000, 40_000):
        configs[f"B@{budget // 1000}k"] = lambda pages, units, q, pr, ca, b=budget: strategy_paragraph(pages, units, q, pr, ca, b)
        configs[f"C+@{budget // 1000}k"] = lambda pages, units, q, pr, ca, b=budget: strategy_hybrid(pages, units, q, pr, ca, b, fill=True)
    configs["C"] = lambda pages, units, q, pr, ca: strategy_hybrid(pages, units, q, pr, ca, BUDGET, fill=False)

    def fixed(fn):
        def call(*args):
            with concept_fix():
                return fn(*args)
        return call

    def candidate(pages, units, q, pr, ca):
        """The backend implementation (`paragraphs.select_units`), as it would run in production."""
        chosen = paragraphs.choose_units([ContractPage(page_number=p.page_number, text=p.text) for p in pages], q,
                                         priority_pages=pr, cover_all=ca)
        return strategy_pages(pages, q, pr, ca, BUDGET)[0] if chosen is None else paragraphs.excerpt_spans(chosen)

    configs["P"] = candidate
    configs["A+fix"] = fixed(configs["A"])
    configs["B@30k+fix"] = fixed(configs["B@30k"])
    for budget in (25_000, 30_000, 40_000):
        configs[f"B-safe@{budget // 1000}k"] = lambda pages, units, q, pr, ca, b=budget: strategy_paragraph_safe(pages, units, q, pr, ca, b)
    result = run(data, configs)
    rows = result["rows"]
    report = {"date": "2026-11-30", "synthetic_data_only": True, "model_calls": 0,
              "tokens_per_char": round(ratio, 4), "token_estimate": how, "budget_chars": BUDGET,
              "segmentation_ms_per_contract": {"mean": round(statistics.mean(result["segmentation_ms"].values()), 1),
                                                "max": round(max(result["segmentation_ms"].values()), 1)},
              "strategies": {}}
    for name in configs:
        for subset, keep in (("main_with_analysis", lambda r: not r["holdout"] and r["analysis"]),
                             ("main_without_analysis", lambda r: not r["holdout"] and not r["analysis"]),
                             ("holdout_without_analysis", lambda r: r["holdout"])):
            sel = [r for r in rows if r["strategy"] == name and keep(r)]
            report["strategies"].setdefault(name, {})[subset] = summarize(sel, ratio)
        if name != "A":
            report["strategies"][name]["vs_A"] = compare(rows, "A", name)
    report["payment_evidence"] = payment_report(data, rows, ("A", "P"))
    report["repeated_sentence_share_pct"] = {name: boilerplate_share(data, rows, name) for name in ("A", "B-safe@30k", "P")}
    report["whole_page_contexts_long_contracts_pct"] = {
        name: round(100 * statistics.mean(r["fallback_to_pages"] for r in rows if r["strategy"] == name and not r["whole_contract"]), 1)
        for name in ("A", "B-safe@30k", "P")}
    # Per-case rows for the strategies the audit discusses (summaries above cover every variant).
    report["per_case"] = [{k: v for k, v in r.items() if k != "spans"} for r in rows if r["strategy"] in ("A", "A@30k", "B@30k", "C", "P")]
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(f"tokens/char {ratio:.4f} ({how})")
    head = f"{'strategy':<9}{'set':<26}{'recall':>8}{'crit':>8}{'48p':>8}{'endpg':>8}{'lastpg':>8}{'pay':>8}{'xpage':>8}{'confl':>8}{'review':>8}{'med tok':>9}{'p90 tok':>9}{'max tok':>9}{'long med':>9}{'new crit miss':>14}{'new hits':>9}"
    print(head)
    for name, sets in report["strategies"].items():
        for subset in ("main_with_analysis", "main_without_analysis", "holdout_without_analysis"):
            s = sets[subset]
            g = lambda k: f"{s[k]['pct']:.1f}" if s[k] else "–"
            vs = sets.get("vs_A") or {}
            subset_key = subset
            ncm = sum(1 for x in vs.get("new_critical_misses", []) if _in_subset(x, subset_key, data))
            nh = sum(1 for x in vs.get("new_hits", []) if _in_subset(x, subset_key, data))
            print(f"{name:<9}{subset:<26}{g('fact_recall'):>8}{g('critical_recall'):>8}{g('recall_48_pages'):>8}{g('end_of_page_recall'):>8}{g('last_page_recall'):>8}{g('payment_recall'):>8}{g('cross_page_recall'):>8}{g('conflict_recall'):>8}{g('broad_review_recall'):>8}"
                  f"{s['context_tokens_all_cases']['median']:>9}{s['context_tokens_all_cases']['p90']:>9}{s['context_tokens_all_cases']['max']:>9}{s['context_tokens_long_contracts']['median']:>9}{ncm:>14}{nh:>9}")
    print("wrote", OUT)


def _in_subset(item: dict, subset: str, data: dict) -> bool:
    holdout = data[item["case"].split("/")[0]]["holdout"]
    if subset == "holdout_without_analysis":
        return holdout
    return not holdout and item["analysis"] == (subset == "main_with_analysis")


if __name__ == "__main__":
    sys.exit(main())
