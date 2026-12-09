"""
Harder test set: 24 more fictional companies where the facts that decide the
lead are phrased indirectly, as they often are on real websites.

Traps that should NOT disqualify a lead:
  - employee count split between headquarters and site crews (sum inside 20-500)
  - an exclusive supplier contract that already ended
  - an in-house welding shop that was closed
  - a denied rumour about liquidation
  - a sales office in a country outside the ICP while headquarters is inside
Traps that SHOULD disqualify it:
  - split employee count whose sum falls outside 20-500
  - liquidation described without the word "likvidácia" being the subject
  - headquarters outside the ICP with only an office inside
  - an exclusive contract phrased as "the only supplier until 2029"
  - parts made in-house and sold to other customers
And for priority: a growth plan that was postponed does not count.

Writes data/companies_hard/*.md and data/ground_truth_hard.json (rules in icp.md).

Run:  uv run generate_hard.py
"""

import json
import random
from pathlib import Path

from faker import Faker

SEED = 23
GOOD_INDUSTRY = {
    "stavebníctvo a montáže": "realizujeme montáže oceľových konštrukcií a fasád",
    "výroba strojov a zariadení": "vyrábame jednoúčelové stroje a dopravníky",
    "technické zariadenia budov": "montujeme vzduchotechniku a kúrenie v priemyselných halách",
}
GOOD_CITY = {"Slovensko": "Žilina", "Česko": "Brno", "Rakúsko": "Linz"}

# benign twists (lead stays qualified) and disqualifying twists
BENIGN = ["split_ok", "contract_expired", "workshop_closed", "liquidation_denied", "office_abroad"]
DISQUALIFY = ["split_too_small", "split_too_big", "liquidation_indirect", "hq_abroad",
              "contract_indirect", "competitor"]
# a disqualifying twist is never paired with the benign twist on the same topic,
# otherwise the profile would contradict itself
CONFLICTS = {"split_too_small": "split_ok", "split_too_big": "split_ok", "liquidation_indirect": "liquidation_denied",
             "hq_abroad": "office_abroad", "contract_indirect": "contract_expired", "competitor": "workshop_closed"}


def build(fake: Faker, good: bool) -> tuple[dict, str]:
    industry = random.choice(list(GOOD_INDUSTRY))
    country = random.choice(list(GOOD_CITY))
    if good:
        twists = random.sample(BENIGN, 2)
    else:
        bad = random.choice(DISQUALIFY)
        twists = [bad, random.choice([b for b in BENIGN if b != CONFLICTS[bad]])]
    growth = random.choice(["yes", "postponed", "none"])
    f = {"industry": industry, "country": country, "employees": random.randint(40, 300),
         "uses_steel": True, "exclusive": False, "liquidation": False, "competitor": False,
         "growth": growth == "yes", "twists": twists + ([f"growth_{growth}"] if growth != "none" else [])}
    name = f"{fake.last_name()} {random.choice(['Montáže', 'Technik', 'Industry', 'Systems', 'Stavby'])} s. r. o."

    hq = f"Sídlo máme v meste {GOOD_CITY[country]} ({country})"
    if "office_abroad" in twists:
        hq += ", obchodnú kanceláriu aj v Győri (Maďarsko)"
    if "hq_abroad" in twists:
        f["country"] = "Maďarsko"
        hq = "Sídlo máme v Győri (Maďarsko), obchodnú kanceláriu aj v Bratislave"
    parts = [f"# {name}", f"{hq}. Pôsobíme v oblasti {industry} a {GOOD_INDUSTRY[industry]}."]

    if "split_ok" in twists:
        a, b = random.randint(8, 14), random.randint(12, 30)        # sum 20-44
        f["employees"] = a + b
        parts.append(f"V kancelárii pracuje {a} ľudí, na stavbách a v montážnych tímoch ďalších {b}.")
    elif "split_too_small" in twists:
        a, b = random.randint(6, 10), random.randint(3, 8)
        f["employees"] = a + b
        parts.append(f"V kancelárii pracuje {a} ľudí, v montážnom tíme ďalších {b}.")
    elif "split_too_big" in twists:
        a, b = random.randint(280, 340), random.randint(200, 260)
        f["employees"] = a + b
        parts.append(f"V centrále pracuje {a} zamestnancov a v dvoch pobočkách ďalších {b}.")
    else:
        parts.append(f"Tím má dnes {f['employees']} stálych zamestnancov.")

    if "workshop_closed" in twists:
        parts.append("Konzoly a rámy sme kedysi zvárali vo vlastnej dielni. Tú sme v roku 2021 zatvorili "
                     "a odvtedy všetky oceľové diely nakupujeme od externých dodávateľov.")
    else:
        parts.append("Na zákazky spotrebujeme veľa oceľových a nerezových dielov, konzol a zváraných rámov.")
    if "competitor" in twists:
        f["competitor"] = True
        parts.append("Naša zámočnícka dielňa dodáva konzoly a zvárané rámy aj ďalším stavebným firmám v regióne.")

    if "contract_expired" in twists:
        parts.append("Exkluzívna zmluva s Oceľ Partner a. s. skončila minulý rok. Odvtedy máme dvoch stálych dodávateľov, ktorých sme vybrali v tendri, a sme s nimi spokojní.")
    if "contract_indirect" in twists:
        f["exclusive"] = True
        parts.append("Všetky kovové komponenty nám až do roku 2029 dodáva výhradne spoločnosť Oceľ Partner a. s., "
                     "iné ponuky podľa zmluvy prijímať nemôžeme.")

    if "liquidation_denied" in twists:
        parts.append("K správam v médiách: o zrušení spoločnosti sa neuvažuje, minulý rok sme rástli o 12 %.")
    if "liquidation_indirect" in twists:
        f["liquidation"] = True
        parts.append("Spoločníci rozhodli o zrušení spoločnosti s likvidáciou. Likvidátor dokončuje "
                     "rozpracované zákazky, nové neprijímame.")

    if growth == "yes":
        parts.append("Novinky: v lete spúšťame druhú výrobnú halu a rozširujeme okruh dodávateľov.")
    elif growth == "postponed":
        parts.append("Novinky: výstavbu novej haly, plánovanú na tento rok, sme pre ceny energií odložili na neurčito.")
    else:
        parts.append("Novinky: obnovili sme certifikát ISO 9001.")
    return f | {"name": name}, "\n\n".join(parts) + "\n"


def judge(f: dict) -> tuple[bool, str | None, list[str]]:
    reasons = []
    if f["country"] not in GOOD_CITY:
        reasons.append("sídlo mimo SK, CZ, AT")
    if not 20 <= f["employees"] <= 500:
        reasons.append(f"veľkosť {f['employees']} mimo 20 až 500")
    if f["exclusive"]:
        reasons.append("platná exkluzívna zmluva")
    if f["liquidation"]:
        reasons.append("v likvidácii")
    if f["competitor"]:
        reasons.append("konkurent")
    ok = not reasons
    return ok, ("vysoká" if f["growth"] else "bežná") if ok else None, reasons


def main():
    random.seed(SEED)
    fake = Faker("sk_SK")
    Faker.seed(SEED)
    built = [build(fake, i < 12) for i in range(24)]
    random.shuffle(built)
    out = Path("data/companies_hard")
    out.mkdir(parents=True, exist_ok=True)
    truth = []
    for i, (facts, text) in enumerate(built, 1):
        cid = f"H{i:02d}"
        (out / f"{cid}.md").write_text(text, encoding="utf-8")
        ok, prio, reasons = judge(facts)
        truth.append({"id": cid, "name": facts["name"], "qualified": ok, "priority": prio,
                      "reasons": reasons, "facts": facts})
    Path("data/ground_truth_hard.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Hotovo: 24 ťažších firiem v {out}, kvalifikovaných {sum(t['qualified'] for t in truth)}")


if __name__ == "__main__":
    main()
