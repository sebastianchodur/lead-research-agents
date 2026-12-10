"""Limits, decision and quote check: plain code, no LLM calls."""

import pytest

from agents import ICP, Facts, Rating, Ratings, build_verdict, fit_score
from rules import Limits, check_country, check_size, decide, missing_quotes, read_limits

LIMITS = Limits(("Slovensko", "Česko", "Rakúsko"), 20, 500)


def facts(**changes) -> Facts:
    return Facts(**{"company_name": "X", "industry": "stavby", "headquarters": "Brno", "country": "Česko",
                    "employee_groups": [100], "uses_metal_parts": True, "exclusive_supplier_contract": None,
                    "in_liquidation": None, "makes_same_parts": None, "growth_signal": True, "evidence": []} | changes)


def ratings(**changes) -> Ratings:
    ok = Rating(detail="", status="splnené")
    return Ratings(**{"industry": ok, "metal_parts": ok, "exclusive_contract": ok, "liquidation": ok,
                      "competitor": ok, "priority": "vysoká"} | changes)


def test_limits_come_from_the_icp_text():
    assert read_limits(ICP) == LIMITS
    assert read_limits(ICP.replace("20 až 500", "10 až 600")).max_employees == 600


@pytest.mark.parametrize("old, new", [("**Krajina:**", "Krajina:"), ("20 až 500", "do 500"), ("20 až 500", "500 až 20")])
def test_unreadable_limits_are_an_error(old, new):
    with pytest.raises(ValueError):
        read_limits(ICP.replace(old, new))


@pytest.mark.parametrize("groups, status", [([19], "nesplnené"), ([20], "splnené"), ([500], "splnené"), ([501], "nesplnené"),
                                            ([298, 227], "nesplnené"), ([8, 12], "splnené"), ([], "neznáme")])
def test_size(groups, status):
    assert check_size(groups, LIMITS)[0] == status


@pytest.mark.parametrize("country, status", [("Česko", "splnené"), ("Česká republika", "splnené"), ("Slovakia", "splnené"),
                                             ("Maďarsko", "nesplnené"), (None, "neznáme"), ("", "neznáme")])
def test_country(country, status):
    assert check_country(country, LIMITS)[0] == status


def test_decision_follows_from_statuses():
    assert decide(["splnené"] * 7) == "Kvalifikovaný"
    assert decide(["splnené", "neznáme"]) == "Overiť"
    assert decide(["neznáme", "nesplnené"]) == "Vyradený"
    with pytest.raises(ValueError):
        decide([])


def test_verdict():
    good = build_verdict(facts(), ratings(), ICP)
    assert good.qualified and good.priority == "vysoká" and fit_score(good) == 100 and good.reasons == []
    big = build_verdict(facts(employee_groups=[298, 227]), ratings(), ICP)
    assert big.result == "Vyradený" and big.priority is None and "298 + 227 = 525" in big.reasons[0]
    unknown = build_verdict(facts(employee_groups=[]), ratings(), ICP)
    assert unknown.result == "Overiť" and fit_score(unknown) == 86


def test_exclusion_needs_a_source():
    bad = Rating(detail="vyrába lisované diely", status="nesplnené")
    silent = build_verdict(facts(makes_same_parts=None), ratings(competitor=bad), ICP)
    assert silent.qualified and "neuvádza" in silent.criteria[-1].detail
    assert build_verdict(facts(makes_same_parts=True), ratings(competitor=bad), ICP).result == "Vyradený"


def test_missing_quotes():
    text = "Sídlo máme v Brne.\nTím má  145 ľudí."
    assert missing_quotes(["Sídlo máme v Brne. Tím má 145 ľudí", "„tím má 145 ľudí“"], text) == []
    assert missing_quotes(["Tím má 150 ľudí"], text) == ["Tím má 150 ľudí"]
