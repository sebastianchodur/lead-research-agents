# Lead Research Agents

A web app that reads company websites and lets three AI agents decide which companies are worth contacting. Built for a fictional steel parts manufacturer, Modelová výroba s. r. o., whose ideal customer profile (ICP) is in [`icp.md`](icp.md).

Paste a list of websites. The app opens each site with Playwright, finds the "about us", "news" and "contact" pages, and passes the text to a LangGraph graph of three agents. The result is a ranked table: qualified, to check (something the ICP needs is not on the website) or rejected, with a fit score, the reason, and the quotes from the website every decision rests on.

![The app after evaluating 8 demo websites](docs/app.png)

## How it works

```mermaid
flowchart LR
    S([start]) --> R[Researcher<br>facts + quotes]
    R --> A[Analyst<br>rates the rules]
    A --> C[Code<br>limits + decision]
    C --> V{Reviewer}
    V -.approve.-> E([end])
    V -.facts wrong.-> R
    V -.rating wrong.-> A
```

- **Researcher** reads the company profile and extracts the facts: country of the headquarters, total number of employees, whether the company buys metal parts, an active exclusive supplier contract, liquidation, whether it is a competitor, signs of growth. Every fact comes with a verbatim quote.
- **Analyst** gets only the facts and the ICP and rates the rules that need judgement (industry, need for metal parts, exclusions) as met, not met or unknown, plus the priority.
- **Code** ([`rules.py`](rules.py)) adds up the headcount, compares headcount and country with the limits, and derives the decision from the rule statuses, so the decision can never contradict them. An exclusion the website does not mention counts as met. The fit score is the share of rules met.
- **Reviewer** checks facts and decision against the original profile. It approves, or hands the work back to the Researcher (facts do not match the text) or to the Analyst (a rating does not follow the ICP), with a note. At most 2 review rounds; a result that is still not approved is marked in the app. Quotes are checked by code: one that is not on the website word for word is pointed out.

Each agent is one Claude call with structured output, validated against a Pydantic model, so the graph state always holds typed data. The state uses LangGraph reducers to add up tokens and append to the log; the Reviewer's handoff is `Command(goto=...)`.

## Web app

```bash
uv run streamlit run app.py
```

- **Input:** website addresses, one per line. Prefilled with 8 demo websites of fictional companies (`demo_sites/`, served by the app on `localhost:8765`), so the app can be shown without publishing judgements about real companies.
- **Progress:** for each company the app shows which pages it reads and what each agent decided.
- **Result:** counts, a table sorted by result, priority and fit score, CSV download.
- **Detail:** every ICP rule with its status (met, not met, unknown) and why, the quotes from the website, the pages read and the full agent log.
- **ICP in the sidebar:** the rules can be edited in the app and apply to the next run. The country list and the headcount limits are read from the same text and shown below it; if they cannot be read, the app says so and does not start.

![Detail of a company whose website does not say how many people work there](docs/app_detail.png)

On the 8 demo websites the app returns what the answer key expects: 3 qualified, 4 rejected (headcount 298 + 227 over the limit, liquidation, headquarters in Hungary, a competitor) and 1 to check, whose website never mentions the headcount.

### Reading websites

[`scraper.py`](scraper.py) opens the start page and up to 4 pages on the same domain whose link looks like "o nás", "kontakt", "kariéra", "novinky" or their English versions, one page of each kind first. It checks `robots.txt` before every page, waits 1 second between pages and keeps at most 4,000 characters of text per page. Each page is passed to the Researcher with its address, so a quote can be traced back to the page.

Real websites rarely state everything the ICP asks about. The agents therefore mark a rule as **unknown** instead of guessing, and a company with nothing failed but something unknown goes to "to check". Two rules in the ICP came out of testing the app: an exclusion counts only when the website states it (no company writes "we are not in liquidation"), and only rules 1 to 4 can be unknown.

## Test data

Two sets of 24 fictional companies, each a short "About us" profile in Slovak, with the correct answers stored separately. Half of each set fits the ICP.

- **Easy** ([`generate_companies.py`](generate_companies.py)): facts stated plainly; traps are single sentences (19 employees, an exclusive contract, liquidation, a competitor).
- **Hard** ([`generate_hard.py`](generate_hard.py)): the deciding facts are phrased indirectly. Headcount split between office and site crews (the sum decides), a contract that already ended, a welding shop that was closed, a denied liquidation rumour, a sales office abroad, liquidation described as "the shareholders decided to dissolve the company", an exclusive contract described as "the only supplier until 2029", a growth plan that was postponed.

## Results

Claude Haiku 5.5, effort `low`, 4 companies at a time. The baseline is one agent that reads the profile and the ICP and decides in a single call. Facts and rules are counted one by one, 7 of each per company.

| Test set | Approach | Qualified yes/no | Priority | Facts | Rules | Tokens in / out |
|---|---|---|---|---|---|---|
| Hard, run 1 | 1 agent | 22 / 24 | 11 / 11 | | | 39,185 / 4,752 |
| Hard, run 2 | 1 agent | 23 / 24 | 11 / 11 | | | 39,185 / 4,718 |
| Hard, run 1 | 3 agents | 24 / 24 | 12 / 12 | 168 / 168 | 168 / 168 | 173,216 / 36,389 |
| Hard, run 2 | 3 agents | 24 / 24 | 12 / 12 | 168 / 168 | 168 / 168 | 173,483 / 35,781 |
| Hard, run 3 | 3 agents | 24 / 24 | 12 / 12 | 168 / 168 | 168 / 168 | 189,757 / 41,699 |
| Hard, run 4 | 3 agents | 24 / 24 | 12 / 12 | 168 / 168 | 168 / 168 | 173,274 / 35,836 |
| Hard, run 5 | 3 agents | 24 / 24 | 12 / 12 | 168 / 168 | 168 / 168 | 188,461 / 41,266 |
| Easy, run 1 | 3 agents | 24 / 24 | 12 / 12 | 168 / 168 | 168 / 168 | 185,998 / 36,989 |
| Easy, run 2 | 3 agents | 24 / 24 | 12 / 12 | 168 / 168 | 168 / 168 | 183,614 / 36,732 |

Priority is counted only for companies that both the model and the answer key call qualified.

The single agent qualified a company with 298 employees at headquarters and 227 in branches (525 in total, over the limit). In both runs it also rejected a suitable company from Žilina; in the saved run its own reasons say that the rules were met. Three agents use about 4.5x more input tokens; 24 companies cost roughly 4 US cents.

The test companies are short, fictional texts written for this project, and the agents were improved on the same set. The numbers show that the known mistakes are gone, not how accurate the app is on real websites.

### Right decision, wrong details

An earlier version already decided 24 / 24, and only that was measured. Counting every fact and rule over three runs showed what the total was hiding: 7 of 504 facts and 3 of 504 rule statuses were wrong. The country was "not stated" although the text said "Linz (Rakúsko)", and 525 employees were rated as within the limit of 500. A salesperson would see these in the detail of the company.

- The Researcher first copies the sentence about the headquarters, then names the country. It lists headcounts without adding them up.
- Sums, limits and the decision moved from the model to code.
- The facts now separate "the website denies it" from "the website does not mention it". Before, the Analyst wrote that a company "states it has no exclusive contract" when the website said nothing.

### What the Reviewer did

It sent back 4 of 120 companies in the five hard runs and 4 of 48 in the easy ones. All four hard cases were real mistakes: the Researcher had missed that the company sells the same parts, and without the review a competitor would have been qualified.

Two lessons from development:

- **Decision before reasoning gives false alarms.** In the first version the structured output had `decision` before `note`. The Reviewer sent 2 correct leads back and wrote in its own note that the decision was right. Putting `note` first, so the model writes the check before it decides, removed this.
- **It found an ambiguous test case.** It raised the priority of two companies whose profile said "since then we choose suppliers in a tender", reading it as "looking for a new supplier", which the ICP rewards. That reading is defensible, so the sentence in the test data was made unambiguous instead of tuning the agents to the answer key.

### Trial on real websites

The app was tried on 8 public company websites. There is no answer key for them, so this is not an accuracy measurement, and the companies and results are not published. It showed problems the fictional websites could not:

- The scraper took the first matching links, so several similar pages pushed out the contact page. It now reads one page of each kind first. For one company this found the headquarters and the headcount, both unknown before.
- Links were dropped when a website redirected to its `www` address. Found while preparing the trial and fixed.
- The Analyst called one company a competitor although the facts did not say so. Silence about an exclusion is now handled by code.
- Only 3 of the 8 websites stated the headcount on the pages read. Most suitable companies will therefore end up in "to check".

## Before using it on real companies

- Read only public pages, respect `robots.txt` and the site's terms, and keep the request rate low (the scraper does the first and the last by default).
- Treat the result as a suggestion for a salesperson, not a decision: the quotes are there so it can be checked in a minute.
- Headcount is often missing on websites (see the trial above); a company register would be a better source for it than the website.

## Running it

```bash
uv sync
uv run playwright install chromium
cp .env.example .env               # Anthropic API key
uv run pytest                      # 30 tests, no API calls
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

## Project structure

```
app.py                  Streamlit web app
scraper.py              reads company websites
agents.py               LangGraph graph: Researcher, Analyst, Reviewer
rules.py                limits, decision and quote check in code
icp.md                  ideal customer profile
run.py                  runs a test set and compares it with the answers
report.py               lead list in Markdown
generate_companies.py   easy test set
generate_hard.py        hard test set
make_demo_sites.py      demo websites from the hard set
demo_sites/             8 websites of fictional companies
data/, results/         test sets and saved results
tests/                  30 tests without API calls
learning/               LangGraph basics
```

## Learning experiments

[`learning/learn_langgraph.py`](learning/learn_langgraph.py) shows the mechanics without an LLM, on an order-approval example: state, nodes, a reducer, a conditional edge with a loop limit and a handoff with `Command`. It also prints the graph as a Mermaid diagram.

## Stack

Python 3.13, uv, LangGraph, Anthropic API (Claude Haiku 5.5, structured outputs), Pydantic, Playwright, Streamlit, pandas, Faker.

## Related projects

Part of a series of automation projects for a manufacturing company, all with fictional data or test websites:

- [invoice-data-pipeline](https://github.com/sebastianchodur/invoice-data-pipeline): reads PDF invoices with an LLM, validates them and loads them into PostgreSQL with a dashboard
- [policy-rag-assistant](https://github.com/sebastianchodur/policy-rag-assistant): answers questions about internal policies with citations (RAG)
- [price-monitor-agent](https://github.com/sebastianchodur/price-monitor-agent): a browser agent that checks prices in online shops every day
- [offer-generator](https://github.com/sebastianchodur/offer-generator): turns a customer's request into a priced offer that a salesperson approves
