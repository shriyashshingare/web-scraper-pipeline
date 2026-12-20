"""YAML job → crawl → parse → validate → dedupe → store (with change history)."""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin

import yaml
from bs4 import BeautifulSoup

from .fetch import Fetcher

TRANSFORMS = {
    "strip": lambda v: v.strip(),
    "number": lambda v: float(re.sub(r"[^\d.\-]", "", v)) if re.search(r"\d", v) else None,
    "int": lambda v: int(re.sub(r"[^\d\-]", "", v)) if re.search(r"\d", v) else None,
    "lower": str.lower,
    "absolute_url": None,  # handled specially (needs page URL)
}


@dataclass
class Job:
    name: str
    start_urls: list[str]
    item: str
    fields: dict[str, dict]
    key: str
    next_page: str | None = None
    max_pages: int = 50
    required: list[str] = field(default_factory=list)
    follow_detail: dict | None = None

    @classmethod
    def load(cls, path: Path) -> Job:
        return cls(**yaml.safe_load(path.read_text()))


def extract_field(node, spec: dict, page_url: str):
    el = node.select_one(spec["css"]) if spec.get("css") else node
    if el is None:
        return None
    val = el.get(spec["attr"]) if spec.get("attr") else el.get_text(" ", strip=True)
    if val is None:
        return None
    if isinstance(val, list):
        val = " ".join(val)
    for t in spec.get("transform", []):
        val = urljoin(page_url, val) if t == "absolute_url" else TRANSFORMS[t](val)
        if val is None:
            break
    if (m := spec.get("map")) and val in m:
        val = m[val]
    return val


class Store:
    def __init__(self, path: str, table: str):
        self.db = sqlite3.connect(path)
        self.t = re.sub(r"\W", "_", table)
        self.db.execute(f"CREATE TABLE IF NOT EXISTS {self.t}(key TEXT PRIMARY KEY, data TEXT, "
                        "first_seen REAL, last_seen REAL)")
        self.db.execute(f"CREATE TABLE IF NOT EXISTS {self.t}_changes(key TEXT, field TEXT, "
                        "old TEXT, new TEXT, at REAL)")

    def upsert(self, key: str, item: dict) -> str:
        now = time.time()
        row = self.db.execute(f"SELECT data FROM {self.t} WHERE key=?", (key,)).fetchone()
        if not row:
            self.db.execute(f"INSERT INTO {self.t} VALUES (?,?,?,?)",
                            (key, json.dumps(item), now, now))
            return "new"
        old = json.loads(row[0])
        changed = {k for k in item if old.get(k) != item[k]}
        for k in changed:
            self.db.execute(f"INSERT INTO {self.t}_changes VALUES (?,?,?,?,?)",
                            (key, k, json.dumps(old.get(k)), json.dumps(item[k]), now))
        self.db.execute(f"UPDATE {self.t} SET data=?, last_seen=? WHERE key=?",
                        (json.dumps(item), now, key))
        return "changed" if changed else "unchanged"

    def changes(self) -> list[tuple]:
        return self.db.execute(f"SELECT key, field, old, new FROM {self.t}_changes").fetchall()

    def commit(self) -> None:
        self.db.commit()


@dataclass
class RunReport:
    pages: int = 0
    items: int = 0
    new: int = 0
    changed: int = 0
    unchanged: int = 0
    invalid: list[dict] = field(default_factory=list)
    duplicates: int = 0


def run(job: Job, fetcher: Fetcher, store: Store, csv_out: Path | None = None) -> RunReport:
    rep, seen, rows = RunReport(), set(), []
    queue, visited = list(job.start_urls), set()
    while queue and rep.pages < job.max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        html = fetcher.get(url)
        if html is None:
            continue
        rep.pages += 1
        soup = BeautifulSoup(html, "html.parser")
        for node in soup.select(job.item):
            item = {k: extract_field(node, spec, url) for k, spec in job.fields.items()}
            if job.follow_detail and (durl := item.get(job.follow_detail["url_field"])):
                dhtml = fetcher.get(durl)
                if dhtml:
                    dsoup = BeautifulSoup(dhtml, "html.parser")
                    for k, spec in job.follow_detail["fields"].items():
                        item[k] = extract_field(dsoup, spec, durl)
            missing = [r for r in job.required if item.get(r) in (None, "")]
            if missing:
                rep.invalid.append({"url": url, "missing": missing, "item": item})
                continue
            key = str(item[job.key])
            if key in seen:
                rep.duplicates += 1
                continue
            seen.add(key)
            rep.items += 1
            setattr(rep, status := store.upsert(key, item), getattr(rep, status) + 1)
            rows.append(item)
        if job.next_page and (nxt := soup.select_one(job.next_page)) and nxt.get("href"):
            queue.append(urljoin(url, nxt["href"]))
    store.commit()
    if csv_out and rows:
        csv_out.parent.mkdir(parents=True, exist_ok=True)
        with csv_out.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return rep
