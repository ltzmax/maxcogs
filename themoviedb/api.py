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

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
from red_commons.logging import getLogger


log = getLogger("red.maxcogs.themoviedb.api")

BASE = "https://api.themoviedb.org/3"
IMAGE = "https://image.tmdb.org/t/p"
MOVIE = "movie"
TV = "tv"
PERSON = "person"

BANNED_TITLES = {
    "22 july",
    "22 july 2011",
    "utøya: july 22",
    "utoya: july 22",
    "july 22",
    "july 22, 2011",
}


def title_of(item: dict[str, Any], kind: str) -> str:
    return (item.get("title") if kind == MOVIE else item.get("name")) or "Unknown"


def date_of(item: dict[str, Any], kind: str) -> str:
    return (item.get("release_date") if kind == MOVIE else item.get("first_air_date")) or ""


class TMDB:
    def __init__(self, bot) -> None:
        self.bot = bot
        self.session: aiohttp.ClientSession | None = None

    async def start(self) -> None:
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))

    async def close(self) -> None:
        if self.session and not self.session.closed:
            await self.session.close()

    async def key(self) -> str | None:
        return (await self.bot.get_shared_api_tokens("tmdb")).get("api_key") or None

    async def get(self, path: str, **params: Any) -> dict[str, Any] | None:
        key = await self.key()
        if not key or not self.session:
            return None
        query = {"api_key": key, **{k: v for k, v in params.items() if v is not None}}
        try:
            async with self.session.get(f"{BASE}{path}", params=query) as resp:
                if resp.status == 200:
                    return await resp.json()
                log.warning("TMDB %s answered %s", path, resp.status)
        except (aiohttp.ClientError, asyncio.TimeoutError) as error:
            log.error("TMDB %s failed: %s", path, error)
        return None

    async def search(self, kind: str, query: str, adult: bool = False) -> list[dict[str, Any]]:
        data = await self.get(
            f"/search/{kind}", query=query, include_adult=str(adult).lower(), page=1
        )
        results = (data or {}).get("results") or []
        return [r for r in results if title_of(r, kind).lower() not in BANNED_TITLES]

    async def details(self, kind: str, item_id: int) -> dict[str, Any] | None:
        append = "combined_credits,external_ids" if kind == PERSON else "credits,videos"
        data = await self.get(f"/{kind}/{item_id}", append_to_response=append)
        if data and title_of(data, kind).lower() in BANNED_TITLES:
            return None
        return data
