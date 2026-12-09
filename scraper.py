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
from urllib import robotparser
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

USER_AGENT = "Mozilla/5.0 (compatible; lead-research-demo/1.0)"
MAX_SUBPAGES = 4
MAX_CHARS_PER_PAGE = 4000
DELAY_SECONDS = 1.0
# words in a link's text or address that point to pages with company facts
KEYWORDS = re.compile(r"o-nas|o nás|onas|about|o-firme|o firme|spolo[cč]nos|company|kontakt|contact|"
                      r"kari[eé]r|career|pr[aá]ca|jobs|novinky|aktuality|news|referenc", re.I)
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
    return rp is None or rp.can_fetch(USER_AGENT, url)


def page_text(page) -> str:
    text = page.locator("body").inner_text(timeout=10000)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:MAX_CHARS_PER_PAGE]


def fetch_company(url: str, on_page=None) -> dict:
    """Returns {"url", "pages": [{"url", "text"}], "skipped": [...], "error"}.
    on_page(url) is called before each page is opened (for progress in the app)."""
    if not url.startswith("http"):
        url = "https://" + url
    domain = urlparse(url).netloc
    robots, pages, skipped = {}, [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=USER_AGENT)
        try:
            if not allowed(url, robots):
                return {"url": url, "pages": [], "skipped": [url], "error": "robots.txt zakazuje túto stránku"}
            if on_page:
                on_page(url)
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            pages.append({"url": page.url, "text": page_text(page)})

            candidates = []
            for link in page.locator("a[href]").all():
                href = link.get_attribute("href") or ""
                label = (link.inner_text() or "").strip()
                full = urljoin(page.url, href).split("#")[0]
                if (urlparse(full).netloc == domain and not SKIP.search(href)
                        and KEYWORDS.search(href + " " + label) and full not in candidates
                        and full.rstrip("/") != page.url.rstrip("/")):
                    candidates.append(full)

            for sub in candidates[:MAX_SUBPAGES]:
                if not allowed(sub, robots):
                    skipped.append(sub)
                    continue
                time.sleep(DELAY_SECONDS)
                if on_page:
                    on_page(sub)
                try:
                    page.goto(sub, wait_until="domcontentloaded", timeout=20000)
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
