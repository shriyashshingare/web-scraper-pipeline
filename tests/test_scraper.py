import httpx
import pytest

from scrapekit.fetch import Fetcher
from scrapekit.pipeline import Job, Store, run

ROBOTS = "User-agent: *\nDisallow: /private/\n"


def card(title, price, href, stars="Three"):
    return (f'<article class="product_pod"><h3><a href="{href}" title="{title}">{title[:10]}</a>'
            f'</h3><p class="star-rating {stars}"></p><p class="price_color">£{price}</p>'
            f'<p class="instock availability"> In stock </p></article>')


def site(prices):
    p1 = ("<html>" + card("Sapiens", prices[0], "sapiens.html", "Five")
          + card("Dune", "19.99", "dune.html")
          + card("Dune", "19.99", "dune.html")  # duplicate listing
          + '<article class="product_pod"><h3><a href="x.html" title="">x</a></h3></article>'
          + '<ul><li class="next"><a href="page-2.html">next</a></li></ul></html>')
    p2 = ("<html>" + card("Atomic Habits", "11.50", "atomic.html", "Four")
          + '<ul><li class="next"><a href="/private/page-3.html">next</a></li></ul></html>')
    return {"/robots.txt": ROBOTS, "/catalogue/page-1.html": p1, "/catalogue/page-2.html": p2,
            "/private/page-3.html": "<html>secret</html>"}


def transport(pages, flaky=None):
    calls = {"n": 0}

    def handler(req: httpx.Request):
        calls["n"] += 1
        if flaky and req.url.path == flaky and calls.setdefault(flaky, 0) == 0:
            calls[flaky] = 1
            return httpx.Response(429, headers={"Retry-After": "0"})
        body = pages.get(req.url.path)
        return httpx.Response(200, text=body) if body else httpx.Response(404)
    return httpx.MockTransport(handler)


JOB = Job(name="books", start_urls=["https://shop.test/catalogue/page-1.html"],
          item="article.product_pod", key="url", next_page="li.next a",
          required=["title", "price", "url"],
          fields={"title": {"css": "h3 a", "attr": "title"},
                  "url": {"css": "h3 a", "attr": "href", "transform": ["absolute_url"]},
                  "price": {"css": "p.price_color", "transform": ["number"]},
                  "rating": {"css": "p.star-rating", "attr": "class",
                             "map": {"star-rating Five": 5, "star-rating Three": 3,
                                     "star-rating Four": 4}}})


@pytest.fixture
def fetcher():
    def make(prices=("22.00",), flaky=None):
        return Fetcher(delay=0, transport=transport(site(prices), flaky), sleep=lambda s: None)
    return make


def test_crawl_paginates_validates_dedupes_and_respects_robots(fetcher, tmp_path):
    f = fetcher(flaky="/catalogue/page-2.html")
    rep = run(JOB, f, Store(":memory:", "books"), tmp_path / "out.csv")
    assert rep.pages == 2 and rep.items == 3 and rep.duplicates == 1
    assert len(rep.invalid) == 1 and rep.invalid[0]["missing"] == ["title", "price"]
    assert f.stats["blocked_by_robots"] == 1 and f.stats["retries"] == 1
    lines = (tmp_path / "out.csv").read_text().splitlines()
    assert lines[0] == "title,url,price,rating"
    assert "https://shop.test/catalogue/sapiens.html" in lines[1] and lines[1].endswith(",22.0,5")


def test_change_tracking(fetcher, tmp_path):
    db = str(tmp_path / "s.db")
    run(JOB, fetcher(("22.00",)), Store(db, "books"))
    rep = run(JOB, fetcher(("18.50",)), Store(db, "books"))
    assert rep.new == 0 and rep.changed == 1 and rep.unchanged == 2
    key, fld, old, new = Store(db, "books").changes()[0]
    assert key.endswith("sapiens.html") and (fld, old, new) == ("price", "22.0", "18.5")


def test_cache(fetcher, tmp_path):
    f = fetcher()
    f.cache_dir = tmp_path / "cache"
    run(JOB, f, Store(":memory:", "b"))
    n = f.stats["requests"]
    run(JOB, f, Store(":memory:", "b"))
    assert f.stats["requests"] == n and f.stats["cache_hits"] >= 2


def test_gives_up_after_retries():
    f = Fetcher(delay=0, retries=2, sleep=lambda s: None, transport=httpx.MockTransport(
        lambda r: httpx.Response(200, text="") if r.url.path == "/robots.txt"
        else httpx.Response(503)))
    with pytest.raises(httpx.HTTPStatusError):
        f.get("https://x.test/a")
    assert f.stats["requests"] == 3


def test_yaml_job_loads():
    from pathlib import Path
    j = Job.load(Path(__file__).parents[1] / "jobs" / "books_toscrape.yaml")
    assert j.key == "url" and "rating" in j.fields
