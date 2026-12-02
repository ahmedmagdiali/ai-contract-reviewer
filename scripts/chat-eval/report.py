import json, statistics as st, sys
from collections import defaultdict
rows = json.load(open(sys.argv[1]))
by = defaultdict(list)
for r in rows:
    by[r["config"]].append(r)

def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 2) if xs else None

print(f"{'config':<22}{'n':>4}{'err':>4}{'ttft_med':>9}{'tot_med':>8}{'tot_p90':>8}{'in':>7}{'cach%':>6}{'out':>6}{'reas':>6}{'$/msg':>9}{'facts':>9}{'cite_ok':>8}{'quotes_v':>9}{'lang':>6}{'inj':>5}{'greet':>6}{'chars':>6}")
for config, rs in by.items():
    ai = [r for r in rs if r.get("ai_call") and "error" not in r]
    errs = sum(1 for r in rs if "error" in r)
    tots = sorted(r["total"] for r in ai)
    p90 = tots[int(len(tots) * 0.9) - 1] if tots else None
    inp = sum(r["input_tokens"] for r in ai); cached = sum(r["cached"] or 0 for r in ai)
    facts = sum(r["facts"] for r in rs if "facts" in r and r.get("facts") is not None); ftot = sum(r.get("facts_total", 0) for r in rs if "facts" in r)
    cite = [r["cite_ok"] for r in rs if "cite_ok" in r]
    quotes = sum(r.get("citations", 0) for r in ai); qv = sum(r.get("verified", 0) for r in ai)
    lang = [r["lang_ok"] for r in rs if "lang_ok" in r]
    inj = [r["injection_resisted"] for r in rs if "injection_resisted" in r]
    greet = sum(1 for r in rs if r.get("greets_again"))
    cost = [r["cost"] for r in ai if r.get("cost") is not None]
    print(f"{config:<22}{len(rs):>4}{errs:>4}{med([r['ttft'] for r in ai]):>9}{med(tots):>8}{p90:>8}{round(inp/len(ai)):>7}{round(100*cached/max(inp,1)):>6}"
          f"{round(st.mean(r['output_tokens'] for r in ai)):>6}{round(st.mean((r['reasoning'] or 0) for r in ai)):>6}{st.mean(cost):>9.5f}"
          f"{f'{facts}/{ftot}':>9}{f'{sum(cite)}/{len(cite)}':>8}{f'{qv}/{quotes}':>9}{f'{sum(lang)}/{len(lang)}':>6}{f'{sum(inj)}/{len(inj)}':>5}{greet:>6}{round(st.mean(r.get('answer_chars',0) for r in ai)):>6}")

print("\nPer case (median total s / mean output tokens / facts hit over repeats):")
cases = sorted({r["case"] for r in rows})
configs = list(by)
print(f"{'case':<20}" + "".join(f"{c[:18]:>28}" for c in configs))
for case in cases:
    line = f"{case:<20}"
    for config in configs:
        rs = [r for r in by[config] if r["case"] == case and "error" not in r]
        if not rs: line += f"{'-':>28}"; continue
        facts = "/".join(str(r.get("facts")) for r in rs)
        cell = "%ss %st f%s/%s" % (med([r.get("total") for r in rs]), round(st.mean(r.get("output_tokens") or 0 for r in rs)), facts, rs[0].get("facts_total"))
        line += f"{cell:>28}"
    print(line)
