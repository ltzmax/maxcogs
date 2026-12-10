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
from typing import Final

import aiohttp
import discord
import orjson
from discord.ext import tasks
from red_commons.logging import getLogger
from redbot.core import Config, commands
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential


logger = getLogger("red.maxcogs.earthquake")

COUNTRY_VARIANTS: dict[str, list[str]] = {
    "norway": ["norway", "norwegian"],
    "greece": ["greece", "greek"],
    "turkey": ["turkey", "turkish"],
    "france": ["france", "french"],
    "ireland": ["ireland", "irish"],
    "iceland": ["iceland", "icelandic"],
    "philippines": ["philippines", "philippine"],
    "portugal": ["portugal", "portuguese"],
    "sweden": ["sweden", "swedish"],
    "denmark": ["denmark", "danish"],
    "finland": ["finland", "finnish"],
    "poland": ["poland", "polish"],
    "india": ["india", "indian ocean"],
    "iran": ["iran", "iranian"],
    "china": ["china", "chinese"],
    "russia": ["russia", "russian"],
}


def _country_matches(country_filter: str, place: str) -> bool:
    """Check if a USGS place string matches a country filter, including regional variants."""
    cf = country_filter.strip().lower()
    pl = place.lower()
    variants = COUNTRY_VARIANTS.get(cf, [cf])
    return any(v in pl for v in variants)


class Earthquake(commands.Cog):
    """Real-time worldwide earthquake alerts from USGS."""

    __version__: Final[str] = "1.3.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/Earthquake.md"

    def __init__(self, bot):
        self.bot = bot
        self.config = Config.get_conf(
            self, identifier=3456280979299368980690420, force_registration=True
        )
        default_settings = {
            "channel": None,
            "use_webhook": False,
            "ping_role": None,
            "min_magnitude": 4.5,
            "safety_message": "*Monitor local news and follow instructions from emergency officials.*",
            "country_filter": None,
        }
        default_global = {
            "last_processed_time": 0,
            "seen_ids": [],
        }
        self.config.register_guild(**default_settings)
        self.config.register_global(**default_global)
        self.session = aiohttp.ClientSession(json_serialize=orjson.dumps)
        self.earthquake_check.start()

    def format_help_for_context(self, ctx: commands.Context) -> str:
        """Thanks Sinbad!"""
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        """No user data to delete."""
        pass

    async def get_guild_settings(self) -> dict[int, dict]:
        """Cache guild settings to reduce config calls."""
        return {guild.id: await self.config.guild(guild).all() for guild in self.bot.guilds}

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(aiohttp.ClientError),
        reraise=True,
        after=lambda retry_state: logger.warning(
            "Retrying USGS fetch (attempt %s)", retry_state.attempt_number
        ),
    )
    async def fetch_earthquakes(self, min_magnitude: float = 1.0) -> list[dict]:
        try:
            min_magnitude = float(min_magnitude)
            if not 1.0 <= min_magnitude <= 10.0:
                logger.error("min_magnitude must be between 1.0 and 10.0, got %s", min_magnitude)
                return []
        except (ValueError, TypeError):
            logger.error("Invalid min_magnitude value: %s", min_magnitude)
            return []

        url = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"
        async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as response:
            if response.status != 200:
                logger.error(
                    "USGS API returned %s: %s",
                    response.status,
                    await response.text(),
                    exc_info=True,
                )
                return []
            data = await response.json(loads=orjson.loads)
            if not isinstance(data, dict) or "features" not in data:
                logger.error("Invalid USGS API response format")
                return []
            return [
                eq
                for eq in data["features"]
                if isinstance(eq, dict)
                and "properties" in eq
                and "geometry" in eq
                and isinstance(eq["properties"].get("mag"), (int, float))
                and eq["properties"]["mag"] >= min_magnitude
            ]

    async def cog_unload(self):
        self.earthquake_check.cancel()
        if not self.session.closed:
            await self.session.close()

    @tasks.loop(seconds=60)
    async def earthquake_check(self):
        """Check for new earthquakes and post alerts to configured guilds."""
        try:
            guild_settings = await self.get_guild_settings()
            if not guild_settings:
                return

            min_magnitudes = [
                settings["min_magnitude"]
                for settings in guild_settings.values()
                if settings.get("channel")
            ]
            fetch_magnitude = min(min_magnitudes, default=4.5) if min_magnitudes else 4.5
            earthquakes = await self.fetch_earthquakes(min_magnitude=fetch_magnitude)
            if not earthquakes:
                return

            last_processed_time = await self.config.last_processed_time()
            seen_ids: list = await self.config.seen_ids()

            valid_earthquakes = [
                eq
                for eq in earthquakes
                if eq["properties"].get("time", 0) > last_processed_time
                and eq["id"] not in seen_ids
                and isinstance(eq["properties"].get("mag"), (int, float))
                and "time" in eq["properties"]
            ]
            new_earthquakes = sorted(
                valid_earthquakes, key=lambda eq: eq["properties"]["time"], reverse=True
            )
            if not new_earthquakes:
                return

            new_ids = [eq["id"] for eq in new_earthquakes]
            updated_ids = (seen_ids + new_ids)[-500:]
            await self.config.seen_ids.set(updated_ids)
            await self.config.last_processed_time.set(new_earthquakes[0]["properties"]["time"])
            for guild_id, settings in guild_settings.items():
                channel_id = settings.get("channel")
                if not channel_id:
                    continue
                guild = self.bot.get_guild(guild_id)
                if not guild:
                    continue
                channel = guild.get_channel(channel_id)
                if not channel:
                    continue

                min_magnitude = settings["min_magnitude"]
                country_filter = settings.get("country_filter")
                for earthquake in new_earthquakes:
                    magnitude = earthquake["properties"].get("mag")
                    if magnitude is None or magnitude < min_magnitude:
                        continue
                    if country_filter:
                        place = earthquake["properties"].get("place", "")
                        if not _country_matches(country_filter, place):
                            continue
                    await self.post_earthquake(guild, channel, earthquake)

        except asyncio.CancelledError:
            logger.info("Earthquake check task cancelled during shutdown")
            raise
        except (discord.Forbidden, discord.HTTPException) as e:
            logger.error("Error in earthquake_check: %s", e, exc_info=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.error("Failed to fetch earthquakes: %s", e)
        except Exception as e:
            logger.error("Unexpected error in earthquake_check: %s", e, exc_info=True)

    async def get_or_create_webhook(self, channel: discord.TextChannel) -> discord.Webhook | None:
        """Get or create a webhook for earthquake alerts in the channel."""
        our_name = "Earthquake Alert Webhook"
        try:
            webhooks = await channel.webhooks()
        except (discord.Forbidden, discord.HTTPException):
            return None

        for wh in webhooks:
            if wh.name == our_name and wh.user == self.bot.user:
                return wh

        try:
            wh = await channel.create_webhook(name=our_name)
            return wh
        except discord.HTTPException as e:
            if e.code == 30007:
                await self.config.guild(channel.guild).use_webhook.set(False)
                logger.warning(
                    "Maximum number of webhooks reached in %s for guild %s. Disabling webhook use.",
                    channel.name,
                    channel.guild.name,
                )
            else:
                logger.error(
                    "Failed to create webhook in %s (%s): %s",
                    channel.name,
                    channel.guild.name,
                    e,
                )
            return None
        except discord.Forbidden as e:
            logger.error(
                "Permission denied to create webhook in %s (%s): %s",
                channel.name,
                channel.guild.name,
                e,
            )
            return None

    async def post_earthquake(
        self, guild: discord.Guild, channel: discord.TextChannel, earthquake: dict
    ):
        """Post an earthquake alert to the specified channel."""
        properties = earthquake["properties"]
        geometry = earthquake["geometry"]
        magnitude = properties.get("mag", 0.0)
        place = properties.get("place", "Unknown location")
        time = discord.utils.format_dt(
            datetime.datetime.fromtimestamp(properties["time"] / 1000, tz=datetime.timezone.utc),
            style="F",
        )
        url = properties.get("url", "https://earthquake.usgs.gov/")
        depth = (
            round(geometry["coordinates"][2], 1)
            if geometry
            and len(geometry["coordinates"]) > 2
            and isinstance(geometry["coordinates"][2], (int, float))
            else "Unknown"
        )
        tsunami = "⚠️ Yes" if properties.get("tsunami", 0) == 1 else "No"
        felt_reports = properties.get("felt")
        alert_level = properties.get("alert")
        safety_message = await self.config.guild(guild).safety_message()

        mag_emoji = (
            "🟢"
            if magnitude < 3.0
            else "🟡"
            if magnitude < 5.0
            else "🟠"
            if magnitude < 7.0
            else "🔴"
        )

        lines = [
            f"## {mag_emoji} Magnitude {magnitude:.1f} Earthquake\n",
            f"**📍 Location:** {place}",
            f"**🕐 Time:** {time}",
            f"**⬇️ Depth:** {depth} km",
            f"**🌊 Tsunami Warning:** {tsunami}",
        ]
        if felt_reports is not None:
            lines.append(f"**🤝 Felt Reports:** {felt_reports}")
        if alert_level is not None:
            lines.append(f"**🚨 Alert Level:** {alert_level.capitalize()}")
        lines.append(f"\n-# ⚠️ {safety_message}")
        lines.append(f"-# USGS · ID: {earthquake['id']}")

        view = discord.ui.LayoutView(timeout=None)
        view.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("\n".join(lines)),
                discord.ui.Separator(),
                discord.ui.ActionRow(
                    discord.ui.Button(
                        label="View on USGS",
                        style=discord.ButtonStyle.link,
                        url=url,
                        emoji="🌍",
                    )
                ),
            )
        )

        ping_role_id = await self.config.guild(guild).ping_role()
        content = (
            guild.get_role(ping_role_id).mention
            if ping_role_id and guild.get_role(ping_role_id)
            else ""
        )

        use_webhook = await self.config.guild(guild).use_webhook()
        sent = False
        if use_webhook and channel.permissions_for(guild.me).manage_webhooks:
            wh = await self.get_or_create_webhook(channel)
            if wh:
                try:
                    await wh.send(
                        content=content or None,
                        view=view,
                        username=self.bot.user.name,
                        avatar_url=(str(self.bot.user.avatar) if self.bot.user.avatar else None),
                        allowed_mentions=discord.AllowedMentions(roles=True),
                    )
                    sent = True
                except (discord.Forbidden, discord.HTTPException) as e:
                    logger.error("Failed to send via webhook in %s: %s", guild.name, e)

        if not sent:
            if not channel.permissions_for(guild.me).send_messages:
                logger.warning(
                    "Missing permissions in %s (%s) for earthquake alerts",
                    channel.name,
                    guild.name,
                )
                return
            try:
                await channel.send(
                    content=content or None,
                    view=view,
                    allowed_mentions=discord.AllowedMentions(roles=True),
                )
            except (discord.Forbidden, discord.HTTPException) as e:
                logger.error("Failed to send earthquake alert in %s: %s", guild.name, e)

    @earthquake_check.before_loop
    async def before_earthquake_check(self):
        await self.bot.wait_until_ready()

    @commands.group(aliases=["eqset", "earthquake"])
    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    async def earthquakeset(self, ctx: commands.Context):
        """
        Configure earthquake alerts for this server.

        ⚠️**WARNING**⚠️
        This cog provides informational alerts only and may have 15–30 minute delays. Always prioritize local authorities for real-time safety information.
        """

    @earthquakeset.command(name="webhook")
    @commands.bot_has_permissions(manage_webhooks=True)
    async def set_webhook(self, ctx: commands.Context, use_webhook: bool):
        """
        Enable or disable the use of webhooks for earthquake alerts.

        **Example:**
        - `[p]earthquakeset webhook true` to enable webhooks.
        - `[p]earthquakeset webhook false` to disable webhooks (default).

        **Arguments:**
        - `[use_webhook]`: `true` to enable webhooks, `false` to disable.
        """
        if not ctx.guild.me.guild_permissions.manage_webhooks:
            return await ctx.send("I need the `manage_webhooks` permission to use webhooks.")
        await self.config.guild(ctx.guild).use_webhook.set(use_webhook)
        status = "enabled" if use_webhook else "disabled"
        await ctx.send(f"Webhook usage for earthquake alerts has been {status}.")

    @earthquakeset.command(name="channel")
    async def set_channel(self, ctx: commands.Context, channel: discord.TextChannel | None):
        """Set or clear the channel for earthquake alerts."""
        if channel:
            if (
                not channel.permissions_for(ctx.guild.me).send_messages
                or not channel.permissions_for(ctx.guild.me).embed_links
            ):
                return await ctx.send(
                    "I need `send_messages` and `embed_links` permissions in that channel."
                )
            await self.config.guild(ctx.guild).channel.set(channel.id)
            await ctx.send(f"Earthquake alerts will be sent to {channel.mention}.")
        else:
            await self.config.guild(ctx.guild).channel.set(None)
            await ctx.send("Earthquake alerts disabled for this server.")

    @earthquakeset.command(name="role")
    @commands.bot_has_permissions(manage_roles=True)
    async def set_role(self, ctx: commands.Context, role: discord.Role | None):
        """Set or clear the role to ping for earthquake alerts."""
        if role:
            if role >= ctx.guild.me.top_role:
                return await ctx.send("That role is higher than my highest role.")
            if role.is_default() or role.name == "@here":
                return await ctx.send("Cannot set `@everyone` or `@here` as ping roles.")
            await self.config.guild(ctx.guild).ping_role.set(role.id)
            await ctx.send(f"Earthquake alerts will ping {role.mention}.")
        else:
            await self.config.guild(ctx.guild).ping_role.set(None)
            await ctx.send("Role pings disabled for earthquake alerts.")

    @earthquakeset.command(name="magnitude")
    async def set_magnitude(
        self, ctx: commands.Context, magnitude: commands.Range[float, 1.0, 10.0] = 4.5
    ):
        """
        Set the minimum magnitude for earthquake alerts.

        **Note:** Setting a lower magnitude will increase the frequency of notifications, as it includes smaller earthquakes that may not be significant in your area or other. It is recommended to set a higher threshold (e.g., 4.5 or higher) to receive alerts only for significant events.

        **Example:**
        - `[p]earthquakeset magnitude 5.0` to set the minimum magnitude to 5.0.
        - `[p]earthquakeset magnitude` to reset to the default value of 4.5.

        **Arguments:**
        - `[magnitude]`: The minimum magnitude for alerts (default is 4.5, range 1.0 to 10.0).
        """
        await self.config.guild(ctx.guild).min_magnitude.set(magnitude)
        await ctx.send(
            f"Minimum magnitude for alerts set to {magnitude:.1f}.\n-# Note: Lower values may result in frequent notifications."
        )

    @earthquakeset.command(name="safety")
    async def set_safety_message(self, ctx: commands.Context, *, message: str | None = None):
        """Set or clear a custom safety message for alerts."""
        if message:
            if len(message) > 1024:
                return await ctx.send("Safety message cannot exceed 1024 characters in length.")
            await self.config.guild(ctx.guild).safety_message.set(message)
            await ctx.send("Custom safety message set.")
        else:
            await self.config.guild(ctx.guild).safety_message.set(
                "*Monitor local news and follow instructions from emergency officials.*"
            )
            await ctx.send("Safety message reset to default.")

    @earthquakeset.command(name="country")
    async def set_country(self, ctx: commands.Context, *, country: str | None = None):
        """Filter earthquake alerts to a specific country or region.

        The filter is matched against the USGS location string, which typically
        looks like `10km NNE of City, Country`. The match is case-insensitive
        and partial, so `Norway` will also match `Norwegian Sea`.

        Leave blank to clear the filter and receive global alerts.

        **Examples:**
        - `[p]earthquakeset country Japan`
        - `[p]earthquakeset country Norway`
        - `[p]earthquakeset country` to clear and receive global alerts.

        **Arguments:**
        - `[country]`: The country or region name to filter by.
        """
        if country:
            await self.config.guild(ctx.guild).country_filter.set(country.strip())
            await ctx.send(
                f"Earthquake alerts will now be filtered to **{country.strip()}**.\n"
                f"-# Note: This matches against USGS location strings. If you receive no alerts, "
                f"try adjusting the name to match how USGS reports it (e.g. `Norway` vs `Norwegian Sea`)."
            )
        else:
            await self.config.guild(ctx.guild).country_filter.set(None)
            await ctx.send(
                "Country filter cleared. You will now receive global earthquake alerts."
            )

    @earthquakeset.command(name="settings")
    async def show_settings(self, ctx: commands.Context):
        """Show current earthquake alert settings."""
        settings = await self.config.guild(ctx.guild).all()
        channel = ctx.guild.get_channel(settings["channel"]) if settings["channel"] else None
        ping_role = ctx.guild.get_role(settings["ping_role"]) if settings["ping_role"] else None

        lines = [
            "## ⚙️ Earthquake Alert Settings\n",
            f"**📢 Alert Channel:** {channel.mention if channel else 'Not set'}",
            f"**🔔 Ping Role:** {ping_role.mention if ping_role else 'None'}",
            f"**📊 Minimum Magnitude:** {settings['min_magnitude']:.1f}",
            f"**🔗 Webhook:** {'Enabled' if settings['use_webhook'] else 'Disabled'}",
            f"**🌍 Country Filter:** {settings['country_filter'] if settings['country_filter'] else 'Global (no filter)'}",
            f"**⚠️ Safety Message:** {settings['safety_message']}",
        ]

        view = discord.ui.LayoutView(timeout=120)
        view.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay("\n".join(lines)),
            )
        )
        await ctx.send(view=view)
