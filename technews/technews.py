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
import time
from typing import Any, Final

import discord
from discord.ext import tasks
from red_commons.logging import getLogger
from redbot.core import Config, commands
from redbot.core.bot import Red

from .feed import Article, FeedClient
from .utils import ChannelOrThread, can_post
from .views import NewsLayout


log = getLogger("red.maxcogs.technews")

FEED_URL: Final[str] = "https://wccftech.com/feed/"
CHECK_MINUTES: Final[int] = 5
MAX_POSTS: Final[int] = 5
MAX_AGE: Final[int] = 12 * 3600
SLACK: Final[int] = 30 * 60
MAX_SEEN: Final[int] = 400
POST_DELAY: Final[float] = 1.5


class TechNews(commands.Cog):
    """Auto posts new articles from Wccftech to a specified channel in your server."""

    __version__: Final[str] = "2.0.0"
    __author__: Final[str] = "MAX"
    __docs__: Final[str] = "https://github.com/ltzmax/maxcogs/blob/master/docs/TechNews.md"

    def __init__(self, bot: Red) -> None:
        self.bot = bot
        self.config = Config.get_conf(self, identifier=5823741293, force_registration=True)
        self.config.register_guild(
            channel_id=None,
            seen=[],
            last_published=None,
            last_article_link=None,
        )
        self.feed = FeedClient(FEED_URL)

    async def cog_load(self) -> None:
        self.check_feed.start()

    async def cog_unload(self) -> None:
        self.check_feed.cancel()
        await self.feed.close()

    def format_help_for_context(self, ctx: commands.Context) -> str:
        base = super().format_help_for_context(ctx)
        return f"{base}\n\nAuthor: {self.__author__}\nCog Version: {self.__version__}\nDocs: {self.__docs__}"

    async def red_delete_data_for_user(self, *, requester: str, user_id: int) -> None:
        return

    @tasks.loop(minutes=CHECK_MINUTES)
    async def check_feed(self) -> None:
        try:
            articles = await self.feed.fetch()
            if not articles:
                return
            guilds = await self.config.all_guilds()
            await asyncio.gather(
                *(
                    self._serve(guild_id, data, articles)
                    for guild_id, data in guilds.items()
                    if data.get("channel_id")
                )
            )
        except Exception:
            log.exception("Unexpected error in check_feed")

    @check_feed.before_loop
    async def before_check_feed(self) -> None:
        await self.bot.wait_until_ready()

    async def _serve(self, guild_id: int, data: dict[str, Any], articles: list[Article]) -> None:
        try:
            await self._serve_guild(guild_id, data, articles)
        except Exception:
            log.exception("Failed to process tech news for guild %s", guild_id)

    async def _serve_guild(
        self, guild_id: int, data: dict[str, Any], articles: list[Article]
    ) -> None:
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            return
        channel = guild.get_channel_or_thread(data["channel_id"])
        if channel is None:
            log.warning("Channel or thread %s not found in %s", data["channel_id"], guild.name)
            return
        if not can_post(guild.me, channel):
            log.warning(
                "Cannot post in %s (%s): missing permissions or archived", channel, guild.id
            )
            return
        if data["last_published"] is None:
            return await self._prime(guild, channel, data, articles)

        seen = list(data["seen"])
        known = set(seen)
        last = data["last_published"]
        now = time.time()
        fresh = [
            a
            for a in articles
            if known.isdisjoint(a.keys)
            and (
                a.published is None
                or (a.published >= last - SLACK and a.published >= now - MAX_AGE)
            )
        ]
        fresh.sort(key=lambda a: a.published or now)
        for article in fresh[:-MAX_POSTS]:
            seen.extend(article.keys)
        for article in fresh[-MAX_POSTS:]:
            if not await self._send(channel, article):
                break
            seen.extend(article.keys)
            last = max(last, article.published or last)
            await self._remember(guild, seen, last)
            await asyncio.sleep(POST_DELAY)
        else:
            await self._remember(guild, seen, last)

    async def _prime(
        self,
        guild: discord.Guild,
        channel: ChannelOrThread,
        data: dict[str, Any],
        articles: list[Article],
    ) -> None:
        if data["last_article_link"] is None and not await self._send(channel, articles[0]):
            return
        seen = [key for article in articles for key in article.keys]
        last = max((a.published for a in articles if a.published), default=time.time())
        await self._remember(guild, seen, last)
        await self.config.guild(guild).last_article_link.clear()
        log.info("Primed tech news in %s with %s articles", guild.name, len(articles))

    async def _remember(self, guild: discord.Guild, seen: list[str], last: float) -> None:
        group = self.config.guild(guild)
        await group.seen.set(seen[-MAX_SEEN:])
        await group.last_published.set(last)

    async def _send(self, channel: ChannelOrThread, article: Article) -> bool:
        for image in (article.image, None) if article.image else (None,):
            try:
                await channel.send(
                    view=NewsLayout(article, image),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return True
            except discord.HTTPException as e:
                if e.status == 400 and image:
                    continue
                log.warning("Failed to send %s to %s: %s", article.link, channel.id, e)
                return e.status == 400
        return True

    @commands.guild_only()
    @commands.group(name="technews")
    @commands.admin_or_permissions(manage_guild=True)
    async def technews(self, ctx: commands.Context) -> None:
        """Manage Wccftech news auto-posting."""

    @technews.command(name="channel")
    async def technews_channel(
        self, ctx: commands.Context, channel: discord.TextChannel | discord.Thread | None = None
    ) -> None:
        """Set or clear the channel or thread for tech news in this server.

        Supports both regular text channels and active threads.

        Note: changing the channel keeps track of what was already posted.
        Only articles newer than that are posted.

        **Examples:**
        - `[p]technews channel #news` - post to a text channel.
        - `[p]technews channel #some-thread` - post to a thread.
        - `[p]technews channel` - disable auto-posting.
        """
        group = self.config.guild(ctx.guild)
        if channel is None:
            await group.clear()
            return await ctx.send("Tech news auto-posting has been **disabled** in this server.")
        if not can_post(ctx.guild.me, channel):
            if isinstance(channel, discord.Thread) and channel.archived:
                return await ctx.send(f"{channel.mention} is archived. Choose an active thread.")
            return await ctx.send(f"I can't send messages in {channel.mention}.")
        await group.channel_id.set(channel.id)
        kind = "thread" if isinstance(channel, discord.Thread) else "channel"
        await ctx.send(f"Tech news will now be posted in {channel.mention} ({kind}).")
        if self.feed.articles:
            await self._serve(ctx.guild.id, await group.all(), self.feed.articles)

    @technews.command(name="status")
    async def technews_status(self, ctx: commands.Context) -> None:
        """Check the current tech news posting status for this server."""
        data = await self.config.guild(ctx.guild).all()
        channel = (
            ctx.guild.get_channel_or_thread(data["channel_id"]) if data["channel_id"] else None
        )
        last = data["last_published"]
        checked = self.feed.checked
        await ctx.send(
            f"**Posting channel:** {channel.mention if channel else 'Not set'}\n"
            f"**Last article published:** {f'<t:{int(last)}:R>' if last else 'None yet'}\n"
            f"**Articles tracked:** {len(data['seen'])}\n"
            f"**Feed:** {self.feed.error or 'OK'}"
            f"{f' (checked <t:{int(checked)}:R>)' if checked else ''}"
        )

    @technews.command(name="forcepost", hidden=True)
    @commands.cooldown(1, 120, commands.BucketType.guild)
    async def technews_forcepost(self, ctx: commands.Context) -> None:
        """Post the latest article here for debugging. This does not affect tracking."""
        if not can_post(ctx.guild.me, ctx.channel):
            return await ctx.send("I can't post in this channel or thread.")
        articles = await self.feed.fetch()
        if not articles:
            return await ctx.send(f"No articles available. Feed: {self.feed.error or 'empty'}")
        await self._send(ctx.channel, articles[0])
