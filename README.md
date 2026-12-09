# Lead Research Agents

Three AI agents in a LangGraph graph that research B2B leads and decide which ones are worth contacting. Built for a fictional steel parts manufacturer, Modelová výroba s. r. o., whose ideal customer profile is in [`icp.md`](icp.md). The output is a list of qualified leads, ranked by priority, with the quotes each decision rests on: [`results/qualified_leads_hard.md`](results/qualified_leads_hard.md).

## How it works

```mermaid
flowchart LR
    S([start]) --> R[Researcher<br>facts + quotes]
    R --> A[Analyst<br>applies the ICP]
    A --> V{Reviewer}
    V -.approve.-> E([end])
    V -.facts wrong.-> R
    V -.decision wrong.-> A
```

- **Researcher** reads the company profile and extracts the facts: country of the headquarters, total number of employees, whether the company buys metal parts, an active exclusive supplier contract, liquidation, whether it is a competitor, signs of growth. Every fact comes with a verbatim quote.
- **Analyst** gets only the facts and the ICP and decides: qualified or not, priority, and which rules are not met.
- **Reviewer** checks facts and decision against the original profile. It approves, or hands the work back to the Researcher (facts do not match the text) or to the Analyst (decision does not follow the ICP), with a note. At most 2 review rounds.

Each agent is one Claude call with structured output, validated against a Pydantic model, so the graph state always holds typed data. The state uses LangGraph reducers to add up tokens and append to the log; the Reviewer's handoff is `Command(goto=...)`.

## Test data

Two sets of 24 fictional companies, each a short "About us" profile in Slovak, with the correct answers stored separately. Half of each set fits the ICP.

- **Easy** ([`generate_companies.py`](generate_companies.py)): facts stated plainly; traps are single sentences (19 employees, an exclusive contract, liquidation, a competitor).
- **Hard** ([`generate_hard.py`](generate_hard.py)): the deciding facts are phrased indirectly. Headcount split between office and site crews (the sum decides), a contract that already ended, a welding shop that was closed, a denied liquidation rumour, a sales office abroad, liquidation described as "the shareholders decided to dissolve the company", an exclusive contract described as "the only supplier until 2029", a growth plan that was postponed.

## Results

Claude Haiku 5.5, effort `low`. The baseline is one agent that reads the profile and the ICP and decides in a single call.

| Test set | Approach | Qualified yes/no | Priority | Time | Tokens in / out |
|---|---|---|---|---|---|
| Easy | 3 agents | 24 / 24 | 12 / 12 | 134 s | 112,934 / 15,483 |
| Hard, run 1 | 1 agent | 21 / 24 | 10 / 10 | 36 s | 35,033 / 3,367 |
| Hard, run 2 | 1 agent | 23 / 24 | 11 / 11 | 40 s | 35,033 / 3,698 |
| Hard, run 1 | 3 agents | 24 / 24 | 12 / 12 | 154 s | 114,895 / 20,559 |
| Hard, run 2 | 3 agents | 24 / 24 | 12 / 12 | 162 s | 114,953 / 21,503 |

Priority is counted only for companies that both the model and the answer key call qualified.

The single agent failed where a fact had to be worked out first. It qualified a company with 298 employees at headquarters and 227 in branches (525 in total, over the limit), and it rejected a company based in Žilina because it also has an office in Hungary, while its own reason said the headquarters is what counts. With three agents the Researcher writes the total and the headquarters country into the facts before anyone decides, and these mistakes did not occur. The price is about 3.3x more input tokens and 4x the time; for 24 companies that is roughly 2 US cents.

### What the Reviewer did

In the final runs the Reviewer approved everything in the first round, so the accuracy gain comes from splitting extraction from the decision, not from the review loop. Two things it showed during development:

- **Decision before reasoning gives false alarms.** In the first version the structured output had `decision` before `note`. The Reviewer sent 2 correct leads back and wrote in its own note that the decision was right. Putting `note` first, so the model writes the check before it decides, removed this.
- **It found an ambiguous test case.** It raised the priority of two companies whose profile said "since then we choose suppliers in a tender", reading it as "looking for a new supplier", which the ICP rewards. That reading is defensible, so the sentence in the test data was made unambiguous instead of tuning the agents to the answer key.

## Running it

```bash
uv sync
cp .env.example .env               # Anthropic API key
uv run generate_companies.py       # easy set
uv run generate_hard.py            # hard set
uv run agents.py H10               # one company, prints what each agent did
uv run run.py --hard               # hard set, 3 agents -> results/
uv run run.py --hard --single      # hard set, 1 agent (baseline)
```

`run.py` writes the full results (verdict, reasons, quotes, agent log) to `results/*.json` and the lead list to `results/qualified_leads_*.md` via [`report.py`](report.py).

## LangGraph basics

[`learning/learn_langgraph.py`](learning/learn_langgraph.py) shows the mechanics without an LLM, on an order-approval example: state, nodes, a reducer, a conditional edge with a loop limit and a handoff with `Command`. It also prints the graph as a Mermaid diagram.

## Stack

Python 3.13, uv, LangGraph, Anthropic API (Claude Haiku 5.5, structured outputs), Pydantic, Faker.
