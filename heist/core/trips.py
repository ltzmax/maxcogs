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
from redbot.core import bank

from ..systems import achievements, city, seasonal, travel
from .utils import confiscate_on_arrest, fmt


log = getLogger("red.cogs.heist.trips")

CAR_CHOICE_TIMEOUT = 600
TAX_RATE = 0.15


def _now() -> float:
    return datetime.datetime.now(datetime.timezone.utc).timestamp()


async def dump_car(cog, member) -> None:
    user_config = cog.config.user(member)
    inventory = await user_config.inventory()
    if inventory.get(travel.STOLEN_CAR, 0) > 0:
        inventory[travel.STOLEN_CAR] -= 1
        if inventory[travel.STOLEN_CAR] <= 0:
            inventory.pop(travel.STOLEN_CAR, None)
        await user_config.inventory.set(inventory)
    await user_config.car_risk.set(0)


async def settle(cog, member, *, auto_dump: bool = True) -> dict | None:
    async with cog._trip_locks[member.id]:
        user_config = cog.config.user(member)
        trip = await user_config.travel()
        if not trip or trip["arrive_at"] > _now():
            return None
        await user_config.travel.set(None)
        origin, dest, mode = trip["origin"], trip["dest"], trip["mode"]
        result: dict = {
            "origin": origin,
            "dest": dest,
            "mode": mode,
            "outcome": "arrived",
            "car": False,
            "dumped": False,
            "seized": [],
        }
        risk = await user_config.car_risk()
        if mode == "car" and random.random() < travel.bust_chance(risk):
            result["outcome"] = "busted"
            await user_config.city.set(origin)
            data = await cog.get_heist_settings(travel.STOLEN_CAR)
            bail = int(data["max_loss"] * random.uniform(0.5, 1.0))
            end = datetime.datetime.now(datetime.timezone.utc) + data["jail_time"]
            await user_config.jail.set({"end_time": end.timestamp(), "bail_amount": bail})
            await user_config.heat.set(0)
            inventory = await user_config.inventory()
            if inventory.get(travel.STOLEN_CAR, 0) > 0:
                inventory[travel.STOLEN_CAR] -= 1
                if inventory[travel.STOLEN_CAR] <= 0:
                    inventory.pop(travel.STOLEN_CAR, None)
            equipped = await user_config.equipped()
            result["seized"] = confiscate_on_arrest(inventory, equipped)
            await user_config.inventory.set(inventory)
            await user_config.equipped.set(equipped)
            await user_config.car_risk.set(0)
            result["jail_end"] = int(end.timestamp())
            result["bail"] = bail
            await achievements.bump(cog, member, drive_busts=1)
        else:
            await user_config.city.set(dest)
            async with user_config.visited() as visited:
                if dest not in visited:
                    visited.append(dest)
            await achievements.bump(cog, member, trips=1, drives=int(mode == "car"))
            if mode == "car":
                await user_config.car_risk.set(risk + 1)
                result["car"] = True
        if result["car"] and auto_dump:
            await dump_car(cog, member)
            result["car"] = False
            result["dumped"] = True
        result["unlocked"] = await achievements.check(cog, member)
        return result


async def status(cog, member) -> tuple[str, dict | None]:
    trip = await cog.config.user(member).travel()
    if trip and trip["arrive_at"] <= _now():
        await settle(cog, member, auto_dump=True)
    trip = await cog.config.user(member).travel()
    return await travel.location(cog, member), trip


async def depart(cog, member, dest: str, mode: str, channel) -> tuple[bool, str | dict]:
    if dest not in travel.CITIES or mode not in travel.MODES:
        return False, "That trip isn't available."
    origin, trip = await status(cog, member)
    user_config = cog.config.user(member)
    if trip:
        return False, f"You're already travelling to **{travel.label(trip['dest'])}**."
    if await user_config.active_heist():
        return False, "You can't travel while a heist is running."
    if await cog._is_in_jail(member):
        return False, "You can't travel from behind bars."
    if dest == origin:
        return False, f"You're already in **{travel.label(origin)}**."
    discount = seasonal.travel_discount((await city.get_state(cog, member)).theme_keys)
    quote = travel.quote(origin, dest, discount)[mode]
    if mode == "car":
        inventory = await user_config.inventory()
        if inventory.get(travel.STOLEN_CAR, 0) < 1:
            return False, "You need a stolen **Street Car** to drive. Steal one first."
    else:
        try:
            await bank.withdraw_credits(member, quote.cost)
        except ValueError:
            currency = await bank.get_currency_name(member.guild)
            return (
                False,
                f"A {mode} ticket costs **{quote.cost:,}** {currency} and you can't afford it.",
            )
    arrive_at = _now() + quote.minutes * 60
    trip = {
        "origin": origin,
        "dest": dest,
        "mode": mode,
        "arrive_at": arrive_at,
        "guild_id": member.guild.id,
        "channel_id": channel.id if channel else None,
    }
    await user_config.travel.set(trip)
    schedule_arrival(cog, member.id, member.guild.id, trip["channel_id"], quote.minutes * 60)
    return True, {"trip": trip, "quote": quote}


def schedule_arrival(cog, user_id: int, guild_id: int, channel_id: int | None, seconds: float):
    old = cog.trip_tasks.pop(user_id, None)
    if old:
        old.cancel()
    cog.trip_tasks[user_id] = asyncio.create_task(
        _arrival_task(cog, user_id, guild_id, channel_id, seconds)
    )


async def _arrival_task(cog, user_id: int, guild_id: int, channel_id: int | None, seconds: float):
    try:
        if seconds > 0:
            await asyncio.sleep(seconds)
        guild = cog.bot.get_guild(guild_id)
        member = guild.get_member(user_id) if guild else None
        if member is None:
            return
        channel = guild.get_channel(channel_id) if channel_id else None
        result = await settle(cog, member, auto_dump=channel is None)
        if result and channel:
            await announce_arrival(cog, member, channel, result)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        log.error("Arrival task failed for %s: %s", user_id, e, exc_info=True)
    finally:
        cog.trip_tasks.pop(user_id, None)


def arrival_text(result: dict, currency: str) -> str:
    dest = travel.get(result["dest"])
    origin = travel.get(result["origin"])
    if result["outcome"] == "busted":
        bail = result["bail"]
        tax = int(bail * TAX_RATE)
        lines = [
            "## 🚔 Busted on the road",
            f"Police pulled over the stolen car on the way to **{dest.name}**. "
            f"You were hauled back to **{travel.label(origin.key)}** and thrown in jail "
            f"until <t:{result['jail_end']}:f> (<t:{result['jail_end']}:R>).",
            f"Bail: {bail:,} + {tax:,} tax = **{bail + tax:,}** {currency}.",
            "🚗 The car was taken.",
        ]
        if result["seized"]:
            lines.append(
                "🚔 Police seized your gear: " + ", ".join(f"**{x}**" for x in result["seized"])
            )
    else:
        verb = {
            "flight": "Your flight landed",
            "train": "Your train pulled in",
            "car": "You rolled in",
        }
        specials = ", ".join(f"{fmt(h)}" for h in dest.focus[:4])
        lines = [
            f"## {dest.emoji} Welcome to {travel.label(dest.key)}",
            f"{verb.get(result['mode'], 'You arrived')}. {dest.blurb}",
            f"**Known for:** {specials}",
            f"-# Police x{travel.police_mult(dest.key):.2f} · Rewards x{travel.reward_mult(dest.key):.2f}",
        ]
        if result["car"]:
            lines.append(
                "\n🚗 You still have the stolen car. Dump it now, or keep it for free rides "
                "(every drive makes the police more likely to catch you)."
            )
        elif result["dumped"]:
            lines.append("🚗 You ditched the stolen car.")
    lines.extend(achievements.unlock_lines(result.get("unlocked", []), currency))
    return "\n".join(lines)


class _CarButton(discord.ui.Button):
    def __init__(self, view: "CarChoiceView", keep: bool):
        super().__init__(
            label="Keep the car" if keep else "Dump the car",
            emoji="🔑" if keep else "🗑️",
            style=discord.ButtonStyle.danger if keep else discord.ButtonStyle.success,
        )
        self.keep = keep
        self.owner_view = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.owner_view.decide(interaction, self.keep)


class CarChoiceView(discord.ui.LayoutView):
    def __init__(self, cog, member, text: str, colour: discord.Colour | None):
        super().__init__(timeout=CAR_CHOICE_TIMEOUT)
        self.cog = cog
        self.member = member
        self.text = text
        self.colour = colour
        self.message: discord.Message | None = None
        self.done = False
        self._build()

    def _build(self, footer: str | None = None) -> None:
        self.clear_items()
        parts: list = [discord.ui.TextDisplay(self.text)]
        if footer:
            parts.append(discord.ui.TextDisplay(footer))
        else:
            parts.append(
                discord.ui.ActionRow(_CarButton(self, keep=False), _CarButton(self, keep=True))
            )
        self.add_item(discord.ui.Container(*parts, accent_colour=self.colour))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.member.id:
            await interaction.response.send_message("That isn't your car.", ephemeral=True)
            return False
        return True

    async def decide(self, interaction: discord.Interaction, keep: bool) -> None:
        self.done = True
        if keep:
            note = "🔑 You kept the car. It's yours for free rides, but every drive adds heat."
        else:
            await dump_car(self.cog, self.member)
            note = "🗑️ You ditched the car and walked away clean."
        self._build(note)
        await interaction.response.edit_message(view=self)
        self.stop()

    async def on_timeout(self) -> None:
        if self.done:
            return
        await dump_car(self.cog, self.member)
        self._build("🗑️ You took too long, so the car was ditched.")
        if self.message:
            with contextlib.suppress(discord.HTTPException):
                await self.message.edit(view=self)


async def announce_arrival(cog, member, channel, result: dict) -> None:
    currency = await bank.get_currency_name(member.guild)
    colour = await cog.bot.get_embed_colour(channel)
    text = f"{member.mention}\n" + arrival_text(result, currency)
    if result["car"]:
        view = CarChoiceView(cog, member, text, colour)
        with contextlib.suppress(discord.HTTPException):
            view.message = await channel.send(view=view)
        return
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(discord.ui.TextDisplay(text), accent_colour=colour))
    with contextlib.suppress(discord.HTTPException):
        await channel.send(view=view)
