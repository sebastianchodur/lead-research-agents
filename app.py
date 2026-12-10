"""
Web app for the lead research: paste company websites, the app reads them,
the three agents evaluate each company against the ideal customer profile,
and the results come back as a ranked table with the reasons and quotes.

The demo websites of fictional companies (demo_sites/) are served on
http://localhost:8765 so the app works without touching real companies.

Run:  uv run streamlit run app.py
"""

import functools
import http.server
import socket
import threading
from pathlib import Path

import pandas as pd
import streamlit as st

from agents import ICP, app as graph, fit_score, initial_state
from rules import missing_quotes, read_limits
from scraper import as_profile, fetch_company

DEMO_PORT = 8765
DEMO_DIR = Path(__file__).with_name("demo_sites")
ORDER = {"Kvalifikovaný": 0, "Overiť": 1, "Vyradený": 2}
COLORS = {"Kvalifikovaný": "background-color:#e3f1e5", "Overiť": "background-color:#fdf1d6",
          "Vyradený": "color:#6b6b6b"}


@st.cache_resource
def demo_server() -> str:
    """Serves demo_sites/ once per app process."""
    with socket.socket() as s:
        busy = s.connect_ex(("localhost", DEMO_PORT)) == 0
    if not busy:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DEMO_DIR))
        handler.log_message = lambda *args: None
        server = http.server.ThreadingHTTPServer(("localhost", DEMO_PORT), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://localhost:{DEMO_PORT}"


def demo_urls() -> list[str]:
    import json
    sites = json.loads((DEMO_DIR / "sites.json").read_text(encoding="utf-8"))
    return [f"{demo_server()}/{s['path']}" for s in sites]


def evaluate(url: str, icp: str, box) -> dict:
    """Reads one website and runs the agents on it, writing progress into the status box."""
    site = fetch_company(url, on_page=lambda u: box.write(f"Čítam {u}"))
    if site["error"] or not site["pages"]:
        return {"url": url, "error": site["error"] or "web sa nepodarilo načítať"}
    box.write(f"Prečítané stránky: {len(site['pages'])}")
    state = initial_state(url, as_profile(site), icp)
    final = dict(state)
    names = {"researcher": "Researcher", "analyst": "Analyst", "reviewer": "Reviewer"}
    for update in graph.stream(state, stream_mode="updates"):
        for node, changes in update.items():
            for line in changes.get("log", []):
                box.write(f"{names[node]}: {line.split(': ', 1)[-1][:160]}")
            for key, value in changes.items():
                final[key] = final[key] + value if key in ("log", "tokens_in", "tokens_out") else value
    v = final["verdict"]
    return {"url": url, "error": None, "name": final["facts"].company_name, "result": v.result,
            "priority": v.priority, "score": fit_score(v), "reasons": v.reasons, "criteria": v.criteria,
            "evidence": final["facts"].evidence,
            "missing_quotes": missing_quotes(final["facts"].evidence, final["profile"]),
            "approved": final["review"].decision == "approve", "note": final["review"].note, "pages": [p["url"] for p in site["pages"]],
            "log": final["log"], "tokens": final["tokens_in"] + final["tokens_out"]}


st.set_page_config(page_title="Výskum B2B leadov", layout="wide")
st.title("Výskum B2B leadov")
st.write("Vložte weby firiem. Aplikácia ich prečíta, traja AI agenti každú firmu porovnajú s profilom "
         "ideálneho zákazníka a výsledok zoradia od najvhodnejšej.")

with st.sidebar:
    st.subheader("Profil ideálneho zákazníka")
    icp = st.text_area("Pravidlá, podľa ktorých agenti rozhodujú", ICP, height=420)
    try:
        limits = read_limits(icp)
        st.caption(f"Program kontroluje: {', '.join(limits.countries)}; "
                   f"{limits.min_employees} až {limits.max_employees} zamestnancov.")
    except ValueError as e:
        limits = None
        st.error(str(e))
    st.caption("Zmena platí pre ďalšie vyhodnotenie. Agenti: Researcher, Analyst, Reviewer (Claude Haiku).")

urls_text = st.text_area("Weby firiem, jedna adresa na riadok", "\n".join(demo_urls()), height=200,
                         help="Predvyplnené sú ukážkové weby fiktívnych firiem.")
if st.button("Vyhodnotiť", type="primary", disabled=limits is None):
    urls = [u.strip() for u in urls_text.splitlines() if u.strip()]
    results = []
    progress = st.progress(0.0, text="Vyhodnocujem")
    for i, url in enumerate(urls):
        with st.status(url, expanded=False) as box:
            try:
                r = evaluate(url, icp, box)
            except Exception as e:                     # one bad website must not stop the rest
                r = {"url": url, "error": str(e).splitlines()[0]}
            label = r["error"] and f"{url} – chyba: {r['error']}" or f"{r['name']} – {r['result']}"
            box.update(label=label, state="error" if r["error"] else "complete")
        results.append(r)
        progress.progress((i + 1) / len(urls), text=f"Vyhodnotené {i + 1} z {len(urls)}")
    st.session_state["results"] = results

results = st.session_state.get("results")
if results:
    ok = [r for r in results if not r["error"]]
    ok.sort(key=lambda r: (ORDER[r["result"]], r["priority"] != "vysoká", -r["score"]))
    cols = st.columns(4)
    for col, (label, n) in zip(cols, [("Vyhodnotené", len(ok)),
                                      *[(k, sum(r["result"] == k for r in ok)) for k in ORDER]]):
        col.metric(label, n)

    table = pd.DataFrame([{
        "Firma": r["name"], "Výsledok": r["result"], "Priorita": r["priority"] or "",
        "Zhoda s profilom": r["score"], "Reviewer": "schválil" if r["approved"] else "neschválil",
        "Dôvod": " ".join(r["reasons"]) or ("chýba: " + ", ".join(c.rule for c in r["criteria"] if c.status == "neznáme")
                                            if r["result"] == "Overiť" else "spĺňa všetky pravidlá"),
        "Web": r["url"],
    } for r in ok])
    st.dataframe(
        table.style.map(lambda v: COLORS.get(v, ""), subset=["Výsledok"]),
        hide_index=True, use_container_width=True,
        column_config={"Zhoda s profilom": st.column_config.ProgressColumn(format="%d %%", min_value=0, max_value=100),
                       "Web": st.column_config.LinkColumn(), "Dôvod": st.column_config.TextColumn(width="large")},
    )
    st.download_button("Stiahnuť CSV", table.to_csv(index=False).encode("utf-8-sig"), "leady.csv", "text/csv")
    for r in results:
        if r["error"]:
            st.error(f"{r['url']}: {r['error']}")

    st.subheader("Detail firmy")
    for r in ok:
        with st.expander(f"{r['name']} – {r['result']}, zhoda {r['score']} %"):
            st.table(pd.DataFrame([{"Pravidlo": c.rule, "Stav": c.status, "Na čom to stojí": c.detail}
                                   for c in r["criteria"]]).set_index("Pravidlo"))
            if not r["approved"]:
                st.warning(f"Reviewer výsledok neschválil: {r['note']}")
            st.markdown("**Citáty z webu**")
            for q in r["evidence"]:
                st.markdown(f"> {q}" + (" (na webe sa doslova nenašlo)" if q in r["missing_quotes"] else ""))
            st.markdown("**Prečítané stránky:** " + ", ".join(r["pages"]))
            st.markdown("**Záznam agentov**")
            st.code("\n".join(r["log"]), language=None, wrap_lines=True)
            st.caption(f"Tokeny: {r['tokens']}")
