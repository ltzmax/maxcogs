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

import io
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from red_commons.logging import getLogger
from redbot.core import Config


log = getLogger("red.maxcogs.autopublisher.stats")

KEEP_DAYS = 400  # days of per-day history kept
WEEK_START = 0  # first day of the week: Monday = 0 ... Sunday = 6
FIELDS = {
    "day": "published_daily_count",
    "week": "published_weekly_count",
    "month": "published_monthly_count",
    "year": "published_yearly_count",
}


async def get_timezone(config: Config) -> ZoneInfo:
    """The owner's timezone, UTC if it is unset or invalid."""
    name = await config.timezone()
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        log.warning("Invalid timezone %r in config, using UTC.", name)
        return ZoneInfo("UTC")


def period_keys(today: date) -> dict[str, str]:
    week = today - timedelta(days=(today.weekday() - WEEK_START) % 7)
    return {
        "day": today.isoformat(),
        "week": week.isoformat(),
        "month": today.strftime("%Y-%m"),
        "year": str(today.year),
    }


def next_resets(now: datetime) -> dict[str, int]:
    """Unix timestamps of the next local midnight for each period."""
    tz, today = now.tzinfo, now.date()
    week = today - timedelta(days=(today.weekday() - WEEK_START) % 7) + timedelta(days=7)
    month = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
    year = date(today.year + 1, 1, 1)
    nxt = {"day": today + timedelta(days=1), "week": week, "month": month, "year": year}
    return {k: int(datetime.combine(v, time.min, tz).timestamp()) for k, v in nxt.items()}


def _roll(data: dict, keys: dict[str, str]) -> None:
    """Zero every counter whose period has ended. Existing counts are kept the
    first time this runs, so upgrading from the old version loses nothing."""
    stored = data.get("period_keys") or {}
    for period, field in FIELDS.items():
        if period in stored and stored[period] != keys[period]:
            data[field] = 0
    data["period_keys"] = dict(keys)


async def record_publish(config: Config) -> None:
    """Count one published message."""
    now = datetime.now(await get_timezone(config))
    keys = period_keys(now.date())
    async with config.all() as data:
        _roll(data, keys)
        data["published_count"] = data.get("published_count", 0) + 1
        for field in FIELDS.values():
            data[field] = data.get(field, 0) + 1
        history = data.setdefault("history", {})
        history[keys["day"]] = history.get(keys["day"], 0) + 1
        cutoff = (now.date() - timedelta(days=KEEP_DAYS)).isoformat()
        for day in [d for d in history if d < cutoff]:
            del history[day]
        data["last_count_time"] = datetime.now(ZoneInfo("UTC")).isoformat()


async def get_snapshot(config: Config) -> dict:
    """Current numbers for the stats view."""
    tz = await get_timezone(config)
    now = datetime.now(tz)
    async with config.all() as data:
        _roll(data, period_keys(now.date()))
        snap = {
            "tz": tz.key,
            "now": now,
            "total": data.get("published_count", 0),
            "history": dict(data.get("history") or {}),
            "last": data.get("last_count_time"),
            **{period: data.get(field, 0) for period, field in FIELDS.items()},
        }
    snap["resets"] = next_resets(now)
    return snap


def series(history: dict[str, int], days: int, today: date) -> list[tuple[date, int]]:
    """One (date, count) point per day for the last `days` days, today included."""
    out = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        out.append((d, int(history.get(d.isoformat(), 0))))
    return out


BG = (25, 22, 65)  # #191641
GRID = (58, 54, 104)
MUTED = (170, 166, 203)
LINE = (56, 189, 248)  # #38bdf8


def _short(v: float) -> str:
    if v >= 1000:
        return f"{v / 1000:.1f}k"
    return str(round(v)) if v >= 10 else f"{v:.1f}"


def render_chart(points: list[tuple[date, int]], width: int = 1000, height: int = 380) -> bytes:
    """Draw the chart and return PNG bytes. Blocking: run it in a thread."""
    from PIL import Image, ImageDraw, ImageFont

    s = 2
    w, h = width * s, height * s
    try:
        font = ImageFont.load_default(size=13 * s)
    except TypeError:  # very old Pillow
        font = ImageFont.load_default()

    img = Image.new("RGBA", (w, h), (*BG, 255))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    left, right, top, bottom = 56 * s, 14 * s, 14 * s, 30 * s
    cw, ch = w - left - right, h - top - bottom
    values = [v for _, v in points]
    peak = max(max(values, default=0), 1) * 1.15

    for i in range(4):
        y = top + ch * i / 3
        d.line([(left, y), (w - right, y)], fill=(*GRID, 255), width=s)
        label = _short(peak * (1 - i / 3))
        tw = d.textlength(label, font=font)
        d.text((left - 8 * s - tw, y - 8 * s), label, fill=(*MUTED, 255), font=font)

    n = len(points)
    if not any(values):
        msg = "No data yet"
        d.text(
            ((w - d.textlength(msg, font=font)) / 2, h / 2 - 10 * s),
            msg,
            fill=(*MUTED, 255),
            font=font,
        )
    else:
        xs = [left + (i / (n - 1) * cw if n > 1 else cw / 2) for i in range(n)]
        ys = [top + ch - v / peak * ch for v in values]
        xy = list(zip(xs, ys, strict=False))
        area = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(area).polygon(
            [*xy, (xs[-1], top + ch), (xs[0], top + ch)], fill=(*LINE, 28)
        )
        layer = Image.alpha_composite(layer, area)
        d = ImageDraw.Draw(layer)
        if n > 1:
            d.line(xy, fill=(*LINE, 255), width=int(2.5 * s), joint="curve")
        else:
            x, y = xy[0]
            d.ellipse([x - 4 * s, y - 4 * s, x + 4 * s, y + 4 * s], fill=(*LINE, 255))

    def fmt(day: date) -> str:
        return f"{day.strftime('%b')} {day.day}"

    if points:
        d.text((left, h - 24 * s), fmt(points[0][0]), fill=(*MUTED, 255), font=font)
        last = fmt(points[-1][0])
        d.text(
            (w - right - d.textlength(last, font=font), h - 24 * s),
            last,
            fill=(*MUTED, 255),
            font=font,
        )

    img = Image.alpha_composite(img, layer).resize((width, height), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG", optimize=True)
    return buf.getvalue()
