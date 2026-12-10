"""The scraper on small websites served from this computer."""

import functools
import http.server
import threading

import pytest

import scraper

BASE = "https://www.firma.sk/"


def test_pick_links():
    links = [("/o-nas", "O nás"), ("o-nas/", "O nás"), ("https://firma.sk/kontakt", "Kontakt"), ("/produkty", "Produkty"),
             ("https://ina.sk/o-nas", "O nás"), ("/kontakt.pdf", "Kontakt"), ("mailto:a@firma.sk", "Kontakt"), ("/", "O firme")]
    assert scraper.pick_links(links, BASE) == ["https://www.firma.sk/o-nas", "https://firma.sk/kontakt"]


def test_contact_is_not_pushed_out_by_similar_links():
    links = [(f"/spolocnosti/{i}", "Naša spoločnosť") for i in range(6)] + [("/kontakt", "Kontakt"), ("/o-nas", "O nás")]
    assert scraper.pick_links(links, BASE)[:2] == ["https://www.firma.sk/o-nas", "https://www.firma.sk/kontakt"]


def test_domain_name_is_not_a_keyword():
    """A domain such as news-company.sk must not make every link look promising."""
    assert scraper.pick_links([("https://news-company.sk/cennik", "Cenník")], "https://news-company.sk/") == []


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(scraper, "DELAY_SECONDS", 0)
    (tmp_path / "index.html").write_text(
        '<meta charset="utf-8">Úvod <a href="o-nas.html">O nás</a> <a href="kontakt.html">Kontakt</a> <a href="novinky.html">Novinky</a>')
    (tmp_path / "o-nas.html").write_text("Pracuje u nas 45 ludi" + "x" * 9000)
    (tmp_path / "kontakt.html").write_text("tajne")
    (tmp_path / "robots.txt").write_text(f"User-agent: {scraper.BOT_NAME}\nDisallow: /kontakt.html\n")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = http.server.ThreadingHTTPServer(("localhost", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://localhost:{server.server_port}"
    server.shutdown()


def test_reads_allowed_pages_only(site):
    result = scraper.fetch_company(site)
    assert result["error"] is None
    assert [p["url"].rsplit("/", 1)[1] for p in result["pages"]] == ["", "o-nas.html"]
    assert len(result["skipped"]) == 2                            # robots.txt and a missing page (404)
    assert len(result["pages"][1]["text"]) == scraper.MAX_CHARS_PER_PAGE
    assert "45 ludi" in scraper.as_profile(result) and "tajne" not in scraper.as_profile(result)


def test_missing_website_is_an_error(site):
    assert "404" in scraper.fetch_company(site + "/nic.html")["error"]
