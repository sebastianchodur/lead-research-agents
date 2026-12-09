"""
Runs the three-agent graph on every company in data/companies, compares the
result with data/ground_truth.json and saves the qualified leads.

Measured: qualified yes/no accuracy, priority accuracy for true leads, how often
the Reviewer sent work back, and tokens.

Run:  uv run run.py            (all 24)
      uv run run.py L01 L07    (selected companies)
"""

import json
import sys
import time
from pathlib import Path

from agents import run_lead

truth = {t["id"]: t for t in json.loads(Path("data/ground_truth.json").read_text(encoding="utf-8"))}
ids = sys.argv[1:] or sorted(truth)

results, ok_q, ok_p, n_p, returned = [], 0, 0, 0, 0
t_in = t_out = 0
started = time.perf_counter()
for cid in ids:
    r = run_lead(cid)
    v, t = r["verdict"], truth[cid]
    q_ok = v.qualified == t["qualified"]
    ok_q += q_ok
    if t["qualified"] and v.qualified:
        n_p += 1
        ok_p += v.priority == t["priority"]
    returned += r["rounds"] > 1
    t_in, t_out = t_in + r["tokens_in"], t_out + r["tokens_out"]
    results.append({"id": cid, "name": t["name"], "qualified": v.qualified, "priority": v.priority,
                    "reasons": v.reasons, "expected_qualified": t["qualified"], "expected_priority": t["priority"],
                    "review_rounds": r["rounds"], "review_note": r["review"].note, "evidence": r["facts"].evidence})
    got = f"ÁNO {v.priority}" if v.qualified else "nie"
    exp = f"ÁNO {t['priority']}" if t["qualified"] else "nie"
    print(f"{'OK ' if q_ok else 'ZLE'} {cid} {t['name'][:28]:<28} agenti: {got:<11} správne: {exp:<11} kôl: {r['rounds']}")

n = len(ids)
print(f"\nKvalifikácia áno/nie: {ok_q}/{n} = {100 * ok_q / n:.0f} %")
if n_p:
    print(f"Priorita pri správne kvalifikovaných: {ok_p}/{n_p}")
print(f"Reviewer vrátil prácu: {returned}× | čas {time.perf_counter() - started:.0f} s | tokeny vstup {t_in}, výstup {t_out}")

if len(ids) == len(truth):
    out = Path("results")
    out.mkdir(exist_ok=True)
    (out / "leads.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    leads = [x for x in results if x["qualified"]]
    leads.sort(key=lambda x: x["priority"] != "vysoká")
    lines = ["| ID | Firma | Priorita |", "|---|---|---|"] + [f"| {x['id']} | {x['name']} | {x['priority']} |" for x in leads]
    (out / "qualified_leads.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Uložené: results/leads.json, results/qualified_leads.md ({len(leads)} leadov)")
