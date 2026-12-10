"""
Downloads the text of a company website for the agents.

Opens the start page, then up to MAX_SUBPAGES pages on the same domain whose
link looks like "about us", "contact", "career" or "news", because that is
where headquarters, headcount and plans usually are. Text only, no images.

Polite by default: checks robots.txt before every page, waits between pages,
stays on one domain and reads at most a few pages per company.

Run:  uv run scraper.py https://example.com
"""

import re
import sys
import time
from itertools import zip_longest
from urllib import robotparser
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

BOT_NAME = "lead-research-demo"                # the name robots.txt rules are matched against
USER_AGENT = f"Mozilla/5.0 (compatible; {BOT_NAME}/1.0)"
MAX_SUBPAGES = 4
MAX_CHARS_PER_PAGE = 4000
DELAY_SECONDS = 1.0
# words in a link's text or address that point to pages with company facts, the most useful kind first
KINDS = [re.compile(words, re.I) for words in (
    r"o-nas|o nás|onas|about|o-firme|o firme|o-spolo[cč]nosti|o spolo[cč]nosti|profil|company",
    r"kontakt|contact",
    r"kari[eé]r|career|pr[aá]ca|jobs",
    r"novinky|aktuality|news",
    r"referenc|spolo[cč]nos",
)]
SKIP = re.compile(r"\.(pdf|jpe?g|png|gif|zip|docx?|xlsx?)$|mailto:|tel:|#", re.I)


def allowed(url: str, cache: dict) -> bool:
    root = "{0.scheme}://{0.netloc}".format(urlparse(url))
    if root not in cache:
        rp = robotparser.RobotFileParser(root + "/robots.txt")
        try:
            rp.read()
        except Exception:          # no robots.txt or unreachable: treat as allowed
            rp = None
        cache[root] = rp
    rp = cache[root]
    return rp is None or rp.can_fetch(BOT_NAME, url)


def site_name(url: str) -> str:
    """example.com and www.example.com are the same site."""
    return urlparse(url).netloc.lower().removeprefix("www.")


def pick_links(links: list[tuple[str, str]], base: str) -> list[str]:
    """Addresses worth reading from (href, label) pairs, same site only. One page of every kind
    comes first, so five "about us" links do not push out the contact page."""
    groups = [[] for _ in KINDS]
    seen = {base.split("#")[0].rstrip("/")}
    for href, label in links:
        full = urljoin(base, href).split("#")[0]
        if site_name(full) != site_name(base) or SKIP.search(href) or full.rstrip("/") in seen:
            continue
        words = urlparse(full).path + " " + label
        kind = next((i for i, pattern in enumerate(KINDS) if pattern.search(words)), None)
        if kind is not None:
            seen.add(full.rstrip("/"))
            groups[kind].append(full)
    return [url for row in zip_longest(*groups) for url in row if url]


def page_text(page) -> str:
    text = page.locator("body").inner_text(timeout=10000)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:MAX_CHARS_PER_PAGE]


def fetch_company(url: str, on_page=None) -> dict:
    """Returns {"url", "pages": [{"url", "text"}], "skipped": [...], "error"}.
    on_page(url) is called before each page is opened (for progress in the app)."""
    if not url.startswith("http"):
        url = "https://" + url
    robots, pages, skipped = {}, [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=USER_AGENT)
        try:
            if not allowed(url, robots):
                return {"url": url, "pages": [], "skipped": [url], "error": "robots.txt zakazuje túto stránku"}
            if on_page:
                on_page(url)
            response = page.goto(url, wait_until="domcontentloaded", timeout=20000)
            if response and response.status >= 400:
                return {"url": url, "pages": [], "skipped": [url], "error": f"web vrátil chybu {response.status}"}
            pages.append({"url": page.url, "text": page_text(page)})
            # read all links at once; textContent also covers menus that are collapsed
            links = page.eval_on_selector_all(
                "a[href]", "els => els.map(a => [a.getAttribute('href'), (a.textContent || '').trim()])")
            candidates = pick_links(links, page.url)

            for sub in candidates[:MAX_SUBPAGES]:
                if not allowed(sub, robots):
                    skipped.append(sub)
                    continue
                time.sleep(DELAY_SECONDS)
                if on_page:
                    on_page(sub)
                try:
                    response = page.goto(sub, wait_until="domcontentloaded", timeout=20000)
                    if response and response.status >= 400:
                        skipped.append(sub)
                        continue
                    pages.append({"url": page.url, "text": page_text(page)})
                except PlaywrightError:
                    skipped.append(sub)
        except PlaywrightError as e:
            return {"url": url, "pages": pages, "skipped": skipped, "error": str(e).splitlines()[0]}
        finally:
            browser.close()
    return {"url": url, "pages": pages, "skipped": skipped, "error": None}


def as_profile(site: dict) -> str:
    """Joins the pages into one text for the Researcher, each page marked with its address."""
    return "\n\n".join(f"=== STRÁNKA: {p['url']} ===\n{p['text']}" for p in site["pages"])


if __name__ == "__main__":
    site = fetch_company(sys.argv[1], on_page=lambda u: print("čítam", u))
    print(f"\nstránok: {len(site['pages'])}, preskočené: {site['skipped']}, chyba: {site['error']}")
    print(as_profile(site)[:1500])
