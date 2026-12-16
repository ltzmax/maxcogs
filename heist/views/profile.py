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
from redbot.core import bank
from redbot.core.utils.chat_formatting import humanize_number

from ..core import trips
from ..core.utils import HEISTS, ITEMS, fmt, item_summary
from ..systems import city, ranked, seasonal, travel, treasury
from ..systems.leveling import MAX_LEVEL, xp_bar, xp_progress
from .base import _container, heat_bar


async def build_profile_view(
    cog, member: discord.Member, colour: discord.Colour | None = None
) -> discord.ui.LayoutView:
    user_config = cog.config.user(member)
    state = await city.get_state(cog, member)
    active = await user_config.active_heist()
    jail = await user_config.jail()
    heat = await cog._get_effective_heat(member)
    stats = await user_config.stats()
    xp = await user_config.xp()
    level = await user_config.level()
    rating = await user_config.rating()
    streak = await user_config.streak()
    pending = await user_config.pending_rewards()
    debt = await user_config.debt()
    equipped = await user_config.equipped()
    inventory = await user_config.inventory()
    season, ends_at = await ranked.season_state(cog)
    currency = await bank.get_currency_name(member.guild)

    info = ranked.rank_info(rating)
    level, into, span, pct = xp_progress(xp, level)
    if info["next_floor"]:
        rank_line = f"{ranked.rating_bar(info['pct'])} {rating:,}/{info['next_floor']:,}"
    else:
        rank_line = f"{rating:,} rating · top rank"
    level_line = (
        "Max level"
        if level >= MAX_LEVEL
        else f"{xp_bar(pct)} {humanize_number(into)}/{humanize_number(span)} XP"
    )
    header = discord.ui.Section(
        discord.ui.TextDisplay(
            f"## {member.display_name}\n"
            f"{info['emoji']} **{info['name']}** · {rank_line}\n"
            f"🎓 **Level {level}** {level_line}"
        ),
        accessory=discord.ui.Thumbnail(member.display_avatar.url),
    )

    success = stats.get("success", 0)
    fail = stats.get("fail", 0)
    caught = stats.get("caught", 0)
    total = success + fail + caught
    win_rate = f"{success / total * 100:.0f}%" if total else "-"
    career = (
        "**Career**\n"
        f"✅ {humanize_number(success)}  ·  ❌ {humanize_number(fail)}  ·  🚨 {humanize_number(caught)}\n"
        f"-# {humanize_number(total)} heists · {win_rate} win rate · 🔥 streak {streak}"
    )

    status_lines = ["**Status**"]
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    if active and not active.get("lobby") and active["end_time"] > now:
        end_ts = int(active["end_time"])
        status_lines.append(f"🎭 {fmt(active['type'])} · finishes <t:{end_ts}:R>")
    elif active and active.get("lobby"):
        status_lines.append("🎭 Waiting in a crew lobby")
    else:
        status_lines.append("🎭 No active heist")
    if jail and jail["end_time"] > now:
        end_ts = int(jail["end_time"])
        bail = jail["bail_amount"]
        status_lines.append(
            f"⛓️ In jail until <t:{end_ts}:R>\n-# Bail {bail:,} + {int(bail * 0.15):,} tax"
        )
    else:
        status_lines.append("🕊️ Free")
    status_lines.append(f"🌡️ Heat {heat_bar(heat)}")
    if debt > 0:
        status_lines.append(f"💸 Debt {debt:,} {currency}")

    def slot(name: str, label: str) -> str:
        item = equipped.get(name)
        if item and item in ITEMS and inventory.get(item, 0) > 0:
            return (
                f"**{label}** {ITEMS[item][0]} {fmt(item)} ×{inventory[item]}\n"
                f"-# {item_summary(item)}"
            )
        return f"**{label}** *empty*"

    loadout = "**Loadout**\n" + "\n".join(
        [slot("shield", "🛡️ Shield"), slot("tool", "🔧 Tool"), slot("consumable", "💊 Consumable")]
    )

    parts: list = [
        header,
        discord.ui.Separator(),
        discord.ui.TextDisplay(career),
        discord.ui.Separator(),
        discord.ui.TextDisplay("\n".join(status_lines)),
        discord.ui.Separator(),
        discord.ui.TextDisplay(loadout),
    ]
    footer = f"-# {state.phase_emoji} {state.phase_label} · {ranked.season_title(season, await ranked.season_name(cog, season))} ends <t:{int(ends_at)}:R>"
    if pending > 0:
        footer += f"\n-# 🎁 {pending:,} season rewards waiting. Use `heist rank` to claim."
    parts.append(discord.ui.TextDisplay(footer))
    return _container(*parts, colour=colour)


async def build_city_view(
    cog, colour: discord.Colour | None = None, member: discord.Member | None = None
) -> discord.ui.LayoutView:
    state = await city.get_state(cog, member)
    vault = ""
    if member is not None:
        home, trip = await trips.status(cog, member)
        spot = travel.get(home)
        where = f"\n📍 **{travel.label(home)}** · {spot.pop:,} people"
        if trip:
            where += f"\n✈️ Travelling to **{travel.label(trip['dest'])}**, landing <t:{int(trip['arrive_at'])}:R>."
        vault = (
            f"{where}\n"
            f"-# Police x{travel.police_mult(home):.2f} · Rewards x{travel.reward_mult(home):.2f} · "
            f"Specialties: {', '.join(h.replace('_', ' ').title() for h in spot.focus)}\n"
            f"🏛️ **City treasury:** {await treasury.describe(cog, member.guild, home)}\n"
            "-# Bail taxes pile up here. Rob the Tax Office to take a cut."
        )
    lines = [
        f"## 🌆 The City\n{state.header_line()}{vault}",
        (
            f"Night falls <t:{state.next_night_ts()}:R>."
            if not state.is_night
            else f"Dawn breaks <t:{state.next_change_ts()}:R>."
        ),
    ]
    parts: list = [discord.ui.TextDisplay("\n".join(lines)), discord.ui.Separator()]
    if state.event:
        mods = state.event["mods"]
        effects = []
        if mods.success_add:
            effects.append(f"Success {mods.success_add:+d}%")
        if mods.reward_mult != 1.0:
            effects.append(f"Rewards x{mods.reward_mult:g}")
        if mods.police_mult != 1.0:
            effects.append(f"Police x{mods.police_mult:g}")
        if mods.loss_mult != 1.0:
            effects.append(f"Losses x{mods.loss_mult:g}")
        parts.append(
            discord.ui.TextDisplay(
                f"### {state.event['emoji']} {state.event['name']}\n{state.event['blurb']}\n"
                f"-# {' · '.join(effects)} · ends <t:{int(state.event_ends_at)}:R>"
            )
        )
    else:
        parts.append(discord.ui.TextDisplay("### 🌫️ Quiet streets\nNo city event right now."))
    for key, ends in state.themes:
        theme = seasonal.THEMES[key]
        parts.append(
            discord.ui.TextDisplay(
                f"### {theme['emoji']} {theme['name']}\n{theme['blurb']}\n"
                f"-# {seasonal.effects_text(key)} · ends <t:{int(ends)}:R>"
            )
        )
    parts.append(discord.ui.Separator())
    best = [n for n in HEISTS if city.favourable(n, state) and not HEISTS[n].get("crew_size")]
    shown = ", ".join(f"{HEISTS[n]['emoji']} {fmt(n)}" for n in best[:12]) or "none"
    parts.append(
        discord.ui.TextDisplay(
            f"**Best jobs right now**\n{shown}\n"
            f"-# Night jobs get +8% success and +15% rewards after dark but face more patrols. "
            f"Bank jobs do best by day. "
            f"{'The black market is open.' if state.market_open else 'The black market opens at night.'}"
        )
    )
    return _container(*parts, colour=colour)
