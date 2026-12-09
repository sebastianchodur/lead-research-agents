"""
Lead research with three agents in a LangGraph graph:

  Researcher  reads the company profile and pulls out the facts (with quotes).
  Analyst     applies the ideal customer profile (icp.md) to those facts.
  Reviewer    checks both against the original text and either approves the
              lead or hands it back to the Researcher or the Analyst with a note.

Each agent is one Claude call with structured output (a Pydantic model), so
the state always holds validated data, not free text. The review loop is
limited to MAX_ROUNDS.

single_agent() is the baseline: one call that reads the profile and the ICP
and decides at once, with no separate facts step and no review.

Run one company:  uv run agents.py L07      (H01..H24 = the harder set)
"""

import operator
import os
import sys
from pathlib import Path
from typing import Annotated, Literal, TypedDict

import anthropic
from dotenv import load_dotenv
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import BaseModel, Field

load_dotenv()

MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")
MAX_ROUNDS = 2
ICP = Path(__file__).with_name("icp.md").read_text(encoding="utf-8")
client = anthropic.Anthropic()


# ---------- what each agent returns ----------

class Facts(BaseModel):
    company_name: str = Field(description="názov firmy, ako ho uvádza text")
    industry: str = Field(description="odvetvie firmy vlastnými slovami z profilu")
    country: str = Field(description="krajina sídla firmy; 'neuvedené', ak to text neuvádza")
    employees: int | None = Field(description="počet zamestnancov spolu, null ak nie je uvedený")
    uses_metal_parts: bool | None = Field(description="nakupuje oceľové/nerezové diely, konzoly, rámy; null ak text mlčí")
    exclusive_supplier_contract: bool = Field(description="platná exkluzívna zmluva; false, ak text nič také neuvádza")
    in_liquidation: bool = Field(description="false, ak text nič také neuvádza")
    makes_same_parts: bool = Field(description="sama vyrába rovnaké kovové diely pre iných (konkurent)")
    growth_signal: bool = Field(description="rozširuje výrobu, otvára prevádzku alebo hľadá dodávateľa")
    evidence: list[str] = Field(description="doslovné citáty z profilu, ktoré fakty dokladajú")


class Criterion(BaseModel):
    rule: str = Field(description="krátky názov pravidla z ICP, napr. Odvetvie, Sídlo, Veľkosť, Kovové diely, "
                                  "Exkluzívna zmluva, Likvidácia, Konkurent")
    status: Literal["splnené", "nesplnené", "neznáme"] = Field(
        description="splnené = firma je v poriadku podľa tohto pravidla (pri vylučujúcom pravidle: dôvod nenastal); "
                    "nesplnené = pravidlo lead vyraďuje (napr. 525 zamestnancov pri limite 500)")
    detail: str = Field(description="jedna veta, na čom status stojí")


class Verdict(BaseModel):
    # criteria first, decision after: same lesson as with the Reviewer
    criteria: list[Criterion] = Field(description="každé pravidlo ICP vrátane vylučujúcich, každé raz")
    qualified: bool = Field(description="true len ak sú všetky kritériá splnené")
    needs_check: bool = Field(description="true, ak nič nie je nesplnené, ale niektoré kritérium je neznáme")
    priority: Literal["vysoká", "bežná"] | None = Field(description="len pre kvalifikované, inak null")
    reasons: list[str] = Field(description="ktoré pravidlá ICP lead nespĺňa; prázdne ak je kvalifikovaný")


class Review(BaseModel):
    # the note comes first: the model writes its check before it picks a decision.
    # With the decision first it sometimes returned work and then concluded it was right.
    note: str = Field(description="kontrola faktov a rozhodnutia; ak niečo nesedí, čo presne opraviť")
    decision: Literal["approve", "redo_research", "redo_analysis"] = Field(
        description="approve, ak kontrola nenašla chybu, ktorá mení výsledok")


# ---------- shared state ----------

class LeadState(TypedDict):
    company_id: str
    profile: str
    icp: str                    # rules can be edited in the app, so they travel in the state
    facts: Facts | None
    verdict: Verdict | None
    review: Review | None
    feedback: str               # note from the Reviewer for the next attempt
    rounds: int
    tokens_in: Annotated[int, operator.add]
    tokens_out: Annotated[int, operator.add]
    log: Annotated[list[str], operator.add]


def ask(system: str, user: str, schema: type[BaseModel]):
    response = client.messages.parse(
        model=MODEL,
        max_tokens=4000,
        output_config={"effort": "low"},
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format=schema,
    )
    return response.parsed_output, response.usage.input_tokens, response.usage.output_tokens


def with_feedback(text: str, state: LeadState) -> str:
    if state["feedback"]:
        text += f"\n\nPOZNÁMKA OD KONTROLÓRA K PREDCHÁDZAJÚCEMU POKUSU:\n{state['feedback']}"
    return text


# ---------- agents (graph nodes) ----------

def researcher(state: LeadState) -> dict:
    facts, t_in, t_out = ask(
        "Si researcher B2B leadov. Z profilu firmy vytiahni fakty. Uvádzaj len to, čo v texte naozaj je, "
        "a ku každému dôležitému faktu pridaj doslovný citát. Nič neodhaduj.",
        with_feedback(f"PROFIL FIRMY:\n{state['profile']}", state),
        Facts,
    )
    return {"facts": facts, "tokens_in": t_in, "tokens_out": t_out,
            "log": [f"researcher: {facts.country}, {facts.employees} ľudí, kovové diely={facts.uses_metal_parts}"]}


def analyst(state: LeadState) -> dict:
    verdict, t_in, t_out = ask(
        "Si analytik obchodu. Pre každé pravidlo ICP urč, či je splnené, nesplnené alebo neznáme, "
        "potom rozhodni, či je lead kvalifikovaný, urč prioritu a vymenuj nesplnené pravidlá. "
        "Rozhoduj len podľa faktov, ktoré dostaneš. Chýbajúci údaj je neznámy, nie nesplnený: "
        "lead bez nesplneného pravidla, ale s neznámym, nie je kvalifikovaný a má needs_check=true.",
        with_feedback(f"ICP:\n{state['icp']}\n\nFAKTY O FIRME (JSON):\n{state['facts'].model_dump_json(indent=1)}", state),
        Verdict,
    )
    if verdict.qualified:
        label = f"ÁNO ({verdict.priority})"
    elif verdict.needs_check:
        label = "overiť: " + ", ".join(c.rule for c in verdict.criteria if c.status == "neznáme")
    else:
        label = "nie: " + "; ".join(verdict.reasons)
    return {"verdict": verdict, "tokens_in": t_in, "tokens_out": t_out, "log": [f"analyst: {label}"]}


def reviewer(state: LeadState) -> Command[Literal["researcher", "analyst", "__end__"]]:
    review, t_in, t_out = ask(
        "Si kontrolór kvality. Porovnaj fakty a rozhodnutie s pôvodným profilom a s ICP. "
        "approve = všetko sedí. redo_research = fakty nezodpovedajú textu (napíš ktoré). "
        "redo_analysis = fakty sedia, ale rozhodnutie podľa ICP je zlé (napíš prečo). "
        "Prácu vráť len vtedy, keď chyba mení výsledok (kvalifikovaný áno/nie alebo prioritu), "
        "nie kvôli formulácii dôvodov. Skontroluj aj, či stav každého kritéria zodpovedá rozhodnutiu: "
        "nekvalifikovaný lead bez needs_check musí mať aspoň jedno kritérium nesplnené.",
        f"ICP:\n{state['icp']}\n\nPROFIL FIRMY:\n{state['profile']}\n\n"
        f"FAKTY:\n{state['facts'].model_dump_json(indent=1)}\n\n"
        f"ROZHODNUTIE:\n{state['verdict'].model_dump_json(indent=1)}",
        Review,
    )
    rounds = state["rounds"] + 1
    update = {"review": review, "rounds": rounds, "feedback": review.note,
              "tokens_in": t_in, "tokens_out": t_out,
              "log": [f"reviewer (kolo {rounds}): {review.decision} – {review.note}"]}
    # handoff: the Reviewer decides who continues; after MAX_ROUNDS the last verdict stands
    if review.decision == "approve" or rounds >= MAX_ROUNDS:
        return Command(update=update, goto=END)
    return Command(update=update, goto="researcher" if review.decision == "redo_research" else "analyst")


graph = StateGraph(LeadState)
graph.add_node("researcher", researcher)
graph.add_node("analyst", analyst)
graph.add_node("reviewer", reviewer)
graph.add_edge(START, "researcher")
graph.add_edge("researcher", "analyst")
graph.add_edge("analyst", "reviewer")
app = graph.compile()


def load_profile(company_id: str) -> str:
    folder = "companies_hard" if company_id.startswith("H") else "companies"
    return Path(f"data/{folder}/{company_id}.md").read_text(encoding="utf-8")


def single_agent(company_id: str) -> tuple[Verdict, int, int]:
    return ask(
        "Si analytik obchodu. Prečítaj profil firmy a podľa ICP rozhodni, či je lead kvalifikovaný, "
        "urč prioritu a vymenuj všetky nesplnené pravidlá.",
        f"ICP:\n{ICP}\n\nPROFIL FIRMY:\n{load_profile(company_id)}",
        Verdict,
    )


def initial_state(company_id: str, profile: str, icp: str = ICP) -> LeadState:
    return {"company_id": company_id, "profile": profile, "icp": icp, "facts": None, "verdict": None,
            "review": None, "feedback": "", "rounds": 0, "tokens_in": 0, "tokens_out": 0, "log": []}


def fit_score(verdict: Verdict) -> int:
    """Share of ICP rules met, in %. Unknown counts as not met."""
    if not verdict.criteria:
        return 0
    return round(100 * sum(c.status == "splnené" for c in verdict.criteria) / len(verdict.criteria))


def run_lead(company_id: str) -> LeadState:
    return app.invoke(initial_state(company_id, load_profile(company_id)))


if __name__ == "__main__":
    result = run_lead(sys.argv[1] if len(sys.argv) > 1 else "L01")
    for line in result["log"]:
        print(line)
    print(f"tokeny: vstup {result['tokens_in']}, výstup {result['tokens_out']}")
