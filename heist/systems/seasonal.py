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

import datetime

import discord


def easter_date(year: int) -> datetime.date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


LUNAR_NEW_YEAR = {
    2026: (2, 17),
    2027: (2, 6),
    2028: (1, 26),
    2029: (2, 13),
    2030: (2, 3),
}
DIWALI = {
    2026: (11, 8),
    2027: (10, 29),
    2028: (10, 17),
    2029: (11, 5),
    2030: (10, 26),
}


def _span(day: datetime.date, before: int, after: int) -> tuple[str, str]:
    first = day - datetime.timedelta(days=before)
    last = day + datetime.timedelta(days=after)
    return first.strftime("%m-%d"), last.strftime("%m-%d")


def _easter_dates(year: int) -> tuple[str, str]:
    return _span(easter_date(year), 3, 1)


def _carnival_dates(year: int) -> tuple[str, str]:
    day = easter_date(year) - datetime.timedelta(days=46)
    return _span(day, 5, 0)


def _lunar_dates(year: int) -> tuple[str, str]:
    if year not in LUNAR_NEW_YEAR:
        return "02-01", "02-15"
    return _span(datetime.date(year, *LUNAR_NEW_YEAR[year]), 2, 13)


def _diwali_dates(year: int) -> tuple[str, str]:
    if year not in DIWALI:
        return "10-25", "11-08"
    return _span(datetime.date(year, *DIWALI[year]), 2, 3)


THEMES: dict[str, dict] = {
    "halloween": {
        "name": "Halloween Night",
        "emoji": "🎃",
        "blurb": "Masks everywhere and the black market never closes. Police have their hands full.",
        "start": "10-24",
        "end": "11-02",
        "mods": {"success_add": 3, "police_mult": 0.85, "tags": ("🎃 Halloween",)},
        "market_open": True,
    },
    "black_friday": {
        "name": "Black Friday",
        "emoji": "💸",
        "blurb": "Everything is on sale, even the stuff that fell off a truck.",
        "start": "11-24",
        "end": "11-30",
        "mods": {"reward_mult": 1.05, "tags": ("💸 Black Friday",)},
        "market_discount": 0.8,
    },
    "winter": {
        "name": "Winter Wonderland",
        "emoji": "❄️",
        "blurb": "Snow on the streets and cheap tickets out of town. Tracks are easy to lose.",
        "start": "12-01",
        "end": "12-26",
        "mods": {"success_add": 2, "police_mult": 0.9, "reward_mult": 1.05, "tags": ("❄️ Winter",)},
        "travel_discount": 0.25,
    },
    "new_year": {
        "name": "New Year Rush",
        "emoji": "🎆",
        "blurb": "Fireworks cover everything and the city is flush with cash. Rewards are doubled.",
        "start": "12-30",
        "end": "01-02",
        "mods": {"reward_mult": 2.0, "police_mult": 1.25, "tags": ("🎆 New Year",)},
    },
    "lunar_new_year": {
        "name": "Lunar New Year",
        "emoji": "🧧",
        "blurb": "Lanterns, red envelopes and firecrackers. Luck is running high and tickets are cheap.",
        "dates": _lunar_dates,
        "mods": {"success_add": 3, "reward_mult": 1.3, "tags": ("🧧 Lunar New Year",)},
        "travel_discount": 0.15,
    },
    "carnival": {
        "name": "Carnival",
        "emoji": "🎭",
        "blurb": "Everyone is masked and nobody is watching. Parades block every police route.",
        "dates": _carnival_dates,
        "mods": {"success_add": 5, "police_mult": 0.8, "tags": ("🎭 Carnival",)},
    },
    "easter": {
        "name": "Easter Weekend",
        "emoji": "🐣",
        "blurb": "Families on holiday and banks closed early. Hunt for golden eggs.",
        "dates": _easter_dates,
        "mods": {"success_add": 2, "reward_mult": 1.15, "tags": ("🐣 Easter",)},
    },
    "midsummer": {
        "name": "Midsummer",
        "emoji": "🌻",
        "blurb": "The sun barely sets and the whole city is outside dancing around flowers.",
        "start": "06-19",
        "end": "06-24",
        "mods": {"success_add": 3, "reward_mult": 1.1, "tags": ("🌻 Midsummer",)},
        "travel_discount": 0.1,
    },
    "summer": {
        "name": "Summer Rush",
        "emoji": "🏖️",
        "blurb": "Beaches are packed and everyone is travelling. Holiday deals on every ticket.",
        "start": "07-01",
        "end": "08-15",
        "mods": {"reward_mult": 1.1, "police_mult": 1.1, "tags": ("🏖️ Summer rush",)},
        "travel_discount": 0.3,
    },
    "oktoberfest": {
        "name": "Oktoberfest",
        "emoji": "🍺",
        "blurb": "Beer halls overflow and wallets are loose. Watch your step on the way out.",
        "start": "09-19",
        "end": "10-04",
        "mods": {
            "success_add": 3,
            "reward_mult": 1.2,
            "loss_mult": 0.9,
            "tags": ("🍺 Oktoberfest",),
        },
    },
    "diwali": {
        "name": "Festival of Lights",
        "emoji": "🪔",
        "blurb": "Every window glows and the markets are generous. Cover is easy to find.",
        "dates": _diwali_dates,
        "mods": {"reward_mult": 1.25, "police_mult": 0.9, "tags": ("🪔 Festival of Lights",)},
        "market_discount": 0.9,
    },
    "valentines": {
        "name": "Lovers' Heist",
        "emoji": "💘",
        "blurb": "Jewellers and florists are packed. Generous crowds, generous hauls.",
        "start": "02-10",
        "end": "02-16",
        "mods": {"success_add": 4, "reward_mult": 1.25, "tags": ("💘 Valentine's",)},
    },
}


def _parse(text: str) -> tuple[int, int]:
    month, day = text.split("-")
    return int(month), int(day)


def valid_date(text: str) -> bool:
    try:
        month, day = _parse(text)
        datetime.date(2024, month, day)
    except (ValueError, AttributeError):
        return False
    return True


def window_end(now: datetime.datetime, start: str, end: str) -> float | None:
    sm, sd = _parse(start)
    em, ed = _parse(end)
    for year in (now.year - 1, now.year):
        begin = datetime.datetime(year, sm, sd, tzinfo=datetime.timezone.utc)
        finish_year = year if (sm, sd) <= (em, ed) else year + 1
        finish = datetime.datetime(
            finish_year, em, ed, tzinfo=datetime.timezone.utc
        ) + datetime.timedelta(days=1)
        if begin <= now < finish:
            return finish.timestamp()
    return None


def _settings(overrides: dict, key: str) -> dict:
    base = THEMES[key]
    saved = overrides.get(key) or {}
    if "dates" in base:
        year = datetime.datetime.now(datetime.timezone.utc).year
        default_start, default_end = base["dates"](year)
    else:
        default_start, default_end = base["start"], base["end"]
    return {
        "enabled": saved.get("enabled", True),
        "start": saved.get("start") or default_start,
        "end": saved.get("end") or default_end,
        "until": saved.get("until"),
    }


async def settings(cog) -> dict[str, dict]:
    overrides = await cog.config.themes()
    return {key: _settings(overrides, key) for key in THEMES}


async def active(cog) -> tuple[tuple[str, float], ...]:
    now = datetime.datetime.now(datetime.timezone.utc)
    found = []
    for key, cfg in (await settings(cog)).items():
        until = cfg["until"]
        if until and until > now.timestamp():
            found.append((key, float(until)))
            continue
        if not cfg["enabled"]:
            continue
        ends = window_end(now, cfg["start"], cfg["end"])
        if ends:
            found.append((key, ends))
    return tuple(found)


async def set_option(cog, key: str, **values) -> None:
    async with cog.config.themes() as saved:
        entry = saved.setdefault(key, {})
        entry.update(values)


async def reset(cog, key: str) -> None:
    async with cog.config.themes() as saved:
        saved.pop(key, None)


def travel_discount(keys) -> float:
    return max((THEMES[k].get("travel_discount", 0.0) for k in keys), default=0.0)


def market_discount(keys) -> float:
    return min((THEMES[k].get("market_discount", 1.0) for k in keys), default=1.0)


def market_open(keys) -> bool:
    return any(THEMES[k].get("market_open") for k in keys)


def effects_text(key: str) -> str:
    theme = THEMES[key]
    mods = theme["mods"]
    effects = []
    if mods.get("success_add"):
        effects.append(f"Success {mods['success_add']:+d}%")
    if mods.get("reward_mult", 1.0) != 1.0:
        effects.append(f"Rewards x{mods['reward_mult']:g}")
    if mods.get("police_mult", 1.0) != 1.0:
        effects.append(f"Police x{mods['police_mult']:g}")
    if theme.get("market_open"):
        effects.append("Black market open all day")
    if theme.get("market_discount"):
        effects.append(f"Black market {round((1 - theme['market_discount']) * 100)}% off")
    if theme.get("travel_discount"):
        effects.append(f"Travel {round(theme['travel_discount'] * 100)}% off")
    return " · ".join(effects)


def theme_extras(key: str) -> str:
    from ..core import themed

    heist = themed.heist_for(key)
    items = list(themed.CONTENT.get(key, {}).get("items", {}))
    parts = []
    if heist:
        parts.append("Limited heist: " + heist.replace("_", " ").title())
    if items:
        parts.append("Limited gear: " + ", ".join(i.replace("_", " ").title() for i in items))
    return "\n".join(parts)


def build_theme_view(key: str, ends_at: float, colour: discord.Colour | None = None):
    theme = THEMES[key]
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(
                f"## {theme['emoji']} {theme['name']} has begun\n{theme['blurb']}\n\n"
                f"**Effects:** {effects_text(key)}\n"
                f"{theme_extras(key)}\n"
                f"-# Ends <t:{int(ends_at)}:R>. Stacks with city events."
            ),
            accent_colour=colour,
        )
    )
    return view
