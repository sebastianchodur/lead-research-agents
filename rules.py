"""
The part of the lead research that does not need a model.

Headcount and country are compared with the limits by code, and the final
decision follows from the rule statuses. The limits are read from the ICP text,
so there is one place to edit them (icp.md or the sidebar of the app).
"""

import re
from dataclasses import dataclass
from typing import Literal

Status = Literal["splnené", "nesplnené", "neznáme"]
Result = Literal["Kvalifikovaný", "Overiť", "Vyradený"]

# names a website or the model may use for the same country
COUNTRY_ALIASES = {
    "slovenská republika": "Slovensko", "sr": "Slovensko", "slovakia": "Slovensko",
    "česká republika": "Česko", "čr": "Česko", "czechia": "Česko", "czech republic": "Česko",
    "rakúska republika": "Rakúsko", "austria": "Rakúsko", "österreich": "Rakúsko",
}


@dataclass(frozen=True)
class Limits:
    countries: tuple[str, ...]
    min_employees: int
    max_employees: int


def read_limits(icp: str) -> Limits:
    """Reads '**Krajina:** A, B, C (...)' and '**Veľkosť:** 20 až 500 ...' from the ICP text."""
    country = re.search(r"\*\*Krajina:\*\*([^(.\n]+)", icp)
    countries = tuple(normal_country(c) for c in country[1].split(",") if c.strip()) if country else ()
    if not countries:
        raise ValueError("V profile chýba riadok v tvare „**Krajina:** Slovensko, Česko (…)“.")
    size = re.search(r"\*\*Veľkosť:\*\*\s*(\d+)\s*až\s*(\d+)", icp)
    if not size or int(size[1]) > int(size[2]):
        raise ValueError("V profile chýba riadok v tvare „**Veľkosť:** 20 až 500 zamestnancov“.")
    return Limits(countries, int(size[1]), int(size[2]))


def normal_country(name: str) -> str:
    name = name.strip()
    return COUNTRY_ALIASES.get(name.lower(), name[:1].upper() + name[1:])


def check_country(country: str | None, limits: Limits) -> tuple[Status, str]:
    if not country:
        return "neznáme", "Zdroj neuvádza sídlo firmy."
    ok = normal_country(country) in limits.countries
    return ("splnené" if ok else "nesplnené",
            f"{normal_country(country)} (povolené: {', '.join(limits.countries)}).")


def check_size(groups: list[int], limits: Limits) -> tuple[Status, str]:
    if not groups:
        return "neznáme", "Zdroj neuvádza počet zamestnancov."
    total = sum(groups)
    count = f"{' + '.join(map(str, groups))} = {total}" if len(groups) > 1 else str(total)
    ok = limits.min_employees <= total <= limits.max_employees
    return ("splnené" if ok else "nesplnené",
            f"{count} zamestnancov (limit {limits.min_employees} až {limits.max_employees}).")


def decide(statuses: list[Status]) -> Result:
    if not statuses:
        raise ValueError("bez pravidiel sa nedá rozhodnúť")
    if "nesplnené" in statuses:
        return "Vyradený"
    return "Overiť" if "neznáme" in statuses else "Kvalifikovaný"


def missing_quotes(quotes: list[str], text: str) -> list[str]:
    """Quotes that are not in the source text word for word (spaces, case and outer punctuation ignored)."""
    def clean(s: str) -> str:
        return " ".join(s.split()).strip("\"'„“”. ").lower()
    source = clean(text)
    return [q for q in quotes if clean(q) not in source]
