# Case Study — Web Scraper Pipeline

**Upwork job type:** Web scraping / data mining / price monitoring
**Typical brief:** "Scrape product data (name, price, rating, stock) from these sites into Excel/CSV daily and alert us to price changes."

## Problem
Most scrapers are one-off scripts. They break on the next site, hammer servers, silently write half-empty rows, and can't tell you what changed since yesterday.

## Solution
A reusable pipeline where every site is a YAML job. One engine handles polite fetching, pagination, validation, de-duplication and storage, and it keeps a field-level change history, which makes it a price and stock monitor out of the box.

## Engineering highlights
- **Respectful crawling:** robots.txt and Crawl-delay, per-host throttling, and backoff that honours `Retry-After`.
- **Data contracts:** required fields are enforced, and bad records are quarantined with their source URL for debugging.
- **Fully testable offline** with httpx `MockTransport`, so CI never touches a real site.

## Demo results
- Against a mock catalogue: 2 pages crawled, 3 valid items, 1 duplicate skipped, 1 invalid record quarantined, 1 robots-disallowed page refused, and a 429 retried successfully.
- A second run recorded the price change `22.0 → 18.5` in the change history.
- 5 automated tests.

## Stack
Python, httpx, BeautifulSoup, PyYAML, SQLite, GitHub Actions
