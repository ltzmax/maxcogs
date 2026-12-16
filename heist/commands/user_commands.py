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
import random

import discord
from redbot.core import bank, commands
from redbot.core.utils.chat_formatting import humanize_number

from ..core.utils import HEISTS, ITEMS, fmt, item_summary
from ..systems import city
from ..systems.leveling import MAX_LEVEL, XP_TABLE, level_success_bonus, xp_bar, xp_progress
from ..views import (
    AchievementsView,
    BlackMarketView,
    CraftView,
    CrewLobbyView,
    EquipView,
    HeistView,
    RankView,
    ShopView,
    TravelView,
    build_city_view,
    build_profile_view,
)


class UserCommands:
    """Mixin containing all player-facing heist commands."""

    @commands.hybrid_group()
    @commands.guild_only()
    async def heist(self, ctx: commands.Context):
        """
        Heist game commands.

        Every single informations about this game can be found at: https://heist.maxapp.tv/
        """

    @heist.command(name="profile")
    async def heist_status(self, ctx: commands.Context, member: discord.Member = commands.Author):
        """Check a heist profile: rank, level, stats, status and loadout."""
        await ctx.typing()
        await ctx.send(view=await build_profile_view(self, member, await ctx.embed_colour()))

    @heist.command(name="city")
    async def heist_city(self, ctx: commands.Context):
        """See the city: day or night, active events and which heists pay best right now."""
        await ctx.send(view=await build_city_view(self, await ctx.embed_colour(), ctx.author))

    @heist.command(name="travel", aliases=["fly", "trip"])
    async def heist_travel(self, ctx: commands.Context):
        """Travel to another city by plane, train or stolen car."""
        view = await TravelView.create(self, ctx)
        view.message = await ctx.send(view=view)

    @heist.command(name="market", aliases=["blackmarket", "bm"])
    @commands.bot_has_permissions(embed_links=True)
    async def heist_market(self, ctx: commands.Context):
        """Visit the black market.

        Only open at night, with stronger gear and a few risks."""
        if not await self.check_jail(ctx, ctx.author):
            return
        view = await BlackMarketView.create(self, ctx)
        if isinstance(view, BlackMarketView):
            view.message = await ctx.send(view=view)
        else:
            await ctx.send(view=view)

    @heist.command(name="rank", aliases=["ranked", "season"])
    async def heist_rank(self, ctx: commands.Context):
        """See your rank, season progress and claim season rewards."""
        view = await RankView.create(self, ctx)
        view.message = await ctx.send(view=view)

    @heist.command(name="achievements", aliases=["ach", "achievement", "trophies"])
    async def heist_achievements(self, ctx: commands.Context, member: discord.Member = None):
        """See your heist achievements and how close you are to the next ones."""
        view = await AchievementsView.create(self, ctx, member)
        view.message = await ctx.send(view=view)

    @heist.command(name="timezone", aliases=["tz"])
    async def heist_timezone(self, ctx: commands.Context, timezone: str | None = None):
        """Set your own timezone for the day and night clock

        **Example**:
        - `[p]heist timezone Europe/Oslo`. Use `reset` to go back to the server default."""
        user_config = self.config.user(ctx.author)
        if timezone is None:
            state = await city.get_state(self, ctx.author)
            personal = await user_config.timezone()
            source = "your timezone" if personal else "the default timezone"
            return await ctx.send(
                f"{state.phase_emoji} It is **{state.phase_label}** for you "
                f"({state.clock}, {source}: **{state.tz_name}**).\n"
                "-# Set yours with `heist timezone Europe/Oslo`, or `heist timezone reset`."
            )
        if timezone.lower() in ("reset", "default", "clear", "none"):
            await user_config.timezone.set(None)
            state = await city.get_state(self, ctx.author)
            return await ctx.send(
                f"Back to the default timezone **{state.tz_name}**. "
                f"It is **{state.phase_label}** ({state.clock})."
            )
        if not city.valid_timezone(timezone):
            return await ctx.send(
                "Unknown timezone. Use an IANA name such as `Europe/Oslo` or `America/New_York`."
            )
        await user_config.timezone.set(timezone)
        state = await city.get_state(self, ctx.author)
        await ctx.send(
            f"Timezone set to **{timezone}**. It is **{state.phase_label}** for you "
            f"({state.clock})."
        )

    @heist.command(name="leaderboard", aliases=["lb", "top"])
    async def heist_leaderboard(self, ctx: commands.Context):
        """Show the top ranked players in this server."""
        view = await RankView.create(self, ctx)
        view.mode = "board"
        view._build()
        view.message = await ctx.send(view=view)

    @heist.command(name="equip")
    @commands.bot_has_permissions(embed_links=True, send_messages=True)
    async def heist_equip(self, ctx: commands.Context):
        """Equip or unequip items from your inventory.

        Each slot (shield, tool, consumable) has its own select menu.
        """
        if not await self.check_jail(ctx, ctx.author):
            return
        if await self._has_active_heist(ctx.author, ctx.channel.id):
            return await ctx.send(
                "You have an active heist ongoing. You can't equip during a heist."
            )

        inventory = await self.config.user(ctx.author).inventory()
        equipped = await self.config.user(ctx.author).equipped()
        view = EquipView(self, ctx, inventory, equipped)
        view.set_colour(await ctx.embed_colour())
        view.message = await ctx.send(view=view)

    @heist.command(name="shop", aliases=["shopping"])
    @commands.bot_has_permissions(embed_links=True)
    async def buy_item(self, ctx: commands.Context):
        """Buy items like shields or tools to aid in heists."""
        if not await self.check_jail(ctx, ctx.author):
            return
        if not await self.check_debt(ctx):
            return
        if await self._has_active_heist(ctx.author, ctx.channel.id):
            return await ctx.send("You cannot go shopping while on a heist.")

        view = await ShopView.create(self, ctx)
        view.message = await ctx.send(view=view)

    @heist.command(name="start")
    @commands.bot_has_permissions(embed_links=True)
    async def do_heist(self, ctx: commands.Context):
        """Plan and start a heist.

        Pick a target, choose your approach and getaway, then go.
        Longer heists throw decisions at you while they run.
        """
        if not await self.check_debt(ctx):
            return
        if not await self.check_jail(ctx, ctx.author):
            return
        if await self._has_active_heist(ctx.author, ctx.channel.id):
            return await ctx.send("You have an active heist ongoing. Wait for it to finish.")

        equipped = await self.config.user(ctx.author).equipped()
        inventory = await self.config.user(ctx.author).inventory()
        warnings = []
        for item_type in ["shield", "tool", "consumable"]:
            equipped_item = equipped.get(item_type)
            if equipped_item and inventory.get(equipped_item, 0) <= 0:
                warnings.append(
                    f"Your equipped {item_type} ({fmt(equipped_item)}) is out of stock "
                    "and will not be used."
                )
                equipped[item_type] = None
        await self.config.user(ctx.author).equipped.set(equipped)
        if warnings:
            await ctx.send("\n".join(warnings))

        view = await HeistView.create(self, ctx)
        view.message = await ctx.send(view=view)

    @heist.command(name="crew")
    @commands.guild_only()
    @commands.bot_has_permissions(embed_links=True, send_messages=True)
    async def crew_heist(self, ctx: commands.Context):
        """Organise a 4-player crew robbery for massive rewards.

        Start a lobby: 3 others must join before you can begin.
        Each player's tools and shields apply independently.
        Rewards are split equally among all crew members.
        """
        if not await self.check_debt(ctx):
            return
        if not await self.check_jail(ctx, ctx.author):
            return
        player_level = await self.config.user(ctx.author).level()
        need = await self.unlock_level("crew_robbery")
        if player_level < need:
            return await ctx.send(
                f"You must be **level {need}** or higher to organise a crew robbery."
            )

        if await self._has_active_heist(ctx.author, ctx.channel.id):
            return await ctx.send("You have an active heist ongoing. Wait for it to finish.")

        data = await self.get_heist_settings("crew_robbery")
        currency_name = await bank.get_currency_name(ctx.guild)
        await self.config.user(ctx.author).active_heist.set(
            {
                "type": "crew_robbery",
                "end_time": datetime.datetime.now(datetime.timezone.utc).timestamp()
                + data["duration"].total_seconds(),
                "channel_id": ctx.channel.id,
                "lobby": True,
            }
        )
        view = CrewLobbyView(self, ctx, data, currency_name)
        view.set_colour(await ctx.embed_colour())
        view.message = await ctx.send(view=view)

    @heist.command(name="bailout")
    async def bailout(self, ctx: commands.Context, member: discord.Member = None):
        """Pay bail to get yourself or another user out of jail."""
        jailed_user = member if member else ctx.author
        if not await self._is_in_jail(jailed_user):
            return await ctx.send(f"{jailed_user.display_name} is not in jail!")
        await self.check_jail(ctx, jailed_user)

    @heist.command(name="inventory", aliases=["inv"])
    @commands.bot_has_permissions(embed_links=True)
    async def check_inventory(self, ctx: commands.Context):
        """Check your stolen items and tools."""
        if not await self.check_jail(ctx, ctx.author):
            return
        if await self._has_active_heist(ctx.author, ctx.channel.id):
            return await ctx.send(
                "You have an active heist ongoing. You can't check inventory during heist"
            )
        inventory = await self.config.user(ctx.author).inventory()
        debt = await self.config.user(ctx.author).debt()
        currency_name = await bank.get_currency_name(ctx.guild)
        if not inventory and debt <= 0:
            return await ctx.send("Your inventory is empty and you have no debt.")

        equipped = await self.config.user(ctx.author).equipped()
        sections: dict[str, list[str]] = {
            "🛡️ Shields": [],
            "🔧 Tools": [],
            "💊 Consumables": [],
            "💰 Loot": [],
            "🧱 Materials": [],
        }
        titles = {
            "shield": "🛡️ Shields",
            "tool": "🔧 Tools",
            "consumable": "💊 Consumables",
            "loot": "💰 Loot",
            "material": "🧱 Materials",
        }

        for item, count in inventory.items():
            emoji, data = ITEMS.get(item, ("❓", {"type": "unknown"}))
            is_equipped = item in (
                equipped.get("shield"),
                equipped.get("tool"),
                equipped.get("consumable"),
            )
            tag = " *(equipped)*" if is_equipped else ""
            line = f"**{emoji} {fmt(item)} ×{count}**{tag}"
            kind = data.get("type")
            if kind in ("shield", "tool", "consumable"):
                line += f"\n-# {item_summary(item)} (single use)"
            elif kind in ("loot", "material"):
                line += f"\n-# {item_summary(item)} {currency_name}"
            sections[titles.get(kind, "💰 Loot")].append(line)

        components: list = [
            discord.ui.Section(
                discord.ui.TextDisplay(
                    f"## 🎒 {ctx.author.display_name}'s Inventory\n-# {len(inventory)} item types"
                ),
                accessory=discord.ui.Thumbnail(ctx.author.display_avatar.url),
            )
        ]
        if debt > 0:
            components.append(discord.ui.Separator())
            components.append(discord.ui.TextDisplay(f"**💸 Debt:** {debt:,} {currency_name}"))
        for section_name, items in sections.items():
            if items:
                components.append(discord.ui.Separator())
                components.append(
                    discord.ui.TextDisplay(f"**{section_name}**\n" + "\n".join(items))
                )

        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.Container(*components, accent_colour=await ctx.embed_colour()))
        await ctx.send(view=view)

    @heist.command(name="sell")
    async def sell_item(self, ctx: commands.Context, item: str, amount: int = 1):
        """Sell a stolen item or material for currency."""
        if not await self.check_jail(ctx, ctx.author):
            return
        if await self._has_active_heist(ctx.author, ctx.channel.id):
            return await ctx.send(
                "You have an active heist ongoing. You can't sell while on heist."
            )
        if amount < 1:
            return await ctx.send("Amount must be at least 1.")
        inventory = await self.config.user(ctx.author).inventory()
        item = item.lower().replace(" ", "_")
        if item not in ITEMS or ITEMS[item][1]["type"] not in ["loot", "material"]:
            return await ctx.send("Invalid item type. Only loot and materials can be sold.")
        if inventory.get(item, 0) < amount:
            return await ctx.send(f"You don't have enough {fmt(item)} to sell.")
        data = ITEMS[item][1]
        sell_price = sum(random.randint(data["min_sell"], data["max_sell"]) for _ in range(amount))
        await bank.deposit_credits(ctx.author, sell_price)
        inventory[item] -= amount
        if inventory[item] <= 0:
            del inventory[item]
        await self.config.user(ctx.author).inventory.set(inventory)
        currency_name = await bank.get_currency_name(ctx.guild)
        await ctx.send(f"Sold {amount} {fmt(item)} for {sell_price:,} {currency_name}.")

    @heist.command(name="craft")
    @commands.bot_has_permissions(embed_links=True, send_messages=True)
    async def craft_item(self, ctx: commands.Context):
        """Craft upgraded shields or tools using materials from heists."""
        if not await self.check_jail(ctx, ctx.author):
            return
        if await self._has_active_heist(ctx.author, ctx.channel.id):
            return await ctx.send(
                "You have an active heist ongoing. You can't craft while on heist."
            )

        inventory = await self.config.user(ctx.author).inventory()
        view = CraftView(self, ctx, inventory)
        view.set_colour(await ctx.embed_colour())
        view.message = await ctx.send(view=view)

    @heist.command(name="shield")
    async def check_shield(self, ctx: commands.Context):
        """Check your active shield status."""
        if not await self.check_jail(ctx, ctx.author):
            return
        equipped = await self.config.user(ctx.author).equipped()
        equipped_shield = equipped["shield"]
        if equipped_shield:
            inventory = await self.config.user(ctx.author).inventory()
            count = inventory.get(equipped_shield, 0)
            if count > 0:
                emoji, _data = ITEMS[equipped_shield]
                return await ctx.send(
                    f"Active {emoji} {fmt(equipped_shield)} shield: "
                    f"{item_summary(equipped_shield)} (single use). You have {count}."
                )
        await ctx.send("No active shield.")

    @heist.command(name="level")
    async def heist_level(self, ctx: commands.Context, member: discord.Member = commands.Author):
        """Check heist level and XP progress."""
        await ctx.typing()
        xp = await self.config.user(member).xp()
        lvl = await self.config.user(member).level()
        lvl, into, span, pct = xp_progress(xp, lvl)
        lv_bonus = level_success_bonus(lvl)

        if lvl >= MAX_LEVEL:
            next_line = "-# Max level reached!"
        else:
            xp_needed = XP_TABLE[lvl] - xp
            next_line = f"-# {humanize_number(xp_needed)} XP until level {lvl + 1}"

        lines = [
            f"## 🎓 {member.display_name}'s Level",
            f"**Level {lvl}** / {MAX_LEVEL}",
            f"{xp_bar(pct)} {humanize_number(into)}/{humanize_number(span)} XP",
            next_line,
        ]
        if lv_bonus > 0:
            lines.append(f"**Bonus:** +{lv_bonus * 100:.0f}% success chance on all heists")
        else:
            lines.append(
                "-# Earn XP by completing heists to gain success bonuses "
                "(+0.5% per level, max +20% at Lv.40)"
            )

        view = discord.ui.LayoutView(timeout=None)
        view.add_item(
            discord.ui.Container(
                discord.ui.Section(
                    discord.ui.TextDisplay("\n".join(lines)),
                    accessory=discord.ui.Thumbnail(member.display_avatar.url),
                ),
                accent_colour=await ctx.embed_colour(),
            )
        )
        await ctx.send(view=view)

    @heist.command(name="cooldowns", aliases=["cooldown"])
    @commands.bot_has_permissions(embed_links=True)
    async def check_cooldowns(self, ctx: commands.Context):
        """Check cooldowns for all heists."""
        await ctx.typing()
        if not await self.check_jail(ctx, ctx.author):
            return
        cooldowns = await self.config.user(ctx.author).heist_cooldowns()
        now = datetime.datetime.now(datetime.timezone.utc)
        state = await city.get_state(self, ctx.author)

        ready_lines = []
        cd_lines = []
        locked_lines = []
        my_level = await self.config.user(ctx.author).level()

        for heist_type in sorted(HEISTS.keys(), key=lambda x: fmt(x)):
            if HEISTS[heist_type].get("crew_size"):
                continue
            if (
                HEISTS[heist_type].get("theme")
                and HEISTS[heist_type]["theme"] not in state.theme_keys
            ):
                continue
            data = await self.get_heist_settings(heist_type)
            last_timestamp = cooldowns.get(heist_type)
            star = " ✨" if city.favourable(heist_type, state) else ""
            heist_label = f"{data['emoji']} {fmt(heist_type)}{star}"
            need = await self.unlock_level(heist_type)
            if my_level < need:
                locked_lines.append((need, f"🔒 {fmt(heist_type)} - level {need}"))
                continue
            if last_timestamp:
                last_time = datetime.datetime.fromtimestamp(
                    last_timestamp, tz=datetime.timezone.utc
                )
                if now - last_time < data["cooldown"]:
                    remaining = data["cooldown"] - (now - last_time)
                    end_ts = int((now + remaining).timestamp())
                    cd_lines.append(f"**{heist_label}** - <t:{end_ts}:R>")
                    continue
            ready_lines.append(f"**{heist_label}** - ✅ Ready")

        components: list = [discord.ui.TextDisplay(f"## ⏱️ Heist Cooldowns\n{state.header_line()}")]

        if cd_lines:
            components.append(discord.ui.Separator())
            components.append(discord.ui.TextDisplay("**On Cooldown**\n" + "\n".join(cd_lines)))

        if ready_lines:
            components.append(discord.ui.Separator())
            components.append(discord.ui.TextDisplay("**Ready**\n" + "\n".join(ready_lines)))

        if locked_lines:
            components.append(discord.ui.Separator())
            components.append(
                discord.ui.TextDisplay(
                    "**Locked**\n" + "\n".join(line for _, line in sorted(locked_lines))
                )
            )

        view = discord.ui.LayoutView(timeout=None)
        view.add_item(discord.ui.Container(*components, accent_colour=await ctx.embed_colour()))
        await ctx.send(view=view)
