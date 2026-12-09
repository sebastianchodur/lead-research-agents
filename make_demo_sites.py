"""
Builds small websites for 8 fictional companies from the hard test set, so the
scraper and the app can be shown without judging real companies in public.

Each site has a home page, "O nás", "Novinky" and "Kontakt". The facts are
spread over the pages as on a real website: headquarters on the home page,
headcount and suppliers under "O nás", plans under "Novinky". One site leaves
out the headcount, so the agents have to say it is unknown.

Writes demo_sites/<slug>/*.html. The app serves them on http://localhost:8765.

Run:  uv run make_demo_sites.py
"""

import html
import json
import re
import unicodedata
from pathlib import Path

PICK = ["H07", "H22", "H15", "H10", "H18", "H20", "H17", "H23"]
NO_HEADCOUNT = "H23"          # this site does not say how many people work there
STYLE = ("body{font-family:Georgia,serif;max-width:720px;margin:40px auto;padding:0 20px;color:#222;line-height:1.6}"
         "nav a{margin-right:18px;color:#1d4e89}header{border-bottom:1px solid #ccc;margin-bottom:24px}")


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s.replace("s. r. o.", "")).strip("-")


def page(company: str, title: str, paragraphs: list[str]) -> str:
    nav = "".join(f'<a href="{href}">{label}</a>' for href, label in
                  [("index.html", "Úvod"), ("o-nas.html", "O nás"), ("novinky.html", "Novinky"), ("kontakt.html", "Kontakt")])
    body = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs)
    return (f'<!DOCTYPE html><html lang="sk"><head><meta charset="utf-8"><title>{html.escape(title)} | '
            f'{html.escape(company)}</title><style>{STYLE}</style></head><body><header><h1>{html.escape(company)}</h1>'
            f"<nav>{nav}</nav></header><h2>{html.escape(title)}</h2>{body}</body></html>")


def main():
    truth = {t["id"]: t for t in json.loads(Path("data/ground_truth_hard.json").read_text(encoding="utf-8"))}
    out = Path("demo_sites")
    index = []
    for cid in PICK:
        name = truth[cid]["name"]
        paras = Path(f"data/companies_hard/{cid}.md").read_text(encoding="utf-8").split("\n\n")[1:]
        paras = [p.strip() for p in paras if p.strip()]
        intro, news = paras[0], paras[-1].removeprefix("Novinky: ")
        about = [p for p in paras[1:-1] if not (cid == NO_HEADCOUNT and re.search(r"pracuje|zamestnanc|Tím má", p))]
        site = out / slug(name)
        site.mkdir(parents=True, exist_ok=True)
        files = {
            "index.html": page(name, "Úvod", [intro, "Ponúkame kompletnú realizáciu od projektu po odovzdanie stavby."]),
            "o-nas.html": page(name, "O nás", about),
            "novinky.html": page(name, "Novinky", [news]),
            "kontakt.html": page(name, "Kontakt", [f"E-mail: info@{slug(name)}.example", "Pondelok až piatok 7:00 – 15:30"]),
        }
        for fname, content in files.items():
            (site / fname).write_text(content, encoding="utf-8")
        expected = "overiť" if cid == NO_HEADCOUNT else ("áno" if truth[cid]["qualified"] else "nie")
        index.append({"id": cid, "name": name, "path": f"{slug(name)}/index.html", "expected": expected})
    (out / "sites.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n".join(f"{s['id']} {s['path']}  očakávané: {s['expected']}" for s in index))


if __name__ == "__main__":
    main()
