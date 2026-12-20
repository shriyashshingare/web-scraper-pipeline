"""CLI: web-scraper-pipeline jobs/books.yaml --db data.db --csv output/books.csv"""
import argparse
import logging
from pathlib import Path

from .fetch import Fetcher
from .pipeline import Job, Store, run


def main() -> None:
    ap = argparse.ArgumentParser(prog="web-scraper-pipeline")
    ap.add_argument("job", type=Path)
    ap.add_argument("--db", default="scrape.db")
    ap.add_argument("--csv", type=Path)
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--cache", type=Path)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    job = Job.load(a.job)
    f = Fetcher(delay=a.delay, cache_dir=a.cache)
    rep = run(job, f, Store(a.db, job.name), a.csv)
    print(f"{job.name}: {rep.pages} pages, {rep.items} items "
          f"({rep.new} new, {rep.changed} changed), {len(rep.invalid)} invalid, "
          f"{rep.duplicates} dupes | http {f.stats}")


if __name__ == "__main__":
    main()
