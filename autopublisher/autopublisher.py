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
from typing import Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from red_commons.logging import getLogger
from redbot.core import Config, commands
from redbot.core.bot import Red
from redbot.core.utils.chat_formatting import humanize_list
from redbot.core.utils.views import ConfirmView

from . import stats
from .views import SettingsView, StatsView


log = getLogger("red.maxcogs.autopublisher")

LEARN_MORE = (
    "https://support.discord.com/hc/en-us/articles/360047132851-Enabling-Your-Community-Server"
)
PUBLISHABLE = (discord.MessageType.default, discord.MessageType.reply)


class AutoPublisher(commands.Cog):
    """Automatically publish messages in announcement channels."""

    __version__: Final[str] = "4.0.0"
    __author__: Final[str] = "MAX, AAA3A"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/AutoPublisher.md"

    def __init__(self, bot: Red) -> None:
        self.bot = bot
        self.config = Config.get_conf(self, identifier=15786223, force_registration=True)
        self.config.register_guild(toggle=False, ignored_channels=[])
        self.config.register_global(
            timezone="UTC",
            published_count=0,
            published_daily_count=0,
            published_weekly_count=0,
            published_monthly_count=0,
            published_yearly_count=0,
            last_count_time=None,
            period_keys={},
            history={},
        )

    def format_help_for_context(self, ctx: commands.Context) -> str:
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nVersion: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, **kwargs) -> None:
        """No user data is stored."""

    @commands.Cog.listener()
    async def on_message_without_command(self, message: discord.Message) -> None:
        channel = message.channel
        if (
            not message.guild
            or not isinstance(channel, discord.TextChannel)
            or not channel.is_news()
            or message.type not in PUBLISHABLE
            or message.flags.crossposted
        ):
            return

        guild_conf = self.config.guild(message.guild)
        settings = await guild_conf.all()
        if not settings["toggle"] or channel.id in settings["ignored_channels"]:
            return
        if "NEWS" not in message.guild.features:
            await guild_conf.toggle.set(False)
            log.warning("Disabled AutoPublisher in %s: no NEWS feature.", message.guild.id)
            return
        if await self.bot.cog_disabled_in_guild(self, message.guild):
            return

        perms = channel.permissions_for(message.guild.me)
        if not (
            perms.view_channel
            and perms.read_message_history
            and perms.send_messages
            and perms.manage_messages
        ):
            return

        try:
            await asyncio.sleep(0.5)
            await asyncio.wait_for(message.publish(), timeout=60)
        except asyncio.TimeoutError:
            log.error("Timed out publishing a message in %s.", channel.id)
        except discord.Forbidden:
            log.error("Missing permissions to publish in %s.", channel.id, exc_info=True)
        except discord.HTTPException as e:
            if e.status == 429:
                log.warning("Rate limited publishing in %s (10 per hour per channel).", channel.id)
            else:
                log.error("Failed to publish in %s.", channel.id, exc_info=True)
        else:
            await stats.record_publish(self.config)

    @commands.guild_only()
    @commands.admin_or_permissions(manage_guild=True)
    @commands.group(aliases=["aph", "autopub"])
    async def autopublisher(self, ctx: commands.Context) -> None:
        """Manage AutoPublisher settings."""

    @autopublisher.command(aliases=["view"])
    async def settings(self, ctx: commands.Context) -> None:
        """Open the AutoPublisher settings."""
        view = SettingsView(self, ctx)
        await view.load()
        view.message = await ctx.send(view=view)

    async def _no_community(self, ctx: commands.Context) -> None:
        view = discord.ui.View()
        view.add_item(
            discord.ui.Button(
                style=discord.ButtonStyle.link, label="Learn more", url=LEARN_MORE, emoji="ℹ️"
            )
        )
        await ctx.send(
            "This server has no Announcement channels. Turn on Community first.", view=view
        )

    @autopublisher.command()
    @commands.bot_has_permissions(manage_messages=True, view_channel=True)
    async def toggle(self, ctx: commands.Context) -> None:
        """Turn AutoPublisher on or off."""
        if "NEWS" not in ctx.guild.features:
            return await self._no_community(ctx)
        conf = self.config.guild(ctx.guild)
        new = not await conf.toggle()
        await conf.toggle.set(new)
        await ctx.send(f"AutoPublisher is now **{'enabled' if new else 'disabled'}**.")

    @autopublisher.command()
    async def ignorechannel(
        self, ctx: commands.Context, channels: commands.Greedy[discord.TextChannel]
    ) -> None:
        """Ignore or stop ignoring announcement channels.

        Give one or more channels to flip them, or use `settings` to pick from a menu.
        """
        if "NEWS" not in ctx.guild.features:
            return await self._no_community(ctx)
        news = [c for c in channels if c.is_news()]
        if not news:
            return await ctx.send("Mention at least one Announcement channel.")
        conf = self.config.guild(ctx.guild)
        ignored = set(await conf.ignored_channels())
        ignored ^= {c.id for c in news}
        await conf.ignored_channels.set(sorted(ignored))
        now_ignored = [c.mention for c in news if c.id in ignored]
        now_active = [c.mention for c in news if c.id not in ignored]
        lines = []
        if now_ignored:
            lines.append(f"Now ignoring {humanize_list(now_ignored)}.")
        if now_active:
            lines.append(f"No longer ignoring {humanize_list(now_active)}.")
        await ctx.send("\n".join(lines))

    @autopublisher.command()
    async def reset(self, ctx: commands.Context) -> None:
        """Reset this server's AutoPublisher settings."""
        view = ConfirmView(ctx.author, disable_buttons=True)
        view.message = await ctx.send(
            "Reset the AutoPublisher settings for this server?", view=view
        )
        await view.wait()
        if view.result:
            await self.config.guild(ctx.guild).clear()
            await ctx.send("Settings reset.")
        else:
            await ctx.send("Cancelled.")

    @commands.is_owner()
    @autopublisher.command()
    async def stats(self, ctx: commands.Context) -> None:
        """Show how many messages have been published, with a chart."""
        async with ctx.typing():
            view = StatsView(self, ctx)
            await view.load()
        await view.first_message()

    @commands.is_owner()
    @autopublisher.command(name="settimezone")
    async def set_timezone(self, ctx: commands.Context, timezone: str) -> None:
        """Set the timezone the stats count days in.

        Counters reset at midnight in this timezone, for example `Europe/Oslo`.
        See: https://whatismyti.me
        """
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            return await ctx.send(
                "That isn't a valid timezone. Use the `Continent/City` form, like `Europe/Oslo` or `UTC`."
            )
        await self.config.timezone.set(timezone)
        await ctx.send(
            f"Timezone set to `{timezone}`. Counters reset at midnight there, no reload needed."
        )

    @commands.is_owner()
    @autopublisher.command(hidden=True)
    async def resetcount(self, ctx: commands.Context) -> None:
        """Reset all published counts and the chart history."""
        view = ConfirmView(ctx.author, disable_buttons=True)
        view.message = await ctx.send(
            "Reset **all** published counts and chart history? This can't be undone.", view=view
        )
        await view.wait()
        if not view.result:
            return await ctx.send("Cancelled.")
        for key in (
            "published_count",
            "published_daily_count",
            "published_weekly_count",
            "published_monthly_count",
            "published_yearly_count",
            "last_count_time",
            "period_keys",
            "history",
        ):
            await getattr(self.config, key).clear()
        await ctx.send("Counts reset. Your timezone is unchanged.")
