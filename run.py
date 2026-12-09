"""
Runs the lead research on a test set, compares it with the correct answers and
saves the results.

  uv run run.py                     easy set (L01-L24), three agents
  uv run run.py --hard              harder set (H01-H24), three agents
  uv run run.py --hard --single     harder set, one agent (baseline)
  uv run run.py --hard H03 H10      selected companies only

Measured: qualified yes/no accuracy, priority accuracy for leads both sides
call qualified, how often the Reviewer sent work back, time and tokens.
"""

import argparse
import json
import time
from pathlib import Path

from agents import run_lead, single_agent

parser = argparse.ArgumentParser()
parser.add_argument("ids", nargs="*")
parser.add_argument("--hard", action="store_true", help="harder test set")
parser.add_argument("--single", action="store_true", help="one agent instead of three")
args = parser.parse_args()

suffix = "_hard" if args.hard else ""
truth = {t["id"]: t for t in json.loads(Path(f"data/ground_truth{suffix}.json").read_text(encoding="utf-8"))}
ids = args.ids or sorted(truth)
mode = "single" if args.single else "agents"

results, ok_q, ok_p, n_p, returned, fixed = [], 0, 0, 0, 0, 0
t_in = t_out = 0
started = time.perf_counter()
for cid in ids:
    t = truth[cid]
    if args.single:
        v, i, o = single_agent(cid)
        rounds, note, evidence, log = 0, None, [], []
    else:
        r = run_lead(cid)
        v, i, o = r["verdict"], r["tokens_in"], r["tokens_out"]
        rounds, note, evidence, log = r["rounds"], r["review"].note, r["facts"].evidence, r["log"]
    q_ok = v.qualified == t["qualified"]
    ok_q += q_ok
    if t["qualified"] and v.qualified:
        n_p += 1
        ok_p += v.priority == t["priority"]
    returned += rounds > 1
    t_in, t_out = t_in + i, t_out + o
    results.append({"id": cid, "name": t["name"], "qualified": v.qualified, "priority": v.priority,
                    "reasons": v.reasons, "expected_qualified": t["qualified"], "expected_priority": t["priority"],
                    "expected_reasons": t["reasons"], "review_rounds": rounds, "review_note": note,
                    "evidence": evidence, "log": log})
    got = f"ÁNO {v.priority}" if v.qualified else "nie"
    exp = f"ÁNO {t['priority']}" if t["qualified"] else "nie"
    mark = "OK " if q_ok and (not v.qualified or v.priority == t["priority"]) else ("PRI" if q_ok else "ZLE")
    print(f"{mark} {cid} {t['name'][:28]:<28} {got:<11} správne: {exp:<11}" + (f" kôl: {rounds}" if rounds else ""))

n = len(ids)
print(f"\n[{mode}{suffix}] Kvalifikácia áno/nie: {ok_q}/{n} = {100 * ok_q / n:.0f} %")
if n_p:
    print(f"Priorita pri správne kvalifikovaných: {ok_p}/{n_p}")
if not args.single:
    print(f"Reviewer vrátil prácu pri {returned} firmách")
print(f"Čas {time.perf_counter() - started:.0f} s | tokeny vstup {t_in}, výstup {t_out}")

if not args.ids:
    out = Path("results")
    out.mkdir(exist_ok=True)
    name = f"{mode}{suffix}"
    summary = {"set": "hard" if args.hard else "easy", "mode": mode, "companies": n, "qualified_correct": ok_q,
               "priority_correct": ok_p, "priority_checked": n_p, "review_returned": returned,
               "seconds": round(time.perf_counter() - started), "tokens_in": t_in, "tokens_out": t_out}
    (out / f"{name}.json").write_text(json.dumps({"summary": summary, "companies": results},
                                                 ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Uložené: results/{name}.json")
    if mode == "agents":
        from report import write_report
        print("Uložené:", write_report(out / f"{name}.json"))
