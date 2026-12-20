"""Polite HTTP fetching: robots.txt, per-host rate limit, retries with backoff, caching."""
from __future__ import annotations

import hashlib
import logging
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

log = logging.getLogger("scrapekit")
RETRY_STATUS = {429, 500, 502, 503, 504}


class Fetcher:
    def __init__(self, user_agent: str = "scrapekit/1.0 (+contact@example.com)",
                 delay: float = 1.0, retries: int = 3, backoff: float = 1.5,
                 cache_dir: Path | None = None, transport: httpx.BaseTransport | None = None,
                 sleep=time.sleep):
        self.client = httpx.Client(headers={"User-Agent": user_agent}, timeout=20,
                                   follow_redirects=True, transport=transport)
        self.ua, self.delay, self.retries, self.backoff = user_agent, delay, retries, backoff
        self.cache_dir, self.sleep = cache_dir, sleep
        self._robots: dict[str, RobotFileParser] = {}
        self._last: dict[str, float] = {}
        self.stats = {"requests": 0, "cache_hits": 0, "retries": 0, "blocked_by_robots": 0}

    def allowed(self, url: str) -> bool:
        p = urlparse(url)
        host = f"{p.scheme}://{p.netloc}"
        if host not in self._robots:
            rp = RobotFileParser()
            try:
                r = self.client.get(urljoin(host, "/robots.txt"))
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except httpx.HTTPError:
                rp.parse([])
            self._robots[host] = rp
            if (cd := rp.crawl_delay(self.ua)) and cd > self.delay:
                self.delay = float(cd)
        return self._robots[host].can_fetch(self.ua, url)

    def _throttle(self, host: str) -> None:
        wait = self._last.get(host, 0) + self.delay - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        self._last[host] = time.monotonic()

    def get(self, url: str) -> str | None:
        if not self.allowed(url):
            self.stats["blocked_by_robots"] += 1
            log.warning("robots.txt disallows %s", url)
            return None
        key = self.cache_dir / hashlib.sha1(url.encode()).hexdigest() if self.cache_dir else None
        if key and key.exists():
            self.stats["cache_hits"] += 1
            return key.read_text()
        host = urlparse(url).netloc
        for attempt in range(self.retries + 1):
            self._throttle(host)
            self.stats["requests"] += 1
            try:
                r = self.client.get(url)
            except httpx.TransportError as e:
                if attempt == self.retries:
                    raise
                log.info("transport error %s, retrying", e)
            else:
                if r.status_code not in RETRY_STATUS:
                    r.raise_for_status()
                    if key:
                        key.parent.mkdir(parents=True, exist_ok=True)
                        key.write_text(r.text)
                    return r.text
                if attempt == self.retries:
                    r.raise_for_status()
                wait = float(r.headers.get("Retry-After", self.backoff ** (attempt + 1)))
                self.stats["retries"] += 1
                self.sleep(wait)
                continue
            self.stats["retries"] += 1
            self.sleep(self.backoff ** (attempt + 1))
        return None
