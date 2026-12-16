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
import datetime
import random
from collections import defaultdict
from typing import Final

import discord
from red_commons.logging import getLogger
from redbot.core import Config, bank, commands

from .commands.owner_commands import OwnerCommands
from .commands.user_commands import UserCommands
from .core import trips
from .core.handlers import (
    resolve_crew_heist,
    resolve_heist,
    schedule_crew_resolve,
    schedule_resolve,
)
from .core.utils import HEISTS, ITEMS, default_unlock, tool_applies
from .systems import achievements, city, ranked, seasonal, travel, treasury
from .systems.leveling import get_level
from .views import ConfirmLayoutView


log = getLogger("red.cogs.heist")

CITY_LOOP_SECONDS = 300
EVENT_CHANCE = 0.03


def _simple_view(text: str, colour: discord.Colour | None = None) -> discord.ui.LayoutView:
    v = discord.ui.LayoutView(timeout=None)
    v.add_item(discord.ui.Container(discord.ui.TextDisplay(text), accent_colour=colour))
    return v


class Heist(UserCommands, OwnerCommands, commands.Cog):
    """A game where players commit heists to steal valuable items or currency, using tools to boost success and shields to reduce losses, with a risk of getting caught by police!"""

    __version__: Final[str] = "3.0.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://heist.maxapp.tv/"

    def __init__(self, bot):
        self.bot = bot
        self.config = Config.get_conf(self, identifier=11236022492481444, force_registration=True)
        default_user = {
            "shield": None,
            "shield_end": None,
            "heist_cooldowns": {},
            "active_heist": None,
            "inventory": {},
            "debt": 0,
            "jail": None,
            "equipped": {"shield": None, "tool": None, "consumable": None},
            "heat": 0,
            "ach": {},
            "city": travel.DEFAULT_CITY,
            "travel": None,
            "car_risk": 0,
            "visited": [travel.DEFAULT_CITY],
            "timezone": None,
            "ach_stats": {},
            "material_heat": 0,
            "heat_last_set": None,
            "stats": {
                "success": 0,
                "fail": 0,
                "caught": 0,
            },
            "xp": 0,
            "level": 1,
            "rating": 0,
            "best_rating": 0,
            "streak": 0,
            "pending_rewards": 0,
        }
        default_global = {
            "heist_settings": {
                name: {
                    "risk": data["risk"],
                    "min_reward": data["min_reward"],
                    "max_reward": data["max_reward"],
                    "cooldown": data["cooldown"].total_seconds(),
                    "min_success": data["min_success"],
                    "max_success": data["max_success"],
                    "duration": data["duration"].total_seconds(),
                    "police_chance": data["police_chance"],
                    "jail_time": data["jail_time"].total_seconds(),
                }
                for name, data in HEISTS.items()
            },
            "item_settings": {
                name: {"cost": data["cost"]} for name, (_, data) in ITEMS.items() if "cost" in data
            },
            "event_multiplier": 1,
            "event_ends_at": None,
            "night_start": 22,
            "night_end": 5,
            "timezone": "UTC",
            "city_event": None,
            "season": 1,
            "season_ends_at": None,
            "season_days": 28,
            "last_season": {},
            "season_names": {},
            "level_locks": True,
            "themes": {},
            "themes_seen": [],
            "rank_rewards": list(ranked.DEFAULT_TIER_REWARDS),
            "top_bonus": list(ranked.DEFAULT_TOP_BONUS),
            "soft_reset": ranked.DEFAULT_SOFT_RESET,
            "bm_cities": {},
        }
        default_guild = {"alert_channel": None, "treasury": 0, "city_treasury": {}}
        self.config.register_user(**default_user)
        self.config.register_global(**default_global)
        self.config.register_guild(**default_guild)
        self.pending_tasks = {}
        self.trip_tasks = {}
        self._trip_locks = defaultdict(asyncio.Lock)
        self._bm_lock = asyncio.Lock()
        self._loop_task: asyncio.Task | None = None
        self._recover_task: asyncio.Task | None = None
        self._trip_task: asyncio.Task | None = None

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        """Delete all user-specific data for the specified user_id."""
        await self.config.user_from_id(user_id).clear()

    async def _has_active_shield(self, user: discord.Member) -> bool:
        equipped = await self.config.user(user).equipped()
        equipped_shield = equipped["shield"]
        if equipped_shield:
            inventory = await self.config.user(user).inventory()
            if inventory.get(equipped_shield, 0) > 0:
                return True
        return False

    async def _get_equipped_tool(self, user: discord.Member, heist_type: str) -> tuple:
        equipped = await self.config.user(user).equipped()
        equipped_tool = equipped["tool"]
        if equipped_tool:
            inventory = await self.config.user(user).inventory()
            if inventory.get(equipped_tool, 0) > 0 and tool_applies(
                ITEMS[equipped_tool][1], heist_type
            ):
                return equipped_tool, ITEMS[equipped_tool][1]["boost"]
        return None, 0.0

    async def _has_equipped_consumable(self, user: discord.Member) -> bool:
        equipped = await self.config.user(user).equipped()
        equipped_consumable = equipped["consumable"]
        if equipped_consumable:
            inventory = await self.config.user(user).inventory()
            if inventory.get(equipped_consumable, 0) > 0:
                return True
        return False

    async def _consume_item(self, member: discord.Member, item_name: str):
        inventory = await self.config.user(member).inventory()
        if inventory.get(item_name, 0) > 0:
            inventory[item_name] -= 1
            if inventory[item_name] <= 0:
                del inventory[item_name]
            await self.config.user(member).inventory.set(inventory)

    async def _has_active_heist(self, user: discord.Member, channel_id: int | None = None) -> bool:
        active = await self.config.user(user).active_heist()
        if not active:
            return False
        now = datetime.datetime.now(datetime.timezone.utc).timestamp()
        if now >= active["end_time"]:
            if active.get("channel_id"):
                channel = self.bot.get_channel(active["channel_id"])
                if channel:
                    await resolve_heist(self, user, active["type"], channel, channel_id)
            return False
        return True

    async def _is_in_jail(self, user: discord.Member) -> bool:
        jail = await self.config.user(user).jail()
        if not jail:
            return False
        now = datetime.datetime.now(datetime.timezone.utc).timestamp()
        if now >= jail["end_time"]:
            await self.config.user(user).jail.clear()
            return False
        return True

    async def _get_effective_heat(self, user: discord.Member) -> int:
        """Return heat decayed by 1 per 2 hours idle, and persist the result."""
        heat = await self.config.user(user).heat()
        if heat <= 0:
            return 0
        last_set = await self.config.user(user).heat_last_set()
        if last_set is None:
            return heat
        now = datetime.datetime.now(datetime.timezone.utc).timestamp()
        hours_idle = (now - last_set) / 3600
        decay = int(hours_idle / 2)
        if decay > 0:
            new_heat = max(0, heat - decay)
            await self.config.user(user).heat.set(new_heat)
            await self.config.user(user).heat_last_set.set(now)
            return new_heat
        return heat

    async def check_debt(self, ctx: commands.Context) -> bool:
        """Check if user has debt and prompt for payment."""
        colour = await ctx.embed_colour()
        debt = await self.config.user(ctx.author).debt()
        if debt <= 0:
            return True
        balance = await bank.get_balance(ctx.author)
        currency_name = await bank.get_currency_name(ctx.guild)
        body = (
            f"## 💸 Outstanding Debt\n"
            f"You owe **{debt:,} {currency_name}** in debt.\n"
            f"Your current balance is **{balance:,} {currency_name}**.\n\n"
            f"Pay **{min(balance, debt):,} {currency_name}** now?"
        )
        view = ConfirmLayoutView(ctx.author, body, timeout=60)
        view.set_colour(colour)
        view.message = await ctx.send(view=view)
        await view.wait()
        if view.confirmed is None:
            await view.message.edit(view=_simple_view("Debt payment timed out.", colour))
            return False
        if not view.confirmed:
            await view.message.edit(view=_simple_view("Debt payment declined.", colour))
            return False
        pay_amount = min(balance, debt)
        await bank.withdraw_credits(ctx.author, pay_amount)
        remaining_debt = debt - pay_amount
        await self.config.user(ctx.author).debt.set(remaining_debt)
        await view.message.edit(
            view=_simple_view(
                f"Paid **{pay_amount:,}** {currency_name} towards your debt. "
                f"(**{remaining_debt:,}** {currency_name} remaining.)",
                colour,
            )
        )
        return remaining_debt == 0

    async def check_jail(self, ctx: commands.Context, jailed_user: discord.Member) -> bool:
        """Check if a user is in jail and prompt for bailout."""
        colour = await ctx.embed_colour()
        if jailed_user.bot:
            await ctx.send("Bots can't be in jail!")
            return False
        if not await self._is_in_jail(jailed_user):
            return True
        jail = await self.config.user(jailed_user).jail()
        balance = await bank.get_balance(ctx.author)
        currency_name = await bank.get_currency_name(ctx.guild)
        bail_amount = jail["bail_amount"]
        tax = int(bail_amount * 0.15)
        total_bail = bail_amount + tax
        end_timestamp = int(jail["end_time"])
        is_self = jailed_user == ctx.author
        target = "You are" if is_self else f"**{jailed_user.display_name}** is"
        body = (
            f"## 🚨 {'Behind Bars' if is_self else 'Bail Request'}\n"
            f"{target} in jail until <t:{end_timestamp}:f> (<t:{end_timestamp}:R>).\n\n"
            f"**Bail amount:** {bail_amount:,} + {tax:,} (15% tax) = **{total_bail:,}** {currency_name}\n"
            f"**Your balance:** {balance:,} {currency_name}\n\n"
            f"Pay bail now?"
        )
        view = ConfirmLayoutView(ctx.author, body, timeout=60)
        view.set_colour(colour)
        view.message = await ctx.send(view=view)
        await view.wait()
        if view.confirmed is None:
            await view.message.edit(view=_simple_view("Bailout timed out.", colour))
            return False
        if not view.confirmed:
            await view.message.edit(view=_simple_view("Bailout declined.", colour))
            return False
        if balance < total_bail:
            await view.message.edit(
                view=_simple_view(
                    f"You need **{total_bail:,}** {currency_name} to bail out "
                    f"{'yourself' if is_self else jailed_user.display_name}, "
                    f"but you only have **{balance:,}**.",
                    colour,
                )
            )
            return False
        await bank.withdraw_credits(ctx.author, total_bail)
        await treasury.add(self, ctx.guild, tax, await travel.location(self, jailed_user))
        await self.config.user(jailed_user).jail.clear()
        await self.config.user(jailed_user).heat.set(0)
        await self.config.user(jailed_user).material_heat.set(0)
        await achievements.bump(self, ctx.author, bailouts=1)
        await view.message.edit(
            view=_simple_view(
                f"{ctx.author.mention} paid **{total_bail:,}** {currency_name} - "
                f"{'you are' if is_self else f'{jailed_user.display_name} is'} free!",
                colour,
            )
        )
        await achievements.announce(
            self, ctx.author, ctx.channel, await achievements.check(self, ctx.author)
        )
        return True

    async def get_heist_settings(self, heist_type: str) -> dict:
        """Retrieve heist settings, merging defaults with custom config."""
        defaults = HEISTS.get(heist_type, {})
        custom = await self.config.heist_settings.get_raw(heist_type, default={})
        return {
            "emoji": defaults.get("emoji", "❓"),
            "risk": custom.get("risk", defaults.get("risk", 0.0)),
            "min_reward": int(custom.get("min_reward", defaults.get("min_reward", 0))),
            "max_reward": int(custom.get("max_reward", defaults.get("max_reward", 0))),
            "cooldown": datetime.timedelta(
                seconds=custom.get(
                    "cooldown",
                    defaults.get("cooldown", datetime.timedelta()).total_seconds(),
                )
            ),
            "min_success": int(custom.get("min_success", defaults.get("min_success", 0))),
            "max_success": int(custom.get("max_success", defaults.get("max_success", 100))),
            "duration": datetime.timedelta(
                seconds=custom.get(
                    "duration",
                    defaults.get("duration", datetime.timedelta()).total_seconds(),
                )
            ),
            "min_loss": defaults.get("min_loss", 0),
            "max_loss": defaults.get("max_loss", 0),
            "police_chance": custom.get("police_chance", defaults.get("police_chance", 0.0)),
            "treasury": defaults.get("treasury", False),
            "theme": defaults.get("theme"),
            "material_drop_chance": defaults.get("material_drop_chance", 0.0),
            "material_tiers": defaults.get("material_tiers"),
            "xp_reward": defaults.get("xp_reward", 50),
            "min_level": int(custom.get("min_level", default_unlock(heist_type))),
            "jail_time": datetime.timedelta(
                seconds=custom.get(
                    "jail_time",
                    defaults.get("jail_time", datetime.timedelta()).total_seconds(),
                )
            ),
        }

    async def get_item_cost(self, item_name: str) -> int:
        """Retrieve item cost, merging default with custom config."""
        default_cost = ITEMS.get(item_name, (None, {}))[1].get("cost", 0)
        custom = await self.config.item_settings.get_raw(item_name, default={})
        return int(custom.get("cost", default_cost))

    async def cog_load(self):
        await self._backfill_levels()
        await travel.migrate_names(self)
        self._recover_task = asyncio.create_task(self._recover_heists())
        self._loop_task = asyncio.create_task(self._city_loop())
        self._trip_task = asyncio.create_task(self._recover_trips())

    async def cog_unload(self):
        for task in (self._loop_task, self._recover_task, self._trip_task):
            if task:
                task.cancel()
        for task in list(self.pending_tasks.values()) + list(self.trip_tasks.values()):
            task.cancel()
        self.pending_tasks.clear()
        self.trip_tasks.clear()

    async def _backfill_levels(self):
        all_users = await self.config.all_users()
        for user_id, data in all_users.items():
            if "xp" in data and "level" not in data:
                await self.config.user_from_id(user_id).level.set(get_level(data["xp"]))

    async def _recover_heists(self):
        try:
            await self.bot.wait_until_red_ready()
            all_users = await self.config.all_users()
            now = datetime.datetime.now(datetime.timezone.utc).timestamp()
            crews: dict[tuple[int, float], list[int]] = {}
            for user_id, data in all_users.items():
                active = data.get("active_heist")
                if not active or active.get("lobby"):
                    if active and active.get("lobby"):
                        await self.config.user_from_id(user_id).active_heist.clear()
                    continue
                channel = self.bot.get_channel(active.get("channel_id") or 0)
                user = self.bot.get_user(user_id)
                if not channel or not user:
                    await self.config.user_from_id(user_id).active_heist.clear()
                    log.warning("Could not recover heist for user %s", user_id)
                    continue
                if active["type"] == "crew_robbery":
                    crews.setdefault((channel.id, active["end_time"]), []).append(user_id)
                    continue
                if now >= active["end_time"]:
                    await resolve_heist(self, user, active["type"], channel)
                    continue
                if user_id in self.pending_tasks:
                    self.pending_tasks[user_id].cancel()
                self.pending_tasks[user_id] = asyncio.create_task(
                    schedule_resolve(
                        self,
                        user_id,
                        active["end_time"] - now,
                        active["type"],
                        channel,
                        incidents=False,
                    )
                )
            for (channel_id, end_time), user_ids in crews.items():
                channel = self.bot.get_channel(channel_id)
                members = [m for m in (channel.guild.get_member(u) for u in user_ids) if m]
                if not members:
                    continue
                if now >= end_time:
                    await resolve_crew_heist(self, members, "crew_robbery", channel)
                    continue
                task = asyncio.create_task(
                    schedule_crew_resolve(self, members, end_time - now, channel)
                )
                for member in members:
                    self.pending_tasks[member.id] = task
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Heist recovery failed")

    async def _recover_trips(self):
        try:
            await self.bot.wait_until_red_ready()
            now = datetime.datetime.now(datetime.timezone.utc).timestamp()
            for user_id, data in (await self.config.all_users()).items():
                trip = data.get("travel")
                if not trip:
                    continue
                trips.schedule_arrival(
                    self,
                    user_id,
                    trip["guild_id"],
                    trip.get("channel_id"),
                    max(0.0, trip["arrive_at"] - now),
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Trip recovery failed")

    async def _announce_themes(self, state):
        seen = set(await self.config.themes_seen())
        now_keys = set(state.theme_keys)
        if seen == now_keys:
            return
        await self.config.themes_seen.set(sorted(now_keys))
        for key, ends_at in state.themes:
            if key not in seen:
                await self._announce(
                    lambda colour, k=key, e=ends_at: seasonal.build_theme_view(k, e, colour)
                )

    async def unlock_level(self, heist_type: str) -> int:
        if not await self.config.level_locks():
            return 0
        return (await self.get_heist_settings(heist_type))["min_level"]

    async def _announce(self, builder):
        for guild in self.bot.guilds:
            channel_id = await self.config.guild(guild).alert_channel()
            channel = guild.get_channel(channel_id) if channel_id else None
            if channel is None:
                continue
            try:
                await channel.send(view=builder(await self.bot.get_embed_colour(channel)))
            except discord.HTTPException:
                log.warning("Could not announce in %s", channel_id)

    async def _city_loop(self):
        try:
            await self.bot.wait_until_red_ready()
            while True:
                try:
                    summary = await ranked.maybe_end_season(self)
                    if summary:
                        await self._announce(
                            lambda colour, s=summary: ranked.build_season_view(s, colour)
                        )
                    state = await city.get_state(self)
                    await self._announce_themes(state)
                    if state.event_key is None and random.random() < EVENT_CHANCE:
                        key = city.pick_event()
                        ends_at = await city.start_event(self, key, random.randint(30, 75))
                        await self._announce(
                            lambda colour, k=key, e=ends_at: city.build_event_view(k, e, colour)
                        )
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("City loop iteration failed")
                await asyncio.sleep(CITY_LOOP_SECONDS)
        except asyncio.CancelledError:
            raise
