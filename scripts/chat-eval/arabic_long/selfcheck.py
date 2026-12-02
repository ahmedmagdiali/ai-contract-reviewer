"""Checks that the ground truth and the scorer agree with each other (no model involved).

    PYTHONPATH=backend backend/.venv/bin/python scripts/chat-eval/arabic_long/selfcheck.py

- every fact is satisfiable by its own clause text (with the clauses it depends on);
- a verified citation of the fact's quote on its page earns citation credit; on another page it doesn't;
- a wrong value, or the right words scattered across unrelated sentences, doesn't count as understood.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from score import meaning, supporting_citation  # noqa: E402

problems = []
facts_total = 0
for path in sorted((HERE / "fixtures" / "contracts").glob("*.json")):
    contract = json.loads(path.read_text())
    facts = {f["id"]: f for f in contract["facts"]}
    for fact in contract["facts"]:
        facts_total += 1
        answer = "\n".join([fact["clause"], *(facts[d]["clause"] for d in fact["depends_on"])])
        if fact["category"] == "conflict":
            answer = f"يوجد تعارض بين «{facts[fact['depends_on'][0]]['quote']}» و«{fact['quote']}»"
        ok, missing = meaning(fact, answer, window=6)
        cited, _ = supporting_citation(fact, [{"source_verified": True, "page_number": fact["page"], "source_text": fact["quote"]}])
        elsewhere, _ = supporting_citation(fact, [{"source_verified": True, "page_number": fact["page"] + 1, "source_text": fact["quote"]}])
        if not ok or not cited or elsewhere:
            problems.append((contract["id"], fact["id"], missing))

renewal = next(f for f in json.loads((HERE / "fixtures" / "contracts" / "ar48-01.json").read_text())["facts"] if f["id"] == "renewal")
assert not meaning(renewal, "يتجدد العقد تلقائياً ما لم يُخطر الطرف الآخر قبل 30 يوماً من انتهاء المدة")[0], "wrong value accepted"
assert not meaning(renewal, "يتجدد العقد تلقائياً.\nالرسوم شهرية.\nالسرية خمس سنوات.\nالإنهاء بإشعار 60 يوماً قبل الموعد")[0], "scattered words accepted"
# Scorer v2: clauses of one sentence joined by ؛ stay together; a wrong value still fails.
assert meaning(renewal, "لازم ترسل إشعاراً قبل ٦٠ يوماً من انتهاء المدة السارية؛ والإشعار المتأخر لا يُعتد به؛ والعقد يتجدد تلقائياً")[0], "semicolon clauses rejected"
assert not meaning(renewal, "لازم ترسل إشعاراً قبل 30 يوماً من انتهاء المدة السارية؛ والعقد يتجدد تلقائياً")[0], "wrong value accepted (v2)"
indemnity = next(f for f in json.loads((HERE / "fixtures" / "contracts" / "ar12-01.json").read_text())["facts"] if f["id"] == "indemnity")
assert meaning(indemnity, "العميل هو اللي يعوّض المزوّد، وما فيه حد أقصى للتعويض.")[0], "Gulf 'no cap' wording rejected"
assert not meaning(indemnity, "العميل هو اللي يعوّض المزوّد.\nالرسوم شهرية.\nالسرية خمس سنوات.\nوما فيه حد أقصى لمدة الإشعار.")[0], "scattered 'no cap' accepted"
no_exit = next(f for f in json.loads((HERE / "fixtures" / "contracts" / "ar24-05.json").read_text())["facts"] if f["id"] == "termination_convenience")
assert not meaning(no_exit, "يجوز لأي طرف إنهاء العقد قبل انتهاء المدة الأولية دون سبب بإشعار 30 يوماً.")[0], "opposite meaning accepted"
on_notice = next(f for f in json.loads((HERE / "fixtures" / "contracts" / "ar48-01.json").read_text())["facts"] if f["id"] == "termination_convenience")
assert meaning(on_notice, "يحق لأي طرف إنهاء العقد بإشعار قبل ٣٠ يوماً.")[0], "termination on notice rejected"
assert not meaning(on_notice, "يجوز لأي طرف إنهاء العقد بإشعار 15 يوماً.")[0], "wrong notice accepted"
print(f"facts: {facts_total}, self-check problems: {len(problems)}")
for problem in problems:
    print("  ", problem)
sys.exit(1 if problems else 0)
