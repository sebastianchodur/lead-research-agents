# Lead Research Agents

A web app that reads company websites and lets three AI agents decide which companies are worth contacting. Built for a fictional steel parts manufacturer, Modelová výroba s. r. o., whose ideal customer profile (ICP) is in [`icp.md`](icp.md).

Paste a list of websites. The app opens each site with Playwright, finds the "about us", "news" and "contact" pages, and passes the text to a LangGraph graph of three agents. The result is a ranked table: qualified, to check (something the ICP needs is not on the website) or rejected, with a fit score, the reason, and the quotes from the website every decision rests on.

![The app after evaluating 8 demo websites](docs/app.png)

## Web app

```bash
uv run streamlit run app.py
```

- **Input:** website addresses, one per line. Prefilled with 8 demo websites of fictional companies (`demo_sites/`, served by the app on `localhost:8765`), so the app can be shown without publishing judgements about real companies.
- **Progress:** for each company the app shows which pages it reads and what each agent decided.
- **Result:** counts, a table sorted by result, priority and fit score, CSV download.
- **Detail:** every ICP rule with its status (met, not met, unknown) and why, the quotes from the website, the pages read and the full agent log.
- **ICP in the sidebar:** the rules can be edited in the app; the agents use the edited text for the next run.

![Detail of a company whose website does not say how many people work there](docs/app_detail.png)

On the 8 demo websites the app returns what the answer key expects: 3 qualified, 4 rejected (headcount 298 + 227 over the limit, liquidation, headquarters in Hungary, a competitor) and 1 to check, whose website never mentions the headcount.

### Reading websites

[`scraper.py`](scraper.py) opens the start page and up to 4 pages on the same domain whose link looks like "o nás", "kontakt", "kariéra", "novinky" or their English versions. It checks `robots.txt` before every page, waits 1 second between pages and keeps at most 4,000 characters of text per page. Each page is passed to the Researcher with its address, so a quote can be traced back to the page.

Real websites rarely state everything the ICP asks about. The agents therefore mark a rule as **unknown** instead of guessing, and a company with nothing failed but something unknown goes to "to check". Two rules in the ICP came out of testing the app: an exclusion counts only when the website states it (no company writes "we are not in liquidation"), and only rules 1 to 4 can be unknown.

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
- **Analyst** gets only the facts and the ICP, rates every rule as met, not met or unknown, then decides: qualified, to check or not, and the priority. The fit score in the app is the share of rules met.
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
| Hard, run 3 | 3 agents, per-rule ratings | 24 / 24 | 12 / 12 | 223 s | 168,025 / 37,675 |

Run 3 is the version used by the app: the Analyst rates every rule separately, which costs about 45 % more tokens.

Priority is counted only for companies that both the model and the answer key call qualified.

The single agent failed where a fact had to be worked out first. It qualified a company with 298 employees at headquarters and 227 in branches (525 in total, over the limit), and it rejected a company based in Žilina because it also has an office in Hungary, while its own reason said the headquarters is what counts. With three agents the Researcher writes the total and the headquarters country into the facts before anyone decides, and these mistakes did not occur. The price is about 3.3x more input tokens and 4x the time; for 24 companies that is roughly 2 US cents.

### What the Reviewer did

In the final runs the Reviewer approved everything in the first round, so the accuracy gain comes from splitting extraction from the decision, not from the review loop. Two things it showed during development:

- **Decision before reasoning gives false alarms.** In the first version the structured output had `decision` before `note`. The Reviewer sent 2 correct leads back and wrote in its own note that the decision was right. Putting `note` first, so the model writes the check before it decides, removed this.
- **It found an ambiguous test case.** It raised the priority of two companies whose profile said "since then we choose suppliers in a tender", reading it as "looking for a new supplier", which the ICP rewards. That reading is defensible, so the sentence in the test data was made unambiguous instead of tuning the agents to the answer key.

## Running it

```bash
uv sync
uv run playwright install chromium
cp .env.example .env               # Anthropic API key
uv run streamlit run app.py        # web app
uv run scraper.py <url>            # just read one website
uv run generate_companies.py       # easy set
uv run generate_hard.py            # hard set
uv run make_demo_sites.py          # demo websites from the hard set
uv run agents.py H10               # one company, prints what each agent did
uv run run.py --hard               # hard set, 3 agents -> results/
uv run run.py --hard --single      # hard set, 1 agent (baseline)
```

`run.py` writes the full results (verdict, reasons, quotes, agent log) to `results/*.json` and the lead list to `results/qualified_leads_*.md` via [`report.py`](report.py).

## LangGraph basics

[`learning/learn_langgraph.py`](learning/learn_langgraph.py) shows the mechanics without an LLM, on an order-approval example: state, nodes, a reducer, a conditional edge with a loop limit and a handoff with `Command`. It also prints the graph as a Mermaid diagram.

## Stack

Python 3.13, uv, LangGraph, Anthropic API (Claude Haiku 5.5, structured outputs), Pydantic, Playwright, Streamlit, pandas, Faker.

## Before using it on real companies

- Read only public pages, respect `robots.txt` and the site's terms, and keep the request rate low (the scraper does the first and the last by default).
- Treat the result as a suggestion for a salesperson, not a decision: the quotes are there so it can be checked in a minute.
- Headcount is often missing on websites; a company register would be a better source for it than the website.
