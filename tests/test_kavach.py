"""Rule-layer accuracy on tests/kavach_cases.json.   python tests/test_kavach.py"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import kavach

here = pathlib.Path(__file__).parent
cases = [c for f in ("kavach_cases.json", "kavach_holdout.json") for c in json.loads((here / f).read_text(encoding="utf-8"))]
ok, misses = 0, []
for c in cases:
    r = kavach.run_rules(c["text"])
    flagged = r.risk in ("high", "suspicious")
    right = flagged if c["label"] == "scam" else r.risk == "low"
    ok += right
    if not right:
        misses.append((c["label"], r.risk, r.score, [f.key for f in r.findings], c["text"][:70]))
print(f"{ok}/{len(cases)} correct")
for m in misses:
    print("MISS", m)
sys.exit(0 if ok == len(cases) else 1)
