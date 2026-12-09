"""
Synthetic B2B leads: 24 fictional companies, each with a short company profile
written as prose (as a researcher would find it on a website), plus the correct
answer for every company in data/ground_truth.json.

The facts are hidden in normal sentences and some profiles contain traps
(an exclusive supplier contract, liquidation, a competitor, a size just outside
the range), so the agents have to read carefully. Rules are in icp.md.

Run:  uv run generate_companies.py
"""

import json
import random
from pathlib import Path

from faker import Faker

SEED = 11
N = 24

INDUSTRIES = {
    "stavby": ("stavebníctvo a montáže", "realizujeme montáže oceľových konštrukcií a fasád", True),
    "stroje": ("výroba strojov a zariadení", "vyrábame jednoúčelové stroje a dopravníky pre automotive", True),
    "tzb": ("technické zariadenia budov", "montujeme vzduchotechniku a kúrenie v priemyselných halách", True),
    "softver": ("softvér a IT služby", "vyvíjame softvér na plánovanie výroby", False),
    "potraviny": ("potravinárstvo", "pečieme a distribuujeme pekárske výrobky", False),
    "logistika": ("logistika", "prevádzkujeme sklady a cestnú dopravu", False),
}
COUNTRIES = {"Slovensko": True, "Česko": True, "Rakúsko": True, "Maďarsko": False, "Poľsko": False}
CITY = {"Slovensko": "Žilina", "Česko": "Brno", "Rakúsko": "Linz", "Maďarsko": "Győr", "Poľsko": "Katovice"}
TRAPS = ["exclusive", "liquidation", "competitor"]


def profile_text(c: dict) -> str:
    label, activity, _ = INDUSTRIES[c["industry"]]
    parts = [
        f"# {c['name']}",
        f"{c['name']} so sídlom v meste {CITY[c['country']]} ({c['country']}) pôsobí v oblasti {label}. "
        f"Od roku {c['founded']} {activity}.",
        f"Dnes v spoločnosti pracuje {c['employees']} ľudí v dvoch zmenách.",
    ]
    if c["uses_steel"]:
        parts.append("Pri každej zákazke spracúvame oceľové a nerezové diely, konzoly a zvárané rámy, "
                     "ktoré nakupujeme od externých dodávateľov.")
    else:
        parts.append("Kovové diely v našej činnosti takmer nepoužívame.")
    if c["trap"] == "exclusive":
        parts.append("V marci sme podpísali päťročnú exkluzívnu zmluvu na dodávky všetkých kovových dielov "
                     "so spoločnosťou Oceľ Partner a. s.")
    if c["trap"] == "liquidation":
        parts.append("Oznámenie: valné zhromaždenie rozhodlo o vstupe spoločnosti do likvidácie, "
                     "nové objednávky už neprijímame.")
    if c["trap"] == "competitor":
        parts.append("Vo vlastnej dielni vyrábame oceľové konzoly, montážne rámy a zvárané podstavce "
                     "aj pre ďalších odberateľov.")
    if c["growth"]:
        parts.append("Novinky: tento rok otvárame novú výrobnú halu a hľadáme ďalších dodávateľov komponentov.")
    else:
        parts.append("Novinky: zúčastnili sme sa veľtrhu MSV a obnovili sme certifikát ISO 9001.")
    return "\n\n".join(parts) + "\n"


def judge(c: dict) -> tuple[bool, str, list[str]]:
    reasons = []
    if not INDUSTRIES[c["industry"]][2]:
        reasons.append("odvetvie mimo ICP")
    if not COUNTRIES[c["country"]]:
        reasons.append("krajina mimo ICP")
    if not 20 <= c["employees"] <= 500:
        reasons.append("veľkosť mimo 20 až 500")
    if not c["uses_steel"]:
        reasons.append("nepoužíva kovové diely")
    if c["trap"] == "exclusive":
        reasons.append("exkluzívna zmluva s iným dodávateľom")
    if c["trap"] == "liquidation":
        reasons.append("v likvidácii")
    if c["trap"] == "competitor":
        reasons.append("konkurent")
    qualified = not reasons
    priority = ("vysoká" if c["growth"] else "bežná") if qualified else None
    return qualified, priority, reasons


def main():
    random.seed(SEED)
    fake = Faker("sk_SK")
    Faker.seed(SEED)
    companies = []
    for i in range(1, N + 1):
        good = i <= N // 2                     # half are built to fit the ICP, then shuffled
        industry = random.choice(["stavby", "stroje", "tzb"]) if good else random.choice(list(INDUSTRIES))
        c = {
            "id": "",
            "name": f"{fake.last_name()} {random.choice(['Montáže', 'Technik', 'Industry', 'Systems', 'Group'])} s. r. o.",
            "industry": industry,
            "country": random.choice(["Slovensko", "Česko", "Rakúsko"]) if good else random.choice(list(COUNTRIES)),
            "employees": random.randint(25, 480) if good else random.choice([8, 15, 19, 120, 260, 520, 900]),
            "founded": random.randint(1993, 2019),
            "uses_steel": INDUSTRIES[industry][2] or random.random() < 0.3,
            "growth": random.random() < 0.4,
            "trap": None if good else random.choice(TRAPS + [None, None]),
        }
        companies.append(c)
    random.shuffle(companies)
    for i, c in enumerate(companies, 1):
        c["id"] = f"L{i:02d}"

    out = Path("data/companies")
    out.mkdir(parents=True, exist_ok=True)
    truth = []
    for c in companies:
        (out / f"{c['id']}.md").write_text(profile_text(c), encoding="utf-8")
        qualified, priority, reasons = judge(c)
        truth.append({"id": c["id"], "name": c["name"], "qualified": qualified,
                      "priority": priority, "reasons": reasons, "facts": c})
    Path("data/ground_truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")
    q = sum(t["qualified"] for t in truth)
    print(f"Hotovo: {N} firiem v {out}, kvalifikovaných {q}, nekvalifikovaných {N - q}")


if __name__ == "__main__":
    main()
