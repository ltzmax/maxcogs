"""
MIT License

Copyright (c) 2022-present ltzmax

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import asyncio
import calendar
import re
import textwrap
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import aiohttp
import feedparser
from bs4 import BeautifulSoup
from red_commons.logging import getLogger


log = getLogger("red.maxcogs.technews.feed")

USER_AGENT = "Mozilla/5.0 (compatible; RedBot-TechNews; +https://github.com/ltzmax/maxcogs)"
SUMMARY_LIMIT = 700
FOOTER = re.compile(r"\s*The post .+? appeared first on .+?\.?\s*$", re.DOTALL)


@dataclass(frozen=True)
class Article:
    keys: tuple[str, ...]
    title: str
    link: str
    summary: str
    image: str | None
    published: float | None


def normalize(url: str) -> str:
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    return f"{host}{path}" if path else f"{host}?{parts.query}"


def clean_text(html: str) -> str:
    text = BeautifulSoup(html, "html.parser").get_text(separator=" ")
    text = FOOTER.sub("", " ".join(text.split()))
    return textwrap.shorten(text, SUMMARY_LIMIT, placeholder="…") if text else ""


def find_image(entry) -> str | None:
    candidates = []
    for source in ("media_content", "media_thumbnail"):
        candidates += [m.get("url") for m in entry.get(source, []) if m.get("url")]
    candidates += [
        e.get("href")
        for e in entry.get("enclosures", [])
        if e.get("href") and str(e.get("type", "")).startswith("image")
    ]
    for block in [*entry.get("content", []), {"value": entry.get("summary", "")}]:
        img = BeautifulSoup(block.get("value", ""), "html.parser").find("img")
        if img and img.get("src"):
            candidates.append(img["src"])
    return next((url for url in candidates if url.startswith("https://")), None)


def to_article(entry) -> Article | None:
    link = (entry.get("link") or "").strip()
    title = " ".join((entry.get("title") or "").split())
    if not link or not title:
        return None
    keys = [normalize(link)]
    guid = (entry.get("id") or "").strip()
    if guid and guid not in keys:
        keys.append(guid)
    stamp = entry.get("published_parsed") or entry.get("updated_parsed")
    return Article(
        keys=tuple(keys),
        title=title,
        link=link,
        summary=clean_text(entry.get("summary", "")),
        image=find_image(entry),
        published=float(calendar.timegm(stamp)) if stamp else None,
    )


def parse_articles(body: bytes) -> list[Article]:
    feed = feedparser.parse(body)
    seen: set[str] = set()
    articles = []
    for entry in feed.entries:
        article = to_article(entry)
        if article is None or seen.intersection(article.keys):
            continue
        seen.update(article.keys)
        articles.append(article)
    articles.sort(key=lambda a: a.published or 0, reverse=True)
    return articles


class FeedClient:
    def __init__(self, url: str) -> None:
        self.url = url
        self.articles: list[Article] = []
        self.checked: float | None = None
        self.error: str | None = None
        self._session: aiohttp.ClientSession | None = None
        self._etag: str | None = None
        self._modified: str | None = None

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def fetch(self) -> list[Article]:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": USER_AGENT}, timeout=aiohttp.ClientTimeout(total=20)
            )
        headers = {}
        if self._etag:
            headers["If-None-Match"] = self._etag
        if self._modified:
            headers["If-Modified-Since"] = self._modified
        self.checked = time.time()
        try:
            async with self._session.get(self.url, headers=headers) as response:
                if response.status == 304:
                    self.error = None
                    return self.articles
                if response.status != 200:
                    self.error = f"HTTP {response.status}"
                    log.warning("Feed returned HTTP %s", response.status)
                    return self.articles
                body = await response.read()
                etag = response.headers.get("ETag")
                modified = response.headers.get("Last-Modified")
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            self.error = type(e).__name__
            log.warning("Failed to fetch feed: %s", e)
            return self.articles
        articles = await asyncio.to_thread(parse_articles, body)
        if not articles:
            self.error = "No articles in feed"
            log.warning("Feed contained no usable articles")
            return self.articles
        self.error = None
        self.articles = articles
        self._etag, self._modified = etag, modified
        return articles
