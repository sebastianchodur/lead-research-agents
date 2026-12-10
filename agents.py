"""
Lead research with three agents in a LangGraph graph:

  Researcher  reads the company profile and pulls out the facts (with quotes).
  Analyst     rates the rules of the ideal customer profile (icp.md) that need
              judgement. Headcount, country and the final decision are worked
              out by code (rules.py).
  Reviewer    checks facts and ratings against the original text and either
              approves them or hands the work back to the Researcher or the
              Analyst with a note.

Each agent is one Claude call with structured output (a Pydantic model), so
the state always holds validated data, not free text. The review loop is
limited to MAX_ROUNDS.

single_agent() is the baseline: one call that reads the profile and the ICP
and decides at once, with no separate facts step, no code and no review.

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

from rules import Result, Status, check_country, check_size, decide, missing_quotes, read_limits

load_dotenv()

MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")
MAX_ROUNDS = 2
ICP = Path(__file__).with_name("icp.md").read_text(encoding="utf-8")
client = anthropic.Anthropic()


# ---------- what each agent returns ----------

class Facts(BaseModel):
    company_name: str = Field(description="názov firmy, ako ho uvádza text")
    industry: str = Field(description="odvetvie firmy vlastnými slovami z profilu")
    # the sentence first, the value after: the model copies the source before it interprets it
    headquarters: str | None = Field(description="doslovná časť textu o sídle alebo adrese firmy; null, ak v texte nie je")
    country: str | None = Field(description="krajina sídla krátkym slovenským názvom, napr. Slovensko, Nemecko; "
                                            "ak je uvedené iba mesto alebo adresa, krajina tohto mesta; null, ak sídlo nie je uvedené")
    employee_groups: list[int] = Field(
        description="počty zamestnancov, ktoré sa neprekrývajú a spolu dávajú celú firmu, napr. centrála a pobočky [120, 45]. "
                    "Ak text uvádza celkový počet, iba ten. Nesčítavaj. Prázdne, ak počet nie je uvedený")
    uses_metal_parts: bool | None = Field(description="používa oceľové/nerezové diely, konzoly, rámy; null ak text mlčí")
    # null and false differ: "the website says nothing" must not turn into "the company says it has no contract"
    exclusive_supplier_contract: bool | None = Field(
        description="platná exkluzívna zmluva na kovové diely; false, ak text hovorí, že neplatí alebo skončila; null ak text mlčí")
    in_liquidation: bool | None = Field(description="likvidácia alebo konkurz; false, ak to text popiera; null ak text mlčí")
    makes_same_parts: bool | None = Field(
        description="sama vyrába rovnaké kovové diely pre iných (konkurent); false, ak to text popiera; null ak text mlčí")
    growth_signal: bool = Field(description="práve rozširuje výrobu, otvára prevádzku alebo hľadá dodávateľa; "
                                            "rast tržieb v minulosti ani odložený plán sa nepočíta")
    evidence: list[str] = Field(description="doslovné citáty z profilu, ktoré fakty dokladajú")


class Rating(BaseModel):
    detail: str = Field(description="jedna veta, na čom status stojí")
    status: Status = Field(
        description="splnené = firma je v poriadku podľa tohto pravidla (pri vylučujúcom pravidle: dôvod nenastal); "
                    "nesplnené = pravidlo lead vyraďuje; neznáme = údaj chýba")


class Ratings(BaseModel):
    """What the Analyst returns: only the rules that need judgement, each exactly once."""
    industry: Rating = Field(description="Odvetvie")
    metal_parts: Rating = Field(description="Potreba kovových dielov")
    exclusive_contract: Rating = Field(description="Exkluzívna zmluva s iným dodávateľom")
    liquidation: Rating = Field(description="Likvidácia alebo konkurz")
    competitor: Rating = Field(description="Konkurent")
    priority: Literal["vysoká", "bežná"] = Field(description="priorita podľa ICP, keby bol lead kvalifikovaný")


class Criterion(BaseModel):
    rule: str
    status: Status
    detail: str


class Verdict(BaseModel):
    """Put together by build_verdict(), not by a model."""
    criteria: list[Criterion]
    result: Result
    priority: Literal["vysoká", "bežná"] | None      # only for qualified leads

    @property
    def qualified(self) -> bool:
        return self.result == "Kvalifikovaný"

    def with_status(self, status: Status) -> list[Criterion]:
        return [c for c in self.criteria if c.status == status]

    @property
    def reasons(self) -> list[str]:
        return [f"{c.rule}: {c.detail}" for c in self.with_status("nesplnené")]


class SingleVerdict(BaseModel):
    """Output of the one-agent baseline."""
    reasons: list[str] = Field(description="ktoré pravidlá ICP lead nespĺňa; prázdne ak je kvalifikovaný")
    qualified: bool = Field(description="true len ak sú všetky pravidlá splnené")
    priority: Literal["vysoká", "bežná"] | None = Field(description="len pre kvalifikované, inak null")


class Review(BaseModel):
    # the note comes first: the model writes its check before it picks a decision.
    # With the decision first it sometimes returned work and then concluded it was right.
    note: str = Field(description="kontrola faktov a rozhodnutia; ak niečo nesedí, čo presne opraviť")
    decision: Literal["approve", "redo_research", "redo_analysis"] = Field(
        description="approve, ak kontrola nenašla chybu vo faktoch ani v stavoch pravidiel")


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


def build_verdict(facts: Facts, ratings: Ratings, icp: str) -> Verdict:
    """Joins the rules checked by code with the Analyst's ratings and derives the decision."""
    limits = read_limits(icp)

    def exclusion(fact: bool | None, rating: Rating) -> tuple[Status, str]:
        # the ICP counts an exclusion only when the source states it, so silence is not left to the model
        if fact is None:
            return "splnené", "Zdroj to neuvádza, overiť pri prvom kontakte."
        return rating.status, rating.detail

    rows = [("Odvetvie", ratings.industry.status, ratings.industry.detail),
            ("Sídlo", *check_country(facts.country, limits)),
            ("Veľkosť", *check_size(facts.employee_groups, limits)),
            ("Kovové diely", ratings.metal_parts.status, ratings.metal_parts.detail),
            ("Exkluzívna zmluva", *exclusion(facts.exclusive_supplier_contract, ratings.exclusive_contract)),
            ("Likvidácia", *exclusion(facts.in_liquidation, ratings.liquidation)),
            ("Konkurent", *exclusion(facts.makes_same_parts, ratings.competitor))]
    criteria = [Criterion(rule=r, status=s, detail=d) for r, s, d in rows]
    result = decide([c.status for c in criteria])
    return Verdict(criteria=criteria, result=result, priority=ratings.priority if result == "Kvalifikovaný" else None)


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
            "log": [f"researcher: {facts.country}, {'+'.join(map(str, facts.employee_groups)) or '?'} ľudí, kovové diely={facts.uses_metal_parts}"]}


def analyst(state: LeadState) -> dict:
    ratings, t_in, t_out = ask(
        "Si analytik obchodu. Podľa ICP ohodnoť odvetvie, potrebu kovových dielov a tri vylučujúce pravidlá "
        "a urč prioritu. Krajinu a veľkosť neposudzuj, tie kontroluje program. "
        "Rozhoduj len podľa faktov, ktoré dostaneš; null znamená, že zdroj o tom mlčí. "
        "Chýbajúce odvetvie alebo potreba dielov je neznáme, nie nesplnené. Vylučujúce pravidlo je pri null splnené "
        "a detail má povedať, že to zdroj neuvádza, nie že to firma potvrdila.",
        with_feedback(f"ICP:\n{state['icp']}\n\nFAKTY O FIRME (JSON):\n{state['facts'].model_dump_json(indent=1)}", state),
        Ratings,
    )
    verdict = build_verdict(state["facts"], ratings, state["icp"])
    label = verdict.result
    if verdict.qualified:
        label += f" (priorita {verdict.priority})"
    elif rules := verdict.with_status("nesplnené") or verdict.with_status("neznáme"):
        label += ": " + ", ".join(c.rule for c in rules)
    return {"verdict": verdict, "tokens_in": t_in, "tokens_out": t_out, "log": [f"analyst: {label}"]}


def reviewer(state: LeadState) -> Command[Literal["researcher", "analyst", "__end__"]]:
    review, t_in, t_out = ask(
        "Si kontrolór kvality. Porovnaj fakty a stavy pravidiel s pôvodným profilom a s ICP. "
        "approve = všetko sedí. redo_research = fakt nezodpovedá textu alebo chýba, hoci v texte je (napíš ktorý). "
        "redo_analysis = fakty sedia, ale stav pravidla alebo priorita je podľa ICP zle (napíš prečo). "
        "Prácu vráť aj vtedy, keď chyba nemení konečný výsledok, obchodník totiž vidí každé pravidlo. "
        "Nevracaj ju kvôli formulácii. Výsledok, veľkosť a krajinu počíta program z faktov, pri nich kontroluj iba fakty. "
        "Priorita je vyplnená iba pri kvalifikovanom leade.",
        f"ICP:\n{state['icp']}\n\nPROFIL FIRMY:\n{state['profile']}\n\n"
        f"FAKTY:\n{state['facts'].model_dump_json(indent=1)}\n\n"
        f"CITÁTY, KTORÉ V TEXTE DOSLOVA NIE SÚ: {missing_quotes(state['facts'].evidence, state['profile']) or 'žiadne'}\n\n"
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


def single_agent(company_id: str) -> tuple[SingleVerdict, int, int]:
    return ask(
        "Si analytik obchodu. Prečítaj profil firmy a podľa ICP rozhodni, či je lead kvalifikovaný, "
        "urč prioritu a vymenuj všetky nesplnené pravidlá.",
        f"ICP:\n{ICP}\n\nPROFIL FIRMY:\n{load_profile(company_id)}",
        SingleVerdict,
    )


def initial_state(company_id: str, profile: str, icp: str = ICP) -> LeadState:
    return {"company_id": company_id, "profile": profile, "icp": icp, "facts": None, "verdict": None,
            "review": None, "feedback": "", "rounds": 0, "tokens_in": 0, "tokens_out": 0, "log": []}


def fit_score(verdict: Verdict) -> int:
    """Share of ICP rules met, in %. Unknown counts as not met."""
    return round(100 * len(verdict.with_status("splnené")) / len(verdict.criteria))


def run_lead(company_id: str) -> LeadState:
    return app.invoke(initial_state(company_id, load_profile(company_id)))


if __name__ == "__main__":
    result = run_lead(sys.argv[1] if len(sys.argv) > 1 else "L01")
    for line in result["log"]:
        print(line)
    print(f"tokeny: vstup {result['tokens_in']}, výstup {result['tokens_out']}")
