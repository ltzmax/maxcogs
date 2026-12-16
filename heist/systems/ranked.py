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
from red_commons.logging import getLogger
from redbot.core import bank, errors


log = getLogger("red.cogs.heist.ranked")

TIERS: list[tuple[int, str, str]] = [
    (0, "Rookie", "🔰"),
    (1001, "Veteran", "🧢"),
    (2001, "Elite", "💼"),
    (3001, "Pro", "🤠"),
    (4501, "Master", "🧠"),
    (6001, "Grand Master", "👑"),
    (8001, "Legendary", "🔥"),
]
DIVISIONS = 5
ROMAN = ["I", "II", "III", "IV", "V"]
DEFAULT_TIER_REWARDS: list[int] = [0, 5_000, 15_000, 40_000, 90_000, 200_000, 400_000]
DEFAULT_TOP_BONUS: list[int] = [500_000, 250_000, 100_000]
DEFAULT_SOFT_RESET = 50
PROTECTED_BELOW = 1000


def _build_ranks() -> list[tuple[int, str, str, int]]:
    ranks = []
    for t, (start, name, emoji) in enumerate(TIERS):
        if t + 1 >= len(TIERS):
            ranks.append((start, name, emoji, t))
            continue
        span = TIERS[t + 1][0] - start
        for d in range(DIVISIONS):
            ranks.append((start + round(d * span / DIVISIONS), f"{name} {ROMAN[d]}", emoji, t))
    return ranks


RANKS = _build_ranks()


def tier_by_name(text: str) -> int | None:
    wanted = text.lower().replace("_", " ").strip()
    for i, (_, name, _) in enumerate(TIERS):
        if name.lower() == wanted:
            return i
    return None


async def tier_rewards(cog) -> list[int]:
    values = list(await cog.config.rank_rewards())
    values += DEFAULT_TIER_REWARDS[len(values) :]
    return values[: len(TIERS)]


async def top_bonus(cog) -> list[int]:
    return list(await cog.config.top_bonus())


async def soft_reset(cog) -> float:
    return max(0, min(100, int(await cog.config.soft_reset()))) / 100


def rank_index(rating: int) -> int:
    index = 0
    for i, (floor, _, _, _) in enumerate(RANKS):
        if rating >= floor:
            index = i
    return index


def rank_info(rating: int) -> dict:
    index = rank_index(rating)
    floor, name, emoji, tier = RANKS[index]
    nxt = RANKS[index + 1] if index + 1 < len(RANKS) else None
    if nxt:
        span = nxt[0] - floor
        pct = (rating - floor) / span if span else 1.0
    else:
        pct = 1.0
    return {
        "index": index,
        "tier": tier,
        "tier_name": TIERS[tier][1],
        "name": name,
        "emoji": emoji,
        "floor": floor,
        "next_floor": nxt[0] if nxt else None,
        "next_name": nxt[1] if nxt else None,
        "pct": max(0.0, min(pct, 1.0)),
    }


def rank_label(rating: int) -> str:
    info = rank_info(rating)
    return f"{info['emoji']} {info['name']}"


def rating_bar(pct: float, length: int = 12) -> str:
    filled = min(length, max(0, round(pct * length)))
    return "▰" * filled + "▱" * (length - filled)


def streak_bonus(streak: int) -> int:
    return min(max(streak - 2, 0) * 2, 10)


RATING_SUCCESS = 2.0
RATING_FAIL = 0.35
RATING_CAUGHT = 0.15


def rating_delta(xp_reward: int, outcome: str, rating: int, new_streak: int) -> int:
    base = 20 + xp_reward // 5
    if outcome == "success":
        return int(base * RATING_SUCCESS) + streak_bonus(new_streak)
    return max(1, int(base * (RATING_CAUGHT if outcome == "caught" else RATING_FAIL)))


async def apply_result(cog, member, xp_reward: int, outcome: str) -> tuple[int, int, int, int]:
    user_config = cog.config.user(member)
    rating = await user_config.rating()
    streak = await user_config.streak()
    new_streak = streak + 1 if outcome == "success" else 0
    delta = rating_delta(xp_reward, outcome, rating, new_streak)
    new_rating = max(0, rating + delta)
    delta = new_rating - rating
    await user_config.rating.set(new_rating)
    await user_config.streak.set(new_streak)
    if new_rating > await user_config.best_rating():
        await user_config.best_rating.set(new_rating)
    return rating, new_rating, delta, new_streak


async def season_state(cog) -> tuple[int, float]:
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    ends_at = await cog.config.season_ends_at()
    if ends_at is None:
        days = await cog.config.season_days()
        ends_at = now + days * 86400
        await cog.config.season_ends_at.set(ends_at)
    return await cog.config.season(), ends_at


def season_title(season: int, name: str | None) -> str:
    return f"Season {season}: {name}" if name else f"Season {season}"


async def season_name(cog, season: int) -> str | None:
    return (await cog.config.season_names()).get(str(season)) or None


async def set_season_name(cog, season: int, name: str | None) -> None:
    async with cog.config.season_names() as names:
        if name:
            names[str(season)] = name
        else:
            names.pop(str(season), None)


async def leaderboard(cog, guild: discord.Guild | None = None, limit: int = 10):
    rows = []
    for user_id, data in (await cog.config.all_users()).items():
        rating = data.get("rating", 0)
        if rating <= 0:
            continue
        if guild is not None and guild.get_member(user_id) is None:
            continue
        rows.append((user_id, rating))
    rows.sort(key=lambda row: row[1], reverse=True)
    return rows[:limit]


async def position_of(cog, guild: discord.Guild, user_id: int) -> int | None:
    rows = await leaderboard(cog, guild, limit=100000)
    for i, (uid, _) in enumerate(rows, 1):
        if uid == user_id:
            return i
    return None


async def end_season(cog) -> dict:
    season = await cog.config.season()
    days = await cog.config.season_days()
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    users = await cog.config.all_users()
    ranked_rows = sorted(
        ((uid, d.get("rating", 0)) for uid, d in users.items() if d.get("rating", 0) > 0),
        key=lambda row: row[1],
        reverse=True,
    )
    rewards = await tier_rewards(cog)
    bonuses = await top_bonus(cog)
    reset = await soft_reset(cog)
    paid = 0
    for position, (uid, rating) in enumerate(ranked_rows):
        reward = rewards[rank_info(rating)["tier"]]
        if position < len(bonuses):
            reward += bonuses[position]
        user_config = cog.config.user_from_id(uid)
        if reward:
            pending = await user_config.pending_rewards()
            await user_config.pending_rewards.set(pending + reward)
            paid += reward
        await user_config.rating.set(int(rating * reset))
        await user_config.streak.set(0)
    summary = {
        "season": season,
        "name": await season_name(cog, season),
        "top": ranked_rows[:3],
        "players": len(ranked_rows),
        "paid": paid,
        "reset": int(reset * 100),
    }
    await cog.config.last_season.set(summary)
    await cog.config.season.set(season + 1)
    await cog.config.season_ends_at.set(now + days * 86400)
    return summary


async def maybe_end_season(cog) -> dict | None:
    _, ends_at = await season_state(cog)
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    if now >= ends_at:
        return await end_season(cog)
    return None


async def claim_rewards(cog, member: discord.Member) -> tuple[int, str]:
    user_config = cog.config.user(member)
    pending = await user_config.pending_rewards()
    if pending <= 0:
        return 0, "You have nothing to claim."
    currency = await bank.get_currency_name(member.guild)
    try:
        await bank.deposit_credits(member, pending)
    except errors.BalanceTooHigh:
        return 0, "Your balance is too high to receive that. Spend some and try again."
    await user_config.pending_rewards.set(0)
    return pending, f"Claimed **{pending:,} {currency}** in season rewards."


def build_season_view(
    summary: dict, colour: discord.Colour | None = None
) -> discord.ui.LayoutView:
    medals = ["🥇", "🥈", "🥉"]
    lines = []
    for i, (uid, rating) in enumerate(summary["top"]):
        lines.append(f"{medals[i]} <@{uid}> - **{rating:,}** ({rank_label(rating)})")
    body = f"## 🏆 Heist {season_title(summary['season'], summary.get('name'))} has ended\n"
    body += "\n".join(lines) if lines else "Nobody ranked this season."
    body += (
        f"\n\n-# {summary['players']:,} ranked players. Ratings were reset to "
        f"{summary.get('reset', 50)}% for the new season. "
        "Use `heist rank` to claim your rewards."
    )
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(discord.ui.TextDisplay(body), accent_colour=colour))
    return view
