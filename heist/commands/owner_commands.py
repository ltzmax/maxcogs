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
from redbot.core import commands

from ..core.utils import HEISTS, ITEMS, fmt
from ..systems import city, market, ranked, seasonal, travel, treasury
from ..systems.events import EventView
from ..systems.leveling import MAX_LEVEL, XP_TABLE
from ..views import HeistConfigView, ItemPriceConfigView


class OwnerCommands:
    """Mixin containing all owner-only heistset commands."""

    @commands.group(with_app_command=False)
    @commands.is_owner()
    async def heistset(self, ctx):
        """
        Manage global heist settings.
        """

    @heistset.command(name="set")
    async def heistset_set(self, ctx: commands.Context):
        """Configure a heist's parameters.

        Select the heist, then the parameter, then enter the new value.
        """
        view = HeistConfigView(self, ctx)
        view.set_colour(await ctx.embed_colour())
        view.message = await ctx.send(view=view, ephemeral=True)

    @heistset.command(name="price")
    async def heistset_price(self, ctx: commands.Context):
        """Configure item shop prices.

        Select the item and enter the new price.
        """
        view = ItemPriceConfigView(self, ctx)
        view.set_colour(await ctx.embed_colour())
        view.message = await ctx.send(view=view, ephemeral=True)

    @heistset.command(name="reset")
    async def heistset_reset(self, ctx: commands.Context, heist_type: str | None = None):
        """Reset heist settings to default values.

        If no heist_type is provided, resets all heists.
        """
        async with self.config.heist_settings() as settings:
            if heist_type:
                heist_type = heist_type.lower().replace(" ", "_")
                if heist_type not in HEISTS:
                    return await ctx.send(f"Invalid heist type: {heist_type}")
                settings[heist_type] = {
                    "risk": HEISTS[heist_type]["risk"],
                    "min_reward": HEISTS[heist_type]["min_reward"],
                    "max_reward": HEISTS[heist_type]["max_reward"],
                    "cooldown": HEISTS[heist_type]["cooldown"].total_seconds(),
                    "min_success": HEISTS[heist_type]["min_success"],
                    "max_success": HEISTS[heist_type]["max_success"],
                    "duration": HEISTS[heist_type]["duration"].total_seconds(),
                    "police_chance": HEISTS[heist_type]["police_chance"],
                    "jail_time": HEISTS[heist_type]["jail_time"].total_seconds(),
                }
                await ctx.send(
                    f"Reset settings for {heist_type.replace('_', ' ').title()} to defaults."
                )
            else:
                settings.clear()
                settings.update(
                    {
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
                    }
                )
                await ctx.send("Reset all heist settings to defaults.")

    @heistset.command(name="resetprice")
    async def heistset_resetprice(self, ctx: commands.Context, item_name: str | None = None):
        """Reset item prices to default values.

        If no item_name is provided, resets all item prices.
        """
        async with self.config.item_settings() as settings:
            if item_name:
                item_name = item_name.lower().replace(" ", "_")
                if item_name not in ITEMS or "cost" not in ITEMS[item_name][1]:
                    return await ctx.send(f"Invalid item: {item_name}")
                settings[item_name] = {"cost": ITEMS[item_name][1]["cost"]}
                await ctx.send(
                    f"Reset price for {item_name.replace('_', ' ').title()} to default."
                )
            else:
                settings.clear()
                settings.update(
                    {
                        name: {"cost": data["cost"]}
                        for name, (_, data) in ITEMS.items()
                        if "cost" in data
                    }
                )
                await ctx.send("Reset all item prices to defaults.")

    @heistset.command(name="cooldownreset")
    async def heistset_cooldownreset(
        self, ctx: commands.Context, member: discord.Member, heist_type: str | None = None
    ):
        """Reset heist cooldowns for a user.

        If no heist_type is provided, resets all cooldowns for that user.

        **Arguments**
        - `<member>` The member whose cooldowns to reset.
        - `[heist_type]` The specific heist to reset. Omit to reset all.
        """
        if heist_type:
            heist_type = heist_type.lower().replace(" ", "_")
            if heist_type not in HEISTS:
                return await ctx.send(f"Invalid heist type: `{heist_type}`.")
            async with self.config.user(member).heist_cooldowns() as cooldowns:
                cooldowns.pop(heist_type, None)
            await ctx.send(f"Reset **{fmt(heist_type)}** cooldown for {member.display_name}.")
        else:
            await self.config.user(member).heist_cooldowns.set({})
            await ctx.send(f"Reset all heist cooldowns for {member.display_name}.")

    @heistset.command(name="setlevel")
    async def heistset_setlevel(self, ctx: commands.Context, member: discord.Member, level: int):
        """Manually set a member's heist level.

        This is a safety net for the level migration, use it if a member's
        level didn't get backfilled correctly, or to hand-correct someone
        after manual data changes. Also sets their XP to the exact threshold
        for that level, so their progress bar starts at 0% into the level
        rather than showing a mismatched XP total.

        **Arguments**
        - `<member>` The member to update.
        - `<level>` The level to set them to (1-120).
        """
        if not 1 <= level <= MAX_LEVEL:
            return await ctx.send(f"Level must be between 1 and {MAX_LEVEL}.")
        xp_for_level = XP_TABLE[level - 1]
        await self.config.user(member).level.set(level)
        await self.config.user(member).xp.set(xp_for_level)
        await ctx.send(f"Set {member.display_name}'s level to **{level}** ({xp_for_level:,} XP).")

    @heistset.command(name="settings")
    @commands.bot_has_permissions(embed_links=True)
    async def heistset_show(self, ctx: commands.Context, heist_type: str | None = None):
        """Show current settings for a heist or all heists."""
        heist_type = heist_type.lower().replace(" ", "_") if heist_type else None
        if heist_type and heist_type not in HEISTS:
            return await ctx.send(f"Invalid heist type: {heist_type}")

        embed = discord.Embed(
            title="Heist Settings",
            description=f"Settings for {'all heists' if not heist_type else heist_type.replace('_', ' ').title()} (custom values marked with ⭐)",
            color=await ctx.embed_color(),
        )

        heists_to_show = (
            [heist_type]
            if heist_type
            else [n for n in sorted(HEISTS.keys()) if not HEISTS[n].get("crew_size")]
        )
        current_settings = await self.config.heist_settings()
        for name in heists_to_show:
            data = await self.get_heist_settings(name)
            custom = current_settings.get(name, {})
            defaults = HEISTS.get(name, {})
            _timedelta_params = {"cooldown", "duration", "jail_time"}
            is_custom = {}
            for param in [
                "risk",
                "min_reward",
                "max_reward",
                "cooldown",
                "min_success",
                "max_success",
                "duration",
                "police_chance",
                "jail_time",
            ]:
                if param not in custom:
                    is_custom[param] = False
                    continue
                default_val = defaults.get(param)
                if param in _timedelta_params:
                    default_secs = (
                        default_val.total_seconds()
                        if isinstance(default_val, datetime.timedelta)
                        else 0.0
                    )
                    is_custom[param] = custom[param] != default_secs
                else:
                    is_custom[param] = custom[param] != (default_val or 0)
            loot_item = name if name in ITEMS and ITEMS[name][1]["type"] == "loot" else None
            reward_text = (
                f"{ITEMS[loot_item][1]['min_sell']:,}-{ITEMS[loot_item][1]['max_sell']:,} credits"
                if loot_item
                else f"{data['min_reward']:,}-{data['max_reward']:,} credits{' ⭐' if is_custom['min_reward'] or is_custom['max_reward'] else ''}"
            )
            field_value = (
                f"Reward: {reward_text}\n"
                f"Risk: {data['risk'] * 100:.0f}%{' ⭐' if is_custom['risk'] else ''}\n"
                f"Success: {data['min_success']}-{data['max_success']}%{' ⭐' if is_custom['min_success'] or is_custom['max_success'] else ''}\n"
                f"Cooldown: {data['cooldown'].total_seconds() / 3600:.1f}h{' ⭐' if is_custom['cooldown'] else ''}\n"
                f"Duration: {int(data['duration'].total_seconds() // 60)} min{' ⭐' if is_custom['duration'] else ''}\n"
                f"Police Chance: {data['police_chance'] * 100:.0f}%{' ⭐' if is_custom['police_chance'] else ''}\n"
                f"Jail Time: {data['jail_time'].total_seconds() / 3600:.1f}h{' ⭐' if is_custom['jail_time'] else ''}\n"
                f"Loss: {data['min_loss']:,}-{data['max_loss']:,} credits"
            )
            embed.add_field(
                name=f"{data['emoji']} {name.replace('_', ' ').title()}",
                value=field_value,
                inline=True,
            )
        await ctx.send(embed=embed)

    @heistset.group(name="event")
    async def heistset_event(self, ctx):
        """Manage heist reward events."""

    @heistset_event.command(name="start")
    async def heistset_event_status(self, ctx: commands.Context):
        """Show current event and start/stop one."""
        view = await EventView.create(self, ctx)
        view.set_colour(await ctx.embed_colour())
        view.message = await ctx.send(view=view)

    @heistset.command(name="showprices")
    @commands.bot_has_permissions(embed_links=True)
    async def heistset_showprices(self, ctx: commands.Context, item_name: str | None = None):
        """Show current prices for an item or all shop items."""
        item_name = item_name.lower().replace(" ", "_") if item_name else None
        shop_items = {name: data for name, (_, data) in ITEMS.items() if "cost" in data}
        if item_name and item_name not in shop_items:
            return await ctx.send(f"Invalid item: {item_name}")

        embed = discord.Embed(
            title="Shop Item Prices",
            description=f"Prices for {'all items' if not item_name else item_name.replace('_', ' ').title()} (custom values marked with ⭐)",
            color=await ctx.embed_color(),
        )
        embed.set_footer(
            text="Use [p]heistset price to modify values or [p]heistset resetprice to revert to defaults."
        )

        items_to_show = [item_name] if item_name else sorted(shop_items.keys())
        current_settings = await self.config.item_settings()
        for name in items_to_show:
            data = shop_items[name]
            custom = current_settings.get(name, {})
            default_cost = data["cost"]
            is_custom = "cost" in custom and custom["cost"] != default_cost
            cost = custom.get("cost", default_cost)
            emoji = ITEMS[name][0]
            embed.add_field(
                name=f"{emoji} {name.replace('_', ' ').title()}",
                value=f"Cost: {cost:,}{' ⭐' if is_custom else ''}",
                inline=True,
            )
        await ctx.send(embed=embed)

    @heistset.command(name="night")
    async def heistset_night(
        self,
        ctx: commands.Context,
        start: commands.Range[int, 0, 23],
        end: commands.Range[int, 0, 23],
    ):
        """Set when night starts and ends, as hours from 0 to 23.

        **Example**:
        - `[p]heistset night 22 5` makes night run from 22:00 to 05:00.
        """
        if start == end:
            return await ctx.send("Start and end can't be the same hour.")
        await self.config.night_start.set(start)
        await self.config.night_end.set(end)
        await ctx.send(f"Night now runs from **{start:02d}:00** to **{end:02d}:00**.")

    @heistset.command(name="timezone")
    async def heistset_timezone(self, ctx: commands.Context, timezone: str):
        """Set the default timezone for the day and night clock.

        **Example**:
        - `[p]heistset timezone Europe/Oslo`. Players can set their own with `[p]heist timezone`."""
        if not city.valid_timezone(timezone):
            return await ctx.send(
                "Unknown timezone. Use an IANA name such as `Europe/Oslo` or `America/New_York`."
            )
        await self.config.timezone.set(timezone)
        state = await city.get_state(self)
        await ctx.send(
            f"Timezone set to **{timezone}**. It is **{state.clock}** there, "
            f"so it is currently **{state.phase_label.lower()}**."
        )

    @heistset.command(name="alerts")
    @commands.guild_only()
    async def heistset_alerts(
        self, ctx: commands.Context, channel: discord.TextChannel | None = None
    ):
        """Set the channel for city events and season announcements in this server.

        Leave the channel out to turn announcements off here.
        """
        if channel is None:
            await self.config.guild(ctx.guild).alert_channel.clear()
            return await ctx.send("City and season announcements are off in this server.")
        await self.config.guild(ctx.guild).alert_channel.set(channel.id)
        await ctx.send(f"City and season announcements will go to {channel.mention}.")

    @heistset.command(name="cityevent")
    async def heistset_cityevent(
        self, ctx: commands.Context, key: str, minutes: commands.Range[int, 5, 240] = 45
    ):
        """Start a city event by hand, or stop the current one with `none`.

        Events: crackdown, blackout, turf_war, convoy, festival
        """
        key = key.lower()
        if key == "none":
            await city.stop_event(self)
            return await ctx.send("City event stopped.")
        if key not in city.CITY_EVENTS:
            return await ctx.send(f"Unknown event. Choose from: {', '.join(city.CITY_EVENTS)}.")
        ends_at = await city.start_event(self, key, minutes)
        await self._announce(lambda colour: city.build_event_view(key, ends_at, colour))
        await ctx.send(f"Started **{city.CITY_EVENTS[key]['name']}** for {minutes} minutes.")

    @heistset.group(name="season")
    async def heistset_season(self, ctx: commands.Context):
        """Season settings and manage seasons."""

    @heistset_season.command("currentseason")
    async def heistset_currentseason(self, ctx: commands.Context):
        """Shows you the current season."""
        season, ends_at = await ranked.season_state(self)
        days = await self.config.season_days()
        title = ranked.season_title(season, await ranked.season_name(self, season))
        await ctx.send(
            f"**{title}** ends <t:{int(ends_at)}:R> (<t:{int(ends_at)}:f>). "
            f"Seasons last **{days}** days."
        )

    @heistset_season.command(name="length")
    async def heistset_season_length(
        self, ctx: commands.Context, days: commands.Range[int, 7, 120]
    ):
        """Set how many days a season lasts. Applies from the next season."""
        await self.config.season_days.set(days)
        await ctx.send(f"Seasons will now last **{days}** days, starting with the next one.")

    @heistset_season.command(name="end")
    async def heistset_season_end(self, ctx: commands.Context):
        """End the current season right now, pay rewards and soft reset ratings."""
        summary = await ranked.end_season(self)
        await self._announce(lambda colour: ranked.build_season_view(summary, colour))
        await ctx.send(
            f"Season **{summary['season']}** ended. {summary['players']:,} players ranked, "
            f"{summary['paid']:,} in rewards queued for claiming."
        )

    @heistset_season.command(name="name")
    async def heistset_season_name(self, ctx: commands.Context, *, name: str | None = None):
        """Name the current season.

        **Example**:
        - `[p]heistset season name The Winter`. Leave empty to clear it."""
        if name and len(name) > 40:
            return await ctx.send("Keep the name to 40 characters or less.")
        season, _ = await ranked.season_state(self)
        await ranked.set_season_name(self, season, name)
        title = ranked.season_title(season, name)
        await ctx.send(
            f"The current season is now **{title}**." if name else "Season name cleared."
        )

    @heistset_season.command(name="nextname")
    async def heistset_season_nextname(self, ctx: commands.Context, *, name: str | None = None):
        """Name the next season ahead of time.

        Leave empty to clear it."""
        if name and len(name) > 40:
            return await ctx.send("Keep the name to 40 characters or less.")
        season, _ = await ranked.season_state(self)
        await ranked.set_season_name(self, season + 1, name)
        title = ranked.season_title(season + 1, name)
        await ctx.send(
            f"The next season will be **{title}**." if name else "Next season name cleared."
        )

    @heistset_season.command(name="endsin")
    async def heistset_season_endsin(
        self, ctx: commands.Context, days: commands.Range[float, 0.01, 120.0]
    ):
        """Change when the current season ends, counted from now in days."""
        now = datetime.datetime.now(datetime.timezone.utc).timestamp()
        ends_at = now + days * 86400
        await self.config.season_ends_at.set(ends_at)
        await ctx.send(f"The current season now ends <t:{int(ends_at)}:f> (<t:{int(ends_at)}:R>).")

    @heistset_season.command(name="rewards")
    async def heistset_season_rewards(self, ctx: commands.Context):
        """Show the season rewards, top placement bonuses and the rating reset."""
        rewards = await ranked.tier_rewards(self)
        bonuses = await ranked.top_bonus(self)
        lines = [
            f"{emoji} **{name}** ({floor:,}+): {rewards[i]:,}"
            for i, (floor, name, emoji) in enumerate(ranked.TIERS)
        ]
        medals = ["🥇", "🥈", "🥉"]
        lines.append("")
        lines.extend(f"{medals[i]} Place {i + 1} bonus: {v:,}" for i, v in enumerate(bonuses))
        lines.append(
            f"🔁 Ratings reset to **{int(await ranked.soft_reset(self) * 100)}%** each season"
        )
        await ctx.send("\n".join(lines))

    @heistset_season.command(name="reward")
    async def heistset_season_reward(
        self, ctx: commands.Context, tier: str, amount: commands.Range[int, 0, 10_000_000_000]
    ):
        """Set the season reward for a rank tier.

        **Example**:
        - `[p]heistset season reward "grand master" 250000`."""
        index = ranked.tier_by_name(tier)
        if index is None:
            names = ", ".join(name for _, name, _ in ranked.TIERS)
            return await ctx.send(f"Unknown tier. Choose from: {names}.")
        rewards = await ranked.tier_rewards(self)
        rewards[index] = amount
        await self.config.rank_rewards.set(rewards)
        await ctx.send(f"**{ranked.TIERS[index][1]}** now pays **{amount:,}** at season end.")

    @heistset_season.command(name="top")
    async def heistset_season_top(
        self,
        ctx: commands.Context,
        place: commands.Range[int, 1, 3],
        amount: commands.Range[int, 0, 10_000_000_000],
    ):
        """Set the bonus paid for finishing 1st, 2nd or 3rd."""
        bonuses = await ranked.top_bonus(self)
        bonuses += [0] * (3 - len(bonuses))
        bonuses[place - 1] = amount
        await self.config.top_bonus.set(bonuses)
        await ctx.send(f"Place **{place}** now gets a bonus of **{amount:,}**.")

    @heistset_season.command(name="reset")
    async def heistset_season_reset(
        self, ctx: commands.Context, percent: commands.Range[int, 0, 100]
    ):
        """Set how much rating players keep when a season ends, in percent."""
        await self.config.soft_reset.set(percent)
        await ctx.send(f"Players now keep **{percent}%** of their rating after each season.")

    @heistset.group(name="theme", invoke_without_command=True)
    async def heistset_theme(self, ctx: commands.Context):
        """List the themed events, their dates and whether they are on."""
        now = datetime.datetime.now(datetime.timezone.utc)
        live = {k for k, _ in await seasonal.active(self)}
        lines = []
        for key, cfg in (await seasonal.settings(self)).items():
            theme = seasonal.THEMES[key]
            state = "🟢 live" if key in live else ("✅ on" if cfg["enabled"] else "⛔ off")
            lines.append(
                f"{theme['emoji']} `{key}` **{theme['name']}** · {cfg['start']} to {cfg['end']} (UTC) · {state}"
            )
        lines.append(f"-# Now: {now:%Y-%m-%d %H:%M} UTC. Dates are MM-DD.")
        await ctx.send("\n".join(lines))

    @heistset_theme.command(name="on")
    async def heistset_theme_on(self, ctx: commands.Context, key: str):
        """Turn a themed event on so it runs in its date window."""
        key = key.lower()
        if key not in seasonal.THEMES:
            return await ctx.send(f"Unknown theme. Choose from: {', '.join(seasonal.THEMES)}.")
        await seasonal.set_option(self, key, enabled=True)
        await ctx.send(f"{seasonal.THEMES[key]['name']} is on.")

    @heistset_theme.command(name="off")
    async def heistset_theme_off(self, ctx: commands.Context, key: str):
        """Turn a themed event off so it never runs by date."""
        key = key.lower()
        if key not in seasonal.THEMES:
            return await ctx.send(f"Unknown theme. Choose from: {', '.join(seasonal.THEMES)}.")
        await seasonal.set_option(self, key, enabled=False)
        await ctx.send(f"{seasonal.THEMES[key]['name']} is off.")

    @heistset_theme.command(name="dates")
    async def heistset_theme_dates(self, ctx: commands.Context, key: str, start: str, end: str):
        """Change a theme's window.

        **Example**:
        - `[p]heistset theme dates halloween 10-20 11-03`."""
        key = key.lower()
        if key not in seasonal.THEMES:
            return await ctx.send(f"Unknown theme. Choose from: {', '.join(seasonal.THEMES)}.")
        if not (seasonal.valid_date(start) and seasonal.valid_date(end)):
            return await ctx.send("Use dates like `10-24` (month-day).")
        await seasonal.set_option(self, key, start=start, end=end)
        await ctx.send(
            f"{seasonal.THEMES[key]['name']} now runs {start} to {end} (UTC) each year."
        )

    @heistset_theme.command(name="reset")
    async def heistset_theme_reset(self, ctx: commands.Context, key: str):
        """Put a theme back to its default dates and switch."""
        key = key.lower()
        if key not in seasonal.THEMES:
            return await ctx.send(f"Unknown theme. Choose from: {', '.join(seasonal.THEMES)}.")
        await seasonal.reset(self, key)
        await ctx.send(f"{seasonal.THEMES[key]['name']} is back to its defaults.")

    @heistset_theme.command(name="start")
    async def heistset_theme_start(
        self, ctx: commands.Context, key: str, hours: commands.Range[float, 0.1, 720.0] = 24.0
    ):
        """Start a theme right now for some hours, whatever the date."""
        key = key.lower()
        if key not in seasonal.THEMES:
            return await ctx.send(f"Unknown theme. Choose from: {', '.join(seasonal.THEMES)}.")
        until = datetime.datetime.now(datetime.timezone.utc).timestamp() + hours * 3600
        await seasonal.set_option(self, key, until=until)
        await self._announce(lambda colour: seasonal.build_theme_view(key, until, colour))
        await ctx.send(f"{seasonal.THEMES[key]['name']} runs until <t:{int(until)}:f>.")

    @heistset_theme.command(name="stop")
    async def heistset_theme_stop(self, ctx: commands.Context, key: str):
        """Stop a manually started theme."""
        key = key.lower()
        if key not in seasonal.THEMES:
            return await ctx.send(f"Unknown theme. Choose from: {', '.join(seasonal.THEMES)}.")
        await seasonal.set_option(self, key, until=None)
        await ctx.send(f"Manual run of {seasonal.THEMES[key]['name']} stopped.")

    @heistset.command(name="levellocks")
    async def heistset_levellocks(self, ctx: commands.Context, enabled: bool | None = None):
        """Turn level requirements for heists on or off.

        Change a heist's level in `[p]heistset set`."""
        if enabled is None:
            enabled = not await self.config.level_locks()
        await self.config.level_locks.set(enabled)
        await ctx.send(f"Heist level requirements are now **{'on' if enabled else 'off'}**.")

    @heistset.command(name="rating")
    async def heistset_rating(self, ctx: commands.Context, member: discord.Member, rating: int):
        """Set a member's ranked rating by hand."""
        if rating < 0:
            return await ctx.send("Rating can't be negative.")
        await self.config.user(member).rating.set(rating)
        if rating > await self.config.user(member).best_rating():
            await self.config.user(member).best_rating.set(rating)
        await ctx.send(
            f"Set {member.display_name}'s rating to **{rating:,}** ({ranked.rank_label(rating)})."
        )

    @heistset.command(name="treasury")
    async def heistset_treasury(
        self, ctx: commands.Context, city: str | None = None, amount: int | None = None
    ):
        """Show or set a city treasury.

        **Example**:
        - `[p]heistset treasury goldspur 50000`. Without a city it shows all pools."""
        if city is None:
            lines = []
            for key, entry in travel.CITIES.items():
                pool = await treasury.get(self, ctx.guild, key)
                if pool:
                    lines.append(f"{entry.emoji} {travel.label(key)}: **{pool:,}**")
            return await ctx.send("\n".join(lines) or "Every city treasury is empty.")
        if amount is None and city.isdigit():
            city, amount = travel.DEFAULT_CITY, int(city)
        key = travel.find(city)
        if key is None:
            return await ctx.send('Unknown city. Use a name like `goldspur` or `"Port Meridian"`.')
        if amount is None:
            return await ctx.send(
                f"{travel.label(key)} treasury: **{await treasury.describe(self, ctx.guild, key)}**."
            )
        if amount < 0:
            return await ctx.send("The treasury can't be negative.")
        await treasury.set_pool(self, ctx.guild, amount, key)
        await ctx.send(
            f"{travel.label(key)} treasury set to **{await treasury.describe(self, ctx.guild, key)}**."
        )

    @heistset.command(name="restock")
    async def heistset_restock(self, ctx: commands.Context):
        """Re-roll tonight's black market stock."""
        state = await city.get_state(self)
        for key in travel.CITIES:
            await market.restock(self, state, key)
        await ctx.send(f"Black market restocked in {len(travel.CITIES)} cities.")
