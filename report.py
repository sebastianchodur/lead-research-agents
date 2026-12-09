"""
Turns a results file from run.py into a list of qualified leads for the sales
team: high priority first, each lead with the reason and the quotes the
Researcher found, plus a short list of rejected companies and why.

Run:  uv run report.py results/agents_hard.json    -> results/qualified_leads_hard.md
"""

import json
import sys
from pathlib import Path


def write_report(results_path: Path) -> Path:
    data = json.loads(results_path.read_text(encoding="utf-8"))
    companies = data["companies"]
    leads = sorted((c for c in companies if c["qualified"]), key=lambda c: (c["priority"] != "vysoká", c["id"]))
    rejected = [c for c in companies if not c["qualified"]]

    lines = [f"# Kvalifikované leady ({len(leads)} z {len(companies)})", "",
             "Pre Modelovú výrobu s. r. o., podľa icp.md. Vysoká priorita = firma práve rastie alebo hľadá dodávateľa.", ""]
    for c in leads:
        lines.append(f"## {c['id']} {c['name']} – priorita {c['priority']}")
        lines += [f"> {q}" for q in c["evidence"]]
        lines.append("")
    lines += ["## Vyradené", "", "| ID | Firma | Dôvod |", "|---|---|---|"]
    lines += [f"| {c['id']} | {c['name']} | {'; '.join(c['reasons'])} |" for c in rejected]

    suffix = results_path.stem.removeprefix("agents").lstrip("_") or "easy"
    out = results_path.with_name(f"qualified_leads_{suffix}.md")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    print("Uložené:", write_report(Path(sys.argv[1])))
