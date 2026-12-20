# Web Scraper Pipeline

A config-driven scraping framework. Each new site is a ~20-line YAML file rather than a new script. It fetches politely, validates every record, removes duplicates and **tracks changes over time** (prices, stock, ratings), with output to SQLite and CSV.

## Features
- **Polite by default:** obeys `robots.txt` (including `Crawl-delay`), applies a per-host rate limit, sets an identifying User-Agent, and retries 429/5xx with exponential backoff that honours `Retry-After`.
- **YAML jobs:** list selector, fields (`css`, `attr`, `transform: [number|int|strip|lower|absolute_url]`, `map`), pagination, max pages, required fields, and optional detail-page following.
- **Data quality:** records missing required fields are quarantined with their URL. Duplicates are counted and skipped.
- **Change tracking:** an SQLite upsert keyed on your chosen field, plus a `<table>_changes` history (field, old, new, timestamp). That's a ready-made price monitor.
- An on-disk response cache for development, and a run report with HTTP stats.

## Quick start
```bash
pip install -e ".[dev]"
web-scraper-pipeline jobs/books_toscrape.yaml --csv output/books.csv --delay 1
# books: 5 pages, 100 items (100 new, 0 changed), 0 invalid, 0 dupes | http {...}
```
Schedule it with cron or GitHub Actions to get daily price and stock monitoring.

## Example job
```yaml
name: books
start_urls: ["https://books.toscrape.com/catalogue/page-1.html"]
item: "article.product_pod"
key: url
next_page: "li.next a"
required: [title, price, url]
fields:
  title: {css: "h3 a", attr: title}
  price: {css: "p.price_color", transform: [number]}
```

## Responsible use
Only scrape data you're allowed to collect. Respect each site's terms, `robots.txt` and rate limits, and don't collect personal data without a lawful basis. The defaults are set up for that.

## Tests
`pytest -q` runs 5 offline tests against a mock site (httpx `MockTransport`): pagination, robots blocking, 429 retry, validation, de-duplication, CSV output, price-change history, caching, and giving up after the retry limit.
