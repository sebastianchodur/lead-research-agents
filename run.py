"""
Runs the lead research on a test set, compares it with the correct answers and
saves the results.

  uv run run.py                     easy set (L01-L24), three agents
  uv run run.py --hard              harder set (H01-H24), three agents
  uv run run.py --hard --single     harder set, one agent (baseline)
  uv run run.py --hard H03 H10      selected companies only

Measured: the decision, the priority of leads both sides call qualified, every
single fact and rule status (three agents only), quotes that are not in the
text, how often the Reviewer sent work back, time and tokens.
"""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agents import load_profile, run_lead, single_agent
from rules import missing_quotes, normal_country

WORKERS = 4
GOOD_INDUSTRIES = {"stavby", "stroje", "tzb",                                              # easy set
                   "stavebníctvo a montáže", "výroba strojov a zariadení", "technické zariadenia budov"}


def expected_facts(f: dict) -> dict:
    """The answer key in the shape of the Researcher's facts. The easy set stores exclusions as one 'trap'."""
    trap = f.get("trap")
    return {"country": f["country"], "employees": f["employees"], "uses_metal_parts": f["uses_steel"],
            "exclusive_supplier_contract": f.get("exclusive", trap == "exclusive"),
            "in_liquidation": f.get("liquidation", trap == "liquidation"),
            "makes_same_parts": f.get("competitor", trap == "competitor"),
            "growth_signal": f["growth"]}


def expected_rules(f: dict) -> dict:
    e = expected_facts(f)
    met = {"Odvetvie": f["industry"] in GOOD_INDUSTRIES,
           "Sídlo": e["country"] in ("Slovensko", "Česko", "Rakúsko"),
           "Veľkosť": 20 <= e["employees"] <= 500,
           "Kovové diely": e["uses_metal_parts"],
           "Exkluzívna zmluva": not e["exclusive_supplier_contract"],
           "Likvidácia": not e["in_liquidation"],
           "Konkurent": not e["makes_same_parts"]}
    return {rule: "splnené" if ok else "nesplnené" for rule, ok in met.items()}


def differences(got: dict, expected: dict) -> list[str]:
    return [f"{k}: {got.get(k)}, správne {v}" for k, v in expected.items() if got.get(k) != v]


def evaluate(t: dict, single: bool) -> dict:
    row = {"id": t["id"], "name": t["name"]}
    if single:
        v, t_in, t_out = single_agent(t["id"])
    else:
        r = run_lead(t["id"])
        v, t_in, t_out, facts = r["verdict"], r["tokens_in"], r["tokens_out"], r["facts"]
        got = facts.model_dump() | {"country": normal_country(facts.country or "") or None,
                                    "employees": sum(facts.employee_groups) or None}
        for key in ("exclusive_supplier_contract", "in_liquidation", "makes_same_parts"):
            got[key] = bool(got[key])         # the answer key does not tell "denied" from "not mentioned"
        statuses = {c.rule: c.status for c in v.criteria}
        row |= {"result": v.result, "facts": {k: got[k] for k in ["company_name", "industry", *expected_facts(t["facts"])]}, "rules": statuses,
                "wrong_facts": differences(got, expected_facts(t["facts"])),
                "wrong_rules": differences(statuses, expected_rules(t["facts"])),
                "evidence": facts.evidence, "missing_quotes": missing_quotes(facts.evidence, load_profile(t["id"])),
                "review_rounds": r["rounds"], "approved": r["review"].decision == "approve",
                "review_note": r["review"].note, "log": r["log"]}
    return row | {"qualified": v.qualified, "priority": v.priority, "reasons": v.reasons,
                  "expected_qualified": t["qualified"], "expected_priority": t["priority"],
                  "expected_reasons": t["reasons"], "tokens_in": t_in, "tokens_out": t_out}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--hard", action="store_true", help="harder test set")
    parser.add_argument("--single", action="store_true", help="one agent instead of three")
    args = parser.parse_args()

    suffix = "_hard" if args.hard else ""
    truth = json.loads(Path(f"data/ground_truth{suffix}.json").read_text(encoding="utf-8"))
    truth = sorted((t for t in truth if not args.ids or t["id"] in args.ids), key=lambda t: t["id"])
    mode = "single" if args.single else "agents"

    started = time.perf_counter()
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(lambda t: evaluate(t, args.single), truth))
    seconds = round(time.perf_counter() - started)

    for r in rows:
        q_ok = r["qualified"] == r["expected_qualified"]
        mark = "ZLE" if not q_ok else "OK " if r["priority"] == r["expected_priority"] else "PRI"
        got = f"ÁNO {r['priority']}" if r["qualified"] else "nie"
        print(f"{mark} {r['id']} {r['name'][:28]:<28} {got}")
        for problem in r.get("wrong_facts", []) + r.get("wrong_rules", []):
            print(f"      {problem}")

    n = len(rows)
    both = [r for r in rows if r["qualified"] and r["expected_qualified"]]
    summary = {"set": "hard" if args.hard else "easy", "mode": mode, "companies": n,
               "qualified_correct": sum(r["qualified"] == r["expected_qualified"] for r in rows),
               "priority_correct": sum(r["priority"] == r["expected_priority"] for r in both),
               "priority_checked": len(both)}
    print(f"\n[{mode}{suffix}] Kvalifikácia áno/nie: {summary['qualified_correct']}/{n}"
          f" | priorita: {summary['priority_correct']}/{len(both)}")
    if not args.single:
        checks = 7 * n                        # 7 facts and 7 rules per company
        summary |= {"facts_correct": checks - sum(len(r["wrong_facts"]) for r in rows),
                    "rules_correct": checks - sum(len(r["wrong_rules"]) for r in rows), "checks": checks,
                    "quotes": sum(len(r["evidence"]) for r in rows),
                    "quotes_not_in_text": sum(len(r["missing_quotes"]) for r in rows),
                    "review_returned": sum(r["review_rounds"] > 1 for r in rows),
                    "not_approved": sum(not r["approved"] for r in rows)}
        print(f"Fakty: {summary['facts_correct']}/{checks} | pravidlá: {summary['rules_correct']}/{checks}"
              f" | citáty mimo textu: {summary['quotes_not_in_text']}/{summary['quotes']}")
        print(f"Reviewer vrátil prácu: {summary['review_returned']} | neschválené na konci: {summary['not_approved']}")
    summary |= {"seconds": seconds, "workers": WORKERS,
                "tokens_in": sum(r["tokens_in"] for r in rows), "tokens_out": sum(r["tokens_out"] for r in rows)}
    print(f"Čas {seconds} s ({WORKERS} firmy naraz) | tokeny vstup {summary['tokens_in']}, výstup {summary['tokens_out']}")

    if not args.ids:
        out = Path("results")
        out.mkdir(exist_ok=True)
        path = out / f"{mode}{suffix}.json"
        path.write_text(json.dumps({"summary": summary, "companies": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Uložené: {path}")
        if mode == "agents":
            from report import write_report
            print("Uložené:", write_report(path))


if __name__ == "__main__":
    main()
