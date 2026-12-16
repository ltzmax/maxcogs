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
import contextlib
import datetime
import random

import discord
from red_commons.logging import getLogger
from redbot.core import bank, errors

from ..systems import achievements, city, ranked, travel, treasury
from ..systems.city import Modifiers
from ..systems.events import get_event_multiplier
from ..systems.incidents import incident_count, run_incident
from ..systems.leveling import award_xp, level_success_bonus, xp_bar, xp_progress
from ..systems.planning import GETAWAYS, clamp_chance, compute_odds, driver_cost
from . import trips
from .meta import (
    _CREW_FLAVOUR_CAUGHT,
    _CREW_FLAVOUR_FAIL,
    _CREW_FLAVOUR_SUCCESS,
    _FLAVOUR_CAUGHT,
    _FLAVOUR_FAIL,
    _FLAVOUR_MATERIAL,
    _FLAVOUR_SHIELD,
    _FLAVOUR_SUCCESS,
    _FLAVOUR_TOOL,
)
from .utils import HEISTS, ITEMS, confiscate_on_arrest, fmt, tool_applies
from .utils import spend as _spend


log = getLogger("red.cogs.heist.handlers")


def use_loadout(inventory: dict, equipped: dict, heist_type: str) -> dict:
    used = {
        "tool": None,
        "tool_boost": 0.0,
        "consumable": None,
        "success_boost": 0.0,
        "police_cut": 0.0,
        "jail_cut": 0.0,
    }
    tool = equipped.get("tool")
    if tool and inventory.get(tool, 0) > 0:
        tool_data = ITEMS.get(tool, (None, {}))[1]
        if tool_applies(tool_data, heist_type):
            used["tool"] = tool
            used["tool_boost"] = tool_data.get("boost", 0.0)
            _spend(inventory, equipped, "tool", tool)
    consumable = equipped.get("consumable")
    if consumable and inventory.get(consumable, 0) > 0:
        cdata = ITEMS.get(consumable, (None, {}))[1]
        used["consumable"] = consumable
        used["success_boost"] = cdata.get("success_boost", 0.0)
        used["police_cut"] = cdata.get("police_cut", 0.0)
        used["jail_cut"] = cdata.get("jail_cut", 0.0)
        _spend(inventory, equipped, "consumable", consumable)
    return used


def _rank_lines(old_rating: int, new_rating: int, delta: int, streak: int) -> str:
    old_info = ranked.rank_info(old_rating)
    info = ranked.rank_info(new_rating)
    arrow = "📈" if delta >= 0 else "📉"
    line = f"{arrow} **{delta:+d}** rating · {info['emoji']} {info['name']} {new_rating:,}"
    if info["next_floor"]:
        line += f"/{info['next_floor']:,} {ranked.rating_bar(info['pct'], 8)}"
    if info["index"] > old_info["index"]:
        line += f"\n⬆️ **Promoted to {info['emoji']} {info['name']}!**"
    elif info["index"] < old_info["index"]:
        line += f"\n⬇️ Demoted to {info['emoji']} {info['name']}."
    if streak >= 3:
        line += f"\n🔥 {streak} win streak (+{ranked.streak_bonus(streak)} bonus rating)"
    return line


def _unique(tags) -> list[str]:
    seen: list[str] = []
    for tag in tags:
        if tag not in seen:
            seen.append(tag)
    return seen


def build_result_view(
    member: discord.Member,
    heist_type: str,
    heist_emoji: str,
    outcome: str,
    payout: list[str],
    tags: list[str],
    footer: list[str],
    colour: discord.Colour,
) -> discord.ui.LayoutView:
    if outcome == "caught":
        narrative = random.choice(_FLAVOUR_CAUGHT)
        status = "🚨 Caught"
    elif outcome == "success":
        narrative = random.choice(_FLAVOUR_SUCCESS)
        status = "✅ Success"
    else:
        narrative = random.choice(_FLAVOUR_FAIL)
        status = "❌ Failed"

    header = discord.ui.Section(
        discord.ui.TextDisplay(
            f"## {heist_emoji} {fmt(heist_type)}\n### {status}\n{member.mention}\n*{narrative}*"
        ),
        accessory=discord.ui.Thumbnail(member.display_avatar.url),
    )
    components: list = [header]
    if payout:
        components.append(discord.ui.Separator())
        components.append(discord.ui.TextDisplay("\n".join(payout)))
    if tags:
        components.append(discord.ui.TextDisplay("-# " + " · ".join(tags)))
    if footer:
        components.append(discord.ui.Separator())
        components.append(discord.ui.TextDisplay("\n".join(footer)))
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(*components, accent_colour=colour))
    return view


async def begin_heist(
    cog,
    member: discord.Member,
    channel,
    heist_type: str,
    approach: str,
    getaway: str,
    tax_agreed: bool = False,
) -> tuple[bool, str | dict]:
    data = await cog.get_heist_settings(heist_type)
    if await cog._has_active_heist(member, channel.id):
        return False, "You have an active heist ongoing. Wait for it to finish."
    need = await cog.unlock_level(heist_type)
    if await cog.config.user(member).level() < need:
        return False, f"🔒 {fmt(heist_type)} unlocks at **level {need}**."

    if data.get("theme"):
        live = (await city.get_state(cog, member)).theme_keys
        if data["theme"] not in live:
            return False, "That heist is only available during its event."

    now = datetime.datetime.now(datetime.timezone.utc)
    cooldowns = await cog.config.user(member).heist_cooldowns()
    last = cooldowns.get(heist_type)
    if last:
        last_time = datetime.datetime.fromtimestamp(last, tz=datetime.timezone.utc)
        if now - last_time < data["cooldown"]:
            ready = int((last_time + data["cooldown"]).timestamp())
            return False, f"On cooldown. Ready <t:{ready}:R>."

    home, trip = await trips.status(cog, member)
    if trip:
        return (
            False,
            f"You're on the way to **{travel.label(trip['dest'])}**. "
            f"You land <t:{int(trip['arrive_at'])}:R>.",
        )

    if data.get("treasury") and await treasury.get(cog, member.guild, home) < treasury.MIN_POOL:
        pool_text = await treasury.describe(cog, member.guild, home)
        return (
            False,
            f"The {travel.get(home).name} vault only holds {pool_text}. "
            "Come back when more people have paid bail here.",
        )

    state = await city.get_state(cog, member)
    odds = await compute_odds(cog, member, heist_type, data, state, approach, getaway)

    cost = 0
    if GETAWAYS.get(getaway, GETAWAYS["car"]).paid:
        cost = driver_cost(data, heist_type)
        balance = await bank.get_balance(member)
        if balance < cost:
            return False, f"You can't afford the driver ({cost:,}). Pick another getaway."
        await bank.withdraw_credits(member, cost)

    duration = max(20.0, data["duration"].total_seconds() * odds["duration_scale"])
    end_time = now + datetime.timedelta(seconds=duration)
    cooldowns[heist_type] = now.timestamp()
    await cog.config.user(member).heist_cooldowns.set(cooldowns)
    await cog.config.user(member).active_heist.set(
        {
            "type": heist_type,
            "end_time": end_time.timestamp(),
            "channel_id": channel.id,
            "tax_agreed": tax_agreed,
            "mods": odds["mods"].to_dict(),
            "choices": [],
            "approach": approach,
            "getaway": getaway,
            "city": home,
        }
    )

    if member.id in cog.pending_tasks:
        cog.pending_tasks[member.id].cancel()
    cog.pending_tasks[member.id] = asyncio.create_task(
        schedule_resolve(cog, member.id, duration, heist_type, channel)
    )
    return True, {
        "end_ts": int(end_time.timestamp()),
        "duration": duration,
        "odds": odds,
        "cost": cost,
        "data": data,
    }


async def schedule_resolve(
    cog,
    user_id: int,
    seconds: float,
    heist_type: str,
    channel=None,
    incidents: bool = True,
):
    try:
        clock = asyncio.get_running_loop().time
        started = clock()
        count = incident_count(seconds) if incidents and channel else 0
        gap = seconds / (count + 1)
        for i in range(count):
            delay = started + gap * (i + 1) - clock()
            if delay > 0:
                await asyncio.sleep(delay)
            window = max(10.0, min(45.0, gap * 0.8))
            result = await run_incident(cog, user_id, channel, window)
            if result:
                async with cog.config.user_from_id(user_id).active_heist() as active:
                    if active:
                        active.setdefault("choices", []).append(result)
        remaining = started + seconds - clock()
        if remaining > 0:
            await asyncio.sleep(remaining)
        user = cog.bot.get_user(user_id)
        if user and channel:
            await resolve_heist(cog, user, heist_type, channel)
        cog.pending_tasks.pop(user_id, None)
    except asyncio.CancelledError:
        log.info("Schedule resolve task cancelled for user %s on heist %s", user_id, heist_type)
        raise
    except Exception as e:
        log.error(
            "Error in schedule_resolve for user %s, heist %s: %s",
            user_id,
            heist_type,
            e,
            exc_info=True,
        )


async def resolve_heist(
    cog,
    user: discord.User,
    heist_type: str,
    channel: discord.TextChannel,
    fallback_channel_id: int | None = None,
):
    member = None
    try:
        data = await cog.get_heist_settings(heist_type)
        member = channel.guild.get_member(user.id)
        if not member:
            log.warning(
                "User %s not found in guild %s for heist %s",
                user.id,
                channel.guild.id,
                heist_type,
            )
            return

        currency_name = await bank.get_currency_name(channel.guild)
        user_config = cog.config.user(member)
        inventory = await user_config.inventory()
        equipped = await user_config.equipped()
        active = await user_config.active_heist() or {}
        heat = await cog._get_effective_heat(member)
        material_heat = await user_config.material_heat()
        debt = await user_config.debt()
        tax_agreed = active.get("tax_agreed", False)
        event_multiplier, _event_ends_at = await get_event_multiplier(cog.config)

        mods = Modifiers.from_dict(active.get("mods"))
        for choice in active.get("choices", []):
            mods = mods.combine(Modifiers.from_dict(choice.get("mods")))
        choice_labels = [c["label"] for c in active.get("choices", []) if c.get("label")]

        home = active.get("city") or await travel.location(cog, member)

        used = use_loadout(inventory, equipped, heist_type)
        if used["tool"] or used["consumable"]:
            await user_config.inventory.set(inventory)
            await user_config.equipped.set(equipped)

        level = await user_config.level()
        lv_bonus = level_success_bonus(level)
        base_success = random.randint(data["min_success"], data["max_success"])
        flat = int(used["tool_boost"] * 100) + int(used["success_boost"] * 100) + mods.success_add
        success_chance = clamp_chance((base_success + flat) / 100 + lv_bonus)
        success = random.random() < success_chance

        loot_item = (
            heist_type
            if heist_type in ITEMS and ITEMS[heist_type][1].get("type") == "loot"
            else None
        )

        reward = 0
        payout: list[str] = []

        if success:
            if loot_item:
                inventory[loot_item] = inventory.get(loot_item, 0) + 1
                await user_config.inventory.set(inventory)
                payout.append(f"You stole a **{fmt(loot_item)}** from the {fmt(heist_type)}.")
            else:
                if data.get("treasury"):
                    pool = await treasury.get(cog, channel.guild, home)
                    base_reward = int(
                        pool * random.randint(data["min_reward"], data["max_reward"]) / 100
                    )
                    reward = int(base_reward * event_multiplier * mods.reward_mult)
                    reward = await treasury.take(cog, channel.guild, reward, home)
                else:
                    base_reward = random.randint(data["min_reward"], data["max_reward"])
                    reward = int(base_reward * event_multiplier * mods.reward_mult)
                if data.get("treasury") and reward <= 0:
                    payout.append(
                        "🏛️ The city vault was already empty. You walked out with nothing."
                    )
                else:
                    try:
                        await bank.deposit_credits(member, reward)
                        line = f"💰 **+{reward:,} {currency_name}** added to your balance."
                        if data.get("treasury"):
                            line = (
                                f"🏛️ **+{reward:,} {currency_name}** taken from the city treasury."
                            )
                        elif reward != base_reward:
                            line += f"\n-# Base haul {base_reward:,}, adjusted by bonuses."
                        payout.append(line)
                    except errors.BalanceTooHigh:
                        payout.append(
                            f"You would have gained {reward:,} {currency_name}, "
                            "but your balance is already at the maximum."
                        )
                        if data.get("treasury"):
                            await treasury.add(cog, channel.guild, reward, home)
                        reward = 0
        else:
            loss = int(random.randint(data["min_loss"], data["max_loss"]) * mods.loss_mult)
            reduction = 0.0
            equipped_shield = equipped.get("shield")
            if equipped_shield and inventory.get(equipped_shield, 0) > 0:
                shield_data = ITEMS.get(equipped_shield, (None, {}))[1]
                reduction = shield_data.get("reduction", 0.0)
                _spend(inventory, equipped, "shield", equipped_shield)
                await user_config.equipped.set(equipped)
                await user_config.inventory.set(inventory)
                payout.append(f"🛡️ {random.choice(_FLAVOUR_SHIELD)}")

            loss = int(loss * (1 - reduction))
            balance = await bank.get_balance(member)
            if loss > 0:
                if balance >= loss:
                    await bank.withdraw_credits(member, loss)
                    payout.append(f"💸 **-{loss:,} {currency_name}** deducted from your balance.")
                else:
                    debt_to_add = loss
                    tax = 0
                    if tax_agreed:
                        tax = int(loss * 0.2)
                        debt_to_add += tax
                    new_debt = debt + debt_to_add
                    await user_config.debt.set(new_debt)
                    debt_msg = f"📉 **{debt_to_add:,} {currency_name}** added to your debt"
                    if tax > 0:
                        debt_msg += f" (incl. {tax:,} tax)"
                    debt_msg += f". Total debt: **{new_debt:,}**."
                    payout.append(debt_msg)
            else:
                payout.append("Your shield absorbed everything. No losses this time.")

        if used["tool"]:
            payout.append(
                f"🔧 {random.choice(_FLAVOUR_TOOL)}\n"
                f"-# {fmt(used['tool'])} used (+{used['tool_boost'] * 100:.0f}% success)"
            )
        if used["consumable"]:
            payout.append(f"-# 💊 {fmt(used['consumable'])} used.")

        heat += 1
        now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()
        await user_config.heat.set(heat)
        await user_config.heat_last_set.set(now_ts)
        material_heat += 1
        await user_config.material_heat.set(material_heat)

        material_drop_chance = data.get("material_drop_chance", 0.0)
        adjusted_chance = min(material_drop_chance + (material_heat * 0.04), 0.9)
        if random.random() < adjusted_chance:
            await user_config.material_heat.set(0)
            materials = data.get("material_tiers") or [
                k for k, v in ITEMS.items() if v[1].get("type") == "material"
            ]
            if materials:
                dropped = random.choice(materials)
                qty = random.randint(1, 3) if success else random.randint(1, 2)
                inventory[dropped] = inventory.get(dropped, 0) + qty
                await user_config.inventory.set(inventory)
                payout.append(
                    f"🧱 {random.choice(_FLAVOUR_MATERIAL)}\n-# Found {qty}× {fmt(dropped)}"
                )

        caught = False
        seized: list[str] = []
        police = (data["police_chance"] + heat * 0.02) * mods.police_mult
        police = max(0.0, min(police * (1 - used["police_cut"]), 0.9))
        if random.random() < police:
            caught = True
            await user_config.heat.set(0)
            jail_scale = 1 - used["jail_cut"]
            bail_amount = int(data["max_loss"] * random.uniform(0.5, 1.0) * jail_scale)
            jail_duration = data["jail_time"] * jail_scale
            end_time = datetime.datetime.now(datetime.timezone.utc) + jail_duration
            await user_config.jail.set(
                {"end_time": end_time.timestamp(), "bail_amount": bail_amount}
            )

            if success:
                if loot_item:
                    current = inventory.get(loot_item, 0)
                    if current > 0:
                        inventory[loot_item] = current - 1
                        if inventory[loot_item] <= 0:
                            inventory.pop(loot_item, None)
                        payout.append(f"🚔 Police confiscated the **{fmt(loot_item)}**.")
                elif reward > 0:
                    await bank.withdraw_credits(member, reward)
                    if data.get("treasury"):
                        await treasury.add(cog, channel.guild, reward, home)
                    payout.append(f"🚔 Police seized **{reward:,} {currency_name}** from you.")
            else:
                loot_items = [
                    k for k in inventory if ITEMS.get(k, (None, {}))[1].get("type") == "loot"
                ]
                if loot_items:
                    item = random.choice(loot_items)
                    current = inventory.get(item, 0)
                    if current > 0:
                        inventory[item] = current - 1
                        if inventory[item] <= 0:
                            inventory.pop(item, None)
                        payout.append(f"🚔 Police confiscated your **{fmt(item)}**.")

            seized = confiscate_on_arrest(inventory, equipped)
            if seized:
                payout.append(
                    "🚔 Police seized your gear: " + ", ".join(f"**{x}**" for x in seized)
                )
            await user_config.inventory.set(inventory)
            await user_config.equipped.set(equipped)

            tax = int(bail_amount * 0.15)
            total_bail = bail_amount + tax
            end_ts = int(end_time.timestamp())
            payout.append(
                f"⛓️ **In jail** until <t:{end_ts}:f> (<t:{end_ts}:R>).\n"
                f"Bail: {bail_amount:,} + {tax:,} tax = **{total_bail:,}** {currency_name}."
            )

        outcome = "caught" if caught else ("success" if success else "fail")

        async with user_config.stats() as stats:
            key = {"caught": "caught", "success": "success", "fail": "fail"}[outcome]
            stats[key] = stats.get(key, 0) + 1

        old_rating, new_rating, delta, streak = await ranked.apply_result(
            cog, member, data.get("xp_reward", 50), outcome
        )
        footer = [_rank_lines(old_rating, new_rating, delta, streak)]

        old_level, new_level, xp_gained = await award_xp(cog, member, heist_type, success, caught)
        new_xp = await user_config.xp()
        lvl, into, span, pct = xp_progress(new_xp, new_level)
        level_up_str = (
            f" - **Level up! {old_level} -> {new_level}** 🎉" if new_level > old_level else ""
        )
        footer.append(
            f"-# 🎓 +{xp_gained} XP{level_up_str} · Lv.{lvl} {xp_bar(pct)} {into:,}/{span:,}"
        )
        if new_level > old_level and await cog.config.level_locks():
            opened = [
                n
                for n in HEISTS
                if not HEISTS[n].get("theme")
                and old_level < (await cog.get_heist_settings(n))["min_level"] <= new_level
            ]
            if opened:
                footer.append("🔓 **Unlocked:** " + ", ".join(fmt(n) for n in opened))

        state = await city.get_state(cog, member)
        decisions = active.get("choices", [])
        await achievements.bump(
            cog,
            member,
            earned=reward if not caught else 0,
            incidents=len(decisions),
            gambles_won=sum(1 for c in decisions if c.get("gamble") and c.get("won")),
            seized=1 if seized else 0,
            tax_hits=1 if data.get("treasury") and success and not caught and reward > 0 else 0,
            night_wins=1 if success and state.is_night else 0,
            day_wins=1 if success and not state.is_night else 0,
            **({f"ev_{data['theme']}": 1} if data.get("theme") and success else {}),
        )
        unlocked = await achievements.check(cog, member)
        footer.extend(achievements.unlock_lines(unlocked, currency_name))

        tags = _unique(mods.tags)
        if event_multiplier > 1:
            tags.append(f"🎉 {event_multiplier}x event")
        if choice_labels:
            footer.insert(0, "-# Decisions: " + ", ".join(choice_labels))

        result_view = build_result_view(
            member,
            heist_type,
            data.get("emoji", "🎭"),
            outcome,
            payout,
            tags,
            footer,
            await cog.bot.get_embed_colour(channel),
        )

        try:
            await channel.send(view=result_view)
        except discord.Forbidden:
            log.warning("Cannot send to %s", channel.id)
            if fallback_channel_id:
                fb = cog.bot.get_channel(fallback_channel_id)
                if fb:
                    try:
                        await fb.send(view=result_view)
                    except Exception:
                        log.warning("Fallback %s also failed", fallback_channel_id)

    except Exception as e:
        log.error("resolve_heist error for %s - %s: %s", user.id, heist_type, e, exc_info=True)
    finally:
        if member is not None:
            await cog.config.user(member).active_heist.clear()
        else:
            await cog.config.user_from_id(user.id).active_heist.clear()


async def schedule_crew_resolve(cog, members: list, seconds: float, channel) -> None:
    try:
        await asyncio.sleep(seconds)
        await resolve_crew_heist(cog, members, "crew_robbery", channel)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        log.error("schedule_crew_resolve error: %s", e, exc_info=True)
    finally:
        for member in members:
            cog.pending_tasks.pop(member.id, None)


async def resolve_crew_heist(cog, members: list, heist_type: str, channel):
    try:
        data = await cog.get_heist_settings(heist_type)
        currency_name = await bank.get_currency_name(channel.guild)
        event_multiplier, _event_ends_at = await get_event_multiplier(cog.config)
        state = await city.get_state(cog)
        mods = city.phase_modifiers(heist_type, state)

        loadouts: dict[int, dict] = {}
        for member in members:
            user_config = cog.config.user(member)
            inventory = await user_config.inventory()
            equipped = await user_config.equipped()
            loadouts[member.id] = use_loadout(inventory, equipped, heist_type)
            await user_config.inventory.set(inventory)
            await user_config.equipped.set(equipped)

        average_boost = sum(
            lo["tool_boost"] + lo["success_boost"] for lo in loadouts.values()
        ) / len(members)
        base_success = random.randint(data["min_success"], data["max_success"])
        success_chance = clamp_chance(
            (base_success + int(average_boost * 100) + mods.success_add) / 100
        )
        success = random.random() < success_chance

        total_reward = 0
        if success:
            base_total = random.randint(data["min_reward"], data["max_reward"])
            total_reward = int(base_total * event_multiplier * mods.reward_mult)
        total_loss = (
            int(random.randint(data["min_loss"], data["max_loss"]) * mods.loss_mult)
            if not success
            else 0
        )

        per_member_reward = total_reward // len(members) if success else 0
        per_member_loss = total_loss // len(members) if not success else 0

        member_lines = []
        any_caught = False

        for member in members:
            user_config = cog.config.user(member)
            inventory = await user_config.inventory()
            equipped = await user_config.equipped()
            heat = await cog._get_effective_heat(member)
            debt = await user_config.debt()
            active = await user_config.active_heist()
            tax_agreed = active.get("tax_agreed", False) if active else False
            used = loadouts[member.id]

            lines = [f"**{member.display_name}**"]

            if success:
                try:
                    await bank.deposit_credits(member, per_member_reward)
                    lines.append(f"💰 +{per_member_reward:,} {currency_name}")
                except errors.BalanceTooHigh:
                    lines.append("Balance already at maximum.")
            else:
                loss = per_member_loss
                reduction = 0.0
                equipped_shield = equipped.get("shield")
                if equipped_shield and inventory.get(equipped_shield, 0) > 0:
                    shield_data = ITEMS.get(equipped_shield, (None, {}))[1]
                    reduction = shield_data.get("reduction", 0.0)
                    _spend(inventory, equipped, "shield", equipped_shield)
                    await user_config.inventory.set(inventory)
                    await user_config.equipped.set(equipped)
                loss = int(loss * (1 - reduction))
                balance = await bank.get_balance(member)
                if balance >= loss:
                    await bank.withdraw_credits(member, loss)
                    lines.append(f"💸 -{loss:,} {currency_name}")
                else:
                    debt_add = loss
                    if tax_agreed:
                        debt_add += int(loss * 0.2)
                    await user_config.debt.set(debt + debt_add)
                    lines.append(f"📉 Debt +{debt_add:,} {currency_name}")

            heat += 1
            now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()
            await user_config.heat.set(heat)
            await user_config.heat_last_set.set(now_ts)

            police = (data["police_chance"] + heat * 0.02) * mods.police_mult
            police = max(0.0, min(police * (1 - used["police_cut"]), 0.9))
            member_caught = random.random() < police
            crew_seized: list[str] = []

            if member_caught:
                any_caught = True
                await user_config.heat.set(0)
                jail_scale = 1 - used["jail_cut"]
                bail_amount = int(data["max_loss"] * random.uniform(0.5, 1.0) * jail_scale)
                end_time = datetime.datetime.now(datetime.timezone.utc) + (
                    data["jail_time"] * jail_scale
                )
                await user_config.jail.set(
                    {"end_time": end_time.timestamp(), "bail_amount": bail_amount}
                )
                lines.append(f"🚨 Caught · jail until <t:{int(end_time.timestamp())}:R>")
                crew_seized = confiscate_on_arrest(inventory, equipped)
                if crew_seized:
                    lines.append("🚔 Seized: " + ", ".join(crew_seized))
                    await user_config.inventory.set(inventory)
                    await user_config.equipped.set(equipped)
            else:
                lines.append("✅ Got away clean")

            material_heat = await user_config.material_heat() + 1
            await user_config.material_heat.set(material_heat)
            adjusted_chance = min(
                data.get("material_drop_chance", 0.0) + material_heat * 0.04, 0.9
            )
            if random.random() < adjusted_chance:
                await user_config.material_heat.set(0)
                materials = data.get("material_tiers") or [
                    k for k, v in ITEMS.items() if v[1].get("type") == "material"
                ]
                if materials:
                    dropped = random.choice(materials)
                    qty = random.randint(1, 2)
                    inventory[dropped] = inventory.get(dropped, 0) + qty
                    await user_config.inventory.set(inventory)
                    lines.append(f"-# Found {qty}× {fmt(dropped)}")

            await user_config.active_heist.clear()
            outcome = "caught" if member_caught else ("success" if success else "fail")
            async with user_config.stats() as stats:
                stats[outcome] = stats.get(outcome, 0) + 1

            _old_rating, _new_rating, delta, _streak = await ranked.apply_result(
                cog, member, data.get("xp_reward", 50), outcome
            )
            lines.append(f"-# {'📈' if delta >= 0 else '📉'} {delta:+d} rating")

            old_lv, new_lv, xp_gained = await award_xp(
                cog, member, heist_type, success, member_caught
            )
            new_xp = await user_config.xp()
            lvl, _into, _span, _pct = xp_progress(new_xp, new_lv)
            if member_caught:
                lines.append("-# 🎓 No XP earned (caught)")
            else:
                lv_up = f" · Level up! {old_lv} -> {new_lv} 🎉" if new_lv > old_lv else ""
                lines.append(f"-# 🎓 +{xp_gained} XP · Lv.{lvl}{lv_up}")

            await achievements.bump(
                cog,
                member,
                earned=per_member_reward if success and not member_caught else 0,
                crew_wins=1 if success else 0,
                seized=1 if crew_seized else 0,
                night_wins=1 if success and (await city.get_state(cog, member)).is_night else 0,
                day_wins=1 if success and not (await city.get_state(cog, member)).is_night else 0,
            )
            lines.extend(
                achievements.unlock_lines(await achievements.check(cog, member), currency_name)
            )

            member_lines.append("\n".join(lines))

        if any_caught:
            narrative = random.choice(_CREW_FLAVOUR_CAUGHT)
        elif success:
            narrative = random.choice(_CREW_FLAVOUR_SUCCESS)
        else:
            narrative = random.choice(_CREW_FLAVOUR_FAIL)
        colour = await cog.bot.get_embed_colour(channel)

        status = "✅ Success" if success else "❌ Failed"
        if any_caught:
            status += " · 🚨 Some caught"

        mentions = " ".join(m.mention for m in members)
        components: list = [
            discord.ui.TextDisplay(f"## 👥 Crew Robbery\n### {status}\n{mentions}\n*{narrative}*"),
            discord.ui.Separator(),
        ]
        if success:
            haul = (
                f"**Total haul:** {total_reward:,} {currency_name} split {len(members)} ways\n"
                f"**Per member:** ~{per_member_reward:,} {currency_name}"
            )
        else:
            haul = f"**Total loss:** {total_loss:,} {currency_name} split {len(members)} ways"
        components.append(discord.ui.TextDisplay(haul))
        tags = _unique(mods.tags)
        if event_multiplier > 1:
            tags.append(f"🎉 {event_multiplier}x event")
        if tags:
            components.append(discord.ui.TextDisplay("-# " + " · ".join(tags)))
        components.append(discord.ui.Separator())
        components.append(discord.ui.TextDisplay("\n\n".join(member_lines)))

        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.Container(*components, accent_colour=colour))

        try:
            await channel.send(view=view)
        except discord.Forbidden:
            log.warning("Cannot send crew result to %s", channel.id)

    except Exception as e:
        log.error("resolve_crew_heist error: %s", e, exc_info=True)
        for member in members:
            with contextlib.suppress(Exception):
                await cog.config.user(member).active_heist.clear()
