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

import contextlib
import datetime
from dataclasses import dataclass

import discord
from redbot.core import bank, errors

from ..core import themed
from . import seasonal, travel


@dataclass(frozen=True)
class Achievement:
    key: str
    emoji: str
    name: str
    desc: str
    category: str
    stat: str
    goal: int
    reward: int
    hidden: bool = False


CATEGORIES: list[tuple[str, str]] = [
    ("heists", "🎯 Heists"),
    ("money", "💰 Money"),
    ("danger", "🚨 Danger"),
    ("crew", "👥 City & Crew"),
    ("rank", "🏆 Rank & Level"),
    ("dealer", "🕶️ Dealer & Craft"),
    ("travel", "🧳 Travel"),
    ("events", "🎉 Events"),
]

ACHIEVEMENTS: list[Achievement] = [
    Achievement(
        "first_blood",
        "🥉",
        "First Score",
        "Pull off your first successful heist.",
        "heists",
        "success",
        1,
        1_000,
    ),
    Achievement(
        "getaway_artist",
        "🥈",
        "Getaway Artist",
        "Pull off 10 successful heists.",
        "heists",
        "success",
        10,
        5_000,
    ),
    Achievement(
        "pro",
        "🥇",
        "Professional",
        "Pull off 50 successful heists.",
        "heists",
        "success",
        50,
        25_000,
    ),
    Achievement(
        "veteran",
        "🎖️",
        "Veteran",
        "Pull off 250 successful heists.",
        "heists",
        "success",
        250,
        100_000,
    ),
    Achievement(
        "untouchable",
        "👑",
        "Untouchable",
        "Pull off 1,000 successful heists.",
        "heists",
        "success",
        1000,
        500_000,
    ),
    Achievement("bad_day", "🤕", "Bad Day", "Fail 10 heists.", "heists", "fail", 10, 2_000, True),
    Achievement(
        "pocket_money",
        "💵",
        "Pocket Money",
        "Earn 10,000 from heists.",
        "money",
        "earned",
        10_000,
        1_000,
    ),
    Achievement(
        "big_money",
        "💸",
        "Big Money",
        "Earn 100,000 from heists.",
        "money",
        "earned",
        100_000,
        10_000,
    ),
    Achievement(
        "millionaire",
        "🤑",
        "Millionaire",
        "Earn 1,000,000 from heists.",
        "money",
        "earned",
        1_000_000,
        50_000,
    ),
    Achievement(
        "tycoon",
        "🏦",
        "Tycoon",
        "Earn 10,000,000 from heists.",
        "money",
        "earned",
        10_000_000,
        250_000,
    ),
    Achievement(
        "tax_collector",
        "🏛️",
        "Tax Collector",
        "Rob the city treasury.",
        "money",
        "tax_hits",
        1,
        10_000,
    ),
    Achievement(
        "tax_season",
        "🧾",
        "Tax Season",
        "Rob the city treasury 5 times.",
        "money",
        "tax_hits",
        5,
        40_000,
    ),
    Achievement("busted", "🚔", "Busted", "Get caught by the police.", "danger", "caught", 1, 500),
    Achievement(
        "frequent_flyer",
        "⛓️",
        "Frequent Flyer",
        "Get caught 10 times.",
        "danger",
        "caught",
        10,
        5_000,
    ),
    Achievement(
        "lifer", "🔒", "Lifer", "Get caught 50 times.", "danger", "caught", 50, 25_000, True
    ),
    Achievement("bail_bonds", "🗝️", "Bail Bonds", "Pay a bail.", "danger", "bailouts", 1, 500),
    Achievement(
        "cleaned_out",
        "🧹",
        "Cleaned Out",
        "Have the police seize your gear 3 times.",
        "danger",
        "seized",
        3,
        5_000,
        True,
    ),
    Achievement(
        "cool_head",
        "🧊",
        "Cool Head",
        "Make 10 decisions during heists.",
        "danger",
        "incidents",
        10,
        3_000,
    ),
    Achievement(
        "nerves_of_steel",
        "🧠",
        "Nerves of Steel",
        "Make 50 decisions during heists.",
        "danger",
        "incidents",
        50,
        20_000,
    ),
    Achievement(
        "lucky", "🍀", "Lucky Streak", "Win 5 risky gambles.", "danger", "gambles_won", 5, 5_000
    ),
    Achievement(
        "night_owl", "🌙", "Night Owl", "Win 10 night heists.", "crew", "night_wins", 10, 5_000
    ),
    Achievement(
        "daylight", "☀️", "Daylight Robbery", "Win 10 day heists.", "crew", "day_wins", 10, 5_000
    ),
    Achievement(
        "team_player", "🤝", "Team Player", "Win a crew heist.", "crew", "crew_wins", 1, 3_000
    ),
    Achievement(
        "crew_boss",
        "🧑\u200d✈️",
        "Crew Boss",
        "Win 10 crew heists.",
        "crew",
        "crew_wins",
        10,
        30_000,
    ),
    Achievement(
        "streak_3", "🔥", "On Fire", "Win 3 heists in a row.", "rank", "best_streak", 3, 3_000
    ),
    Achievement(
        "streak_5", "🔥", "Heating Up", "Win 5 heists in a row.", "rank", "best_streak", 5, 10_000
    ),
    Achievement(
        "streak_10",
        "☄️",
        "Unstoppable",
        "Win 10 heists in a row.",
        "rank",
        "best_streak",
        10,
        50_000,
    ),
    Achievement(
        "rank_veteran", "🧢", "Veteran", "Reach Veteran rank.", "rank", "best_rating", 1001, 5_000
    ),
    Achievement(
        "rank_elite", "💼", "Elite", "Reach Elite rank.", "rank", "best_rating", 2001, 15_000
    ),
    Achievement("rank_pro", "🤠", "Pro", "Reach Pro rank.", "rank", "best_rating", 3001, 40_000),
    Achievement(
        "rank_master", "🧠", "Master", "Reach Master rank.", "rank", "best_rating", 4501, 100_000
    ),
    Achievement(
        "rank_grand_master",
        "👑",
        "Grand Master",
        "Reach Grand Master rank.",
        "rank",
        "best_rating",
        6001,
        200_000,
    ),
    Achievement(
        "rank_legendary",
        "🔥",
        "Legendary",
        "Reach Legendary rank.",
        "rank",
        "best_rating",
        8001,
        400_000,
    ),
    Achievement(
        "level_10", "🎓", "Learning the Ropes", "Reach heist level 10.", "rank", "level", 10, 5_000
    ),
    Achievement(
        "level_25", "🎓", "Seasoned", "Reach heist level 25.", "rank", "level", 25, 25_000
    ),
    Achievement(
        "level_50", "🎓", "Master Thief", "Reach heist level 50.", "rank", "level", 50, 100_000
    ),
    Achievement(
        "on_the_road", "🧳", "On the Road", "Travel to another city.", "travel", "trips", 1, 2_000
    ),
    Achievement("jet_setter", "✈️", "Jet Setter", "Make 10 trips.", "travel", "trips", 10, 20_000),
    Achievement(
        "tourist",
        "🗺️",
        "Tourist",
        "Visit 5 different cities.",
        "travel",
        "cities_visited",
        5,
        10_000,
    ),
    Achievement(
        "cross_country",
        "🇺🇸",
        "Cross Country",
        "Visit 10 different cities.",
        "travel",
        "cities_visited",
        10,
        40_000,
    ),
    Achievement(
        "coast_to_coast",
        "🌉",
        "Coast to Coast",
        "Visit both Port Meridian and Sunset Vale.",
        "travel",
        "coast",
        1,
        25_000,
    ),
    Achievement(
        "everywhere",
        "🌎",
        "Everywhere",
        "Visit all 20 cities.",
        "travel",
        "cities_visited",
        20,
        150_000,
    ),
    Achievement(
        "road_rage",
        "🚗",
        "Road Rage",
        "Arrive in a city in a stolen car.",
        "travel",
        "drives",
        1,
        3_000,
    ),
    Achievement(
        "highway_robbery",
        "🛣️",
        "Highway Robbery",
        "Drive a stolen car to 5 cities.",
        "travel",
        "drives",
        5,
        20_000,
    ),
    Achievement(
        "joyride_over",
        "🚨",
        "Joyride Over",
        "Get busted driving a stolen car.",
        "travel",
        "drive_busts",
        1,
        2_000,
        True,
    ),
    *[
        Achievement(
            f"event_{theme}",
            seasonal.THEMES[theme]["emoji"],
            f"{seasonal.THEMES[theme]['name']} Heister",
            f"Pull off the {themed.CONTENT[theme]['heist'][0].replace('_', ' ').title()} heist.",
            "events",
            f"ev_{theme}",
            1,
            15_000,
        )
        for theme in themed.CONTENT
    ],
    Achievement(
        "event_regular",
        "🎟️",
        "Seasonal Regular",
        "Win heists in 3 different events.",
        "events",
        "events_won",
        3,
        30_000,
    ),
    Achievement(
        "event_calendar",
        "📅",
        "Calendar Crook",
        "Win heists in 8 different events.",
        "events",
        "events_won",
        8,
        100_000,
    ),
    Achievement(
        "event_all",
        "🌍",
        "Around the World",
        "Win heists in every event.",
        "events",
        "events_won",
        len(themed.CONTENT),
        250_000,
    ),
    Achievement(
        "event_collector",
        "🎁",
        "Limited Edition",
        "Buy 5 limited-time items.",
        "events",
        "themed_bought",
        5,
        25_000,
    ),
    Achievement(
        "shady_deal",
        "🕶️",
        "Shady Deal",
        "Buy something from the black market.",
        "dealer",
        "bm_buys",
        1,
        1_000,
    ),
    Achievement(
        "regular",
        "🃏",
        "Regular",
        "Buy 10 things from the black market.",
        "dealer",
        "bm_buys",
        10,
        15_000,
    ),
    Achievement(
        "sucker",
        "🤡",
        "Sucker",
        "Get scammed by the dealer.",
        "dealer",
        "bm_scams",
        1,
        1_000,
        True,
    ),
    Achievement(
        "tinkerer", "🔨", "Tinkerer", "Craft your first item.", "dealer", "crafts", 1, 1_000
    ),
    Achievement("workshop", "🛠️", "Workshop", "Craft 10 items.", "dealer", "crafts", 10, 10_000),
]

BY_KEY: dict[str, Achievement] = {a.key: a for a in ACHIEVEMENTS}
MAX_STATS = {"best_streak", "best_rating", "level"}


def bar(current: int, goal: int, length: int = 8) -> str:
    ratio = max(0.0, min(current / goal, 1.0)) if goal else 1.0
    filled = round(ratio * length)
    return f"{'▰' * filled}{'▱' * (length - filled)}"


async def bump(cog, member, **counts: int) -> None:
    async with cog.config.user(member).ach_stats() as stats:
        for key, value in counts.items():
            if value:
                stats[key] = stats.get(key, 0) + value


async def snapshot(cog, member) -> dict:
    user_config = cog.config.user(member)
    stats = await user_config.stats()
    extra = await user_config.ach_stats()
    streak = await user_config.streak()
    if streak > extra.get("best_streak", 0):
        extra["best_streak"] = streak
        async with user_config.ach_stats() as saved:
            saved["best_streak"] = streak
    snap = {
        "success": stats.get("success", 0),
        "fail": stats.get("fail", 0),
        "caught": stats.get("caught", 0),
        "best_rating": await user_config.best_rating(),
        "level": await user_config.level(),
    }
    snap.update(extra)
    visited = await user_config.visited()
    snap["cities_visited"] = len({travel.fix(k) for k in visited})
    snap["events_won"] = sum(1 for k, v in extra.items() if k.startswith("ev_") and v > 0)
    snap["coast"] = int({"port_meridian", "sunset_vale"} <= {travel.fix(k) for k in visited})
    return snap


async def check(cog, member) -> list[Achievement]:
    user_config = cog.config.user(member)
    snap = await snapshot(cog, member)
    unlocked: list[Achievement] = []
    async with user_config.ach() as owned:
        for ach in ACHIEVEMENTS:
            if ach.key in owned:
                continue
            if snap.get(ach.stat, 0) >= ach.goal:
                owned[ach.key] = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
                unlocked.append(ach)
    for ach in unlocked:
        with contextlib.suppress(errors.BalanceTooHigh):
            await bank.deposit_credits(member, ach.reward)
    return unlocked


def unlock_lines(unlocked: list[Achievement], currency: str) -> list[str]:
    return [
        f"-# 🏅 Achievement unlocked: {a.emoji} **{a.name}** (+{a.reward:,} {currency})"
        for a in unlocked
    ]


async def announce(cog, member, channel, unlocked: list[Achievement]) -> None:
    if not unlocked or channel is None:
        return
    currency = await bank.get_currency_name(member.guild)
    colour = await cog.bot.get_embed_colour(channel)
    body = "## 🏅 Achievement unlocked\n" + "\n".join(
        f"{a.emoji} **{a.name}** - {a.desc}\n-# +{a.reward:,} {currency}" for a in unlocked
    )
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(f"{member.mention}\n{body}"), accent_colour=colour
        )
    )
    with contextlib.suppress(discord.HTTPException):
        await channel.send(view=view)


async def progress(cog, member) -> tuple[dict, dict]:
    snap = await snapshot(cog, member)
    owned = await cog.config.user(member).ach()
    return snap, owned


def category_lines(category: str, snap: dict, owned: dict, currency: str) -> list[str]:
    lines: list[str] = []
    for ach in ACHIEVEMENTS:
        if ach.category != category:
            continue
        stamp = owned.get(ach.key)
        if stamp:
            lines.append(
                f"✅ {ach.emoji} **{ach.name}** - {ach.desc}\n"
                f"-# +{ach.reward:,} {currency} · <t:{stamp}:d>"
            )
        elif ach.hidden:
            lines.append("🔒 ❓ **???** - Hidden achievement.")
        else:
            current = min(snap.get(ach.stat, 0), ach.goal)
            lines.append(
                f"🔒 {ach.emoji} **{ach.name}** - {ach.desc}\n"
                f"-# {bar(current, ach.goal)} {current:,}/{ach.goal:,} · +{ach.reward:,} {currency}"
            )
    return lines


def totals(owned: dict) -> tuple[int, int, int]:
    count = sum(1 for key in owned if key in BY_KEY)
    earned = sum(BY_KEY[key].reward for key in owned if key in BY_KEY)
    return count, len(ACHIEVEMENTS), earned
