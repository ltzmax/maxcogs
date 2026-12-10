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
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import aiohttp
import orjson
from red_commons.logging import getLogger


log = getLogger("red.maxcogs.history.utils")
DEFAULT_ERA_NOTATION = "BC"
PAGE_CHAR_LIMIT = 3500
EVENTS_PER_PAGE = 10
MAX_EVENT_TEXT = 800
_CIRCA_PREFIXES: tuple[str, ...] = ("circa", "c.", "ca.", "approximately")


def load_timezone(name: str) -> ZoneInfo | None:
    """Return a ZoneInfo for the given name, or None if it is invalid."""
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def format_year(year: int | str | None) -> str:
    """
    Format a year value into a standardized string with era notation, preserving circa notation when present.

    Args:
        year: The year as an integer, string, or None. Can include "circa" or "c." prefixes.
    Returns:
        str: Formatted year (e.g., "2025", "c. 500 BC", "Unknown Year") or "Unknown Year" if invalid.
    """
    if year is None or not isinstance(year, (int, str)):
        log.warning("Invalid year type received: %s", type(year))
        return "Unknown Year"

    try:
        is_circa: bool = False
        if isinstance(year, int):
            year_str: str = str(year)
        else:
            year_str = str(year).strip().lower()
            is_circa = any(prefix in year_str for prefix in _CIRCA_PREFIXES)
            for prefix in _CIRCA_PREFIXES:
                year_str = year_str.replace(prefix, "").strip()

        if year_str == "unknown year":
            return "Unknown Year"

        is_bc = year_str.endswith(" bc")
        is_ad = year_str.endswith(" ad")
        if is_bc or is_ad:
            year_str = year_str[: year_str.rfind(" ")].strip()

        year_int: int = int(year_str)

        if is_bc:
            year_int = -abs(year_int)
        if year_int == 0:
            return "Unknown Year"
        if year_int < 0:
            formatted_year: str = f"{abs(year_int)} {DEFAULT_ERA_NOTATION}"
        elif year_int < 1000:
            formatted_year = f"{year_int} AD"
        else:
            formatted_year = str(year_int)
        return f"c. {formatted_year}" if is_circa else formatted_year

    except (ValueError, TypeError) as e:
        log.error("Failed to format year '%s': %s", year, str(e))
        return "Unknown Year"


def build_pages(events: list[dict[str, Any]], display_date: str, footer: str) -> list[str]:
    """Split events into pages that stay under the Components V2 text limit."""
    header = f"## 📅 On This Day: {display_date}\n"
    base_size = len(header) + len(footer) + 2
    pages: list[str] = []
    entries: list[str] = []
    size = base_size
    for event in events:
        text = str(event.get("text") or "No description available.")
        if len(text) > MAX_EVENT_TEXT:
            text = text[: MAX_EVENT_TEXT - 3] + "..."
        entry = f"**{format_year(event.get('year', 'Unknown Year'))}**\n-# {text}\n"
        if entries and (
            len(entries) >= EVENTS_PER_PAGE or size + len(entry) + 1 > PAGE_CHAR_LIMIT
        ):
            pages.append("\n".join([header, *entries, footer]))
            entries = []
            size = base_size
        entries.append(entry)
        size += len(entry) + 1
    if entries:
        pages.append("\n".join([header, *entries, footer]))
    return pages


async def fetch_events(
    session: aiohttp.ClientSession, month: str, day: str
) -> list[dict[str, Any]]:
    """Fetch historical events from muffinlabs API."""
    url = f"https://history.muffinlabs.com/date/{month}/{day}"
    try:
        async with session.get(url) as response:
            if response.status != 200:
                log.warning(
                    "API request failed with status %s for %s/%s", response.status, month, day
                )
                raise ValueError(f"Failed to fetch history data! (Status: {response.status})")
            body = await response.read()
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        log.error("Network error fetching events for %s/%s: %s", month, day, str(e), exc_info=True)
        raise ValueError(f"Network error while fetching history data: {e}") from e

    try:
        data = orjson.loads(body)
    except orjson.JSONDecodeError as e:
        log.error("Failed to decode API response for %s/%s: %s", month, day, e)
        raise ValueError("Error processing history data from muffinlabs.") from e

    payload = data.get("data") if isinstance(data, dict) else None
    events = payload.get("Events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        log.error("Unexpected API response shape for %s/%s", month, day)
        raise ValueError("Unexpected response from muffinlabs.")
    return [
        {"year": e.get("year"), "text": e.get("text") or "No description available."}
        for e in events
        if isinstance(e, dict)
    ]
