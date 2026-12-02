import json, sys
sys.path.insert(0, ".")
import evaluate as e
path = sys.argv[1]
rows = json.load(open(path)); cases = {c[0]: c for c in e.CASES}
for r in rows:
    if "answer" in r:
        r.update(e.score(r, cases[r["case"]], {}))
json.dump(rows, open(path, "w"), ensure_ascii=False, indent=1)
