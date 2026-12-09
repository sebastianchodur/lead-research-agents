# Lead Research Agents

Three AI agents in a LangGraph graph that research B2B leads and decide which ones are worth contacting. Built for a fictional steel parts manufacturer, Modelová výroba s. r. o., whose ideal customer profile is in [`icp.md`](icp.md).

Work in progress: this is the first version of the graph. The next step is harder test data, so the review loop gets real work to do.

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

- **Researcher** reads the company profile and extracts the facts: industry, country, number of employees, whether the company buys metal parts, an exclusive supplier contract, liquidation, whether it is a competitor, signs of growth. Every fact comes with a verbatim quote from the text.
- **Analyst** gets only the facts and the ICP and decides: qualified or not, priority, and which rules are not met.
- **Reviewer** compares facts and decision with the original profile. It approves, or hands the work back to the Researcher (the facts do not match the text) or to the Analyst (the decision does not follow the ICP), with a note on what to fix. At most 2 review rounds.

Each agent is one Claude call with structured output: the answer is validated against a Pydantic model, so the graph state always holds typed data. The shared state uses LangGraph reducers to add up tokens and append to the log; the Reviewer's handoff uses `Command(goto=...)`.

## Test data

[`generate_companies.py`](generate_companies.py) creates 24 fictional companies, each a short profile written as prose, like the "About us" page of a website, and stores the correct answer in `data/ground_truth.json`. Half of them fit the ICP. The rest fail on one or more rules, some only through a single sentence: 19 employees, an exclusive five-year contract with another supplier, liquidation, or making the same parts in-house.

## Results

First run on all 24 companies, Claude Haiku 5.5, effort `low`:

| Metric | Result |
|---|---|
| Qualified yes/no | 24 / 24 |
| Priority of qualified leads | 12 / 12 |
| Reviewer sent work back | 0 times |
| Time | 140 s |
| Tokens (input / output) | 105,295 / 15,583 |

The output is in [`results/qualified_leads.md`](results/qualified_leads.md) and, with reasons and quotes for every company, in [`results/leads.json`](results/leads.json).

What this does not show yet: the profiles state facts plainly, so the Researcher never got anything wrong and the review loop was never used. A test set with vaguer wording ("about two dozen people", a contract that already expired) is the next step, to see whether the Reviewer catches mistakes.

## Running it

```bash
uv sync
cp .env.example .env              # Anthropic API key
uv run generate_companies.py      # 24 companies + correct answers
uv run agents.py L20              # one company, prints what each agent did
uv run run.py                     # all 24, accuracy, results/
```

## LangGraph basics

[`learning/learn_langgraph.py`](learning/learn_langgraph.py) shows the mechanics without an LLM, on an order-approval example: state, nodes, a reducer, a conditional edge with a loop limit and a handoff with `Command`. It also prints the graph as a Mermaid diagram.

## Stack

Python 3.13, uv, LangGraph, Anthropic API (Claude Haiku 5.5, structured outputs), Pydantic, Faker.
